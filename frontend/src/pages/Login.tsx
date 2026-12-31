import { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { loadGoogleIdentity } from '../lib/googleIdentity';
import type { FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { GoogleAuth, TelegramAuth, getTokens, landingFor } from '../lib/api';
import { ArrowLeftIcon } from '../components/icons';
import SEO from '../components/SEO';
import OtpInput from '../components/OtpInput';
import Brand from '../components/Brand';
import FooterCredit from '../components/FooterCredit';
import LanguageSwitcher from '../components/LanguageSwitcher';
import { safeNext } from '../lib/safeNext';
import {
  broadcastAuthCompleted,
  clearPendingTelegramSession,
  loadPendingTelegramSession,
  resolveInitialAuthTab,
  subscribeAuthCompleted,
} from '../lib/telegramAuthSession';
import TelegramAuthButton from '../components/TelegramAuthButton';

type TgPhase = 'idle' | 'waiting' | 'code' | 'done';

export default function Login() {
  const { user, login, loginWithTelegram, loginWithGoogle, error } = useAuth();
  const { t } = useLang();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const urlError = searchParams.get('error');
  const nextParam = searchParams.get('next');
  const tgExchangeParam = searchParams.get('tg_exchange');
  const tgSessionParam = searchParams.get('tg_session');

  const [authTab, setAuthTab] = useState<'student' | 'staff'>(() => resolveInitialAuthTab(nextParam));
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [googleError, setGoogleError] = useState<string | null>(null);
  const [exchangeBusy, setExchangeBusy] = useState(Boolean(tgExchangeParam || tgSessionParam));
  const exchangeHandledRef = useRef(false);
  const hasGoogle = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID && import.meta.env.VITE_GOOGLE_CLIENT_ID.trim() !== "");

  // Silently clean up ?error=google_not_configured from address bar
  useEffect(() => {
    if (urlError === 'google_not_configured' || (typeof window !== 'undefined' && window.location.search.includes('google_not_configured'))) {
      window.history.replaceState({}, document.title, window.location.pathname);
    }
  }, [urlError]);

  const getUrlErrorMessage = (code: string | null): string | null => {
    if (!code) return null;
    switch (code) {
      case 'google_not_configured':
        return null;
      case 'google_cancelled':
        return t('login_err_google_cancelled');
      case 'google_invalid_state':
        return t('login_err_google_state');
      case 'email_exists':
        return t('login_err_email_exists');
      case 'account_inactive':
        return t('login_err_account_inactive');
      default:
        return t('login_err_generic');
    }
  };

  const isGoogleUnconfigured =
    urlError === 'google_not_configured' ||
    (typeof error === 'string' &&
      (error.includes('google_not_configured') ||
        error.includes('Google orqali kirish hali sozlanmagan') ||
        error.includes('Google kirish hali sozlanmagan')));
  const activeError = isGoogleUnconfigured
    ? null
    : (getUrlErrorMessage(urlError) || googleError || error);

  const handleGoogleClick = async () => {
    setGoogleBusy(true);
    setGoogleError(null);
    try {
      const cfg = await GoogleAuth.getConfig();
      if (cfg.enabled && cfg.client_id) await loadGoogleIdentity().catch(() => undefined);
      const google = (window as unknown as {
        google?: {
          accounts?: {
            id?: {
              initialize: (options: Record<string, unknown>) => void;
              prompt: (notification?: (event: unknown) => void) => void;
            };
          };
        };
      }).google;

      if (cfg.enabled && cfg.client_id && google?.accounts?.id) {
        google.accounts.id.initialize({
          client_id: cfg.client_id,
          callback: async (resp: { credential?: string }) => {
            if (resp.credential) {
              try {
                const user = await loginWithGoogle(resp.credential);
                navigate(safeNext(searchParams.get('next')) || landingFor(user));
              } catch (err) {
                setGoogleError(err instanceof Error ? err.message : t('login_err_google_generic'));
                setGoogleBusy(false);
              }
            }
          },
          auto_select: false,
          cancel_on_tap_outside: true,
        });

        google.accounts.id.prompt((notification: unknown) => {
          const notif = notification as { isNotDisplayed?: () => boolean; isSkippedMoment?: () => boolean };
          if (notif?.isNotDisplayed?.() || notif?.isSkippedMoment?.()) {
            window.location.href = GoogleAuth.startUrl;
          }
        });
        return;
      }
    } catch {
      /* fallback to standard redirect */
    }
    window.location.href = GoogleAuth.startUrl;
  };

  // -- Telegram bot login (fallback 6-digit code state) --------------------
  const [tgPhase, setTgPhase] = useState<TgPhase>('idle');
  const [tgToken, setTgToken] = useState<string | null>(null);
  const [tgDeepLink, setTgDeepLink] = useState<string | null>(null);
  const [tgCode, setTgCode] = useState('');
  const [tgError, setTgError] = useState<string | null>(null);
  const [tgBusy, setTgBusy] = useState(false);
  const pollRef = useRef<number | null>(null);

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  const adoptTelegramLogin = useCallback(
    (
      tokens: { access: string; refresh: string },
      rawUser: Record<string, unknown>,
      meta?: { isNewUser?: boolean; next?: string | null },
    ) => {
      stopPolling();
      setTgPhase('done');
      const adopted = loginWithTelegram(tokens, rawUser);
      const nextUrl = safeNext(searchParams.get('next')) || safeNext(meta?.next);
      if (nextUrl) {
        navigate(nextUrl, { replace: true });
        return;
      }
      const needsOnboarding = Boolean(meta?.isNewUser || rawUser.is_new_user || rawUser.needs_subject_onboarding);
      if (needsOnboarding && adopted.role === 'student') {
        navigate('/profile#subject-choose', { replace: true });
        return;
      }
      navigate(landingFor(adopted), { replace: true });
    },
    [stopPolling, loginWithTelegram, searchParams, navigate],
  );

  // If AuthContext already authenticated the user (TMA auto-login or cross-tab sync), leave /login immediately
  useEffect(() => {
    if (!user || exchangeBusy) return;
    const nextUrl = safeNext(nextParam);
    navigate(nextUrl || landingFor(user), { replace: true });
  }, [user, exchangeBusy, nextParam, navigate]);

  // Listen for login completed in a sibling tab (e.g. user clicked return button from Telegram)
  useEffect(() => {
    return subscribeAuthCompleted((payload) => {
      clearPendingTelegramSession();
      adoptTelegramLogin(payload.tokens, payload.user, {
        isNewUser: payload.isNewUser,
        next: payload.next,
      });
    });
  }, [adoptTelegramLogin]);

  // 1-Click Magic Return Exchange: ?tg_exchange=<code> (or ?tg_session=<token>)
  useEffect(() => {
    const code = (tgExchangeParam || '').trim();
    const sessionTok = (tgSessionParam || '').trim();
    if ((!code && !sessionTok) || exchangeHandledRef.current) return;
    exchangeHandledRef.current = true;

    // Immediately strip single-use code from URL & browser history so it cannot leak via Referer
    if (typeof window !== 'undefined') {
      const cleaned = new URLSearchParams(window.location.search);
      cleaned.delete('tg_exchange');
      cleaned.delete('tg_session');
      const qs = cleaned.toString();
      window.history.replaceState({}, document.title, window.location.pathname + (qs ? `?${qs}` : ''));
    }

    const pendingNext = loadPendingTelegramSession()?.next ?? null;
    const resolvedNext = safeNext(nextParam) || safeNext(pendingNext);
    setAuthTab('student');
    setExchangeBusy(true);
    setTgError(null);

    const run = async () => {
      try {
        if (code) {
          const res = await TelegramAuth.exchangeBotCode(code);
          clearPendingTelegramSession();
          const isNewUser = Boolean(res.is_new_user ?? res.user?.is_new_user);
          broadcastAuthCompleted({
            tokens: res.tokens,
            user: res.user,
            isNewUser,
            next: resolvedNext,
          });
          adoptTelegramLogin(res.tokens, res.user, { isNewUser, next: resolvedNext });
          return;
        }
        if (sessionTok) {
          const poll = await TelegramAuth.pollBotSession(sessionTok);
          if (poll.status === 'APPROVED' && poll.tokens && poll.user) {
            clearPendingTelegramSession();
            const isNewUser = Boolean(poll.is_new_user ?? poll.user?.is_new_user);
            broadcastAuthCompleted({
              tokens: poll.tokens,
              user: poll.user,
              isNewUser,
              next: resolvedNext,
            });
            adoptTelegramLogin(poll.tokens, poll.user, { isNewUser, next: resolvedNext });
            return;
          }
          setTgError(poll.error || t('tg_auth_expired'));
        }
      } catch (err) {
        if (!getTokens().access) {
          setTgError(err instanceof Error ? err.message : t('tg_auth_expired'));
        }
      } finally {
        setExchangeBusy(false);
      }
    };
    void run();
  }, [tgExchangeParam, tgSessionParam, nextParam, adoptTelegramLogin, t]);

  useEffect(() => {
    return stopPolling;
  }, [stopPolling]);

  const pollStatus = async (token: string) => {
    try {
      const st = await TelegramAuth.status(token);
      if (st.status === 'verified') {
        stopPolling();
        setTgBusy(true);
        try {
          const res = await TelegramAuth.loginWithToken(token);
          adoptTelegramLogin(res.tokens, res.user);
          return;
        } catch {
          // If automatic token login fails, fallback to code input
          setTgPhase('code');
          setTgError(null);
        } finally {
          setTgBusy(false);
        }
      } else if (st.status !== 'pending') {
        stopPolling();
        setTgPhase('idle');
        setTgToken(null);
        setTgError(st.error || t('code_invalid_js'));
      }
    } catch {
      /* transient network error — keep polling */
    }
  };

  const submitTelegramCode = async (e?: FormEvent, overrideCode?: string) => {
    if (e) e.preventDefault();
    const codeToSubmit = (overrideCode || tgCode).trim();
    if (!/^\d{6}$/.test(codeToSubmit)) {
      setTgError(t('code_invalid_js'));
      return;
    }
    setTgBusy(true);
    setTgError(null);
    try {
      const data = await TelegramAuth.loginWithCode(codeToSubmit);
      adoptTelegramLogin(data.tokens, data.user);
    } catch (err) {
      setTgError(err instanceof Error ? err.message : t('code_invalid_js'));
    } finally {
      setTgBusy(false);
    }
  };

  const confirmTelegramDone = async () => {
    if (!tgToken) return;
    setTgBusy(true);
    setTgError(null);
    try {
      const data = await TelegramAuth.loginWithToken(tgToken);
      adoptTelegramLogin(data.tokens, data.user);
    } catch {
      // Token not consumable yet (user still in bot conversation) — resume
      // polling and let them finish, or enter the 6-digit code instead.
      if (pollRef.current === null && tgToken) {
        const token = tgToken;
        pollRef.current = window.setInterval(() => void pollStatus(token), 2000);
      }
      setTgError(t('code_hint'));
    } finally {
      setTgBusy(false);
    }
  };

  const cancelTelegramAuth = () => {
    stopPolling();
    setTgPhase('idle');
    setTgToken(null);
    setTgDeepLink(null);
    setTgCode('');
    setTgError(null);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const user = await login(email, password);
      navigate(safeNext(searchParams.get('next')) || landingFor(user));
    } catch {
      /* error shown from context */
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-wrap" id="main-content" tabIndex={-1}>
      <SEO
        title={t('login_title')}
        description={t('login_subtitle')}
        canonical="/login"
      />
      <div className="auth-card">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
          <Link to="/" className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 44, textDecoration: 'none' }}>
            <ArrowLeftIcon size={14} className="ico" /> {t('back_home')}
          </Link>
          <LanguageSwitcher />
        </div>
        <div className="auth-brand"><Brand /></div>
        <h1>{t('login')}</h1>
        <p className="muted">{t('login_subtitle')}</p>

        {/* Auth Role Tabs: Student (Telegram) vs Staff & Admin (Email & Password) */}
        <div
          role="tablist"
          aria-label={t('login')}
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            background: 'var(--bg-elevated)',
            borderRadius: 12,
            padding: 4,
            marginTop: 16,
            marginBottom: 20,
            border: '1px solid var(--border-subtle)',
            gap: 4,
          }}
        >
          <button
            type="button"
            role="tab"
            aria-selected={authTab === 'student'}
            onClick={() => setAuthTab('student')}
            style={{
              minHeight: 42,
              padding: '8px 12px',
              borderRadius: 8,
              border: 'none',
              background: authTab === 'student' ? 'var(--brand-primary)' : 'transparent',
              color: authTab === 'student' ? 'var(--brand-primary-text)' : 'var(--text-primary)',
              fontWeight: 700,
              fontSize: 13,
              cursor: 'pointer',
              transition: 'background-color 160ms ease, color 160ms ease',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {t('login_tab_student')}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={authTab === 'staff'}
            onClick={() => setAuthTab('staff')}
            style={{
              minHeight: 42,
              padding: '8px 12px',
              borderRadius: 8,
              border: 'none',
              background: authTab === 'staff' ? 'var(--brand-primary)' : 'transparent',
              color: authTab === 'staff' ? 'var(--brand-primary-text)' : 'var(--text-primary)',
              fontWeight: 700,
              fontSize: 13,
              cursor: 'pointer',
              transition: 'background-color 160ms ease, color 160ms ease',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {t('login_tab_staff')}
          </button>
        </div>

        {authTab === 'student' ? (
          <div>
            <div
              style={{
                background: 'var(--brand-telegram-bg)',
                border: '1px solid var(--info-border)',
                borderRadius: 12,
                padding: '12px 14px',
                marginBottom: 16,
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--info-text)', marginBottom: 4 }}>
                {t('login_tg_banner_title')}
              </div>
              <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.4 }}>
                {t('login_tg_banner_desc')}
              </div>
            </div>

            {/* Unified Telegram Auth: 1-Click Bot Deep-Link + Collapsible Widget + TMA Auto-Login */}
            {exchangeBusy ? (
              <div
                role="status"
                style={{
                  marginBottom: 12,
                  padding: '16px 14px',
                  borderRadius: 12,
                  background: 'rgba(14, 165, 233, 0.08)',
                  border: '1px solid rgba(14, 165, 233, 0.28)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 10,
                  fontWeight: 700,
                  fontSize: 14,
                }}
              >
                <Loader2 size={18} className="animate-spin" aria-hidden />
                <span>{t('tg_auth_tma_loading')}</span>
              </div>
            ) : tgPhase === 'idle' && (
              <div style={{ marginBottom: 12 }}>
                <TelegramAuthButton
                  nextPath={safeNext(nextParam)}
                  onSuccess={(tokens, rawUser, meta) => adoptTelegramLogin(tokens, rawUser, meta)}
                />
              </div>
            )}

            {/* Telegram Interactive Verification State */}
            {tgPhase === 'waiting' && (
              <div
                style={{
                  marginBottom: 14,
                  padding: 16,
                  borderRadius: 14,
                  background: 'rgba(56, 189, 248, 0.08)',
                  border: '1px solid rgba(56, 189, 248, 0.25)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <strong style={{ fontSize: 14, color: 'var(--info-text)' }}>
                    {t('telegram_1click_authenticating')}
                  </strong>
                </div>
                <p className="muted small" style={{ margin: '0 0 12px', lineHeight: 1.5 }}>
                  {t('telegram_1click_hint')}
                </p>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {tgDeepLink && (
                    <a
                      className="btn"
                      href={tgDeepLink}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{
                        textDecoration: 'none',
                        background: 'rgba(56, 189, 248, 0.15)',
                        color: 'var(--info-text)',
                        border: '1px solid rgba(56, 189, 248, 0.3)',
                        fontWeight: 700,
                        padding: '8px 14px',
                      }}
                    >
                      {t('telegram_open_btn')}
                    </a>
                  )}
                  <button
                    type="button"
                    className="btn primary sm"
                    disabled={tgBusy}
                    onClick={() => void confirmTelegramDone()}
                  >
                    {tgBusy ? '…' : t('submit')}
                  </button>
                  <button type="button" className="btn sm" onClick={cancelTelegramAuth}>
                    ✕
                  </button>
                </div>
                <div style={{ marginTop: 12, paddingTop: 10, borderTop: '1px dashed var(--border-subtle)' }}>
                  <button
                    type="button"
                    onClick={() => setTgPhase('code')}
                    style={{
                      background: 'none',
                      border: 'none',
                      color: 'var(--text-muted)',
                      fontSize: 12,
                      minHeight: 36,
                      cursor: 'pointer',
                      textDecoration: 'underline',
                      padding: '4px 0',
                    }}
                  >
                    {t('telegram_manual_code_fallback')}
                  </button>
                </div>
              </div>
            )}

            {/* Telegram 6-digit Code State */}
            {tgPhase === 'code' && (
              <form onSubmit={(e) => void submitTelegramCode(e)} className="form" style={{ marginBottom: 14 }}>
                <div style={{ textAlign: 'center', marginBottom: 6 }}>
                  <h4 style={{ margin: '0 0 4px', fontSize: 16, fontWeight: 700, color: 'var(--ink)' }}>
                    {t('telegram_login_step2')}
                  </h4>
                  <p className="muted small" style={{ margin: 0, fontSize: 13 }}>
                    {t('code_hint')}
                  </p>
                </div>

                <OtpInput
                  value={tgCode}
                  onChange={setTgCode}
                  onComplete={(code) => void submitTelegramCode(undefined, code)}
                  disabled={tgBusy}
                  error={Boolean(tgError)}
                />

                <button
                  type="submit"
                  className="btn primary"
                  style={{
                    width: '100%',
                    height: 44,
                    fontSize: 15,
                    fontWeight: 600,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 8,
                    borderRadius: 12,
                  }}
                  disabled={tgBusy || tgCode.length !== 6}
                >
                  {tgBusy ? '…' : (
                    <>
                      <span>{t('submit')}</span>
                      <span>→</span>
                    </>
                  )}
                </button>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10 }}>
                  <p className="muted small" style={{ margin: 0, fontSize: 11 }}>{t('code_expires')}</p>
                  <button
                    type="button"
                    onClick={cancelTelegramAuth}
                    style={{
                      background: 'none',
                      border: 'none',
                      color: 'var(--text-muted)',
                      fontSize: 12,
                      minHeight: 36,
                      cursor: 'pointer',
                      padding: '4px 6px',
                    }}
                  >
                    ← {t('cancel')}
                  </button>
                </div>
              </form>
            )}

            {/* Secondary CTA: Google Auth (Only shown if VITE_GOOGLE_CLIENT_ID is configured) */}
            {hasGoogle && (
              <button
                type="button"
                onClick={handleGoogleClick}
                disabled={googleBusy}
                className="btn"
                style={{
                  width: '100%',
                  minHeight: 44,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 10,
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-strong)',
                  color: 'var(--text-primary)',
                  fontWeight: 700,
                  padding: '12px 16px',
                  borderRadius: 12,
                  cursor: googleBusy ? 'wait' : 'pointer',
                  opacity: googleBusy ? 0.7 : 1,
                }}
              >
                <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                </svg>
                {googleBusy ? t('login_google_connecting') : t('login_google_cta')}
              </button>
            )}

            {tgError && <p className="error" style={{ marginTop: 12 }}>{tgError}</p>}
            {activeError && activeError !== 'google_not_configured' && !activeError.includes('google_not_configured') && (
              <p className="error" style={{ marginTop: 12 }}>{activeError}</p>
            )}
          </div>
        ) : (
          <div>
            <p className="muted small" style={{ marginBottom: 16 }}>
              {t('login_staff_desc')}
            </p>
            <form onSubmit={onSubmit} className="form">
              <div className="floating">
                <input
                  id="email"
                  type="email"
                  required
                  placeholder={t('email')}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                />
                <label htmlFor="email">{t('email')}</label>
              </div>
              <div className="floating">
                <input
                  id="password"
                  type="password"
                  required
                  placeholder={t('password')}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                />
                <label htmlFor="password">{t('password')}</label>
              </div>
              {activeError && <p className="error">{activeError}</p>}
              <button className="btn primary btn-glow" disabled={busy} style={{ width: '100%', marginTop: 8 }}>
                {busy ? '…' : t('login')}
              </button>
            </form>
            <div style={{ marginTop: 14, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
              <Link to="/password-reset" className="muted small">
                {t('forgot_password')}
              </Link>
              <button
                type="button"
                onClick={() => setAuthTab('student')}
                style={{
                  background: 'none',
                  border: 'none',
                  color: 'var(--info-text)',
                  fontSize: 12.5,
                  fontWeight: 600,
                  cursor: 'pointer',
                  padding: '4px 8px',
                  minHeight: 34,
                }}
              >
                {t('login_staff_tg_shortcut')}
              </button>
            </div>
          </div>
        )}

        <div
          style={{
            marginTop: 20,
            paddingTop: 16,
            borderTop: '1px solid var(--border-subtle)',
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
          }}
        >
          {authTab === 'student' && (
            <p className="muted small" style={{ margin: 0, fontSize: 12 }}>
              {t('login_tg_auto_signup_hint')}
            </p>
          )}
          <p className="muted small" style={{ margin: 0 }}>
            <Link to="/register">{t('login_register_email_cta')}</Link>
          </p>
        </div>

        <FooterCredit compact />
      </div>
    </main>
  );
}
