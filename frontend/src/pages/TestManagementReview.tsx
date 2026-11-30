import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { Panel, type TestManagementPlan } from '../lib/api';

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
    void run(() => Panel.transferTestOwner(target.id, { owner_id: Number(ownerId), reason: ownerReason }), t('tm_done_transfer'))
      .then(() => { setOwnerId(''); setOwnerReason(''); });
  }

  function removeAssignments(event: FormEvent) {
    event.preventDefault();
    if (removeConfirm !== removePhrase || !password || removeReason.trim().length < 10) return;
    void run(() => Panel.removeTestAssignments(target.id, {
      reason: removeReason, confirmation: removeConfirm, password,
    }), t('tm_done_remove')).finally(() => { setPassword(''); setRemoveConfirm(''); });
  }

  const impact = plan?.impact;
  return <Modal open title={t('tm_title')} subtitle={target.title} maxWidth={640}
    onClose={() => { if (!busy) onClose(); }}
    footer={<button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('close')}</button>}>
    {!plan && !error && <p role="status">{t('loading')}</p>}
    {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
    {plan && impact && <div className="tm-sections">
      <section aria-labelledby="tm-deps">
        <h3 id="tm-deps" className="tm-heading">{t('tm_dependencies')}</h3>
        <dl className="pt-preview">
          <dt>{t('tm_owner')}</dt><dd>{plan.owner ? plan.owner.name : '—'}</dd>
          <dt>{t('pt_col_questions')}</dt><dd>{impact.questions_count}</dd>
          <dt>{t('tm_active_attempts')}</dt><dd className={impact.in_progress_attempts ? 'is-danger' : undefined}>{impact.in_progress_attempts}</dd>
          <dt>{t('pt_delete_attempts', 'Attempts')}</dt><dd>{impact.attempts_count}</dd>
          <dt>{t('pt_delete_results', 'Results')}</dt><dd>{impact.results_count}</dd>
          <dt>{t('tm_removable_assignments')}</dt><dd>{impact.removable_assignments}</dd>
          <dt>{t('tm_retained_assignments')}</dt><dd>{impact.retained_assignments}</dd>
        </dl>
        {plan.blockers.length > 0 && <ul className="tm-blockers">
          {plan.blockers.map((code) => <li key={code}>{t(`tm_blocker_${code}`)}</li>)}
        </ul>}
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
        {plan.candidate_owners.length === 0 ? <p className="muted small">{t('tm_no_candidates')}</p>
          : <form className="pt-deletion-form" onSubmit={transfer}>
            <label htmlFor="tm-owner-select">{t('tm_new_owner')}</label>
            <select id="tm-owner-select" required value={ownerId} onChange={(e) => setOwnerId(e.target.value)}>
              <option value="">{t('tm_choose_owner')}</option>
              {plan.candidate_owners.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.email}</option>)}
            </select>
            <label htmlFor="tm-owner-reason">{t('pt_delete_reason', 'Administrative reason')}</label>
            <textarea id="tm-owner-reason" rows={2} minLength={10} maxLength={500} required
              value={ownerReason} onChange={(e) => setOwnerReason(e.target.value)} />
            <div><button className="btn primary sm" type="submit"
              disabled={busy || !ownerId || ownerReason.trim().length < 10}>{t('tm_transfer_submit')}</button></div>
          </form>}
      </section>

      {plan.options.remove_assignments && <section aria-labelledby="tm-assign">
        <h3 id="tm-assign" className="tm-heading">{t('tm_remove')}</h3>
        <Alert tone="warning">{t('tm_remove_hint')}</Alert>
        {plan.removable_assignments.length > 0 && <ul className="tm-list">
          {plan.removable_assignments.map((a) => <li key={a.id}>{a.title}{a.group ? ` · ${a.group}` : ''}</li>)}
        </ul>}
        <form className="pt-deletion-form" onSubmit={removeAssignments}>
          <label htmlFor="tm-remove-reason">{t('pt_delete_reason', 'Administrative reason')}</label>
          <textarea id="tm-remove-reason" rows={2} minLength={10} maxLength={500} required
            value={removeReason} onChange={(e) => setRemoveReason(e.target.value)} />
          <label htmlFor="tm-remove-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', removePhrase)}</label>
          <input id="tm-remove-confirm" autoComplete="off" required value={removeConfirm}
            onChange={(e) => setRemoveConfirm(e.target.value)} />
          <label htmlFor="tm-remove-password">{t('pt_delete_password', 'Current password')}</label>
          <input id="tm-remove-password" type="password" autoComplete="current-password" required
            value={password} onChange={(e) => setPassword(e.target.value)} />
          <div><button className="btn danger sm" type="submit"
            disabled={busy || removeConfirm !== removePhrase || !password || removeReason.trim().length < 10}>
            {t('tm_remove_submit')}</button></div>
        </form>
      </section>}

      <section aria-labelledby="tm-delete">
        <h3 id="tm-delete" className="tm-heading">{t('pt_delete_review', 'Review permanent deletion')}</h3>
        <p className="muted small">{plan.options.permanent_delete ? t('tm_delete_ready') : plan.delete_detail}</p>
        <button className="btn danger sm" disabled={busy || !plan.options.permanent_delete} onClick={onReviewDeletion}>
          {t('pt_delete_permanently', 'Permanently delete')}
        </button>
      </section>
    </div>}
  </Modal>;
}
