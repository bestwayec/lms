import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { TeacherEssays, canReviewEssays, isPlatformAdmin } from '../lib/api';
import { PencilIcon } from '../components/icons';
import InlineEssayHighlighter from '../components/InlineEssayHighlighter';
import type { TeacherEssayDetail } from '../lib/api';

const isScoreMissing = (val: any) => val === undefined || val === null || val === '';

const CRITERION_MAX: Record<number, number> = {
  1: 2, 2: 2, 3: 2, 4: 1.5, 5: 1.5, 6: 1.5,
  7: 2, 8: 1.5, 9: 1.5, 10: 1.5, 11: 1.5, 12: 1.5,
};

const getScoreSteps = (cid: number, criterionMaxMap?: Record<string, number>, scale?: string) => {
  if (scale === 'ielts') {
    const out: number[] = [];
    for (let v = 0; v <= 9.0; v += 0.5) out.push(v);
    return out;
  }
  const max = criterionMaxMap?.[String(cid)] ?? CRITERION_MAX[cid] ?? 2;
  const out: number[] = [];
  for (let v = 0; v <= max + 1e-9; v += 0.5) out.push(Number(v.toFixed(1)));
  return out;
};

/** Single-essay teacher review (parity with legacy /essays/teacher/<id>/review/). */
export default function EssayTeacherReview() {
  const { t } = useLang();
  const { user, loading } = useAuth();
  const { id = '' } = useParams();
  const [data, setData] = useState<TeacherEssayDetail | null>(null);
  const [scores, setScores] = useState<Record<number, number>>({});
  const [comments, setComments] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  // Platform-admin whole-essay edit.
  const [editingText, setEditingText] = useState(false);
  const [draftText, setDraftText] = useState('');
  const [textBusy, setTextBusy] = useState(false);
  const [textSaved, setTextSaved] = useState(false);

  useEffect(() => {
    TeacherEssays.detail(id)
      .then((d) => {
        setData(d);
        const criterionIds = Object.keys(d.criterion_names || {})
          .map(Number)
          .filter((n) => Number.isFinite(n))
          .sort((a, b) => a - b);
        const activeIds = criterionIds.length > 0 ? criterionIds : Array.from({ length: 12 }, (_, i) => i + 1);
        const preset: Record<number, number> = {};
        if (d.rubric_scale !== 'rash') {
          for (const cid of activeIds) preset[cid] = 0;
        }
        if (d.existing_review?.criteria_scores) {
          for (const [k, v] of Object.entries(d.existing_review.criteria_scores)) {
            if (!isScoreMissing(v)) {
              preset[Number(k)] = Number(v);
            }
          }
          setComments(d.existing_review.teacher_comments || '');
        } else if (d.ai_criteria && d.ai_criteria.length > 0) {
          for (const c of d.ai_criteria) {
            if (!isScoreMissing(c.score)) {
              preset[c.criterion_id] = Number(c.score);
            }
          }
        }
        setScores(preset);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : t('err_retry_js')));
  }, [id, t]);

  const criterionIds = data
    ? Object.keys(data.criterion_names || {})
        .map(Number)
        .filter((n) => Number.isFinite(n))
        .sort((a, b) => a - b)
    : Array.from({ length: 12 }, (_, i) => i + 1);
  const activeIds = criterionIds.length > 0 ? criterionIds : Array.from({ length: 12 }, (_, i) => i + 1);
  const isIeltsScale = data?.rubric_scale === 'ielts';
  const displayMax = data?.display_max ?? (isIeltsScale ? 9 : data?.submission.max_score || 20);

  const rawSum = activeIds.reduce((a, cid) => {
    const val = scores[cid];
    return a + (isScoreMissing(val) ? 0 : Number(val));
  }, 0);
  const total = isIeltsScale ? Math.round((rawSum / Math.max(1, activeIds.length)) * 2) / 2 : rawSum;

  const isAdmin = isPlatformAdmin(user);

  const startTextEdit = () => {
    if (!data) return;
    setDraftText(data.submission.essay_text);
    setTextSaved(false);
    setEditingText(true);
  };

  const saveText = async () => {
    if (!data || !draftText.trim()) return;
    setTextBusy(true);
    setErr(null);
    try {
      const updated = await TeacherEssays.updateText(id, draftText);
      setData((d) =>
        d ? { ...d, submission: { ...d.submission, ...updated } } : d,
      );
      setEditingText(false);
      setTextSaved(true);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'Failed.');
    } finally {
      setTextBusy(false);
    }
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);

    // Strict validation: every criterion for this rubric must be present
    const sanitizedScores: Record<number, number> = {};
    for (const cid of activeIds) {
      const val = scores[cid];
      if (isScoreMissing(val)) {
        setErr(`Mezon #${cid}: ball kiritilmadi.`);
        setBusy(false);
        return;
      }
      const num = Number(val);
      if (isNaN(num) || num < 0) {
        setErr(`Mezon #${cid}: ball noto'g'ri kiritildi.`);
        setBusy(false);
        return;
      }
      sanitizedScores[cid] = num;
    }

    try {
      const r = await TeacherEssays.submitReview(id, {
        criteria_scores: sanitizedScores,
        teacher_comments: comments,
        expected_revision: data?.review_revision,
      });
      setSaved(r.final_score);
      setData((prev) => prev ? { ...prev, review_revision: r.review_revision } : prev);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'Failed.');
    } finally {
      setBusy(false);
    }
  };

  if (err && !data) return <p className="error">{err}</p>;
  if (!loading && user && !canReviewEssays(user)) {
    return <Navigate to="/dashboard" replace />;
  }
  if (!data) return <p className="muted">{t('loading')}</p>;

  const { submission } = data;

  return (
    <div>
      <p className="muted small">
        <Link to="/teacher/essays">← {t('tr_back_queue')}</Link>
      </p>
      <h1>
        {submission.student} · {submission.topic ?? '—'}
      </h1>
      <p className="muted small">
        {t('score')}: {submission.total_score}/{submission.max_score} ·{' '}
        {submission.word_count} {t('essay_words')}
      </p>

      <div className="card">
        <strong>{t('tr_essay_text')}</strong>
        {!editingText ? (
          <>
            <div style={{ margin: '10px 0' }}>
              <InlineEssayHighlighter
                essayText={submission.essay_text}
                readOnly={true}
                title="Talaba Essesi (Rangli Tahlil)"
              />
            </div>
            {isAdmin && (
              <button className="btn sm ghost" onClick={startTextEdit}>
                <PencilIcon size={13} className="ico" /> {t('tr_edit_text')}
              </button>
            )}
          </>
        ) : (
          <>
            <textarea
              rows={12}
              style={{ width: '100%', marginTop: 8 }}
              value={draftText}
              onChange={(e) => setDraftText(e.target.value)}
            />
            <p className="muted small">{t('tr_edit_text_hint')}</p>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <button className="btn primary sm" disabled={textBusy || !draftText.trim()} onClick={() => void saveText()}>
                {textBusy ? '…' : t('save_changes')}
              </button>
              <button className="btn sm" onClick={() => setEditingText(false)}>
                {t('cancel')}
              </button>
            </div>
          </>
        )}
        {textSaved && <p className="ok">{t('tr_text_saved')}</p>}
      </div>

      {saved !== null && (
        <p className="ok">
          {t('tr_review_saved')}: {saved}/{displayMax}
        </p>
      )}

      <form onSubmit={onSubmit}>
        <h2>
          {t('tr_your_score')} — {total.toFixed(1)}/{displayMax}
        </h2>
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>#</th>
                <th>{t('th_criterion')}</th>
                {data.rubric_scale !== 'rash' && <th>{t('tr_ai_score')}</th>}
                <th>{t('tr_your_score')}</th>
              </tr>
            </thead>
            <tbody>
              {activeIds.map((cid) => {
                const ai = data.ai_criteria.find((c) => c.criterion_id === cid);
                const max = data.criterion_max?.[String(cid)] ?? CRITERION_MAX[cid] ?? 2;
                const steps = getScoreSteps(cid, data.criterion_max, data.rubric_scale);
                const currentVal = scores[cid] ?? (data.rubric_scale === 'rash' ? '' : 0);
                return (
                  <tr key={cid}>
                    <td>{cid}</td>
                    <td>{data.criterion_names[String(cid)] ?? ai?.name ?? '—'}</td>
                    {data.rubric_scale !== 'rash' && <td>{ai ? `${ai.score}/${max}` : `—/${max}`}</td>}
                    <td>
                      <select
                        value={currentVal}
                        aria-label={data.criterion_names[String(cid)]}
                        required={data.rubric_scale === 'rash'}
                        onChange={(e) => {
                          const val = Number(e.target.value);
                          setScores((s) => ({ ...s, [cid]: val }));
                        }}
                      >
                        {data.rubric_scale === 'rash' && <option value="" disabled>—</option>}
                        {steps.map((v) => (
                          <option key={v} value={v}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="form" style={{ marginTop: 16 }}>
          <label htmlFor="tr-comments">{t('tr_comments')}</label>
          <textarea
            id="tr-comments"
            rows={4}
            value={comments}
            onChange={(e) => setComments(e.target.value)}
          />
        </div>
        {err && <p className="error">{err}</p>}
        <button className="btn primary" disabled={busy} style={{ marginTop: 12 }}>
          {busy ? '…' : t('tr_save_review')}
        </button>
      </form>
    </div>
  );
}
