import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { api, getTokens, type ApiError } from '../lib/api';
import { RashApi } from '../lib/rash';
import { useLang } from '../i18n/LangContext';

interface EssayAuditItem {
  id: number;
  actor_id: number | null;
  action: string;
  reason: string;
  details: Record<string, unknown>;
  created_at: string;
}

interface EssayReview {
  status: 'missing' | 'pending' | 'approved' | 'rejected';
  claim: string | null;
  verified_score: string | null;
  comment: string;
  exceptional_decision?: string;
  has_evidence?: boolean;
  evidence_url?: string | null;
  revision: number;
  can_review: boolean;
  has_online: boolean;
  grading_state?: string;
  history?: EssayAuditItem[];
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
  const [exceptionalDecision, setExceptionalDecision] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [evidenceNotice, setEvidenceNotice] = useState('');

  const accept = (next: EssayReview) => {
    setRecord(next);
    setScore(next.verified_score ?? next.claim ?? '');
    setExceptionalDecision(next.exceptional_decision ?? '');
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
        body: JSON.stringify({
          action,
          score: score.trim(),
          reason: reason.trim(),
          exceptional_decision: record.can_review ? exceptionalDecision : '',
          revision: record.revision,
        }),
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

  const handleEvidenceUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError('');
    setEvidenceNotice('');
    try {
      await RashApi.uploadExternalEvidence(attemptId, file);
      const updated = await api<EssayReview>(url);
      accept(updated);
      setEvidenceNotice(t('rash_evidence_uploaded', 'Tasdiqlovchi hujjat xavfsiz yuklandi.'));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t('error_retry'));
    } finally {
      setBusy(false);
      e.target.value = '';
    }
  };

  const handleDownloadEvidence = async () => {
    if (!record.evidence_url) return;
    try {
      const token = getTokens().access;
      const res = await fetch(record.evidence_url, {
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      window.open(blobUrl, '_blank', 'noopener,noreferrer');
    } catch {
      setError(t('error_retry'));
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
      <p role="status">
        {t(statusLabels[record.status])} {record.verified_score ?? record.claim ?? ''}
        {record.exceptional_decision ? ` · [${record.exceptional_decision}]` : ''}
      </p>
      {record.comment && <p>{record.comment}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {evidenceNotice && <p role="status" className="ok">{evidenceNotice}</p>}
      {record.has_evidence && (
        <p className="small">
          <button type="button" className="btn sm secondary" onClick={() => void handleDownloadEvidence()}>
            {t('rash_download_evidence', 'Maxfiy tasdiqlovchi hujjatni ochish')}
          </button>
        </p>
      )}
      {(record.can_review || record.status !== 'approved') && <form className="pt-deletion-form" onSubmit={submit}>
        <label>{t('rash_essay_raw_score')}
          <input inputMode="decimal" maxLength={5} required value={score} onChange={(event) => setScore(event.target.value)} />
        </label>
        {record.can_review && (
          <label>{t('rash_exceptional_decision', 'Istisno qarori (ixtiyoriy)')}
            <select value={exceptionalDecision} onChange={(e) => setExceptionalDecision(e.target.value)}>
              <option value="">{t('rash_exc_none', 'Oddiy baholash')}</option>
              <option value="off_topic">{t('rash_exc_off_topic', 'Mavzudan chetga chiqqan')}</option>
              <option value="blank">{t('rash_exc_blank', 'Bo‘sh')}</option>
              <option value="plagiarism">{t('rash_exc_plagiarism', 'Plagiat')}</option>
              <option value="illegible">{t('rash_exc_illegible', 'O‘qib bo‘lmaydigan')}</option>
              <option value="word_limit">{t('rash_exc_word_limit', 'So‘z meʼyori buzilgan')}</option>
              <option value="manual_exception">{t('rash_exc_manual_exception', 'Qo‘lda kiritilgan istisno')}</option>
              <option value="admin_override">{t('rash_exc_admin_override', 'Maxsus qaror')}</option>
            </select>
          </label>
        )}
        {record.can_review && <label>{t('pt_delete_reason')}
          <textarea required minLength={10} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>}
        <label className="small">
          {t('rash_upload_evidence', 'Tasdiqlovchi hujjat (ixtiyoriy, PDF/JPG/PNG, maxfiy saqlanadi)')}
          <input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" disabled={busy} onChange={(e) => void handleEvidenceUpload(e)} />
        </label>
        <div className="pt-actions">
          <button type="submit" className="btn primary" disabled={busy}>
            {t(record.can_review ? 'rash_essay_approve' : 'rash_essay_claim')}
          </button>
          {record.can_review && record.status !== 'missing' && <button type="button" className="btn secondary"
            disabled={busy || reason.trim().length < 10} onClick={() => void save('reject')}>{t('rash_essay_reject')}</button>}
        </div>
      </form>}
      {record.history && record.history.length > 0 && (
        <details style={{ marginTop: 10 }}>
          <summary className="small muted">{t('rash_grade_history', 'Baholash audit tarixi')} ({record.history.length})</summary>
          <ul style={{ paddingLeft: 18, marginTop: 6 }}>
            {record.history.map((h) => (
              <li key={h.id} className="small muted">
                {new Date(h.created_at).toLocaleString()} · <strong>{h.action}</strong> {h.reason ? `— ${h.reason}` : ''}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>}
  </section>;
}
