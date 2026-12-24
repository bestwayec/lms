import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { TeacherEssays, canReviewEssays, isPlatformAdmin } from '../lib/api';
import { formatTimeHM } from '../lib/dateFormat';
import { PencilIcon } from '../components/icons';
import InlineEssayHighlighter from '../components/InlineEssayHighlighter';
import type { EssayInlineAnnotation, TeacherEssayDetail } from '../lib/api';

const isScoreMissing = (val: unknown) => val === undefined || val === null || val === '';

const CRITERION_MAX: Record<number, number> = {
  1: 2, 2: 2, 3: 2, 4: 1.5, 5: 1.5, 6: 1.5,
  7: 2, 8: 1.5, 9: 1.5, 10: 1.5, 11: 1.5, 12: 1.5,
};

const EXCEPTIONAL_DECISIONS = [
  { value: '', labelKey: 'rash_exc_none', fallback: 'Oddiy baholash (istisno yo‘q)' },
  { value: 'off_topic', labelKey: 'rash_exc_off_topic', fallback: 'Mavzudan chetga chiqqan' },
  { value: 'blank', labelKey: 'rash_exc_blank', fallback: 'Bo‘sh / yetarli matn yo‘q' },
  { value: 'plagiarism', labelKey: 'rash_exc_plagiarism', fallback: 'Plagiat aniqlandi' },
  { value: 'illegible', labelKey: 'rash_exc_illegible', fallback: 'O‘qib bo‘lmaydigan matn' },
  { value: 'word_limit', labelKey: 'rash_exc_word_limit', fallback: 'So‘z meʼyori buzilgan' },
  { value: 'manual_exception', labelKey: 'rash_exc_manual_exception', fallback: 'Qo‘lda kiritilgan istisno' },
  { value: 'admin_override', labelKey: 'rash_exc_admin_override', fallback: 'Maxsus hakamlik qarori' },
];

const FEEDBACK_TEMPLATES = [
  { key: 'rash_tpl_thesis', fallback: 'Mavzu aniq ochilgan va asosiy tezis izchil rivojlantirilgan.' },
  { key: 'rash_tpl_evidence', fallback: 'Badiiy va hayotiy dalillar ko‘proq keltirilishi tavsiya etiladi.' },
  { key: 'rash_tpl_coherence', fallback: 'Abzaslar o‘rtasidagi mantiqiy bog‘liqlik va xulosa qismini kuchaytiring.' },
  { key: 'rash_tpl_grammar', fallback: 'Imlo va tinish belgilari (vergul, tire, qo‘shtirnoq) ustida qo‘shimcha ishlang.' },
];

const ESSAY_DRAFT_PREFIX = 'grandec_essay_review_draft_v1:';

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

/** Single-essay teacher review (Essay Review Studio 2.1: side-by-side desktop view, 12-criterion rubric, draft recovery, feedback templates, inline annotations, multi-reviewer, audit history). */
export default function EssayTeacherReview() {
  const { t } = useLang();
  const { user, loading } = useAuth();
  const { id = '' } = useParams();
  const draftStorageKey = `${ESSAY_DRAFT_PREFIX}${id}`;
  const [data, setData] = useState<TeacherEssayDetail | null>(null);
  const [scores, setScores] = useState<Record<number, number>>({});
  const [criterionFeedback, setCriterionFeedback] = useState<Record<string, string>>({});
  const [annotations, setAnnotations] = useState<EssayInlineAnnotation[]>([]);
  const [newQuote, setNewQuote] = useState('');
  const [newNote, setNewNote] = useState('');
  const [newCriterion, setNewCriterion] = useState<string>('');
  const [newKind, setNewKind] = useState<EssayInlineAnnotation['kind']>('note');
  const [exceptionalDecision, setExceptionalDecision] = useState('');
  const [exceptionalReason, setExceptionalReason] = useState('');
  const [comments, setComments] = useState('');
  const [draftSavedAt, setDraftSavedAt] = useState<string | null>(null);
  const [hasDraftToRestore, setHasDraftToRestore] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  // Platform-admin whole-essay edit.
  const [editingText, setEditingText] = useState(false);
  const [draftText, setDraftText] = useState('');
  const [textBusy, setTextBusy] = useState(false);
  const [textSaved, setTextSaved] = useState(false);

  const loadDetail = () => {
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
          setCriterionFeedback(d.existing_review.criterion_feedback || {});
          setAnnotations(d.existing_review.annotations || []);
          setExceptionalDecision(d.existing_review.exceptional_decision || '');
          setExceptionalReason(d.existing_review.exceptional_reason || '');
        } else if (d.ai_criteria && d.ai_criteria.length > 0) {
          for (const c of d.ai_criteria) {
            if (!isScoreMissing(c.score)) {
              preset[c.criterion_id] = Number(c.score);
            }
          }
        }
        setScores(preset);
        try {
          setHasDraftToRestore(Boolean(localStorage.getItem(draftStorageKey)));
        } catch {
          setHasDraftToRestore(false);
        }
      })
      .catch((e) => setErr(e instanceof Error ? e.message : t('err_retry_js')));
  };

  useEffect(() => {
    loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, t]);

  // Local review draft autosave (debounced)
  useEffect(() => {
    if (!data) return;
    const handle = window.setTimeout(() => {
      try {
        localStorage.setItem(
          draftStorageKey,
          JSON.stringify({
            scores,
            criterionFeedback,
            annotations,
            exceptionalDecision,
            exceptionalReason,
            comments,
          }),
        );
        setDraftSavedAt(formatTimeHM(new Date()));
      } catch {
        // storage unavailable
      }
    }, 800);
    return () => window.clearTimeout(handle);
  }, [data, draftStorageKey, scores, criterionFeedback, annotations, exceptionalDecision, exceptionalReason, comments]);

  const restoreDraft = () => {
    try {
      const raw = localStorage.getItem(draftStorageKey);
      if (!raw) return;
      const parsed = JSON.parse(raw) as {
        scores?: Record<number, number>;
        criterionFeedback?: Record<string, string>;
        annotations?: EssayInlineAnnotation[];
        exceptionalDecision?: string;
        exceptionalReason?: string;
        comments?: string;
      };
      if (parsed.scores) setScores(parsed.scores);
      if (parsed.criterionFeedback) setCriterionFeedback(parsed.criterionFeedback);
      if (parsed.annotations) setAnnotations(parsed.annotations);
      if (typeof parsed.exceptionalDecision === 'string') setExceptionalDecision(parsed.exceptionalDecision);
      if (typeof parsed.exceptionalReason === 'string') setExceptionalReason(parsed.exceptionalReason);
      if (typeof parsed.comments === 'string') setComments(parsed.comments);
      setHasDraftToRestore(false);
    } catch {
      setHasDraftToRestore(false);
    }
  };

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

  const addAnnotation = () => {
    if (!newQuote.trim() || !newNote.trim()) return;
    setAnnotations((prev) => [
      ...prev,
      {
        quote: newQuote.trim(),
        comment: newNote.trim(),
        criterion_id: newCriterion ? Number(newCriterion) : null,
        kind: newKind,
      },
    ]);
    setNewQuote('');
    setNewNote('');
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);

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

    if (exceptionalDecision && exceptionalReason.trim().length < 10) {
      setErr(t('rash_reason_min10', 'Istisno qarori uchun kamida 10 ta belgili asos kiritish shart.'));
      setBusy(false);
      return;
    }

    try {
      const r = await TeacherEssays.submitReview(id, {
        criteria_scores: sanitizedScores,
        criterion_feedback: criterionFeedback,
        annotations,
        exceptional_decision: exceptionalDecision,
        exceptional_reason: exceptionalReason.trim(),
        teacher_comments: comments,
        expected_revision: data?.review_revision,
      });
      setSaved(r.final_score);
      try {
        localStorage.removeItem(draftStorageKey);
      } catch {
        // ignore
      }
      setHasDraftToRestore(false);
      loadDetail();
    } catch (e2) {
      const maybeCode = (e2 as { code?: string })?.code;
      if (maybeCode === 'essay_stale_review') {
        setErr(t('rash_essay_stale_conflict', 'Esse boshqa hakam tomonidan yangilangan. So‘nggi holat qayta yuklandi.'));
        loadDetail();
      } else {
        setErr(e2 instanceof Error ? e2.message : 'Failed.');
      }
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
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h1>
            {submission.student} · {submission.topic ?? '—'}
          </h1>
          <p className="muted small">
            {t('score')}: {submission.total_score}/{submission.max_score} ·{' '}
            {submission.word_count} {t('essay_words')}
            {data.rubric_scale === 'rash' && ` · RASH 24-ballik rubrika (${data.rubric_policy_status || 'awaiting_official_verification'})`}
          </p>
        </div>
        {draftSavedAt && (
          <span className="muted small" role="status">
            {t('rash_autosaved_at', 'Qoralama saqlandi')}: {draftSavedAt}
          </span>
        )}
      </div>

      {hasDraftToRestore && (
        <div className="card" style={{ marginBottom: 12, padding: 10, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span className="small">{t('rash_essay_draft_found', 'Ushbu esse uchun lokal baholash qoralamasi topildi.')}</span>
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button" className="btn sm primary" onClick={restoreDraft}>
              {t('rash_draft_restore', 'Tiklash')}
            </button>
            <button
              type="button"
              className="btn sm secondary"
              onClick={() => {
                try {
                  localStorage.removeItem(draftStorageKey);
                } catch {
                  // ignore
                }
                setHasDraftToRestore(false);
              }}
            >
              {t('cancel', 'Bekor qilish')}
            </button>
          </div>
        </div>
      )}

      {data.rubric_scale === 'rash' && data.rubric_policy_status === 'awaiting_official_verification' && (
        <div className="card" style={{ marginBottom: 12, borderLeft: '4px solid var(--amber, #d97706)' }}>
          <p className="small">
            {t(
              'rash_rubric_verify_notice',
              'Eslatma: 24 ballik 12-mezonli RASH rubrikasi versiyalangan. Rasmiy UZBMB mezon tavsiflari ishlab chiqarishda tasdiqlanishi kerak.',
            )}
          </p>
        </div>
      )}

      {/* Side-by-side responsive studio: Essay + Annotations left, 12-Criterion Rubric right */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 440px), 1fr))',
          gap: 16,
          alignItems: 'start',
        }}
      >
        <div style={{ display: 'grid', gap: 12 }}>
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

          {/* Inline Annotations Composer */}
          <div className="card">
            <h3>{t('rash_inline_annotations', 'Matn ichidagi izohlar (Inline Annotations)')}</h3>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 8, marginTop: 8 }}>
              <input
                value={newQuote}
                onChange={(e) => setNewQuote(e.target.value)}
                placeholder={t('rash_ann_quote', 'Essedan iqtibos / jumla')}
              />
              <input
                value={newNote}
                onChange={(e) => setNewNote(e.target.value)}
                placeholder={t('rash_ann_comment', 'Ustoz izohi')}
              />
              <select value={newCriterion} onChange={(e) => setNewCriterion(e.target.value)}>
                <option value="">{t('rash_ann_any_criterion', 'Mezon (ixtiyoriy)')}</option>
                {activeIds.map((cid) => (
                  <option key={cid} value={cid}>#{cid} {data.criterion_names[String(cid)] ?? ''}</option>
                ))}
              </select>
              <select value={newKind} onChange={(e) => setNewKind(e.target.value as EssayInlineAnnotation['kind'])}>
                <option value="note">Note</option>
                <option value="grammar">Grammar</option>
                <option value="style">Style</option>
                <option value="structure">Structure</option>
                <option value="praise">Praise</option>
              </select>
              <button type="button" className="btn sm secondary" onClick={addAnnotation}>
                + {t('rash_add_annotation', 'Izoh qo‘shish')}
              </button>
            </div>
            {annotations.length > 0 && (
              <ul style={{ marginTop: 10, display: 'grid', gap: 6, paddingLeft: 18 }}>
                {annotations.map((ann, idx) => (
                  <li key={idx} className="small">
                    <strong>“{ann.quote}”</strong> — {ann.comment}
                    {ann.criterion_id ? ` (Mezon #${ann.criterion_id})` : ''} [{ann.kind || 'note'}]{' '}
                    <button
                      type="button"
                      className="btn sm ghost"
                      onClick={() => setAnnotations((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div>
          {saved !== null && (
            <p className="ok" style={{ marginBottom: 12 }}>
              {t('tr_review_saved')}: {saved}/{displayMax}
            </p>
          )}

          <form onSubmit={onSubmit}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <h2>
                {t('tr_your_score')} — {total.toFixed(1)}/{displayMax}
              </h2>
            </div>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>{t('th_criterion')}</th>
                    {data.rubric_scale !== 'rash' && <th>{t('tr_ai_score')}</th>}
                    <th>{t('tr_your_score')}</th>
                    <th>{t('rash_criterion_feedback', 'Mezon bo‘yicha izoh')}</th>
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
                        <td>
                          <input
                            value={criterionFeedback[String(cid)] ?? ''}
                            onChange={(e) =>
                              setCriterionFeedback((prev) => ({ ...prev, [String(cid)]: e.target.value }))
                            }
                            placeholder={t('rash_criterion_feedback_ph', 'Qisqa izoh...')}
                            style={{ minWidth: 140 }}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {data.rubric_scale === 'rash' && (
              <div className="card" style={{ marginTop: 14 }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
                  <label className="form">
                    <span>{t('rash_exceptional_decision', 'Istisno baholash qarori')}</span>
                    <select value={exceptionalDecision} onChange={(e) => setExceptionalDecision(e.target.value)}>
                      {EXCEPTIONAL_DECISIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {t(opt.labelKey, opt.fallback)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {exceptionalDecision && (
                    <label className="form">
                      <span>{t('rash_exceptional_reason', 'Istisno asosi (kamida 10 belgi)')}</span>
                      <input
                        required
                        minLength={10}
                        value={exceptionalReason}
                        onChange={(e) => setExceptionalReason(e.target.value)}
                      />
                    </label>
                  )}
                </div>
              </div>
            )}

            <div className="form" style={{ marginTop: 14 }}>
              <label htmlFor="tr-comments">{t('tr_comments')}</label>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                {FEEDBACK_TEMPLATES.map((tpl) => (
                  <button
                    key={tpl.key}
                    type="button"
                    className="btn sm secondary"
                    onClick={() => {
                      const text = t(tpl.key, tpl.fallback);
                      setComments((prev) => (prev.trim() ? `${prev.trim()}\n${text}` : text));
                    }}
                  >
                    + {t(tpl.key, tpl.fallback).slice(0, 28)}…
                  </button>
                ))}
              </div>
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
      </div>

      {data.reviewer_assessments && data.reviewer_assessments.length > 0 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h3>{t('rash_multi_reviewer_title', 'Tekshiruvchilar baholari (Ko‘p hakamli tekshiruv)')}</h3>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>{t('rash_reviewer', 'Tekshiruvchi')}</th>
                  <th>{t('score', 'Ball')}</th>
                  <th>{t('rash_exceptional_decision', 'Istisno')}</th>
                  <th>{t('rash_revision', 'Versiya')}</th>
                </tr>
              </thead>
              <tbody>
                {data.reviewer_assessments.map((ra) => (
                  <tr key={ra.id}>
                    <td>{ra.reviewer_name}</td>
                    <td>{ra.final_score}/{displayMax}</td>
                    <td>{ra.exceptional_decision || '—'}</td>
                    <td>v{ra.revision} · {new Date(ra.updated_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {data.grade_history && data.grade_history.length > 0 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h3>{t('rash_grade_history', 'Baholash audit tarixi')}</h3>
          <ul style={{ paddingLeft: 18, display: 'grid', gap: 4 }}>
            {data.grade_history.map((ev) => (
              <li key={ev.id} className="small muted">
                {new Date(ev.created_at).toLocaleString()} — <strong>{ev.action}</strong>: {ev.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
