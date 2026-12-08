import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useLang } from '../i18n/LangContext';
import { Panel, type TestManagementPlan } from '../lib/api';
import { validateDestructiveConfirmation } from '../lib/panelGovernance';

type Lifecycle = 'archive' | 'restore' | 'unpublish';

/**
 * Superadmin dependency review for one test. Every action is enforced and
 * audited by the server; the dialog only explains what each option keeps.
 */
export default function TestManagementReview({ target, onClose, onChanged, onReviewDeletion, onNewVersion }: {
  target: { id: number; title: string };
  onClose: () => void;
  onChanged: (message: string) => void;
  onReviewDeletion: () => void;
  onNewVersion: () => void;
}) {
  const { t } = useLang();
  const [plan, setPlan] = useState<TestManagementPlan>();
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [ownerId, setOwnerId] = useState('');
  const [ownerReason, setOwnerReason] = useState('');
  const [removeReason, setRemoveReason] = useState('');
  const [removeConfirm, setRemoveConfirm] = useState('');
  const [password, setPassword] = useState('');
  const submitting = useRef(false);
  const removePhrase = `REMOVE ASSIGNMENTS ${target.id}`;

  const load = useCallback(() => {
    Panel.testManagement(target.id).then(setPlan).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : t('error'));
    });
  }, [target.id, t]);

  useEffect(() => { load(); }, [load]);

  async function run(action: () => Promise<unknown>, message: string) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      setNotice(message);
      onChanged(message);
      load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  const lifecycle = (kind: Lifecycle) => run(() => (
    kind === 'archive' ? Panel.archiveTest(target.id)
      : kind === 'restore' ? Panel.restoreTest(target.id) : Panel.unpublishTest(target.id)
  ), t(`tm_done_${kind}`));

  function transfer(event: FormEvent) {
    event.preventDefault();
    if (!ownerId || ownerReason.trim().length < 10) return;
    void run(() => Panel.transferTestOwner(target.id, { owner_id: Number(ownerId), reason: ownerReason.trim() }), t('tm_done_transfer'))
      .then(() => { setOwnerId(''); setOwnerReason(''); });
  }

  const removeValidation = validateDestructiveConfirmation({
    reason: removeReason,
    confirmation: removeConfirm,
    expectedPhrase: removePhrase,
    password,
    passwordRequired: true,
  });

  function removeAssignments(event: FormEvent) {
    event.preventDefault();
    if (!removeValidation.valid) return;
    void run(() => Panel.removeTestAssignments(target.id, {
      reason: removeReason.trim(),
      confirmation: removeConfirm,
      password,
    }), t('tm_done_remove')).finally(() => { setPassword(''); setRemoveConfirm(''); });
  }

  const impact = plan?.impact;
  return (
    <Modal
      open
      title={t('tm_title')}
      subtitle={`${target.title} · #${target.id}`}
      maxWidth={660}
      onClose={() => { if (!busy) onClose(); }}
      footer={<button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('close')}</button>}
    >
      {!plan && !error && <p role="status">{t('loading')}</p>}
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger" onClose={() => setError('')}>{error}</Alert></div>}
      {notice && <div style={{ marginBottom: 12 }}><Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert></div>}
      {plan && impact && (
        <div className="tm-sections">
          <section aria-labelledby="tm-deps">
            <h3 id="tm-deps" className="tm-heading">{t('tm_dependencies')}</h3>
            <dl className="pt-preview">
              <dt>{t('tm_owner')}</dt><dd>{plan.owner ? plan.owner.name : '—'}</dd>
              <dt>{t('pt_col_questions')}</dt><dd>{impact.questions_count}</dd>
              <dt>{t('tm_active_attempts')}</dt><dd className={impact.in_progress_attempts ? 'is-danger' : undefined}>{impact.in_progress_attempts}</dd>
              <dt>{t('pt_delete_attempts')}</dt><dd>{impact.attempts_count}</dd>
              <dt>{t('pt_delete_results')}</dt><dd>{impact.results_count}</dd>
              <dt>{t('tm_removable_assignments')}</dt><dd>{impact.removable_assignments}</dd>
              <dt>{t('tm_retained_assignments')}</dt><dd>{impact.retained_assignments}</dd>
            </dl>
            {impact.in_progress_attempts > 0 && (
              <Alert tone="warning">
                {t('panel_active_exam_block_desc')}{' '}
                <Link to={`/panel/tests/${target.id}/attempts?status=in_progress`}>
                  {t('panel_stop_active_attempts')} →
                </Link>
              </Alert>
            )}
            {plan.blockers.length > 0 && (
              <ul className="tm-blockers">
                {plan.blockers.map((code) => <li key={code}>{t(`tm_blocker_${code}`, code)}</li>)}
              </ul>
            )}
          </section>

          <section aria-labelledby="tm-life">
            <h3 id="tm-life" className="tm-heading">{t('tm_lifecycle')}</h3>
            <p className="muted small">{t('tm_lifecycle_hint')}</p>
            <div className="tm-actions">
              {plan.options.unpublish && <button className="btn secondary sm" disabled={busy} onClick={() => void lifecycle('unpublish')}>{t('panel_unpublish_test')}</button>}
              {plan.options.archive && <button className="btn secondary sm" disabled={busy} onClick={() => void lifecycle('archive')}>{t('panel_archive_test')}</button>}
              {plan.options.restore && <button className="btn secondary sm" disabled={busy} onClick={() => void lifecycle('restore')}>{t('panel_restore_test')}</button>}
              <button className="btn secondary sm" disabled={busy} onClick={onNewVersion}>{t('pq_new_version')}</button>
              <Link className="btn secondary sm" to={`/panel/tests/${target.id}/attempts`}>{t('ta_title')}</Link>
            </div>
          </section>

          <section aria-labelledby="tm-owner">
            <h3 id="tm-owner" className="tm-heading">{t('tm_transfer')}</h3>
            <p className="muted small">{t('tm_transfer_hint')}</p>
            {plan.candidate_owners.length === 0 ? (
              <p className="muted small">{t('tm_no_candidates')}</p>
            ) : (
              <form className="pt-deletion-form" onSubmit={transfer}>
                <label htmlFor="tm-owner-select">
                  <span>{t('tm_new_owner')}</span>
                  <select id="tm-owner-select" required value={ownerId} onChange={(e) => setOwnerId(e.target.value)}>
                    <option value="">{t('tm_choose_owner')}</option>
                    {plan.candidate_owners.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.email}</option>)}
                  </select>
                </label>
                <label htmlFor="tm-owner-reason">
                  <span>{t('pt_delete_reason')}</span>
                  <textarea
                    id="tm-owner-reason"
                    rows={2}
                    minLength={10}
                    maxLength={500}
                    required
                    value={ownerReason}
                    onChange={(e) => setOwnerReason(e.target.value)}
                  />
                </label>
                <div>
                  <button
                    className="btn primary sm"
                    type="submit"
                    disabled={busy || !ownerId || ownerReason.trim().length < 10}
                  >
                    {t('tm_transfer_submit')}
                  </button>
                </div>
              </form>
            )}
          </section>

          {plan.options.remove_assignments && (
            <section aria-labelledby="tm-assign">
              <h3 id="tm-assign" className="tm-heading">{t('tm_remove')}</h3>
              <Alert tone="warning">{t('tm_remove_hint')}</Alert>
              {plan.removable_assignments.length > 0 && (
                <ul className="tm-list">
                  {plan.removable_assignments.map((a) => <li key={a.id}>{a.title}{a.group ? ` · ${a.group}` : ''}</li>)}
                </ul>
              )}
              <PanelConfirmationSection
                formId="tm-remove-assignments-form"
                targetLabel={`${target.title} (#${target.id})`}
                phrase={removePhrase}
                reason={removeReason}
                onReasonChange={setRemoveReason}
                confirmation={removeConfirm}
                onConfirmationChange={setRemoveConfirm}
                password={password}
                onPasswordChange={setPassword}
                passwordRequired
                busy={busy}
                onSubmit={removeAssignments}
              />
              <div>
                <button
                  className="btn danger sm"
                  type="submit"
                  form="tm-remove-assignments-form"
                  disabled={busy || !removeValidation.valid}
                >
                  {t('tm_remove_submit')}
                </button>
              </div>
            </section>
          )}

          <section aria-labelledby="tm-delete">
            <h3 id="tm-delete" className="tm-heading">{t('pt_delete_review')}</h3>
            <p className="muted small">{plan.options.permanent_delete ? t('tm_delete_ready') : plan.delete_detail}</p>
            <button className="btn danger sm" type="button" disabled={busy} onClick={onReviewDeletion}>
              {t('pt_delete_permanently')}
            </button>
          </section>
        </div>
      )}
    </Modal>
  );
}
