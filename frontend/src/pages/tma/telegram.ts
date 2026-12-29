/** Minimal Telegram WebApp typings + safe helpers (old tma/index.html parity + full SPA integration). */

export interface TelegramBackButton {
  show: () => void;
  hide: () => void;
  onClick: (cb: () => void) => void;
  offClick: (cb: () => void) => void;
}

export interface TelegramMainButton {
  text: string;
  isVisible: boolean;
  isActive: boolean;
  setText: (text: string) => void;
  show: () => void;
  hide: () => void;
  enable: () => void;
  disable: () => void;
  showProgress: (leaveActive?: boolean) => void;
  hideProgress: () => void;
  onClick: (cb: () => void) => void;
  offClick: (cb: () => void) => void;
}

export interface TelegramHaptics {
  impactOccurred: (style: 'light' | 'medium' | 'heavy') => void;
  notificationOccurred: (type: 'error' | 'success' | 'warning') => void;
  selectionChanged: () => void;
}

export interface TelegramThemeParams {
  bg_color?: string;
  text_color?: string;
  hint_color?: string;
  link_color?: string;
  button_color?: string;
  button_text_color?: string;
  secondary_bg_color?: string;
  header_bg_color?: string;
}

export interface TelegramWebApp {
  initData: string;
  initDataUnsafe?: {
    user?: {
      id?: number;
      first_name?: string;
      last_name?: string;
      username?: string;
      language_code?: string;
    };
    start_param?: string;
    auth_date?: number;
    hash?: string;
  };
  colorScheme: 'light' | 'dark';
  themeParams?: TelegramThemeParams;
  viewportHeight: number;
  viewportStableHeight: number;
  isExpanded: boolean;
  BackButton?: TelegramBackButton;
  MainButton?: TelegramMainButton;
  HapticFeedback?: TelegramHaptics;
  onEvent?: (event: 'themeChanged', callback: () => void) => void;
  offEvent?: (event: 'themeChanged', callback: () => void) => void;
  ready: () => void;
  expand: () => void;
  close: () => void;
  enableClosingConfirmation: () => void;
  disableClosingConfirmation: () => void;
  setHeaderColor: (color: string) => void;
  setBackgroundColor: (color: string) => void;
  openLink?: (url: string, options?: { try_instant_view?: boolean }) => void;
  openTelegramLink?: (url: string) => void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TelegramWebApp };
  }
}

export function tg(): TelegramWebApp | null {
  try {
    return window.Telegram?.WebApp ?? null;
  } catch {
    return null;
  }
}

/**
 * Open an external URL safely inside Telegram Mini App when supported.
 * Returns true only when Telegram WebApp actually handled the navigation
 * (so callers should call e.preventDefault() only on true).
 */
export function openExternalLink(url: string): boolean {
  const wa = tg();
  if (!wa || typeof wa.openLink !== 'function') return false;
  try {
    wa.openLink(url);
    return true;
  } catch {
    return false;
  }
}

/**
 * Open a https://t.me/... link natively inside Telegram Mini App when supported.
 * Falls back to openLink if openTelegramLink is unavailable.
 * Returns true only when Telegram WebApp actually handled the navigation.
 */
export function openTelegramUrl(url: string): boolean {
  const wa = tg();
  if (!wa) return false;
  if (typeof wa.openTelegramLink === 'function' && /^https:\/\/t\.me\//i.test(url)) {
    try {
      wa.openTelegramLink(url);
      return true;
    } catch {
      /* fallback to openLink below */
    }
  }
  return openExternalLink(url);
}

export function hasTelegramLaunch(): boolean {
  if (tg()) return true;
  if (/(?:[?#&])tgWebApp(?:Data|Version|Platform|StartParam)=/.test(location.search + location.hash)) return true;
  try {
    return Boolean(sessionStorage.getItem('__telegram__initParams'));
  } catch {
    return false;
  }
}

let telegramScript: Promise<void> | undefined;

export function loadTelegramScript(): Promise<void> {
  if (tg()) return Promise.resolve();
  telegramScript ??= new Promise((resolve) => {
    const s = document.createElement('script');
    s.src = 'https://telegram.org/js/telegram-web-app.js';
    s.async = true;
    const complete = () => {
      window.clearTimeout(timeout);
      if (!tg()) {
        s.remove();
        telegramScript = undefined;
      }
      resolve();
    };
    const timeout = window.setTimeout(complete, 4000);
    s.onload = complete;
    s.onerror = complete;
    document.head.appendChild(s);
  });
  return telegramScript;
}

/**
 * Sync Telegram Mini App colorScheme into the document when the user has not
 * saved an explicit local theme override, and update WebApp chrome colors.
 */
export function syncTelegramTheme(wa: TelegramWebApp | null = tg()): void {
  if (!wa) return;
  const scheme: 'dark' | 'light' = wa.colorScheme === 'dark' ? 'dark' : 'light';
  try {
    const saved = localStorage.getItem('theme_v2') || localStorage.getItem('theme');
    if (saved !== 'dark' && saved !== 'light' && saved !== 'system') {
      const root = document.documentElement;
      root.setAttribute('data-theme', scheme);
      root.classList.remove('light', 'dark');
      root.classList.add(scheme);
      root.style.colorScheme = scheme;
      const metaTheme = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
      if (metaTheme) {
        metaTheme.content = scheme === 'dark' ? '#070B12' : '#F8FAFC';
      }
    }
  } catch {
    /* ignore storage errors in private mode */
  }
  try {
    wa.setHeaderColor(wa.themeParams?.header_bg_color || (scheme === 'dark' ? '#0D1421' : '#FFFFFF'));
    wa.setBackgroundColor(wa.themeParams?.bg_color || (scheme === 'dark' ? '#070B12' : '#F8FAFC'));
  } catch {
    /* older clients */
  }
}

/**
 * Full Telegram WebApp setup:
 * 1. Expand viewport to full available height
 * 2. Block swipe-down-to-close via enableClosingConfirmation
 * 3. Match theme colors (header & background)
 */
export function initTelegramWebApp(): TelegramWebApp | null {
  const wa = tg();
  if (!wa) return null;
  try {
    wa.ready();
    wa.expand();
    if (typeof wa.enableClosingConfirmation === 'function') {
      wa.enableClosingConfirmation();
    }
    syncTelegramTheme(wa);
  } catch (err) {
    console.warn('Telegram WebApp setup non-critical notice:', err);
  }
  return wa;
}

export function hapticImpact(style: 'light' | 'heavy' = 'light'): void {
  try {
    tg()?.HapticFeedback?.impactOccurred(style);
  } catch {
    /* older clients — ignore */
  }
}

export function hapticNotify(type: 'error' | 'success' | 'warning'): void {
  try {
    tg()?.HapticFeedback?.notificationOccurred(type);
  } catch {
    /* older clients — ignore */
  }
}

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

export function countWords(text: string): number {
  const t = text.trim();
  if (!t) return 0;
  return t.split(/\s+/).filter((w) => w.length > 0).length;
}
