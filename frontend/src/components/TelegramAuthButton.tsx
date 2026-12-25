import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, Copy, ExternalLink, Loader2, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { TelegramAuth, type TelegramAuthConfig, type TokenPair } from '../lib/api';

interface TelegramAuthButtonProps {
  onSuccess: (tokens: TokenPair, user: Record<string, unknown>, meta?: { isNewUser?: boolean }) => void;
  compact?: boolean;
}

declare global {
  interface Window {
    __grandecTgWidgetLogin?: (user: Record<string, unknown>) => void;
  }
}

export default function TelegramAuthButton({ onSuccess, compact = false }: TelegramAuthButtonProps) {
  const { t, setLang } = useLang();
  const [config, setConfig] = useState<TelegramAuthConfig>({
    bot_username: 'uz_essaygrader_bot',
    widget_enabled: false,
    deeplink_enabled: true,
  });
  const [phase, setPhase] = useState<'idle' | 'waiting' | 'error'>('idle');
  const [busy, setBusy] = useState(
    () => typeof window !== 'undefined' && Boolean(window.Telegram?.WebApp?.initData),
  );
  const [botUrl, setBotUrl] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(180);
  const [copied, setCopied] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const pollTimerRef = useRef<number | null>(null);
  const countdownTimerRef = useRef<number | null>(null);
  const widgetRef = useRef<HTMLDivElement | null>(null);
  const tmaTriedRef = useRef(false);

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

  // Silent auto-login when opened inside Telegram Mini App
  useEffect(() => {
    if (tmaTriedRef.current) return;
    const wa = typeof window !== 'undefined' ? window.Telegram?.WebApp : undefined;
    if (!wa?.initData) return;
    tmaTriedRef.current = true;
    const tgLang = wa.initDataUnsafe?.user?.language_code?.toLowerCase();
    if (tgLang) {
      setLang(tgLang.startsWith('ru') ? 'ru' : tgLang.startsWith('en') ? 'en' : 'uz');
    }
    try {
      wa.ready?.();
      wa.expand?.();
    } catch {
      /* ignore */
    }
    TelegramAuth.loginWithInitData(wa.initData)
      .then((res) => {
        onSuccess(res.tokens, res.user, { isNewUser: Boolean(res.user?.is_new_user) });
      })
      .catch(() => {
        setBusy(false);
      });
  }, [onSuccess, setLang]);

  // Mount official Telegram Login Widget when backend enables it
  useEffect(() => {
    if (!config.widget_enabled || !widgetRef.current || phase === 'waiting') return;
    const container = widgetRef.current;
    container.innerHTML = '';

    window.__grandecTgWidgetLogin = (tgUser: Record<string, unknown>) => {
      setBusy(true);
      setErrorMsg(null);
      TelegramAuth.loginWithWidgetV1(tgUser)
        .then((res) => {
          onSuccess(res.tokens, res.user, { isNewUser: Boolean(res.user?.is_new_user) });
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
    script.setAttribute('data-telegram-login', config.bot_username || 'uz_essaygrader_bot');
    script.setAttribute('data-size', compact ? 'medium' : 'large');
    script.setAttribute('data-radius', '12');
    script.setAttribute('data-onauth', '__grandecTgWidgetLogin(user)');
    script.setAttribute('data-request-access', 'write');
    container.appendChild(script);

    return () => {
      container.innerHTML = '';
      delete window.__grandecTgWidgetLogin;
    };
  }, [config.widget_enabled, config.bot_username, compact, phase, onSuccess, t]);

  const startDeepLink = async () => {
    clearTimers();
    setErrorMsg(null);
    setCopied(false);
    setBusy(true);
    const popup = window.open('', '_blank');
    try {
      const started = await TelegramAuth.createBotSession();
      if (!started.bot_url || !started.bot_url.startsWith('https://t.me/')) {
        throw new Error(t('tg_auth_err_generic'));
      }
      setBotUrl(started.bot_url);
      setRemaining(started.expires_in || 180);
      setPhase('waiting');

      if (popup && !popup.closed) {
        popup.opener = null;
        popup.location.href = started.bot_url;
        popup.focus();
      }

      countdownTimerRef.current = window.setInterval(() => {
        setRemaining((prev) => {
          if (prev <= 1) {
            clearTimers();
            setPhase('idle');
            setBotUrl(null);
            setErrorMsg(t('tg_auth_expired'));
            return 0;
          }
          return prev - 1;
        });
      }, 1000);

      pollTimerRef.current = window.setInterval(async () => {
        try {
          const poll = await TelegramAuth.pollBotSession(started.session_token);
          if (poll.status === 'APPROVED' && poll.tokens && poll.user) {
            clearTimers();
            setPhase('idle');
            setBotUrl(null);
            onSuccess(poll.tokens, poll.user, {
              isNewUser: Boolean(poll.is_new_user ?? poll.user.is_new_user),
            });
          } else if (poll.status === 'EXPIRED' || poll.status === 'CONSUMED' || poll.status === 'NOT_FOUND') {
            clearTimers();
            setPhase('idle');
            setBotUrl(null);
            setErrorMsg(t('tg_auth_expired'));
          }
        } catch {
          /* ignore transient poll error */
        }
      }, 2000);
    } catch (err) {
      if (popup && !popup.closed) popup.close();
      setPhase('error');
      setErrorMsg(err instanceof Error ? err.message : t('tg_auth_err_generic'));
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
    clearTimers();
    setPhase('idle');
    setBotUrl(null);
    setErrorMsg(null);
  };

  const mm = String(Math.floor(remaining / 60)).padStart(2, '0');
  const ss = String(remaining % 60).padStart(2, '0');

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
            <Loader2 size={18} className="animate-spin" />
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
              <Loader2 size={16} className="animate-spin" />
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
                <ExternalLink size={14} />
                {t('tg_auth_open_bot')}
              </a>
            )}
            {botUrl && (
              <button
                type="button"
                className="btn sm"
                onClick={() => void handleCopy()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 38 }}
              >
                {copied ? <Check size={14} /> : <Copy size={14} />}
                {copied ? t('tg_auth_copied') : t('tg_auth_copy_link')}
              </button>
            )}
            <button
              type="button"
              className="btn sm"
              onClick={handleCancel}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 4, minHeight: 38 }}
            >
              <X size={14} />
              {t('tg_auth_cancel')}
            </button>
          </div>
        </div>
      )}

      {config.widget_enabled && phase !== 'waiting' && (
        <div
          ref={widgetRef}
          style={{ display: 'flex', justifyContent: 'center', minHeight: 40 }}
          aria-label={t('tg_auth_widget_label')}
        />
      )}

      {errorMsg && (
        <p className="error" role="alert" style={{ margin: 0, fontSize: 13 }}>
          {errorMsg}
        </p>
      )}
    </div>
  );
}
