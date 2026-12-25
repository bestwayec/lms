import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { Alert, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Panel, type AccountDeletionPreview, type AccountResolution } from '../lib/api';
import {
  REVIEW_TOKEN_TTL_SECONDS,
  classifyPlanProtectionBadges,
  computeTokenRemainingSeconds,
  formatCountdown,
  formatModelLabel,
  isReviewTokenStaleError,
  requiresPasswordReauth,
  validateDestructiveConfirmation,
} from '../lib/panelGovernance';

export default function PermanentDeletionReview({ resource, target, onClose, onDeleted, onResolve, onOpenResourceReview }: {
  resource: 'test' | 'account';
  target: { id: number; title: string };
  onClose: () => void;
  onDeleted: () => void;
  onResolve?: (action: AccountResolution) => void;
  onOpenResourceReview?: () => void;
}) {
  const { t, lang } = useLang();
  const { user: actor } = useAuth();
  const [forceMode, setForceMode] = useState(false);
  const [purgeFinance, setPurgeFinance] = useState(false);
  const [review, setReview] = useState<{
    eligible: boolean; detail?: string; code?: string; impact: Record<string, number>;
    dependencies?: AccountDeletionPreview['dependencies']; actions?: AccountResolution[];
    system?: AccountDeletionPreview['system'];
    review_token?: string;
    recent_auth_verified?: boolean;
    reauth_required?: boolean;
    requires_password?: boolean;
  }>();
  const [issuedAt, setIssuedAt] = useState<number>(() => Date.now());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [forcePassword, setForcePassword] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const formId = `${resource}-permanent-deletion`;
  const phrase = `DELETE ${resource === 'account' ? 'ACCOUNT ' : ''}${target.id}`;
  const reviewTitle = resource === 'account' ? t('pu_delete_review') : t('pt_delete_review');

  const [reloadNonce, setReloadNonce] = useState(0);

  const triggerReload = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    let live = true;
    const loader =
      resource === 'account'
        ? Panel.accountDeletionPreview(target.id, forceMode || purgeFinance, purgeFinance)
        : Panel.permanentDeletionPreview(target.id, forceMode);
    loader.then((result) => {
      if (!live) return;
      setReview(result);
      setIssuedAt(Date.now());
      setNowMs(Date.now());
      setError('');
    }).catch((err: unknown) => {
      if (live) setError(err instanceof Error ? err.message : t('error'));
    });
    return () => {
      live = false;
    };
  }, [target.id, resource, forceMode, purgeFinance, reloadNonce, t]);

  useEffect(() => {
    if (!review?.review_token) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [review?.review_token]);

  const remainingTtl = review?.review_token
    ? computeTokenRemainingSeconds(issuedAt, nowMs, REVIEW_TOKEN_TTL_SECONDS)
    : REVIEW_TOKEN_TTL_SECONDS;
  const tokenExpired = Boolean(review?.review_token) && remainingTtl <= 0;
  const passwordRequired = forcePassword || requiresPasswordReauth(review);

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired,
    tokenExpired,
  });
  const ready = Boolean(review?.eligible && validation.valid);
  const protectionBadges = review ? classifyPlanProtectionBadges({ code: review.code }) : [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      if (resource === 'account') {
        await Panel.permanentlyDeleteAccount(target.id, {
          reason: reason.trim(),
          confirmation,
          password,
          review_token: review?.review_token,
          force: forceMode || purgeFinance,
          purge_finance_and_audit: purgeFinance,
        });
      } else {
        await Panel.permanentlyDeleteTest(target.id, {
          reason: reason.trim(),
          confirmation,
          password,
          review_token: review?.review_token,
          force: forceMode,
        });
      }
      onDeleted();
    } catch (err: unknown) {
      if (isReviewTokenStaleError(err)) {
        setError(t('panel_review_token_stale'));
        triggerReload();
      } else {
        const msg = err instanceof Error ? err.message : t('error');
        if (msg.toLowerCase().includes('password') || msg.toLowerCase().includes('parol')) {
          setForcePassword(true);
        }
        setError(msg);
      }
      setPassword('');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={reviewTitle}
      subtitle={`${target.title} · #${target.id}`}
      onClose={() => { if (!busy) onClose(); }}
      maxWidth={resource === 'account' ? 680 : 560}
      footer={
        <>
          <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          {onOpenResourceReview && resource === 'test' && !review?.eligible && (
            <button className="btn secondary" type="button" onClick={onOpenResourceReview} disabled={busy}>
              {t('panel_open_advanced_review')}
            </button>
          )}
          {review?.eligible && (
            <button className="btn danger" style={{ minHeight: 44 }} type="submit" form={formId} disabled={busy || !ready}>
              {busy ? t('pt_processing') : t('pt_delete_permanently')}
            </button>
          )}
        </>
      }
    >
      {!review && !error && <p role="status">{t('loading')}</p>}
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger" onClose={() => setError('')}>{error}</Alert></div>}
      {review && (
        <>
          {protectionBadges.length > 0 && (
            <div className="st-protection-row" style={{ marginBottom: 10 }}>
              {protectionBadges.map((b) => (
                <span key={b.kind} className={`st-pill st-pill--${b.tone === 'warning' ? 'amber' : b.tone === 'violet' ? 'violet' : 'indigo'}`}>
                  <ShieldAlert size={12} aria-hidden />
                  {t(b.labelKey, b.fallbackLabel)}
                </span>
              ))}
            </div>
          )}

          {review.review_token && (
            <div className={`st-ttl-bar${tokenExpired ? ' is-expired' : ''}`}>
              <span>
                {tokenExpired ? t('panel_token_expired') : t('panel_token_ttl')}:{' '}
                <strong className="st-font-mono">{formatCountdown(remainingTtl)}</strong>
              </span>
              <button
                type="button"
                className="btn secondary sm"
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                onClick={triggerReload}
                disabled={busy}
              >
                <RefreshCw size={13} aria-hidden />
                <span>{t('panel_refresh_preview')}</span>
              </button>
            </div>
          )}

          <dl className="pt-preview tabular-nums">
            {resource === 'test' ? (
              <>
                <dt>{t('pt_col_questions')}</dt><dd>{review.impact.questions_count}</dd>
                <dt>{t('pt_delete_attempts')}</dt><dd>{review.impact.attempts_count}</dd>
                <dt>{t('pt_delete_results')}</dt><dd>{review.impact.results_count}</dd>
                <dt>{t('pt_delete_assignments')}</dt><dd>{review.impact.assignments_count}</dd>
              </>
            ) : (
              <>
                <dt>{t('groups')}</dt><dd>{review.impact.groups}</dd>
                <dt>{t('tests')}</dt><dd>{review.impact.tests}</dd>
                <dt>{t('pt_delete_assignments')}</dt><dd>{review.impact.assignments}</dd>
                <dt>{t('panel_total_students')}</dt><dd>{review.impact.students}</dd>
              </>
            )}
          </dl>

          <Alert tone={review.eligible ? (purgeFinance ? 'danger' : 'warning') : 'info'}>
            {resource === 'test'
              ? (review.eligible ? t('pt_delete_retention') : review.detail)
              : (review.eligible
                  ? (purgeFinance ? t('s2_purge_banner_active') : t('pu_delete_retention'))
                  : t(`pu_delete_${review.code}`, 'This account must be retained.'))}
          </Alert>

          {actor?.is_superuser && !review.eligible && !['system_account', 'last_superadmin'].includes(review.code || '') && actor.id !== target.id && (
            <div style={{ marginTop: 10, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
              <span className="muted small">
                {t('panel_superadmin_force_hint', 'Superadmin sifatida barcha bog‘liq yozuvlarni tozalab majburiy o‘chirishingiz mumkin.')}
              </span>
              <button
                type="button"
                className="btn danger sm"
                disabled={busy}
                onClick={() => setForceMode(true)}
              >
                {t('panel_force_delete_btn', 'Majburiy o‘chirish (Force Delete)')}
              </button>
            </div>
          )}

          {actor?.is_superuser && resource === 'account' && actor.id !== target.id && !['system_account', 'last_superadmin'].includes(review.code || '') && (
            <label
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
                marginTop: 12,
                padding: '10px 12px',
                borderRadius: 10,
                border: '1px solid var(--danger, #dc2626)',
                background: 'rgba(220, 38, 38, 0.06)',
                cursor: 'pointer',
                fontSize: 13,
                minHeight: 44,
              }}
            >
              <input
                type="checkbox"
                checked={purgeFinance}
                onChange={(e) => {
                  const next = e.target.checked;
                  setPurgeFinance(next);
                  if (next) setForceMode(true);
                }}
                disabled={busy}
                style={{ marginTop: 3 }}
              />
              <span>{t('s2_purge_finance_audit')}</span>
            </label>
          )}

          {review.system && (
            <div style={{ marginTop: 10 }}>
              <Alert tone="info">{t(review.system.fallback_enabled ? 'next93_arena_enabled' : 'next93_arena_disabled')}</Alert>
            </div>
          )}

          {Boolean(review.dependencies?.length) && (
            <section className="pu-dependencies" aria-label={t('next93_dependencies')} style={{ marginTop: 12 }}>
              <h3>{t('next93_dependencies')}</h3>
              <ul>
                {review.dependencies?.map((dependency) => (
                  <li key={dependency.type}>
                    <div>
                      <strong>{formatModelLabel(dependency.type, lang, t(`next93_dep_${dependency.type}`, dependency.type))}</strong>
                      <span className="badge">{dependency.count}</span>
                    </div>
                    <small>
                      {[
                        dependency.type === 'accounts.teacherprofile' ? t('pu_teacher_quota_note') : '',
                        t(`next93_policy_${dependency.policy}`),
                        dependency.can_remove && t('next93_dependency_removable'),
                        dependency.can_transfer && t('next93_action_reassign'),
                        dependency.can_anonymize && t('next93_dependency_anonymizable'),
                      ].filter(Boolean).join(' · ')}
                    </small>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {onResolve && Boolean(review.actions?.length) && (
            <div className="pu-resolutions" aria-label={t('next93_resolution_actions')}>
              {review.actions?.map((action) => (
                <button type="button" className="btn secondary" key={action} onClick={() => onResolve(action)}>
                  {t(`next93_action_${action}`)}
                </button>
              ))}
            </div>
          )}

          {review.eligible && (
            <PanelConfirmationSection
              formId={formId}
              targetLabel={`${target.title} (#${target.id})`}
              phrase={phrase}
              reason={reason}
              onReasonChange={setReason}
              confirmation={confirmation}
              onConfirmationChange={setConfirmation}
              password={password}
              onPasswordChange={setPassword}
              passwordRequired={passwordRequired}
              busy={busy}
              onSubmit={submit}
            />
          )}
        </>
      )}
    </Modal>
  );
}
