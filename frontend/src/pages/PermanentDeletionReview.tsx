import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { Panel, type AccountDeletionPreview, type AccountResolution } from '../lib/api';

export default function PermanentDeletionReview({ resource, target, onClose, onDeleted, onResolve }: {
  resource: 'test' | 'account';
  target: { id: number; title: string };
  onClose: () => void;
  onDeleted: () => void;
  onResolve?: (action: AccountResolution) => void;
}) {
  const { t } = useLang();
  const [review, setReview] = useState<{
    eligible: boolean; detail?: string; code?: string; impact: Record<string, number>;
    dependencies?: AccountDeletionPreview['dependencies']; actions?: AccountResolution[];
    system?: AccountDeletionPreview['system'];
  }>();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const formId = `${resource}-permanent-deletion`;
  const phrase = `DELETE ${resource === 'account' ? 'ACCOUNT ' : ''}${target.id}`;
  const reviewTitle = resource === 'account' ? t('pu_delete_review', 'Review account deletion') : t('pt_delete_review', 'Review permanent deletion');
  const ready = review?.eligible && confirmation === phrase && password && reason.trim().length >= 10;

  useEffect(() => {
    let current = true;
    const load = resource === 'account' ? Panel.accountDeletionPreview : Panel.permanentDeletionPreview;
    load(target.id).then((result) => {
      if (current) setReview(result);
    }).catch((err: unknown) => {
      if (current) setError(err instanceof Error ? err.message : t('error'));
    });
    return () => { current = false; };
  }, [target.id, resource, t]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const remove = resource === 'account' ? Panel.permanentlyDeleteAccount : Panel.permanentlyDeleteTest;
      await remove(target.id, { reason, confirmation, password });
      onDeleted();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
      setPassword('');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return <Modal open title={reviewTitle} subtitle={target.title}
    onClose={() => { if (!busy) onClose(); }} maxWidth={resource === 'account' ? 680 : 540}
    footer={<>
      <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      {review?.eligible && <button className="btn danger" type="submit" form={formId} disabled={busy || !ready}>
        {busy ? t('pt_processing') : t('pt_delete_permanently', 'Permanently delete')}
      </button>}
    </>}>
    {!review && !error && <p role="status">{t('loading')}</p>}
    {error && <Alert tone="danger">{error}</Alert>}
    {review && <>
      <dl className="pt-preview">
        {resource === 'test' ? <>
          <dt>{t('pt_col_questions')}</dt><dd>{review.impact.questions_count}</dd>
          <dt>{t('pt_delete_attempts', 'Attempts')}</dt><dd>{review.impact.attempts_count}</dd>
          <dt>{t('pt_delete_results', 'Results')}</dt><dd>{review.impact.results_count}</dd>
          <dt>{t('pt_delete_assignments', 'Assignments')}</dt><dd>{review.impact.assignments_count}</dd>
        </> : <>
          <dt>{t('groups')}</dt><dd>{review.impact.groups}</dd>
          <dt>{t('tests')}</dt><dd>{review.impact.tests}</dd>
          <dt>{t('pt_delete_assignments', 'Assignments')}</dt><dd>{review.impact.assignments}</dd>
          <dt>{t('panel_total_students', 'Students')}</dt><dd>{review.impact.students}</dd>
        </>}
      </dl>
      <Alert tone={review.eligible ? 'warning' : 'info'}>{resource === 'test'
        ? (review.eligible ? t('pt_delete_retention', 'This removes the questions and test content permanently. Academic history, assignments, payment records, and audit records are retained.') : review.detail)
        : (review.eligible ? t('pu_delete_retention', 'This permanently removes the unused account and its profile. Audit records are retained.')
          : t(`pu_delete_${review.code}`, 'This account must be retained.'))}</Alert>
      {review.system && <Alert tone="info">{t(review.system.fallback_enabled ? 'next93_arena_enabled' : 'next93_arena_disabled')}</Alert>}
      {Boolean(review.dependencies?.length) && <section className="pu-dependencies" aria-label={t('next93_dependencies')}>
        <h3>{t('next93_dependencies')}</h3>
        <ul>{review.dependencies?.map((dependency) => <li key={dependency.type}>
          <div><strong>{t(`next93_dep_${dependency.type}`, dependency.type)}</strong><span className="badge">{dependency.count}</span></div>
          <small>{[
            t(`next93_policy_${dependency.policy}`),
            dependency.can_remove && t('next93_dependency_removable'),
            dependency.can_transfer && t('next93_action_reassign'),
            dependency.can_anonymize && t('next93_dependency_anonymizable'),
          ].filter(Boolean).join(' · ')}</small>
        </li>)}</ul>
      </section>}
      {onResolve && Boolean(review.actions?.length) && <div className="pu-resolutions" aria-label={t('next93_resolution_actions')}>
        {review.actions?.map((action) => <button type="button" className="btn secondary" key={action}
          onClick={() => onResolve(action)}>{t(`next93_action_${action}`)}</button>)}
      </div>}
      {review.eligible && <form className="pt-deletion-form" id={formId} onSubmit={submit}>
        <label htmlFor={`${formId}-reason`}>{t('pt_delete_reason', 'Administrative reason')}</label>
        <textarea id={`${formId}-reason`} minLength={10} maxLength={500} required rows={3}
          value={reason} onChange={(event) => setReason(event.target.value)} />
        <label htmlFor={`${formId}-confirm`}>{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}</label>
        <input id={`${formId}-confirm`} type="text" autoComplete="off" required value={confirmation}
          onChange={(event) => setConfirmation(event.target.value)} />
        <label htmlFor={`${formId}-password`}>{t('pt_delete_password', 'Current password')}</label>
        <input id={`${formId}-password`} autoComplete="current-password" type="password" required
          value={password} onChange={(event) => setPassword(event.target.value)} />
      </form>}
    </>}
  </Modal>;
}
