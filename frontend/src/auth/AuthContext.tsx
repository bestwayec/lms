import { Ctx } from './authState';
import { loadGoogleIdentity } from '../lib/googleIdentity';
import {
  useCallback,
  useEffect,
  useState,
} from 'react';
import type { ReactNode } from 'react';
import {
  Auth,
  AuthExpiredError,
  GoogleAuth,
  SessionAuth,
  TelegramAuth,
  clearTokens,
  getTokens,
  landingFor,
  login as apiLogin,
  logout as apiLogout,
  normalizeUser,
  register as apiRegister,
  setTokens,
} from '../lib/api';
import type { AuthUser, TokenPair } from '../lib/api';
import { storeLang } from '../i18n/LangContext';
import { safeNext } from '../lib/safeNext';
import { subscribeAuthCompleted } from '../lib/telegramAuthSession';
import {
  getTelegramInitData,
  hasTelegramLaunch,
  initTelegramWebApp,
  loadTelegramScript,
  syncTelegramTheme,
} from '../pages/tma/telegram';

/** Public SPA paths where an expired session must NOT force a /login bounce. */
const PUBLIC_PREFIXES = ['/tma', '/pricing', '/login', '/register', '/password-reset', '/verify', '/certificates/verify'];

function isProtectedPath(pathname: string): boolean {
  if (pathname === '/') return false;
  return !PUBLIC_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

/** Adopt user's saved profile language when this device has no local override yet. */
function adoptServerLang(language: unknown): void {
  try {
    const existing = localStorage.getItem('lms_lang');
    if (existing === 'uz' || existing === 'ru' || existing === 'en') {
      return;
    }
    if (language === 'uz' || language === 'ru' || language === 'en') {
      storeLang(language);
      window.dispatchEvent(new CustomEvent('grandec-lang-sync', { detail: language }));
      return;
    }
    storeLang('uz');
  } catch {
    /* ignore */
  }
}

/** Login and register payloads can lack the plan and subject; /me is the single source for both. */
function syncFromMe(set: (u: AuthUser) => void): void {
  Auth.me().then(set).catch(() => undefined);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [authModalMode, setAuthModalMode] = useState<'login' | 'register'>('login');

  const openAuthModal = useCallback((mode: 'login' | 'register' = 'login') => {
    setAuthModalMode(mode);
    setIsAuthModalOpen(true);
  }, []);

  const closeAuthModal = useCallback(() => {
    setIsAuthModalOpen(false);
  }, []);

  // Sync login completed in another browser tab (e.g. ?tg_exchange= opened from Telegram)
  useEffect(() => {
    return subscribeAuthCompleted(
      (payload) => {
        setTokens(payload.tokens.access, payload.tokens.refresh);
        const adopted = normalizeUser(payload.user);
        setUser(adopted);
        adoptServerLang(adopted.language);
        syncFromMe(setUser);
      },
      () => {
        const { access } = getTokens();
        if (access) {
          Auth.me()
            .then((u) => {
              setUser(u);
              adoptServerLang(u.language);
            })
            .catch(() => undefined);
        }
      },
    );
  }, []);

  // Restore session on mount if tokens exist (api() auto-refreshes if needed).
  // Also check URL parameters for OAuth redirect tokens (?access=...&refresh=...)
  // and fallback to active Django session.
  useEffect(() => {
    let mounted = true;
    let cleanupThemeListener: (() => void) | null = null;
    const restore = () => {
      if (!mounted) return;
      // 1. Initialize Telegram WebApp viewport, closing guard, and theme sync
      const tma = initTelegramWebApp();
      if (tma && typeof tma.onEvent === 'function') {
        const onThemeChanged = () => syncTelegramTheme(tma);
        tma.onEvent('themeChanged', onThemeChanged);
        cleanupThemeListener = () => {
          try {
            tma.offEvent?.('themeChanged', onThemeChanged);
          } catch {
            /* ignore older clients */
          }
        };
      }
      const tmaInitData = getTelegramInitData() || tma?.initData || (typeof window !== 'undefined' ? window.Telegram?.WebApp?.initData : '') || '';
      const isMiniApp = /^\/tma\/?$/.test(window.location.pathname);
      const params = new URLSearchParams(window.location.search);
      const startParam = tma?.initDataUnsafe?.start_param || params.get('tgWebAppStartParam') || '';
      const safeReturnNext = safeNext(params.get('next'));

      const handleDeepLink = (sp: string) => {
        if (isMiniApp || !sp) return;
        if (sp.startsWith('test_')) {
          const testId = sp.replace('test_', '');
          if (testId && !window.location.pathname.includes(`/take-test/${testId}`)) {
            window.location.assign(`/take-test/${testId}`);
          }
        } else if (sp.startsWith('group_')) {
          const groupCode = sp.replace('group_', '');
          if (groupCode) window.location.assign(`/groups/${groupCode}`);
        }
      };

      const authenticateWithTma = (rawInitData: string) => {
        const safetyTimer = setTimeout(() => {
          setLoading(false);
        }, 12_000);

        // Shared single-flight request: Login.tsx signs in with the same
        // initData on mount if needed.
        TelegramAuth.loginWithInitData(rawInitData)
          .then((raw) => {
            const data = raw as typeof raw & { success?: boolean; start_param?: string };
            if (data.success && data.tokens) {
              setTokens(data.tokens.access, data.tokens.refresh);
              const resolved = normalizeUser(data.user);
              setUser(resolved);
              adoptServerLang(resolved.language);
              syncFromMe(setUser);
              const targetParam = data.start_param || startParam;
              if (targetParam) {
                handleDeepLink(targetParam);
              } else if (
                window.location.pathname === '/' ||
                window.location.pathname === '/login' ||
                window.location.pathname === '/register'
              ) {
                window.location.assign(safeReturnNext || landingFor(resolved));
              }
            }
          })
          .catch((err: unknown) => {
            if (mounted && (isMiniApp || window.location.pathname === '/login') && err instanceof Error) {
              setError(err.message);
            }
          })
          .finally(() => {
            clearTimeout(safetyTimer);
            setLoading(false);
          });
      };

      // 2. Zero-friction Telegram Mini App authentication if within Telegram
      if (tmaInitData && !getTokens().access) {
        authenticateWithTma(tmaInitData);
        return;
      }

      // Credentials are never accepted from the URL: a crafted link could otherwise log a
      // victim into the attacker's account, and tokens in URLs leak through history, Referer
      // headers and logs. A legacy ?access=&refresh= link is only stripped from the address bar;
      // the Google/Telegram session is picked up through SessionAuth.status() below.
      if (params.has('access') || params.has('refresh') || params.get('oauth')) {
        params.delete('access');
        params.delete('refresh');
        params.delete('oauth');
        const query = params.toString();
        window.history.replaceState({}, document.title, window.location.pathname + (query ? `?${query}` : '') + window.location.hash);
      }

      const { access, refresh } = getTokens();
      if (!access && !refresh) {
        SessionAuth.status()
          .then((st) => {
            if (st.authenticated && st.tokens) {
              setTokens(st.tokens.access, st.tokens.refresh);
              // The session payload has no plan, subject or onboarding state, so a
              // cookie-restored user (Telegram / Google) showed "FREE" next to an
              // active PRO subscription. /me is the single source for those.
              const fallback = st.user ? normalizeUser(st.user) : null;
              return Auth.me()
                .catch(() => fallback)
                .then((u) => {
                  if (u) {
                    setUser(u);
                    adoptServerLang(u.language);
                  }
                });
            }
            return undefined;
          })
          .catch(() => undefined)
          .finally(() => setLoading(false));
        return;
      }

      Auth.me()
        .then((u) => {
          setUser(u);
          adoptServerLang(u.language);
          if (startParam) {
            handleDeepLink(startParam);
          } else if (tmaInitData && (window.location.pathname === '/' || window.location.pathname === '/login')) {
            window.location.assign(safeReturnNext || landingFor(u));
          }
          setLoading(false);
        })
        .catch((e) => {
          if (tmaInitData) {
            clearTokens();
            authenticateWithTma(tmaInitData);
            return;
          }
          setUser(null);
          setLoading(false);
          if (e instanceof AuthExpiredError && isProtectedPath(window.location.pathname)) {
            window.location.assign('/login');
          }
        });
    };
    if (hasTelegramLaunch()) void loadTelegramScript().then(restore);
    else restore();
    return () => {
      mounted = false;
      cleanupThemeListener?.();
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    setError(null);
    try {
      const { user } = await apiLogin(email, password);
      adoptServerLang(user.language);
      setUser(user);
      syncFromMe(setUser);
      return user;
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Login failed.');
      throw e;
    }
  }, []);

  const loginWithTokens = useCallback(
    async (tokens: TokenPair, rawUser?: Record<string, unknown>) => {
      setError(null);
      setTokens(tokens.access, tokens.refresh);
      let resolvedUser: AuthUser;
      if (rawUser) {
        resolvedUser = normalizeUser(rawUser);
      } else {
        resolvedUser = await Auth.me();
      }
      adoptServerLang(resolvedUser.language);
      setUser(resolvedUser);
      syncFromMe(setUser);
      return resolvedUser;
    },
    [],
  );

  const loginWithGoogle = useCallback(
    async (credential: string) => {
      setError(null);
      try {
        const data = await GoogleAuth.verify(credential);
        setTokens(data.tokens.access, data.tokens.refresh);
        const user = normalizeUser(data.user);
        adoptServerLang(user.language);
        setUser(user);
        syncFromMe(setUser);
        return user;
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Google login failed.');
        throw e;
      }
    },
    [],
  );

  // Google One Tap automatic prompt on landing/public pages
  useEffect(() => {
    if (loading || user) return;

    let cancelled = false;
    GoogleAuth.getConfig().then(async (cfg) => {
      if (cancelled || !cfg.enabled || !cfg.client_id) return;
      // Telegram Mini App users sign in with initData; never pull GIS there.
      if ((window as unknown as { Telegram?: { WebApp?: { initData?: string } } }).Telegram?.WebApp?.initData) return;
      try {
        await loadGoogleIdentity();
      } catch {
        return;
      }
      if (cancelled) return;
      const google = (window as unknown as {
        google?: {
          accounts?: {
            id?: {
              initialize: (options: Record<string, unknown>) => void;
              prompt: () => void;
            };
          };
        };
      }).google;

      if (!google?.accounts?.id) return;

      try {
        google.accounts.id.initialize({
          client_id: cfg.client_id,
          callback: async (resp: { credential?: string }) => {
            if (resp.credential) {
              try {
                await loginWithGoogle(resp.credential);
              } catch (err) {
                console.error('Google One Tap verification failed:', err);
              }
            }
          },
          auto_select: false,
          cancel_on_tap_outside: true,
        });
        google.accounts.id.prompt();
      } catch {
        /* ignore GIS initialization errors */
      }
    });

    return () => {
      cancelled = true;
    };
  }, [loading, user, loginWithGoogle]);

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      password_confirm: string;
      first_name: string;
      last_name: string;
      role?: string;
    }) => {
      setError(null);
      try {
        const { user } = await apiRegister(payload);
        adoptServerLang(user.language);
        setUser(user);
        syncFromMe(setUser);
        return user;
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Registration failed.');
        throw e;
      }
    },
    [],
  );

  const logout = useCallback(async () => {
    await apiLogout();
    setUser(null);
  }, []);

  const loginWithTelegram = useCallback((tokens: TokenPair, rawUser: Record<string, unknown>) => {
    setError(null);
    setTokens(tokens.access, tokens.refresh);
    const user = normalizeUser(rawUser);
    adoptServerLang(user.language);
    setUser(user);
    syncFromMe(setUser);
    return user;
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const u = await Auth.me();
      setUser(u);
      return u;
    } catch {
      return null;
    }
  }, []);

  const updateUserLocal = useCallback((partial: Partial<AuthUser>) => {
    setUser((prev) => (prev ? { ...prev, ...partial } : null));
  }, []);

  return (
    <Ctx.Provider
      value={{
        user,
        loading,
        error,
        isAuthModalOpen,
        authModalMode,
        openAuthModal,
        closeAuthModal,
        login,
        loginWithTokens,
        loginWithTelegram,
        loginWithGoogle,
        register,
        logout,
        refreshUser,
        updateUserLocal,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}
