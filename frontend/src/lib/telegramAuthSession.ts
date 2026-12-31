import { safeNext } from './safeNext.ts';

export const PENDING_TG_AUTH_STORAGE_KEY = 'grandec_tg_bot_auth_session';
export const TG_AUTH_BROADCAST_CHANNEL = 'grandec_tg_auth_sync';
export const TG_AUTH_BROADCAST_STORAGE_KEY = 'grandec_tg_auth_completed';

export interface PendingTelegramBotSession {
  session_token: string;
  bot_url: string;
  bot_username: string;
  expires_at: number; // epoch ms
  next: string | null;
}

export interface AuthCompletedBroadcast {
  tokens: { access: string; refresh: string };
  user: Record<string, unknown>;
  isNewUser?: boolean;
  next?: string | null;
  ts: number;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function defaultStorage(): StorageLike | null {
  try {
    if (typeof window !== 'undefined' && window.localStorage) return window.localStorage;
    if (typeof window !== 'undefined' && window.sessionStorage) return window.sessionStorage;
    return null;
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
      bot_username: typeof parsed.bot_username === 'string' && parsed.bot_username ? parsed.bot_username : 'grandec_uz_bot',
      expires_at: parsed.expires_at,
      next: safeNext(typeof parsed.next === 'string' ? parsed.next : null),
    };
  } catch {
    clearPendingTelegramSession(storage);
    return null;
  }
}

/**
 * Broadcast completed Telegram login to sibling browser tabs via BroadcastChannel
 * with a localStorage storage-event fallback so the original waiting tab signs in
 * cleanly when the user returns via a newly opened tab.
 */
export function broadcastAuthCompleted(payload: Omit<AuthCompletedBroadcast, 'ts'>): void {
  if (typeof window === 'undefined') return;
  const message: AuthCompletedBroadcast = {
    ...payload,
    next: safeNext(payload.next ?? null),
    ts: Date.now(),
  };
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel(TG_AUTH_BROADCAST_CHANNEL);
      ch.postMessage(message);
      ch.close();
    }
  } catch {
    /* ignore unsupported environments */
  }
  try {
    window.localStorage.setItem(TG_AUTH_BROADCAST_STORAGE_KEY, JSON.stringify({ ts: message.ts, next: message.next }));
    window.localStorage.removeItem(TG_AUTH_BROADCAST_STORAGE_KEY);
  } catch {
    /* ignore private-mode storage errors */
  }
}

export function subscribeAuthCompleted(
  onAuth: (payload: AuthCompletedBroadcast) => void,
  onStorageSignal?: (next: string | null) => void,
): () => void {
  if (typeof window === 'undefined') return () => undefined;
  let ch: BroadcastChannel | null = null;
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      ch = new BroadcastChannel(TG_AUTH_BROADCAST_CHANNEL);
      ch.onmessage = (event: MessageEvent<AuthCompletedBroadcast>) => {
        const data = event.data;
        if (data && data.tokens?.access && data.tokens?.refresh && data.user) {
          onAuth(data);
        }
      };
    }
  } catch {
    ch = null;
  }

  const onStorage = (event: StorageEvent) => {
    if (event.key !== TG_AUTH_BROADCAST_STORAGE_KEY || !event.newValue) return;
    try {
      const parsed = JSON.parse(event.newValue) as { next?: string | null } | null;
      onStorageSignal?.(safeNext(parsed?.next ?? null));
    } catch {
      onStorageSignal?.(null);
    }
  };
  window.addEventListener('storage', onStorage);

  return () => {
    try {
      ch?.close();
    } catch {
      /* ignore */
    }
    window.removeEventListener('storage', onStorage);
  };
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
