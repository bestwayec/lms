import { useCallback, useEffect, useRef, useState } from 'react';
import { loadGoogleIdentity } from '../lib/googleIdentity';
import type { FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { GoogleAuth, TelegramAuth, landingFor } from '../lib/api';
import { ArrowLeftIcon } from '../components/icons';
import SEO from '../components/SEO';
import OtpInput from '../components/OtpInput';
import Brand from '../components/Brand';
import FooterCredit from '../components/FooterCredit';
import LanguageSwitcher from '../components/LanguageSwitcher';
import { safeNext } from '../lib/safeNext';
import TelegramAuthButton from '../components/TelegramAuthButton';

type TgPhase = 'idle' | 'waiting' | 'code' | 'done';

export default function Login() {
  const { login, loginWithTelegram, loginWithGoogle, error } = useAuth();
  const { lang, t } = useLang();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const urlError = searchParams.get('error');

  const [authTab, setAuthTab] = useState<'student' | 'staff'>('student');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [googleError, setGoogleError] = useState<string | null>(null);
  const hasGoogle = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID && import.meta.env.VITE_GOOGLE_CLIENT_ID.trim() !== "");

  // Friendly error message for URL error code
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
        return 'Google orqali kirish bekor qilindi.';
      case 'google_invalid_state':
        return 'Xavfsizlik tekshiruvidan o‘tmadi. Iltimos, qaytadan urinib ko‘ring.';
      case 'email_exists':
        return 'Bu email allaqachon ro‘yxatdan o‘tgan. Iltimos, parol bilan kiring.';
      case 'account_inactive':
        return 'Ushbu hisob faol emas. Qo‘llab-quvvatlash xizmatiga murojaat qiling.';
      default:
        return 'Avtorizatsiyada xatolik yuz berdi.';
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
                navigate(landingFor(user));
              } catch (err) {
                setGoogleError(err instanceof Error ? err.message : 'Google orqali kirishda xatolik yuz berdi.');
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
    (tokens: { access: string; refresh: string }, user: Record<string, unknown>, meta?: { isNewUser?: boolean }) => {
      stopPolling();
      setTgPhase('done');
      const adopted = loginWithTelegram(tokens, user);
      const nextUrl = safeNext(searchParams.get('next'));
      if (nextUrl) {
        navigate(nextUrl);
        return;
      }
      const needsOnboarding = Boolean(meta?.isNewUser || user.is_new_user || user.needs_subject_onboarding);
      if (needsOnboarding && adopted.role === 'student') {
        navigate('/profile#subject-choose');
        return;
      }
      navigate(landingFor(adopted));
    },
    [stopPolling, loginWithTelegram, searchParams, navigate],
  );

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

        {/* Auth Role Tabs: Student (1-Click Passwordless) vs Staff/Admin (Email & Password) */}
        <div
          role="tablist"
          style={{
            display: 'flex',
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
              flex: 1,
              minHeight: 44,
              padding: '8px 10px',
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
              gap: 6,
            }}
          >
            {lang === 'en' ? '⚡ Students (Telegram 1-click)' : lang === 'ru' ? '⚡ Ученики (Telegram 1-клик)' : "⚡ O‘quvchilar (Telegram 1-klik)"}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={authTab === 'staff'}
            onClick={() => setAuthTab('staff')}
            style={{
              flex: 1,
              minHeight: 44,
              padding: '8px 10px',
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
              gap: 6,
            }}
          >
            {lang === 'en' ? '🔑 Teachers & Admin' : lang === 'ru' ? '🔑 Учителя и Админ' : "🔑 O‘qituvchilar va Admin"}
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
                marginBottom: 18,
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--info-text)', marginBottom: 4 }}>
                {lang === 'en' ? '⚡ No password needed!' : lang === 'ru' ? '⚡ Пароль запоминать не нужно!' : '⚡ Parol eslab qolish shart emas!'}
              </div>
              <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.4 }}>
                {lang === 'en'
                  ? 'Sign in securely in one click using your Telegram account.'
                  : lang === 'ru'
                  ? 'Безопасный вход в один клик через ваш аккаунт Telegram.'
                  : 'Telegram hisobingiz orqali bir marta bosishda xavfsiz kiring.'}
              </div>
            </div>

            {/* Unified Telegram Auth: 1-Click Bot Deep-Link + Optional Widget + TMA Auto-Login */}
            {tgPhase === 'idle' && (
              <div style={{ marginBottom: 12 }}>
                <TelegramAuthButton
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
                  <span style={{ fontSize: 20 }}>⚡️</span>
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
                  <div
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      width: 42,
                      height: 42,
                      borderRadius: '50%',
                      background: 'rgba(56, 189, 248, 0.12)',
                      color: 'var(--info-text)',
                      fontSize: 20,
                      marginBottom: 8,
                    }}
                  >
                    ⚡
                  </div>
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
                    ← {t('cancel') || 'Bekor qilish'}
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
                <svg width="18" height="18" viewBox="0 0 24 24">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                </svg>
                {googleBusy ? 'Google hisobiga ulanmoqda...' : '🌐 Google orqali kirish'}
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
              {lang === 'en'
                ? 'Sign in with your staff email and password for teachers and administrators.'
                : lang === 'ru'
                ? 'Вход по служебной электронной почте и паролю для учителей и администраторов.'
                : 'Ustozlar va adminlar uchun xizmat pochtasi hamda maxfiy parol orqali kirish.'}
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
            <p className="muted" style={{ marginTop: 16, textAlign: 'center' }}>
              <Link to="/password-reset">{t('forgot_password')}</Link>
            </p>
          </div>
        )}

        <p className="muted" style={{ marginTop: 24, textAlign: 'center' }}>
          <Link to="/register">{t('register')}</Link>
        </p>

        <FooterCredit compact />
      </div>
    </main>
  );
}
