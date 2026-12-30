import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, KeyRound, Lock, Sparkles, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { TeacherAccessCodesApi, type RedeemAccessCodeResponse } from '../lib/api';

interface TeacherCodeUnlockModalProps {
  isOpen: boolean;
  testTitle?: string;
  subscriptionPriceUzs?: number;
  onClose: () => void;
  onUnlocked: (res: RedeemAccessCodeResponse) => void;
}

export default function TeacherCodeUnlockModal(props: TeacherCodeUnlockModalProps) {
  if (!props.isOpen) return null;
  return <TeacherCodeUnlockDialog {...props} />;
}

function TeacherCodeUnlockDialog({
  testTitle,
  subscriptionPriceUzs = 27000,
  onClose,
  onUnlocked,
}: TeacherCodeUnlockModalProps) {
  const { t } = useLang();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const submitLock = useRef(false);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const formattedPrice = subscriptionPriceUzs.toLocaleString('ru-RU').replace(/,/g, ' ');

  const handleRedeem = async (e: FormEvent) => {
    e.preventDefault();
    if (submitLock.current || busy) return;
    const trimmed = code.trim().toUpperCase();
    if (!trimmed) {
      setError(t('tac_err_required'));
      return;
    }
    submitLock.current = true;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await TeacherAccessCodesApi.redeem(trimmed);
      setSuccess(res.message || t('tac_redeem_ok'));
      setCode('');
      onUnlocked(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('tac_err_generic'));
    } finally {
      setBusy(false);
      submitLock.current = false;
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="tac-unlock-title"
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
        backgroundColor: 'var(--modal-backdrop)',
      }}
    >
      <div
        className="st-card"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: 500,
          padding: 22,
          borderRadius: 18,
          background: 'var(--modal-bg)',
          color: 'var(--text-primary)',
          border: '1px solid var(--border-subtle)',
          display: 'grid',
          gap: 16,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                width: 40,
                height: 40,
                borderRadius: 12,
                display: 'inline-grid',
                placeItems: 'center',
                background: 'var(--brand-tint)',
                color: 'var(--brand-primary)',
                flexShrink: 0,
              }}
            >
              <Lock size={20} aria-hidden />
            </span>
            <div>
              <h2 id="tac-unlock-title" style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>
                {t('tac_unlock_title')}
              </h2>
              {testTitle && (
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  {testTitle}
                </p>
              )}
            </div>
          </div>
          <button
            type="button"
            className="btn ghost sm"
            onClick={onClose}
            aria-label={t('close')}
            style={{ minWidth: 44, minHeight: 44, padding: 0, display: 'inline-grid', placeItems: 'center' }}
          >
            <X size={18} aria-hidden />
          </button>
        </div>

        {/* Path A: Free Teacher Access Code */}
        <form
          onSubmit={(e) => void handleRedeem(e)}
          style={{
            padding: 14,
            borderRadius: 14,
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-elevated)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: 14 }}>
            <KeyRound size={16} aria-hidden />
            <span>{t('tac_path_code_title')}</span>
          </div>
          <p className="muted small" style={{ margin: 0 }}>
            {t('tac_path_code_desc')}
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input
              type="text"
              value={code}
              onChange={(e) => {
                setCode(e.target.value.toUpperCase());
                setError(null);
              }}
              placeholder={t('tac_code_placeholder')}
              autoComplete="off"
              spellCheck={false}
              maxLength={32}
              style={{
                flex: '1 1 180px',
                minHeight: 44,
                padding: '8px 12px',
                borderRadius: 10,
                border: '1px solid var(--border-strong)',
                background: 'var(--bg-surface)',
                color: 'var(--text-primary)',
                fontWeight: 700,
                letterSpacing: '0.06em',
              }}
            />
            <button
              type="submit"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              disabled={busy || !code.trim()}
              style={{ minHeight: 44, whiteSpace: 'nowrap' }}
            >
              {busy ? t('loading') : t('tac_redeem_btn')}
            </button>
          </div>
          {error && (
            <p className="error small" role="alert" style={{ margin: 0 }}>
              {error}
            </p>
          )}
          {success && (
            <p
              role="status"
              style={{
                margin: 0,
                fontSize: 13,
                fontWeight: 700,
                color: 'var(--success-text)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <CheckCircle2 size={16} aria-hidden />
              <span>{success}</span>
            </p>
          )}
        </form>

        {/* Path B: 27,000 UZS Monthly Subscription */}
        <div
          style={{
            padding: 14,
            borderRadius: 14,
            border: '1px solid var(--info-border)',
            background: 'var(--brand-tint)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 800, fontSize: 14 }}>
              <Sparkles size={16} aria-hidden />
              <span>{t('tac_path_sub_title').replace('{price}', formattedPrice)}</span>
            </span>
          </div>
          <ul className="small" style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4, color: 'var(--text-secondary)' }}>
            <li>{t('tac_sub_benefit_1')}</li>
            <li>{t('tac_sub_benefit_2')}</li>
            <li>{t('tac_sub_benefit_3')}</li>
          </ul>
          <Link
            to="/subscribe?plan=premium"
            className="st-btn-3d st-btn-3d--amber"
            onClick={onClose}
            style={{ width: '100%', minHeight: 44, textAlign: 'center', justifyContent: 'center' }}
          >
            {t('tac_sub_cta').replace('{price}', formattedPrice)}
          </Link>
        </div>
      </div>
    </div>
  );
}
