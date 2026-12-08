import { useEffect, useMemo, useRef, useState } from 'react';
import { CheckCheck, ExternalLink, Save, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useLang } from '../../i18n/LangContext';
import { TeacherEssays, type TeacherEssayDetail } from '../../lib/api';
import InlineEssayHighlighter from '../InlineEssayHighlighter';

const DEFAULT_CRITERIA = Array.from({ length: 12 }, (_, i) => i + 1);

const steps = (max: number, isIelts = false) => {
  const out: number[] = [];
  const cap = isIelts ? 9 : max;
  for (let v = 0; v <= cap + 1e-9; v += 0.5) out.push(Number(v.toFixed(1)));
  return out;
};

interface Props {
  submissionId: number;
  onClose: () => void;
  onSaved?: (finalScore: number) => void;
}

/**
 * Side-by-side 2-click essay grading drawer:
 * Left pane: student submission + highlights + reason + teacher notes.
 * Right pane: AI preliminary criteria scores vs 1-tap teacher score override + Approve/Finalize.
 */
export default function EssayReviewDrawer(props: Props) {
  const { lang } = useLang();
  return <EssayReviewDrawerBody key={`${props.submissionId}:${lang}`} {...props} />;
}

function EssayReviewDrawerBody({ submissionId, onClose, onSaved }: Props) {
  const { t } = useLang();
  const [data, setData] = useState<TeacherEssayDetail | null>(null);
  const [scores, setScores] = useState<Record<number, number>>({});
  const [comments, setComments] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const criterionIds = useMemo(() => {
    const keys = Object.keys(data?.criterion_names || {})
      .map(Number)
      .filter((n) => Number.isFinite(n))
      .sort((a, b) => a - b);
    return keys.length > 0 ? keys : DEFAULT_CRITERIA;
  }, [data]);

  useEffect(() => {
    let cancelled = false;
    TeacherEssays.detail(submissionId)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        const ids = Object.keys(d.criterion_names || {})
          .map(Number)
          .filter((n) => Number.isFinite(n))
          .sort((a, b) => a - b);
        const activeIds = ids.length > 0 ? ids : DEFAULT_CRITERIA;
        const preset: Record<number, number> = {};
        const source = d.existing_review?.criteria_scores;
        for (const cid of activeIds) {
          const fromReview = source?.[String(cid)];
          const ai = d.ai_criteria.find((c) => c.criterion_id === cid)?.score;
          if (d.rubric_scale !== 'rash' || fromReview != null) {
            preset[cid] = Number(fromReview ?? ai ?? 0);
          }
        }
        setScores(preset);
        setComments(d.existing_review?.teacher_comments ?? '');
      })
      .catch((e) => !cancelled && setErr(e instanceof Error ? e.message : t('err_retry_js')));
    return () => {
      cancelled = true;
    };
  }, [submissionId, t]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    panelRef.current?.focus();
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const isIelts = data?.rubric_scale === 'ielts';
  const isEnglishScale = data?.rubric_scale === 'ielts' || data?.rubric_scale === 'multilevel';
  const maxOf = (cid: number) => (isIelts ? 9 : (data?.criterion_max?.[String(cid)] ?? 2));
  const aiOf = (cid: number) => data?.ai_criteria.find((c) => c.criterion_id === cid);

  const total = useMemo(() => {
    const sum = criterionIds.reduce((a, cid) => a + (scores[cid] ?? 0), 0);
    if (isIelts && criterionIds.length > 0) {
      return Math.round((sum / criterionIds.length) * 2) / 2;
    }
    return sum;
  }, [criterionIds, isIelts, scores]);

  const maxTotal = useMemo(() => {
    if (isIelts) return data?.display_max ?? 9;
    return data?.display_max ?? criterionIds.reduce((a, cid) => a + (data?.criterion_max?.[String(cid)] ?? 2), 0);
  }, [criterionIds, data, isIelts]);

  const overridden = criterionIds.filter((cid) => {
    const ai = aiOf(cid);
    return ai && Number(ai.score) !== scores[cid];
  }).length;

  const submit = async (approveAi: boolean) => {
    if (!data) return;
    const payload: Record<number, number> = {};
    for (const cid of criterionIds) {
      const ai = aiOf(cid);
      payload[cid] = approveAi && ai ? Number(ai.score) : (scores[cid] ?? 0);
    }
    setBusy(true);
    setErr(null);
    try {
      const r = await TeacherEssays.submitReview(submissionId, {
        criteria_scores: payload,
        teacher_comments: comments,
        expected_revision: data.review_revision,
      });
      if (approveAi) setScores(payload);
      setSaved(r.final_score);
      setData((current) => (current ? { ...current, review_revision: r.review_revision } : current));
      onSaved?.(r.final_score);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="studio-drawer" role="presentation" onClick={onClose}>
      <div
        ref={panelRef}
        className="studio-drawer__panel st-essay-drawer__panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="essay-drawer-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
      >
        <header className="studio-drawer__head">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <h2 id="essay-drawer-title" style={{ margin: 0 }}>
                {data ? data.submission.student : t('loading')}
              </h2>
              {data?.rubric_scale && (
                <span className={`st-pill ${isEnglishScale ? 'st-pill--indigo' : 'st-pill--gold'}`}>
                  {data.rubric_scale === 'ielts'
                    ? t('essay_scale_ielts', 'IELTS Writing (0–9)')
                    : data.rubric_scale === 'multilevel'
                      ? t('essay_scale_multilevel', 'CEFR Multilevel')
                      : data.rubric_scale === 'rash'
                        ? t('essay_scale_bmb', 'Milliy Sertifikat')
                        : t('essay_scale_bmb', 'BMB / Milliy Sertifikat')}
                </span>
              )}
            </div>
            {data && (
              <p className="muted small" style={{ marginTop: 4 }}>
                {data.submission.topic ?? '—'} · {data.submission.word_count} {t('essay_words')}
              </p>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {data && (
              <Link to={`/teacher/essays/${submissionId}/review`} className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                <ExternalLink size={14} aria-hidden="true" /> {t('tr_open_review', 'To‘liq rejim')}
              </Link>
            )}
            <button type="button" className="studio-icon" onClick={onClose} aria-label={t('close')}>
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        </header>

        {!data && !err && <div className="studio-skeleton" role="status" aria-label={t('loading')} />}
        {err && (
          <p className="studio-err-text" role="alert">
            {err}
          </p>
        )}

        {data && (
          <div className="studio-drawer__body st-essay-drawer__split">
            {/* Left column: student text + summary + teacher feedback */}
            <div className="st-essay-drawer__left">
              {data.submission.teacher_review_requested && data.submission.teacher_review_reason && (
                <p className="studio-alert is-warn">
                  {t('studio_essay_student_asks')}: {data.submission.teacher_review_reason}
                </p>
              )}

              <div className="st-card" style={{ padding: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <strong>{t('tr_essay_text')}</strong>
                  <span className="st-pill st-pill--indigo">
                    {data.submission.word_count} {t('essay_words')}
                  </span>
                </div>
                <InlineEssayHighlighter
                  essayText={data.submission.essay_text}
                  readOnly={true}
                  title={t('td_essay_highlight_title', 'O‘quvchi essesi')}
                />
              </div>

              {data.submission.summary && (
                <div className="st-card" style={{ padding: 12 }}>
                  <strong className="small">{t('td_ai_summary', 'AI umumiy xulosasi')}</strong>
                  <p className="muted small" style={{ marginTop: 4, marginBottom: 0 }}>{data.submission.summary}</p>
                </div>
              )}

              <label className="studio-field">
                <span>{t('tr_comments')}</span>
                <textarea
                  rows={4}
                  value={comments}
                  placeholder={t('td_teacher_comment_ph', 'O‘quvchi uchun yakuniy izoh yoki tavsiya...')}
                  onChange={(e) => setComments(e.target.value)}
                />
              </label>

              {saved !== null && (
                <p className="studio-alert is-ok" role="status">
                  {t('tr_review_saved')}: {saved}/{maxTotal}
                </p>
              )}
            </div>

            {/* Right column: Side-by-side AI preliminary criteria + Teacher quick score overrides */}
            <div className="st-essay-drawer__right">
              <div className="studio-crit__total st-card" style={{ padding: '12px 14px' }}>
                <div>
                  <div className="small muted">{t('tr_your_score')}</div>
                  <strong style={{ fontSize: '1.2rem' }}>
                    {total.toFixed(1)} / {maxTotal}
                  </strong>
                </div>
                {data.rubric_scale !== 'rash' && (
                  <div style={{ textAlign: 'right' }}>
                    <div className="small muted">{t('tr_ai_score')}</div>
                    <strong className="st-pill st-pill--amber">
                      {data.submission.total_score}/{data.submission.max_score}
                    </strong>
                    {overridden > 0 && (
                      <div className="small muted" style={{ marginTop: 4 }}>
                        {t('studio_essay_overridden').replace('{n}', String(overridden))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              <ol className="studio-crit">
                {criterionIds.map((cid) => {
                  const ai = aiOf(cid);
                  const max = maxOf(cid);
                  const changed = ai && Number(ai.score) !== scores[cid];
                  return (
                    <li key={cid} className={changed ? 'is-changed' : ''}>
                      <div className="studio-crit__name" style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <span>
                          <b>{cid}.</b> {data.criterion_names[String(cid)] ?? ai?.name ?? '—'}
                        </span>
                        {data.rubric_scale !== 'rash' && (
                          <span className="st-pill st-pill--amber">
                            AI: {ai ? ai.score : '—'}/{max}
                          </span>
                        )}
                      </div>
                      {ai?.reason && <p className="studio-crit__reason">{ai.reason}</p>}
                      <div className="studio-seg" role="radiogroup" aria-label={`${t('tr_your_score')} ${cid}`}>
                        {steps(max, isIelts).map((v) => (
                          <button
                            key={v}
                            type="button"
                            role="radio"
                            aria-checked={scores[cid] === v}
                            className={scores[cid] === v ? 'is-on' : ''}
                            onClick={() => setScores((s) => ({ ...s, [cid]: v }))}
                          >
                            {v}
                          </button>
                        ))}
                      </div>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        )}

        {data && (
          <footer className="studio-drawer__foot">
            {data.rubric_scale !== 'rash' && (
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral"
                disabled={busy || data.ai_criteria.length === 0}
                onClick={() => void submit(true)}
              >
                <CheckCheck size={16} aria-hidden="true" /> {t('studio_essay_approve_ai')}
              </button>
            )}
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald"
              disabled={busy || (data.rubric_scale === 'rash' && criterionIds.some((cid) => scores[cid] == null))}
              onClick={() => void submit(false)}
            >
              <Save size={16} aria-hidden="true" /> {busy ? t('studio_saving') : t('tr_save_review')}
            </button>
          </footer>
        )}
      </div>
    </div>
  );
}
