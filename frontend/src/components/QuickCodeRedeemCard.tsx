import { useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, KeyRound, Users } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { TeacherAccessCodesApi, type RedeemAccessCodeResponse } from '../lib/api';

interface QuickCodeRedeemCardProps {
  onUnlocked?: (res: RedeemAccessCodeResponse) => void;
  showGoToTestsCta?: boolean;
}

export default function QuickCodeRedeemCard({
  onUnlocked,
  showGoToTestsCta = true,
}: QuickCodeRedeemCardProps) {
  const { t } = useLang();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RedeemAccessCodeResponse | null>(null);
  const submitLock = useRef(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (submitLock.current || busy) return;
    const cleaned = code.trim().toUpperCase();
    if (!cleaned) {
      setError(t('tac_err_required'));
      return;
    }
    submitLock.current = true;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await TeacherAccessCodesApi.redeem(cleaned);
      setResult(res);
      setCode('');
      onUnlocked?.(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('tac_err_generic'));
    } finally {
      setBusy(false);
      submitLock.current = false;
    }
  };

  return (
    <section
      className="st-card"
      data-testid="quick-code-redeem-card"
      style={{
        padding: 16,
        borderRadius: 16,
        border: '1px solid var(--border-subtle)',
        display: 'grid',
        gap: 10,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span
          style={{
            width: 34,
            height: 34,
            borderRadius: 10,
            display: 'inline-grid',
            placeItems: 'center',
            background: 'var(--brand-tint)',
            color: 'var(--brand-primary)',
            flexShrink: 0,
          }}
          aria-hidden
        >
          <KeyRound size={17} />
        </span>
        <div style={{ minWidth: 0 }}>
          <h3 style={{ margin: 0, fontSize: 15, fontWeight: 800 }}>
            {t('tac_quick_card_title')}
          </h3>
          <p className="muted small" style={{ margin: '2px 0 0' }}>
            {t('tac_quick_card_desc')}
          </p>
        </div>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}
      >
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
          aria-label={t('tac_quick_card_title')}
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
      </form>

      {error && (
        <p className="error small" role="alert" style={{ margin: 0 }}>
          {error}
        </p>
      )}

      {result && (
        <div
          role="status"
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
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
              color: 'var(--success-text)',
              fontWeight: 800,
              fontSize: 13.5,
            }}
          >
            <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden />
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
          {showGoToTestsCta && (
            <div>
              <Link
                to={result.test_id ? `/tests/${result.test_id}` : '/tests'}
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
              >
                <span>{t('tac_go_to_tests_cta')}</span>
                <ArrowRight size={15} aria-hidden />
              </Link>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
