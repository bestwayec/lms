import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, KeyRound, Lock, Sparkles, Users, X } from 'lucide-react';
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
  const [result, setResult] = useState<RedeemAccessCodeResponse | null>(null);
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
    setResult(null);
    try {
      const res = await TeacherAccessCodesApi.redeem(trimmed);
      setResult(res);
      setCode('');
      if (!res.joined_group) {
        onUnlocked(res);
      }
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

        {/* Path A: Free Teacher Access Code + Auto-Group Join */}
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
              onPaste={(e) => {
                const pasted = e.clipboardData.getData('text').trim().toUpperCase();
                if (pasted) {
                  e.preventDefault();
                  setCode(pasted.slice(0, 32));
                  setError(null);
                }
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
                border: '1.5px solid var(--border-strong)',
                background: 'var(--bg-surface)',
                color: 'var(--text-primary)',
                fontWeight: 800,
                fontSize: 15,
                letterSpacing: '0.09em',
                textTransform: 'uppercase',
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
          {result && (
            <div
              role="status"
              data-testid="tac-redeem-success-card"
              style={{
                padding: 12,
                borderRadius: 12,
                border: '1px solid var(--success-border)',
                background: 'var(--success-bg)',
                display: 'grid',
                gap: 8,
              }}
            >
              <div
                style={{
                  fontSize: 13.5,
                  fontWeight: 800,
                  color: 'var(--success-text)',
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 6,
                }}
              >
                <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden />
                <span>
                  {result.joined_group
                    ? t('tac_joined_group_success')
                        .replace('{teacher_name}', result.teacher_name || '')
                        .replace('{group_name}', result.joined_group.name)
                    : result.message || t('tac_redeem_ok')}
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                {result.joined_group && (
                  <span className="st-pill st-pill--indigo" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <Users size={12} aria-hidden />
                    <span>{result.joined_group.name}</span>
                  </span>
                )}
                {typeof result.unlocked_test_count === 'number' && result.unlocked_test_count > 0 && (
                  <span className="st-pill st-pill--emerald">
                    {t('tac_unlocked_count_badge').replace('{n}', String(result.unlocked_test_count))}
                  </span>
                )}
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Link
                  to={result.test_id ? `/tests/${result.test_id}` : '/tests'}
                  className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                  onClick={() => {
                    onUnlocked(result);
                    onClose();
                  }}
                  style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
                >
                  <span>{t('tac_go_to_tests_cta')}</span>
                  <ArrowRight size={15} aria-hidden />
                </Link>
              </div>
            </div>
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
