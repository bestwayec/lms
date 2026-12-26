import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, Copy, ExternalLink, Loader2, ShieldAlert, Unlink, X } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { TelegramAuth, type TelegramAuthConfig } from '../lib/api';

export default function TelegramLinkCard() {
  const { user, updateUserLocal } = useAuth();
  const { t } = useLang();

  const [config, setConfig] = useState<TelegramAuthConfig>({
    bot_username: 'uz_essaygrader_bot',
    widget_enabled: false,
    deeplink_enabled: true,
  });
  const [waiting, setWaiting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [botUrl, setBotUrl] = useState<string | null>(null);
  const [remaining, setRemaining] = useState(180);
  const [copied, setCopied] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const pollTimerRef = useRef<number | null>(null);
  const countdownTimerRef = useRef<number | null>(null);
  const activeTokenRef = useRef<string | null>(null);
  const pollInFlightRef = useRef(false);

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

  const pollLinkOnce = useCallback(async () => {
    const token = activeTokenRef.current;
    if (!token || pollInFlightRef.current) return;
    pollInFlightRef.current = true;
    try {
      const poll = await TelegramAuth.pollBotSession(token);
      if (activeTokenRef.current !== token) return;
      if (poll.status === 'LINKED') {
        clearTimers();
        activeTokenRef.current = null;
        setWaiting(false);
        setBotUrl(null);
        updateUserLocal({
          telegram_linked: true,
          telegram_chat_id: poll.telegram_chat_id ?? user?.telegram_chat_id ?? null,
          telegram_username: poll.telegram_username || '',
        });
        setSuccessMsg(t('tg_link_success'));
      } else if (poll.status === 'EXPIRED' || poll.status === 'NOT_FOUND' || poll.httpStatus === 410) {
        clearTimers();
        activeTokenRef.current = null;
        setWaiting(false);
        setBotUrl(null);
        setErrorMsg(t('tg_auth_expired'));
      } else if (poll.status === 'RATE_LIMITED' || poll.httpStatus === 429) {
        clearTimers();
        setWaiting(false);
        setErrorMsg(t('tg_auth_rate_limited'));
      }
    } catch {
      /* ignore transient poll error */
    } finally {
      pollInFlightRef.current = false;
    }
  }, [clearTimers, t, updateUserLocal, user?.telegram_chat_id]);

  useEffect(() => {
    if (!waiting) return;
    const onVisible = () => {
      if (document.visibilityState === 'visible') void pollLinkOnce();
    };
    const onFocus = () => void pollLinkOnce();
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onFocus);
    return () => {
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onFocus);
    };
  }, [waiting, pollLinkOnce]);

  useEffect(() => {
    let alive = true;
    TelegramAuth.getConfig()
      .then((cfg) => {
        if (alive) setConfig(cfg);
      })
      .catch(() => {
        /* keep default bot username */
      });
    return () => {
      alive = false;
      clearTimers();
    };
  }, [clearTimers]);

  if (!user) return null;

  const isLinked = Boolean(user.telegram_linked ?? user.telegram_chat_id);
  const syntheticEmail = /^tg_\d+(?:_\d+)?@(?:grandec\.uz|telegram\.tma)$/i.test(user.email || '');
  const canUnlink = Boolean(user.has_usable_password !== undefined ? user.has_usable_password : !syntheticEmail);

  const startLink = async () => {
    clearTimers();
    activeTokenRef.current = null;
    setSuccessMsg(null);
    setErrorMsg(null);
    setCopied(false);
    setBusy(true);
    const popup = window.open('', '_blank');
    try {
      const started = await TelegramAuth.startLinkSession();
      activeTokenRef.current = started.session_token;
      setBotUrl(started.bot_url);
      setRemaining(started.expires_in || 180);
      setWaiting(true);
      if (popup && !popup.closed) {
        popup.opener = null;
        popup.location.href = started.bot_url;
        popup.focus();
      }

      countdownTimerRef.current = window.setInterval(() => {
        setRemaining((prev) => {
          if (prev <= 1) {
            clearTimers();
            activeTokenRef.current = null;
            setWaiting(false);
            setBotUrl(null);
            setErrorMsg(t('tg_auth_expired'));
            return 0;
          }
          return prev - 1;
        });
      }, 1000);

      pollTimerRef.current = window.setInterval(() => {
        void pollLinkOnce();
      }, 2000);
    } catch (err) {
      if (popup && !popup.closed) popup.close();
      setErrorMsg(err instanceof Error ? err.message : t('tg_auth_err_generic'));
    } finally {
      setBusy(false);
    }
  };

  const handleUnlink = async () => {
    setBusy(true);
    setSuccessMsg(null);
    setErrorMsg(null);
    try {
      const res = await TelegramAuth.unlink();
      updateUserLocal({
        telegram_linked: res.telegram_linked,
        telegram_chat_id: res.telegram_chat_id,
        telegram_username: res.telegram_username,
        has_usable_password: res.can_unlink,
      });
      setSuccessMsg(t('tg_unlink_success'));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('tg_unlink_lockout'));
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

  const mm = String(Math.floor(remaining / 60)).padStart(2, '0');
  const ss = String(remaining % 60).padStart(2, '0');

  return (
    <section
      className="card"
      style={{
        marginTop: 24,
        padding: 24,
        borderRadius: 16,
        border: '1px solid rgba(14, 165, 233, 0.3)',
        background: 'linear-gradient(135deg, rgba(14, 165, 233, 0.08) 0%, rgba(99, 102, 241, 0.05) 100%)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, marginBottom: 14 }}>
        <div>
          <h2 style={{ fontSize: 18, margin: 0, fontWeight: 800 }}>{t('pf_tg_title')}</h2>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            {t('pf_tg_sub')}
          </p>
        </div>
        {isLinked ? (
          <span
            style={{
              fontSize: 12,
              fontWeight: 700,
              padding: '5px 12px',
              borderRadius: 20,
              background: 'rgba(16, 185, 129, 0.18)',
              color: 'var(--success-text)',
              border: '1px solid rgba(16, 185, 129, 0.35)',
            }}
          >
            {user.telegram_username
              ? t('tg_status_linked_user').replace('{username}', `@${user.telegram_username}`)
              : t('tg_status_linked')}
          </span>
        ) : (
          <span
            style={{
              fontSize: 12,
              fontWeight: 700,
              padding: '5px 12px',
              borderRadius: 20,
              background: 'rgba(245, 158, 11, 0.15)',
              color: 'var(--warning-text)',
              border: '1px solid rgba(245, 158, 11, 0.3)',
            }}
          >
            {t('pf_tg_not_linked')}
          </span>
        )}
      </div>

      {successMsg && (
        <div role="status" className="small" style={{ marginBottom: 12, color: 'var(--success-text)', fontWeight: 700 }}>
          {successMsg}
        </div>
      )}
      {errorMsg && (
        <div role="alert" className="small" style={{ marginBottom: 12, color: 'var(--danger-text)', fontWeight: 700 }}>
          {errorMsg}
        </div>
      )}

      {waiting ? (
        <div
          style={{
            padding: 14,
            borderRadius: 12,
            border: '1px solid rgba(14, 165, 233, 0.3)',
            background: 'rgba(14, 165, 233, 0.06)',
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: 13 }}>
              <Loader2 size={15} className="animate-spin" />
              {t('tg_link_waiting')}
            </span>
            <span style={{ fontVariantNumeric: 'tabular-nums', fontWeight: 800, fontSize: 12 }}>
              {mm}:{ss}
            </span>
          </div>
          <p className="muted small" style={{ margin: 0 }}>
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
              onClick={() => {
                clearTimers();
                setWaiting(false);
                setBotUrl(null);
              }}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 4, minHeight: 38 }}
            >
              <X size={14} />
              {t('tg_auth_cancel')}
            </button>
          </div>
        </div>
      ) : (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <button
            type="button"
            className="btn primary sm"
            disabled={busy}
            onClick={() => void startLink()}
            style={{ minHeight: 42, fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 8 }}
          >
            {busy ? <Loader2 size={15} className="animate-spin" /> : null}
            <span>{isLinked ? t('tg_link_reconnect_btn') : t('tg_link_btn')}</span>
          </button>

          {isLinked && (
            <button
              type="button"
              className="btn sm"
              disabled={busy || !canUnlink}
              onClick={() => void handleUnlink()}
              title={!canUnlink ? t('tg_unlink_lockout') : undefined}
              style={{ minHeight: 42, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              <Unlink size={14} />
              <span>{t('tg_unlink_btn')}</span>
            </button>
          )}
        </div>
      )}

      {isLinked && !canUnlink && (
        <p className="muted small" style={{ margin: '10px 0 0', display: 'flex', alignItems: 'center', gap: 6 }}>
          <ShieldAlert size={14} />
          <span>{t('tg_unlink_lockout')}</span>
        </p>
      )}
    </section>
  );
}
