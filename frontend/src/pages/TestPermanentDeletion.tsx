import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { Panel } from '../lib/api';

const formId = 'test-permanent-deletion';

export default function TestPermanentDeletion({ test, onClose, onDeleted }: {
  test: { id: number; title: string };
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { t } = useLang();
  const [review, setReview] = useState<Awaited<ReturnType<typeof Panel.permanentDeletionPreview>>>();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const phrase = `DELETE ${test.id}`;
  const ready = review?.eligible && confirmation === phrase && password && reason.trim().length >= 10;

  useEffect(() => {
    let current = true;
    Panel.permanentDeletionPreview(test.id).then((result) => {
      if (current) setReview(result);
    }).catch((err: unknown) => {
      if (current) setError(err instanceof Error ? err.message : t('error'));
    });
    return () => { current = false; };
  }, [test.id, t]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await Panel.permanentlyDeleteTest(test.id, { reason, confirmation, password });
      onDeleted();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
      setPassword('');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return <Modal open title={t('pt_delete_review', 'Review permanent deletion')} subtitle={test.title}
    onClose={() => { if (!busy) onClose(); }} maxWidth={540}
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
        <dt>{t('pt_col_questions')}</dt><dd>{review.impact.questions_count}</dd>
        <dt>{t('pt_delete_attempts', 'Attempts')}</dt><dd>{review.impact.attempts_count}</dd>
        <dt>{t('pt_delete_results', 'Results')}</dt><dd>{review.impact.results_count}</dd>
        <dt>{t('pt_delete_assignments', 'Assignments')}</dt><dd>{review.impact.assignments_count}</dd>
      </dl>
      <Alert tone={review.eligible ? 'warning' : 'info'}>{review.eligible
        ? t('pt_delete_retention', 'This removes the questions and test content permanently. Academic history, assignments, payment records, and audit records are retained.')
        : review.detail}</Alert>
      {review.eligible && <form className="pt-deletion-form" id={formId} onSubmit={submit}>
        <label htmlFor={`${formId}-reason`}>{t('pt_delete_reason', 'Administrative reason')}</label>
        <textarea id={`${formId}-reason`} minLength={10} maxLength={500} required rows={3}
          value={reason} onChange={(event) => setReason(event.target.value)} />
        <label htmlFor={`${formId}-confirm`}>{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}</label>
        <input id={`${formId}-confirm`} autoComplete="off" required value={confirmation}
          onChange={(event) => setConfirmation(event.target.value)} />
        <label htmlFor={`${formId}-password`}>{t('pt_delete_password', 'Current password')}</label>
        <input id={`${formId}-password`} autoComplete="current-password" type="password" required
          value={password} onChange={(event) => setPassword(event.target.value)} />
      </form>}
    </>}
  </Modal>;
}
