import { safeNext } from './safeNext.ts';

export const PENDING_TG_AUTH_STORAGE_KEY = 'grandec_tg_bot_auth_session';

export interface PendingTelegramBotSession {
  session_token: string;
  bot_url: string;
  bot_username: string;
  expires_at: number; // epoch ms
  next: string | null;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function defaultStorage(): StorageLike | null {
  try {
    return typeof window !== 'undefined' && window.sessionStorage ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

export function savePendingTelegramSession(
  session: PendingTelegramBotSession,
  storage: StorageLike | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    storage.setItem(PENDING_TG_AUTH_STORAGE_KEY, JSON.stringify(session));
  } catch {
    /* ignore quota/private-mode storage errors */
  }
}

export function clearPendingTelegramSession(
  storage: StorageLike | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    storage.removeItem(PENDING_TG_AUTH_STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

export function loadPendingTelegramSession(
  nowMs: number = Date.now(),
  storage: StorageLike | null = defaultStorage(),
): PendingTelegramBotSession | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(PENDING_TG_AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingTelegramBotSession> | null;
    if (
      !parsed ||
      typeof parsed.session_token !== 'string' ||
      !parsed.session_token.trim() ||
      typeof parsed.bot_url !== 'string' ||
      !parsed.bot_url.startsWith('https://t.me/') ||
      typeof parsed.expires_at !== 'number' ||
      !Number.isFinite(parsed.expires_at)
    ) {
      clearPendingTelegramSession(storage);
      return null;
    }
    if (parsed.expires_at <= nowMs) {
      clearPendingTelegramSession(storage);
      return null;
    }
    return {
      session_token: parsed.session_token,
      bot_url: parsed.bot_url,
      bot_username: typeof parsed.bot_username === 'string' && parsed.bot_username ? parsed.bot_username : 'uz_essaygrader_bot',
      expires_at: parsed.expires_at,
      next: safeNext(typeof parsed.next === 'string' ? parsed.next : null),
    };
  } catch {
    clearPendingTelegramSession(storage);
    return null;
  }
}

/**
 * Choose initial Login tab based on `?next=`.
 * Staff/Admin routes (`/panel`, `/teacher`, `/enterprise`) default to email/password (`staff`);
 * student routes (including `/live?pin=123456` or empty) default to 1-click Telegram (`student`).
 */
export function resolveInitialAuthTab(nextParam: string | null | undefined): 'student' | 'staff' {
  const clean = safeNext(nextParam);
  if (!clean) return 'student';
  if (/^\/(panel|teacher|enterprise)(\/|\?|#|$)/.test(clean)) {
    return 'staff';
  }
  return 'student';
}
