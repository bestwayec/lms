import { useEffect, useState, type FormEvent } from 'react';
import { api, type ApiError } from '../lib/api';
import { useLang } from '../i18n/LangContext';

interface EssayReview {
  status: 'missing' | 'pending' | 'approved' | 'rejected';
  claim: string | null;
  verified_score: string | null;
  comment: string;
  revision: number;
  can_review: boolean;
  has_online: boolean;
  grading_state?: string;
}

const statusLabels: Record<EssayReview['status'], string> = {
  missing: 'rash_essay_missing',
  pending: 'rash_essay_pending',
  approved: 'rash_essay_approved',
  rejected: 'rash_essay_rejected',
};

const errorLabels: Record<string, string> = {
  rash_invalid_essay_score: 'rash_error_rash_invalid_essay_score',
  rash_stale_review: 'rash_error_rash_stale_review',
};

export default function RashEssayReview({ attemptId }: { attemptId: number | string }) {
  const { t } = useLang();
  const url = '/api/tests/attempts/' + attemptId + '/rash-external-essay/';
  const [record, setRecord] = useState<EssayReview>();
  const [score, setScore] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const accept = (next: EssayReview) => {
    setRecord(next);
    setScore(next.verified_score ?? next.claim ?? '');
  };

  useEffect(() => {
    let active = true;
    api<EssayReview>(url).then((value) => { if (active) accept(value); }).catch(() => {});
    return () => { active = false; };
  }, [url]);

  if (!record) return null;
  const save = async (action: 'claim' | 'approve' | 'reject') => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      accept(await api<EssayReview>(url, {
        method: 'POST',
        body: JSON.stringify({ action, score: score.trim(), reason: reason.trim(), revision: record.revision }),
      }));
      setReason('');
    } catch (cause) {
      const code = (cause as ApiError).code ?? '';
      setError(t(errorLabels[code] ?? 'error_retry'));
      if (code === 'rash_stale_review') {
        await api<EssayReview>(url).then(accept).catch(() => {});
      }
    } finally {
      setBusy(false);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save(record.can_review ? 'approve' : 'claim');
  };

  return <section className="card" style={{ marginBlock: '1rem', padding: '1rem' }}>
    <h3>{t('rash_essay_title')}</h3>
    {record.grading_state === 'calibration_pending' && <p>{t('rash_calibration_pending')}</p>}
    {record.has_online ? <p>{t('rash_essay_online')}</p> : <>
      <p role="status">{t(statusLabels[record.status])} {record.verified_score ?? record.claim ?? ''}</p>
      {record.comment && <p>{record.comment}</p>}
      {error && <p role="alert">{error}</p>}
      {(record.can_review || record.status !== 'approved') && <form className="pt-deletion-form" onSubmit={submit}>
        <label>{t('rash_essay_raw_score')}
          <input inputMode="decimal" maxLength={5} required value={score} onChange={(event) => setScore(event.target.value)} />
        </label>
        {record.can_review && <label>{t('pt_delete_reason')}
          <textarea required minLength={10} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>}
        <div className="pt-actions">
          <button type="submit" className="btn primary" disabled={busy}>
            {t(record.can_review ? 'rash_essay_approve' : 'rash_essay_claim')}
          </button>
          {record.can_review && record.status !== 'missing' && <button type="button" className="btn secondary"
            disabled={busy || reason.trim().length < 10} onClick={() => void save('reject')}>{t('rash_essay_reject')}</button>}
        </div>
      </form>}
    </>}
  </section>;
}
