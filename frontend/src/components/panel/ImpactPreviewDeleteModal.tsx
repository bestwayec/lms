import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { RefreshCw, ShieldAlert, StopCircle } from 'lucide-react';
import { Alert, Modal } from '../ui';
import { useAuth } from '../../auth/authState';
import { useLang } from '../../i18n/LangContext';
import {
  Panel,
  Resources,
  type AdminAttemptRow,
  type ResourceDeletionPlan,
  type ResourceRow,
} from '../../lib/api';
import {
  REVIEW_TOKEN_TTL_SECONDS,
  classifyPlanProtectionBadges,
  computeTokenRemainingSeconds,
  formatCountdown,
  formatModelLabel,
  formatModelLabelUz,
  hasActiveExamBlocker,
  isReviewTokenStaleError,
  requiresPasswordReauth,
  summarizeImpactBreakdown,
  validateDestructiveConfirmation,
  type DependencyMode,
} from '../../lib/panelGovernance';
import { formatDependencySampleLabel } from '../../lib/displayIdentity';
import PanelConfirmationSection from './PanelConfirmationSection';

export interface ImpactPreviewDeleteModalProps {
  resource: string;
  row: { id: number; title: string };
  onClose: () => void;
  onDeleted: () => void;
}

const MODE_LABELS: Record<DependencyMode, { titleKey: string; descKey: string }> = {
  default: { titleKey: 'panel_mode_default', descKey: 'panel_mode_default_desc' },
  detach: { titleKey: 'panel_mode_detach', descKey: 'panel_mode_detach_desc' },
  reassign: { titleKey: 'panel_mode_reassign', descKey: 'panel_mode_reassign_desc' },
  cascade: { titleKey: 'panel_mode_cascade', descKey: 'panel_mode_cascade_desc' },
};

export default function ImpactPreviewDeleteModal({
  resource,
  row,
  onClose,
  onDeleted,
}: ImpactPreviewDeleteModalProps) {
  const { t, lang } = useLang();
  const { user } = useAuth();

  const [dependencyMode, setDependencyMode] = useState<DependencyMode>('default');
  const [reassignToId, setReassignToId] = useState<string>('');
  const [reassignCandidates, setReassignCandidates] = useState<ResourceRow[]>([]);
  const [examRecords, setExamRecords] = useState(false);
  const [assignments, setAssignments] = useState(false);

  const [plan, setPlan] = useState<ResourceDeletionPlan>();
  const [planIssuedAt, setPlanIssuedAt] = useState<number>(() => Date.now());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [loadingPlan, setLoadingPlan] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [forcePassword, setForcePassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);

  // Active exam termination helper state
  const [activeAttempts, setActiveAttempts] = useState<AdminAttemptRow[]>([]);
  const [showTerminateBox, setShowTerminateBox] = useState(false);
  const [terminateAttemptId, setTerminateAttemptId] = useState<string>(resource === 'attempts' ? String(row.id) : '');
  const [terminateReason, setTerminateReason] = useState('');
  const [purgeFinance, setPurgeFinance] = useState(false);
  const [terminateConfirm, setTerminateConfirm] = useState('');
  const [terminatePassword, setTerminatePassword] = useState('');
  const [terminating, setTerminating] = useState(false);

  const [planRefreshNonce, setPlanRefreshNonce] = useState(0);

  const parsedReassignId = reassignToId ? Number(reassignToId) : null;
  const triggerRefreshPlan = useCallback(() => {
    setPlanRefreshNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (dependencyMode === 'reassign' && (!parsedReassignId || parsedReassignId === row.id)) {
      return;
    }
    let live = true;
    Resources.deletionPlan(resource, row.id, {
      examRecords: examRecords || dependencyMode === 'cascade',
      assignments: assignments || (dependencyMode === 'cascade' && ['tests', 'groups'].includes(resource)),
      dependencyMode,
      reassignToId: dependencyMode === 'reassign' ? parsedReassignId : null,
    })
      .then((next) => {
        if (!live) return;
        setPlan(next);
        setPlanIssuedAt(Date.now());
        setNowMs(Date.now());
        setLoadError('');
      })
      .catch((err: unknown) => {
        if (!live) return;
        setLoadError(err instanceof Error ? err.message : t('error'));
      })
      .finally(() => {
        if (live) setLoadingPlan(false);
      });
    return () => {
      live = false;
    };
  }, [resource, row.id, examRecords, assignments, dependencyMode, parsedReassignId, planRefreshNonce, t]);

  // Fetch reassign candidate targets when reassign mode is active
  useEffect(() => {
    if (dependencyMode !== 'reassign') return;
    let live = true;
    Resources.list(resource, { state: 'active', page: 1, page_size: 50 })
      .then((res) => {
        if (live) setReassignCandidates((res.results || []).filter((r) => r.id !== row.id));
      })
      .catch(() => {
        if (live) setReassignCandidates([]);
      });
    return () => {
      live = false;
    };
  }, [dependencyMode, resource, row.id]);

  // Live TTL countdown for signed review_token
  useEffect(() => {
    if (!plan?.review_token) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [plan?.review_token]);

  // Load active IN_PROGRESS attempts when blocked by active_attempts
  const hasActiveBlock = hasActiveExamBlocker(plan?.blockers);
  useEffect(() => {
    if (!hasActiveBlock || resource !== 'tests') return;
    let live = true;
    Panel.testAttempts(row.id, { status: 'in_progress' })
      .then((res) => {
        if (!live) return;
        const rows = res.results || [];
        setActiveAttempts(rows);
        if (rows.length > 0) setTerminateAttemptId(String(rows[0].id));
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [hasActiveBlock, resource, row.id]);

  const sampleAttemptId =
    resource !== 'tests'
      ? (plan?.dependencies ?? []).find((d) => d.model === 'tests.testattempt' && d.samples?.length)?.samples[0]?.id
      : undefined;
  const effectiveTerminateAttemptId = terminateAttemptId || (sampleAttemptId ? String(sampleAttemptId) : '');

  const remainingTtl = plan?.review_token
    ? computeTokenRemainingSeconds(planIssuedAt, nowMs, REVIEW_TOKEN_TTL_SECONDS)
    : REVIEW_TOKEN_TTL_SECONDS;
  const tokenExpired = Boolean(plan?.review_token) && remainingTtl <= 0;
  const passwordRequired = forcePassword || requiresPasswordReauth(plan);

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: plan?.confirmation ?? `DELETE ${resource} ${row.id}`,
    password,
    passwordRequired,
    dependencyMode,
    reassignToId: parsedReassignId,
    tokenExpired,
  });

  const expectedExamRecords =
    (examRecords || dependencyMode === 'cascade') &&
    ['tests', 'groups', 'attempts', 'results'].includes(resource);
  const expectedAssignments =
    (assignments || dependencyMode === 'cascade') &&
    ['tests', 'groups'].includes(resource);

  const canSubmit = Boolean(
    plan?.eligible &&
      (dependencyMode === 'cascade' ||
        (Boolean(plan.exam_records) === expectedExamRecords &&
          Boolean(plan.remove_assignments) === expectedAssignments)) &&
      validation.valid &&
      !busy &&
      !loadingPlan,
  );

  const breakdown = plan ? summarizeImpactBreakdown(plan) : null;
  const protectionBadges = plan ? classifyPlanProtectionBadges(plan) : [];

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit || submitting.current || !plan) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await Resources.remove(resource, row.id, {
        reason: reason.trim(),
        confirmation,
        password,
        exam_records: expectedExamRecords,
        remove_assignments: expectedAssignments,
        review_token: plan.review_token,
        dependency_mode: dependencyMode,
        reassign_to_id: dependencyMode === 'reassign' ? parsedReassignId : undefined,
        strict_review: true,
        purge_finance_and_audit: user?.is_superuser ? purgeFinance : false,
      });
      onDeleted();
    } catch (err: unknown) {
      if (isReviewTokenStaleError(err)) {
        setError(t('panel_review_token_stale'));
        setLoadingPlan(true);
        triggerRefreshPlan();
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

  const terminatePhrase = effectiveTerminateAttemptId ? `TERMINATE ATTEMPT ${effectiveTerminateAttemptId}` : '';
  const terminateReady = Boolean(
    user?.is_superuser &&
      effectiveTerminateAttemptId &&
      terminateReason.trim().length >= 10 &&
      terminateConfirm === terminatePhrase &&
      terminatePassword.length > 0 &&
      !terminating,
  );

  async function handleTerminateAttempt(event: FormEvent) {
    event.preventDefault();
    if (!terminateReady) return;
    setTerminating(true);
    setError('');
    try {
      await Resources.confirmAction('attempts', Number(effectiveTerminateAttemptId), 'terminate_attempt', {
        reason: terminateReason.trim(),
        confirmation: terminateConfirm,
        password: terminatePassword,
      });
      setShowTerminateBox(false);
      setTerminateReason('');
      setTerminateConfirm('');
      setTerminatePassword('');
      setLoadingPlan(true);
      triggerRefreshPlan();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      setTerminating(false);
    }
  }

  const supportedModes = (plan?.supported_modes ?? ['default']).filter(
    (m): m is DependencyMode =>
      m === 'default' ||
      m === 'detach' ||
      m === 'reassign' ||
      (m === 'cascade' && Boolean(user?.is_superuser)),
  );

  return (
    <Modal
      open
      title={t('pt_delete_review')}
      subtitle={`${row.title} · #${row.id}`}
      onClose={() => {
        if (!busy && !terminating) onClose();
      }}
      maxWidth={660}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy || terminating}>
            {t('pt_cancel')}
          </button>
          {!plan?.review_token && (
            <button
              type="button"
              className="btn secondary"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              onClick={() => {
                setLoadingPlan(true);
                triggerRefreshPlan();
              }}
              disabled={busy || loadingPlan}
            >
              <RefreshCw size={14} aria-hidden />
              <span>{t('panel_refresh_preview')}</span>
            </button>
          )}
          {plan?.eligible && (
            <button
              type="submit"
              form="rc-impact-delete"
              className="btn danger"
              style={{ minHeight: 44 }}
              disabled={!canSubmit}
            >
              {busy ? t('pt_processing') : t('pt_delete_permanently')}
            </button>
          )}
        </>
      }
    >
      {loadingPlan && !plan && <p role="status">{t('loading')}</p>}
      {(loadError || error) && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="danger" onClose={() => { setError(''); setLoadError(''); }}>
            {loadError || error}
          </Alert>
        </div>
      )}

      {protectionBadges.length > 0 && (
        <div className="st-protection-row" aria-label={t('panel_protected_badges')}>
          {protectionBadges.map((b) => (
            <span
              key={b.kind}
              className={`st-pill st-pill--${b.tone === 'danger' ? 'danger' : b.tone === 'warning' ? 'amber' : b.tone === 'violet' ? 'violet' : 'indigo'}`}
            >
              <ShieldAlert size={12} aria-hidden />
              {t(b.labelKey, b.fallbackLabel)}
            </span>
          ))}
        </div>
      )}

      {plan?.review_token && (
        <div className={`st-ttl-bar${tokenExpired ? ' is-expired' : ''}`}>
          <span>
            {tokenExpired ? t('panel_token_expired') : t('panel_token_ttl')}:{' '}
            <strong className="st-font-mono">{formatCountdown(remainingTtl)}</strong>
          </span>
          <button
            type="button"
            className="btn secondary sm"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            onClick={() => {
              setLoadingPlan(true);
              triggerRefreshPlan();
            }}
            disabled={loadingPlan || busy}
          >
            <RefreshCw size={13} aria-hidden />
            <span>{t('panel_refresh_preview')}</span>
          </button>
        </div>
      )}

      {/* Dependency Mode Selector */}
      {supportedModes.length > 1 && (
        <div style={{ marginBottom: 12 }}>
          <div className="small muted" style={{ fontWeight: 700, marginBottom: 6 }}>
            {t('panel_dependency_mode_label')}
          </div>
          <div className="st-mode-grid" role="radiogroup" aria-label={t('panel_dependency_mode_label')}>
            {supportedModes.map((mode) => {
              const meta = MODE_LABELS[mode];
              const active = dependencyMode === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={busy}
                  className={`st-mode-card${active ? ' is-active' : ''}`}
                  onClick={() => {
                    setDependencyMode(mode);
                    setConfirmation('');
                    if (mode === 'cascade') {
                      setExamRecords(true);
                      setAssignments(true);
                    }
                  }}
                >
                  <strong>
                    <span>{t(meta.titleKey)}</span>
                    {mode === 'cascade' && <span className="st-pill st-pill--danger">Superuser</span>}
                  </strong>
                  <span>{t(meta.descKey)}</span>
                </button>
              );
            })}
          </div>

          {dependencyMode === 'reassign' && (
            <div className="pu-form" style={{ marginBottom: 10 }}>
              <label htmlFor="rc-reassign-target">
                {t('panel_reassign_target_label')}
                <select
                  id="rc-reassign-target"
                  value={reassignToId}
                  onChange={(e) => {
                    setReassignToId(e.target.value);
                    setConfirmation('');
                  }}
                  required
                >
                  <option value="">{t('panel_reassign_choose_target')}</option>
                  {reassignCandidates.map((cand) => (
                    <option key={cand.id} value={cand.id}>
                      #{cand.id} · {cand.title}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
        </div>
      )}

      {plan && (
        <>
          {plan.can_select_exam_records && (
            <label className="rc-check">
              <input
                type="checkbox"
                checked={examRecords || dependencyMode === 'cascade'}
                disabled={busy || dependencyMode === 'cascade'}
                onChange={(e) => {
                  setExamRecords(e.target.checked);
                  setAssignments(false);
                  setConfirmation('');
                }}
              />
              {t('next10_exam_records')}
            </label>
          )}
          {(examRecords || dependencyMode === 'cascade') && plan.can_remove_assignments && (
            <label className="rc-check">
              <input
                type="checkbox"
                checked={assignments}
                disabled={busy}
                onChange={(e) => {
                  setAssignments(e.target.checked);
                  setConfirmation('');
                }}
              />
              {t('next10_remove_assignments')}
            </label>
          )}

          {breakdown && (
            <div className="st-impact-grid tabular-nums" aria-label={t('panel_impact_breakdown')}>
              <div className="st-impact-tile is-danger">
                <span className="st-impact-tile__label">{t('panel_impact_removed')}</span>
                <span className="st-impact-tile__value">{breakdown.removedCount}</span>
              </div>
              <div className="st-impact-tile is-indigo">
                <span className="st-impact-tile__label">{t('panel_impact_detached')}</span>
                <span className="st-impact-tile__value">{breakdown.detachedCount}</span>
              </div>
              {breakdown.reassignedCount > 0 && (
                <div className="st-impact-tile">
                  <span className="st-impact-tile__label">{t('panel_impact_reassigned')}</span>
                  <span className="st-impact-tile__value">{breakdown.reassignedCount}</span>
                </div>
              )}
              <div className={`st-impact-tile${breakdown.blockedCount > 0 ? ' is-amber' : ''}`}>
                <span className="st-impact-tile__label">{t('panel_impact_blocked')}</span>
                <span className="st-impact-tile__value">{breakdown.blockedCount}</span>
              </div>
            </div>
          )}

          {(plan.dependencies.length > 0 || plan.blockers.length > 0 || Object.keys(plan.effects ?? {}).length > 0) ? (
            <ul className="rc-deps">
              {plan.dependencies.map((d) => (
                <li key={`${d.category}-${d.model}-${d.name}`} className={`rc-dep is-${d.category}`}>
                  <span className="rc-dep__cat">{t(`rc_cat_${d.category}`, d.category)}</span>
                  <span className="rc-dep__name">
                    {d.links ? t('rc_model_links') : formatModelLabel(d.model, lang, t(`rc_model_${d.model.replace('.', '_')}`, d.name)) || formatModelLabelUz(d.model)}
                  </span>
                  <b className="tabular-nums">{d.count}</b>
                  {d.samples.length > 0 && (
                    <span className="rc-dep__samples muted small">
                      {d.samples
                        .map((s) =>
                          formatDependencySampleLabel(
                            s.label,
                            t('tg_user_badge'),
                            (name, pro, premium) =>
                              t('pu_teacher_quota_sample')
                                .replace('{name}', name)
                                .replace('{pro}', pro)
                                .replace('{premium}', premium),
                          ),
                        )
                        .join(', ')}
                    </span>
                  )}
                </li>
              ))}
              {Object.entries(plan.effects ?? {}).map(([effect, count]) => (
                <li className="rc-dep is-detached" key={effect}>
                  <span className="rc-dep__cat">{t('next10_effect')}</span>
                  <span className="rc-dep__name">{t(`next10_effect_${effect}`, effect.replaceAll('_', ' '))}</span>
                  <b className="tabular-nums">{count}</b>
                </li>
              ))}
              {plan.blockers
                .filter((b) => b.category === 'guard')
                .map((b) => (
                  <li key={b.name} className="rc-dep is-guard">
                    <span className="rc-dep__cat">{t('rc_cat_guard')}</span>
                    <span className="rc-dep__name">{t(`rc_guard_${b.name}`, b.detail ?? b.name)}</span>
                  </li>
                ))}
            </ul>
          ) : (
            <p className="muted small">{t('rc_no_dependencies')}</p>
          )}

          {/* Active Exam Protection UX */}
          {hasActiveBlock && (
            <div className="st-card" style={{ marginBottom: 12, padding: 14, borderColor: 'var(--st-danger-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <div>
                  <strong style={{ color: 'var(--st-danger)' }}>{t('panel_active_exam_block_title')}</strong>
                  <p className="muted small" style={{ margin: '4px 0 0' }}>
                    {t('panel_active_exam_block_desc')}
                  </p>
                </div>
                {user?.is_superuser && (
                  <button
                    type="button"
                    className="btn danger sm"
                    onClick={() => setShowTerminateBox((v) => !v)}
                    disabled={terminating}
                  >
                    <StopCircle size={14} aria-hidden />
                    <span>{t('panel_stop_active_attempts')}</span>
                  </button>
                )}
              </div>

              {showTerminateBox && user?.is_superuser && (
                <form className="pt-deletion-form" onSubmit={handleTerminateAttempt}>
                  {activeAttempts.length > 0 ? (
                    <label htmlFor="rc-term-attempt-select">
                      {t('panel_select_active_attempt')}
                      <select
                        id="rc-term-attempt-select"
                        value={effectiveTerminateAttemptId}
                        onChange={(e) => {
                          setTerminateAttemptId(e.target.value);
                          setTerminateConfirm('');
                        }}
                      >
                        {activeAttempts.map((a) => (
                          <option key={a.id} value={a.id}>
                            #{a.id} · {a.student.name} ({a.student.email})
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <label htmlFor="rc-term-attempt-id">
                      {t('panel_active_attempt_id')}
                      <input
                        id="rc-term-attempt-id"
                        type="number"
                        min={1}
                        required
                        value={effectiveTerminateAttemptId}
                        onChange={(e) => {
                          setTerminateAttemptId(e.target.value);
                          setTerminateConfirm('');
                        }}
                      />
                    </label>
                  )}

                  {terminatePhrase && (
                    <div className="st-phrase-box">
                      <span className="small muted">{t('panel_copy_phrase_hint')}</span>
                      <code className="st-phrase-pill">{terminatePhrase}</code>
                    </div>
                  )}

                  <label htmlFor="rc-term-reason">
                    {t('pt_delete_reason')}
                    <textarea
                      id="rc-term-reason"
                      rows={2}
                      minLength={10}
                      maxLength={500}
                      required
                      value={terminateReason}
                      onChange={(e) => setTerminateReason(e.target.value)}
                    />
                  </label>
                  <label htmlFor="rc-term-confirm">
                    {t('pt_delete_confirmation').replace('{phrase}', terminatePhrase || 'TERMINATE ATTEMPT <id>')}
                    <input
                      id="rc-term-confirm"
                      name="confirm_phrase_token"
                      type="text"
                      autoComplete="off"
                      autoCorrect="off"
                      autoCapitalize="off"
                      spellCheck={false}
                      data-lpignore="true"
                      data-1p-ignore="true"
                      data-form-type="other"
                      required
                      value={terminateConfirm}
                      onChange={(e) => setTerminateConfirm(e.target.value)}
                    />
                  </label>
                  <label htmlFor="rc-term-pw">
                    {t('pt_delete_password')}
                    <input
                      id="rc-term-pw"
                      name="terminate_admin_password"
                      type="password"
                      autoComplete="new-password"
                      data-lpignore="true"
                      data-1p-ignore="true"
                      data-form-type="other"
                      required
                      value={terminatePassword}
                      onChange={(e) => setTerminatePassword(e.target.value)}
                    />
                  </label>
                  <div>
                    <button type="submit" className="btn danger sm" disabled={!terminateReady}>
                      {terminating ? t('pt_processing') : t('panel_stop_active_attempts')}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}

          {plan.eligible ? (
            <Alert tone={purgeFinance ? 'danger' : 'warning'}>
              {purgeFinance ? t('s2_purge_banner_active') : t('rc_eligible')}
            </Alert>
          ) : (
            <Alert tone="info">
              <p style={{ margin: '0 0 4px' }}>{t('rc_blocked')}</p>
              {plan.retention.map((r) => (
                <p key={r} className="small" style={{ margin: '2px 0' }}>
                  {t(`rc_retention_${r}`, r)}
                </p>
              ))}
              {plan.remedies.length > 0 && (
                <p className="small" style={{ margin: '4px 0 0' }}>
                  <b>{t('rc_remedies')}</b>{' '}
                  {plan.remedies.map((r) => t(`rc_remedy_${r}`, r)).join(' · ')}
                </p>
              )}
            </Alert>
          )}

          {plan.eligible && (
            <>
              {user?.is_superuser && (
            <label
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
                marginTop: 12,
                marginBottom: 8,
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
                onChange={(e) => setPurgeFinance(e.target.checked)}
                disabled={busy}
                style={{ marginTop: 3 }}
              />
              <span>{t('s2_purge_finance_audit')}</span>
            </label>
          )}
          <PanelConfirmationSection
              formId="rc-impact-delete"
              targetLabel={`${row.title} (#${row.id})`}
              phrase={plan.confirmation}
              reason={reason}
              onReasonChange={setReason}
              confirmation={confirmation}
              onConfirmationChange={setConfirmation}
              password={password}
              onPasswordChange={setPassword}
              passwordRequired={passwordRequired}
              busy={busy}
                onSubmit={handleSubmit}
              />
            </>
          )}
        </>
      )}
    </Modal>
  );
}
