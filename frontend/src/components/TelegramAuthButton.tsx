import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, ChevronUp, Copy, ExternalLink, Loader2, RefreshCw, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { Auth, TelegramAuth, getTokens, type TelegramAuthConfig, type TokenPair } from '../lib/api';
import {
  broadcastAuthCompleted,
  clearPendingTelegramSession,
  loadPendingTelegramSession,
  savePendingTelegramSession,
  type PendingTelegramBotSession,
} from '../lib/telegramAuthSession';
import {
  getTelegramInitData,
  hasTelegramLaunch,
  initTelegramWebApp,
  loadTelegramScript,
} from '../pages/tma/telegram';

interface TelegramAuthButtonProps {
  onSuccess: (
    tokens: TokenPair,
    user: Record<string, unknown>,
    meta?: { isNewUser?: boolean; next?: string | null },
  ) => void;
  compact?: boolean;
  nextPath?: string | null;
}

declare global {
  interface Window {
    __grandecTgWidgetLogin?: (user: Record<string, unknown>) => void;
  }
}

export default function TelegramAuthButton({
  onSuccess,
  compact = false,
  nextPath = null,
}: TelegramAuthButtonProps) {
  const { t, lang, setLang } = useLang();
  const inTelegramMiniApp = hasTelegramLaunch() || Boolean(getTelegramInitData());

  const [config, setConfig] = useState<TelegramAuthConfig>({
    bot_username: 'grandec_uz_bot',
    widget_enabled: false,
    deeplink_enabled: true,
  });
  const [phase, setPhase] = useState<'idle' | 'tma_loading' | 'waiting' | 'approved' | 'error'>(() =>
    inTelegramMiniApp ? 'tma_loading' : 'idle',
  );
  const [busy, setBusy] = useState(inTelegramMiniApp);
  const [tmaFailed, setTmaFailed] = useState(false);
  const [botUrl, setBotUrl] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(180);
  const [copied, setCopied] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showWidget, setShowWidget] = useState(false);

  const pollTimerRef = useRef<number | null>(null);
  const countdownTimerRef = useRef<number | null>(null);
  const activeSessionRef = useRef<PendingTelegramBotSession | null>(null);
  const pollInFlightRef = useRef(false);
  const widgetRef = useRef<HTMLDivElement | null>(null);
  const tmaTriedRef = useRef(false);
  const onSuccessRef = useRef(onSuccess);
  onSuccessRef.current = onSuccess;

  const clearTimers = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    if (countdownTimerRef.current !== null) {
      window.clearInterval(countdownTimerRef.current);
      countdownTimerRef.current = null;
    }
  }, []);

  const stopSession = useCallback(
    (clearStorage = true) => {
      clearTimers();
      activeSessionRef.current = null;
      pollInFlightRef.current = false;
      setBotUrl(null);
      if (clearStorage) clearPendingTelegramSession();
    },
    [clearTimers],
  );

  const pollOnce = useCallback(async () => {
    const sess = activeSessionRef.current;
    if (!sess || pollInFlightRef.current) return;
    if (Date.now() >= sess.expires_at) {
      stopSession(true);
      setPhase('error');
      setErrorMsg(t('tg_auth_expired'));
      return;
    }

    pollInFlightRef.current = true;
    try {
      const poll = await TelegramAuth.pollBotSession(sess.session_token);
      // Guard against stale response if user canceled mid-flight
      if (activeSessionRef.current?.session_token !== sess.session_token) return;

      if (poll.status === 'APPROVED' && poll.tokens && poll.user) {
        const savedNext = sess.next;
        const approvedTokens = poll.tokens;
        const approvedUser = poll.user;
        const isNewUser = Boolean(poll.is_new_user ?? approvedUser.is_new_user);
        stopSession(true);
        setPhase('approved');
        broadcastAuthCompleted({
          tokens: approvedTokens,
          user: approvedUser,
          isNewUser,
          next: savedNext,
        });
        window.setTimeout(() => {
          onSuccessRef.current(approvedTokens, approvedUser, {
            isNewUser,
            next: savedNext,
          });
        }, 240);
      } else if (poll.status === 'CONSUMED') {
        // If a sibling tab consumed the session via ?tg_exchange=, adopt the saved tokens cleanly!
        const existingTokens = getTokens();
        if (existingTokens.access && existingTokens.refresh) {
          const savedNext = sess.next;
          stopSession(true);
          setPhase('approved');
          try {
            const me = await Auth.me();
            onSuccessRef.current(
              { access: existingTokens.access, refresh: existingTokens.refresh },
              me as unknown as Record<string, unknown>,
              { next: savedNext },
            );
            return;
          } catch {
            /* fall through to expired state if tokens are invalid */
          }
        }
        stopSession(true);
        setPhase('error');
        setErrorMsg(t('tg_auth_expired'));
      } else if (
        poll.status === 'EXPIRED' ||
        poll.status === 'NOT_FOUND' ||
        poll.httpStatus === 410
      ) {
        stopSession(true);
        setPhase('error');
        setErrorMsg(t('tg_auth_expired'));
      } else if (poll.status === 'RATE_LIMITED' || poll.httpStatus === 429) {
        clearTimers();
        setPhase('error');
        setErrorMsg(t('tg_auth_rate_limited'));
      } else if (poll.status === 'DISABLED' || poll.httpStatus === 403) {
        stopSession(true);
        setPhase('error');
        setErrorMsg(t('tg_auth_account_disabled'));
      }
    } catch {
      /* ignore transient network hiccup while waiting */
    } finally {
      pollInFlightRef.current = false;
    }
  }, [clearTimers, stopSession, t]);

  const attachWaitingLoop = useCallback(
    (sess: PendingTelegramBotSession) => {
      clearTimers();
      activeSessionRef.current = sess;
      setBotUrl(sess.bot_url);
      setConfig((prev) =>
        sess.bot_username && prev.bot_username !== sess.bot_username
          ? { ...prev, bot_username: sess.bot_username }
          : prev,
      );
      setRemaining(Math.max(1, Math.ceil((sess.expires_at - Date.now()) / 1000)));
      setPhase('waiting');
      setShowWidget(false);

      countdownTimerRef.current = window.setInterval(() => {
        const left = Math.max(0, Math.ceil((sess.expires_at - Date.now()) / 1000));
        setRemaining(left);
        if (left <= 0) {
          stopSession(true);
          setPhase('error');
          setErrorMsg(t('tg_auth_expired'));
        }
      }, 1000);

      pollTimerRef.current = window.setInterval(() => {
        void pollOnce();
      }, 1500);
    },
    [clearTimers, pollOnce, stopSession, t],
  );

  // Load non-secret public Telegram config
  useEffect(() => {
    let alive = true;
    TelegramAuth.getConfig()
      .then((cfg) => {
        if (alive) setConfig(cfg);
      })
      .catch(() => {
        /* keep safe default bot username */
      });
    return () => {
      alive = false;
      clearTimers();
    };
  }, [clearTimers]);

  // Immediate poll when user switches back from Telegram app on mobile/desktop
  useEffect(() => {
    if (phase !== 'waiting') return;
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        void pollOnce();
      }
    };
    const onFocus = () => {
      void pollOnce();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onFocus);
    return () => {
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onFocus);
    };
  }, [phase, pollOnce]);

  // Auto-resume pending deep-link session after browser reload or tab switch
  useEffect(() => {
    if (inTelegramMiniApp) return;
    const pending = loadPendingTelegramSession();
    if (!pending) return;
    attachWaitingLoop(pending);
    void pollOnce();
  }, [attachWaitingLoop, inTelegramMiniApp, pollOnce]);

  // Seamless Telegram Mini App auto-login (awaits SDK load, never loops to external bot link)
  const runTmaAuth = useCallback(async () => {
    setPhase('tma_loading');
    setBusy(true);
    setTmaFailed(false);
    setErrorMsg(null);

    if (hasTelegramLaunch()) {
      await loadTelegramScript().catch(() => undefined);
    }
    const wa = initTelegramWebApp() ?? (typeof window !== 'undefined' ? window.Telegram?.WebApp : undefined);
    const initData = getTelegramInitData() || wa?.initData || '';
    if (!initData) {
      if (hasTelegramLaunch()) {
        setTmaFailed(true);
        setPhase('error');
        setErrorMsg(t('tg_auth_tma_err'));
        setBusy(false);
      } else {
        setPhase('idle');
        setBusy(false);
      }
      return;
    }

    const tgLang = wa?.initDataUnsafe?.user?.language_code?.toLowerCase();
    if (tgLang && !localStorage.getItem('lms_lang')) {
      setLang(tgLang.startsWith('ru') ? 'ru' : tgLang.startsWith('en') ? 'en' : 'uz');
    }
    try {
      wa?.ready?.();
      wa?.expand?.();
    } catch {
      /* ignore */
    }

    try {
      const res = await TelegramAuth.loginWithInitData(initData);
      setPhase('approved');
      onSuccessRef.current(res.tokens, res.user, {
        isNewUser: Boolean(res.user?.is_new_user),
        next: nextPath,
      });
    } catch (err) {
      setTmaFailed(true);
      setPhase('error');
      setErrorMsg(err instanceof Error ? err.message : t('tg_auth_tma_err'));
      setBusy(false);
    }
  }, [nextPath, setLang, t]);

  useEffect(() => {
    if (tmaTriedRef.current || !inTelegramMiniApp) return;
    tmaTriedRef.current = true;
    void runTmaAuth();
  }, [inTelegramMiniApp, runTmaAuth]);

  // Mount official Telegram Login Widget ONLY when explicitly opened by the user
  useEffect(() => {
    if (!showWidget || !config.widget_enabled || !widgetRef.current || phase === 'waiting') {
      return;
    }
    const container = widgetRef.current;
    container.innerHTML = '';

    window.__grandecTgWidgetLogin = (tgUser: Record<string, unknown>) => {
      setBusy(true);
      setErrorMsg(null);
      TelegramAuth.loginWithWidgetV1(tgUser)
        .then((res) => {
          clearPendingTelegramSession();
          onSuccessRef.current(res.tokens, res.user, {
            isNewUser: Boolean(res.user?.is_new_user),
          });
        })
        .catch((err) => {
          setErrorMsg(err instanceof Error ? err.message : t('tg_auth_err_generic'));
          setPhase('error');
        })
        .finally(() => setBusy(false));
    };

    const script = document.createElement('script');
    script.src = 'https://telegram.org/js/telegram-widget.js?22';
    script.async = true;
    script.setAttribute('data-telegram-login', config.bot_username || 'grandec_uz_bot');
    script.setAttribute('data-size', compact ? 'medium' : 'large');
    script.setAttribute('data-radius', '12');
    script.setAttribute('data-onauth', '__grandecTgWidgetLogin(user)');
    script.setAttribute('data-request-access', 'write');
    container.appendChild(script);

    return () => {
      container.innerHTML = '';
      delete window.__grandecTgWidgetLogin;
    };
  }, [showWidget, config.widget_enabled, config.bot_username, compact, phase, t]);

  const startDeepLink = async () => {
    stopSession(true);
    setErrorMsg(null);
    setCopied(false);
    setTmaFailed(false);
    setBusy(true);
    const popup = window.open('', '_blank');
    try {
      const started = await TelegramAuth.createBotSession(lang);
      if (!started.bot_url || !started.bot_url.startsWith('https://t.me/')) {
        throw new Error(t('tg_auth_err_generic'));
      }
      const ttlSeconds = Math.max(30, started.expires_in || 180);
      const pending: PendingTelegramBotSession = {
        session_token: started.session_token,
        bot_url: started.bot_url,
        bot_username: started.bot_username || config.bot_username || 'grandec_uz_bot',
        expires_at: Date.now() + ttlSeconds * 1000,
        next: nextPath,
      };
      savePendingTelegramSession(pending);
      attachWaitingLoop(pending);

      if (popup && !popup.closed) {
        popup.opener = null;
        popup.location.href = started.bot_url;
        popup.focus();
      }
    } catch (err) {
      if (popup && !popup.closed) popup.close();
      setPhase('error');
      const status = (err as { status?: number })?.status;
      if (status === 429) {
        setErrorMsg(t('tg_auth_rate_limited'));
      } else if (status === 403) {
        setErrorMsg(t('tg_auth_account_disabled'));
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('tg_auth_err_generic'));
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!botUrl) return;
    try {
      await navigator.clipboard.writeText(botUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore */
    }
  };

  const handleCancel = () => {
    stopSession(true);
    setPhase('idle');
    setErrorMsg(null);
  };

  const mm = String(Math.floor(remaining / 60)).padStart(2, '0');
  const ss = String(remaining % 60).padStart(2, '0');

  // Inside Telegram Mini App: clean loading card without flashing web buttons
  if (phase === 'tma_loading') {
    return (
      <div
        role="status"
        style={{
          width: '100%',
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
    );
  }

  // Confirmed inside Telegram: instant crisp confirmation before redirect
  if (phase === 'approved') {
    return (
      <div
        role="status"
        style={{
          width: '100%',
          padding: '16px 14px',
          borderRadius: 12,
          background: 'rgba(16, 185, 129, 0.12)',
          border: '1px solid rgba(16, 185, 129, 0.38)',
          color: '#10B981',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 10,
          fontWeight: 800,
          fontSize: 14,
        }}
      >
        <Check size={18} aria-hidden />
        <span>{t('tg_auth_approved')}</span>
      </div>
    );
  }

  // Inside Telegram Mini App: if auto-auth genuinely failed, show ONLY a 1-tap retry button
  // (never trap TMA users in an external browser deep-link loop).
  if (inTelegramMiniApp) {
    return (
      <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
        {errorMsg && (
          <div
            role="alert"
            style={{
              padding: '12px 14px',
              borderRadius: 12,
              background: 'rgba(239, 68, 68, 0.08)',
              border: '1px solid rgba(239, 68, 68, 0.28)',
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
            }}
          >
            <span className="error" style={{ margin: 0, fontSize: 13 }}>
              {errorMsg}
            </span>
            <button
              type="button"
              className="btn primary"
              disabled={busy}
              onClick={() => void runTmaAuth()}
              style={{
                width: '100%',
                minHeight: 44,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 8,
                fontWeight: 700,
              }}
            >
              <RefreshCw size={15} aria-hidden />
              <span>{t('tg_auth_retry')}</span>
            </button>
          </div>
        )}
      </div>
    );
  }

  return (
    <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
      {phase !== 'waiting' ? (
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={() => void startDeepLink()}
          style={{
            width: '100%',
            minHeight: compact ? 44 : 48,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 10,
            background: '#1F6391',
            border: 'none',
            color: '#ffffff',
            fontWeight: 800,
            fontSize: compact ? 14 : 15,
            padding: compact ? '10px 16px' : '13px 18px',
            borderRadius: 12,
            boxShadow: '0 4px 16px rgba(34, 158, 217, 0.28)',
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          {busy ? (
            <Loader2 size={18} className="animate-spin" aria-hidden />
          ) : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm4.64 6.8c-.15 1.58-.8 5.42-1.13 7.19-.14.75-.42 1-.68 1.03-.58.05-1.02-.38-1.58-.75-.88-.58-1.38-.94-2.23-1.5-.99-.65-.35-1.01.22-1.59.15-.15 2.71-2.48 2.76-2.69.01-.03.01-.14-.07-.19-.08-.05-.19-.02-.27 0-.12.03-1.99 1.27-5.61 3.72-.53.36-1.01.54-1.44.53-.47-.01-1.38-.27-2.06-.49-.83-.27-1.49-.42-1.43-.88.03-.24.38-.49 1.03-.75 4.04-1.76 6.74-2.92 8.09-3.51 3.85-1.65 4.65-1.94 5.17-1.95.12 0 .37.03.54.17.14.12.18.28.2.45-.02.07-.02.19-.04.28z"
                fill="#ffffff"
              />
            </svg>
          )}
          <span>{busy ? t('tg_auth_opening') : t('tg_auth_cta')}</span>
        </button>
      ) : (
        <div
          role="status"
          style={{
            padding: 14,
            borderRadius: 14,
            background: 'rgba(14, 165, 233, 0.08)',
            border: '1px solid rgba(14, 165, 233, 0.3)',
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: 13 }}>
              <Loader2 size={16} className="animate-spin" aria-hidden />
              {t('tg_auth_waiting')}
            </span>
            <span style={{ fontVariantNumeric: 'tabular-nums', fontWeight: 800, fontSize: 12 }}>
              {mm}:{ss}
            </span>
          </div>
          <p className="muted small" style={{ margin: 0, lineHeight: 1.45 }}>
            {t('tg_auth_bot_hint').replace('{bot}', `@${config.bot_username}`)}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {botUrl && (
              <a
                href={botUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn sm primary"
                style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 38 }}
              >
                <ExternalLink size={14} aria-hidden />
                {t('tg_auth_reopen_bot')}
              </a>
            )}
            {botUrl && (
              <button
                type="button"
                className="btn sm"
                onClick={() => void handleCopy()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 38 }}
              >
                {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                {copied ? t('tg_auth_copied') : t('tg_auth_copy_link')}
              </button>
            )}
            <button
              type="button"
              className="btn sm"
              onClick={handleCancel}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 4, minHeight: 38 }}
            >
              <X size={14} aria-hidden />
              {t('tg_auth_cancel')}
            </button>
          </div>
        </div>
      )}

      {/* Optional secondary Telegram Browser Widget — hidden by default to avoid duplicate CTA */}
      {!inTelegramMiniApp && config.widget_enabled && phase !== 'waiting' && (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
          <button
            type="button"
            aria-expanded={showWidget}
            onClick={() => setShowWidget((v) => !v)}
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--text-muted)',
              fontSize: 12,
              fontWeight: 600,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '4px 8px',
              minHeight: 32,
            }}
          >
            <span>{t('tg_auth_widget_toggle')}</span>
            {showWidget ? <ChevronUp size={14} aria-hidden /> : <ChevronDown size={14} aria-hidden />}
          </button>
          {showWidget && (
            <div
              ref={widgetRef}
              style={{ display: 'flex', justifyContent: 'center', minHeight: 40 }}
              aria-label={t('tg_auth_widget_label')}
            />
          )}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          style={{
            padding: '10px 12px',
            borderRadius: 10,
            background: 'rgba(239, 68, 68, 0.08)',
            border: '1px solid rgba(239, 68, 68, 0.28)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 8,
          }}
        >
          <span className="error" style={{ margin: 0, fontSize: 13 }}>
            {errorMsg}
          </span>
          <button
            type="button"
            className="btn sm"
            onClick={() => {
              if (tmaFailed && inTelegramMiniApp) {
                void runTmaAuth();
              } else {
                void startDeepLink();
              }
            }}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 34 }}
          >
            <RefreshCw size={13} aria-hidden />
            <span>{t('tg_auth_retry')}</span>
          </button>
        </div>
      )}
    </div>
  );
}
