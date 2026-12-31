import { useCallback, useEffect, useMemo, useState } from 'react';
import { Download, Search, X } from 'lucide-react';
import { Alert, Modal } from '../ui';
import { useLang } from '../../i18n/LangContext';
import { api, downloadPrivateFile } from '../../lib/api';
import {
  classifyDifficultyTone,
  classifyMatrixCell,
  formatDurationSeconds,
  getAnalyticsModePresentation,
  type CompletionState,
  type ExamItemStat,
  type ExamReportFull,
  type MatrixColumn,
} from '../../lib/analyticsPresentation';
import EssayReviewDrawer from './EssayReviewDrawer';
import IntegrityTrustBadge from '../IntegrityTrustBadge';

type ReviewQuestion = {
  question_id: number;
  number: number | string;
  text: string;
  state: string;
  answer: string;
  key: string;
  explanation: string;
  topic: string;
  awarded_points: string | null;
  maximum_points: string | null;
  teacher_feedback: string;
};

type Review = {
  attempt_id: number;
  student: string;
  subject?: string;
  is_english?: boolean;
  scoring_mode?: string;
  scoring_state?: string | null;
  percentage: number | null;
  raw_score?: number;
  max_score?: number;
  time_spent_seconds?: number | null;
  english_skills?: { band_score?: number | null; cefr_level?: string | null; section_scores?: Record<string, unknown> } | null;
  rash_assessment?: { score?: number | string | null; level?: string | null; scoring_state?: string | null } | null;
  counts: Record<'correct' | 'incorrect' | 'unanswered' | 'written', number> & { partial_multipart?: number };
  mistakes: ReviewQuestion[];
  questions: ReviewQuestion[];
  recent_attempts: { id: number; started_at: string; status: string; percentage: number | string }[];
};

const STATES: CompletionState[] = ['completed', 'pending_grading', 'expired', 'in_progress', 'not_started'];
const BASE = '/api/v1/teacher/studio/tests';

/** Analytics 3.0 Report: subject-aware summary, Student x Question matrix, item difficulty, drill-downs & exports. */
export default function ExamReport({ testId, groupId }: { testId: number; groupId: number | null }) {
  const { t } = useLang();
  const [data, setData] = useState<ExamReportFull | null>(null);
  const [error, setError] = useState('');
  const [exportError, setExportError] = useState('');
  const [exportBusy, setExportBusy] = useState<'csv' | 'xlsx' | 'pdf' | null>(null);
  const [review, setReview] = useState<{ attemptId: number; name: string } | null>(null);
  const [selectedQuestion, setSelectedQuestion] = useState<MatrixColumn | null>(null);
  const [drawerEssayId, setDrawerEssayId] = useState<number | null>(null);
  const [matrixSearch, setMatrixSearch] = useState('');
  const [matrixTopic, setMatrixTopic] = useState('');
  const [supportOnly, setSupportOnly] = useState(false);

  const query = groupId ? `group=${groupId}` : '';

  const loadReport = useCallback(() => {
    setError('');
    return api<ExamReportFull>(`${BASE}/${testId}/report/${query ? `?${query}` : ''}`)
      .then((r) => setData(r))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : t('error')));
  }, [testId, query, t]);

  useEffect(() => {
    let live = true;
    api<ExamReportFull>(`${BASE}/${testId}/report/${query ? `?${query}` : ''}`)
      .then((r) => { if (live) setData(r); })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : t('error')); });
    return () => { live = false; };
  }, [testId, query, t]);

  const download = async (type: 'csv' | 'xlsx' | 'pdf', attemptId?: number) => {
    setExportError('');
    setExportBusy(type);
    const params = new URLSearchParams({ type });
    if (groupId) params.set('group', String(groupId));
    if (attemptId) params.set('attempt', String(attemptId));
    const name = attemptId ? `test-${testId}-attempt-${attemptId}.${type}` : `test-${testId}-report.${type}`;
    try {
      await downloadPrivateFile(`${BASE}/${testId}/report/export/?${params}`, name);
    } catch (e: unknown) {
      setExportError(e instanceof Error ? e.message : t('error'));
    } finally {
      setExportBusy(null);
    }
  };

  const modeMeta = useMemo(
    () => (data ? getAnalyticsModePresentation(data) : null),
    [data],
  );

  const matrixColumns = useMemo(() => {
    const cols = data?.student_question_matrix?.columns ?? [];
    if (!matrixTopic) return cols;
    return cols.filter((c) => c.topic === matrixTopic);
  }, [data, matrixTopic]);

  const matrixTopics = useMemo(() => {
    const cols = data?.student_question_matrix?.columns ?? [];
    return [...new Set(cols.map((c) => c.topic).filter(Boolean))];
  }, [data]);

  const supportIds = useMemo(
    () => new Set((data?.students_needing_support ?? []).map((s) => s.student_id)),
    [data],
  );

  const matrixRows = useMemo(() => {
    const rows = data?.student_question_matrix?.rows ?? [];
    const q = matrixSearch.trim().toLowerCase();
    return rows.filter((row) => {
      if (supportOnly && !supportIds.has(row.student_id) && row.accuracy >= 60) return false;
      if (q && !row.student.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, matrixSearch, supportIds, supportOnly]);

  const itemByNumber = useMemo(() => {
    const map = new Map<string, ExamItemStat>();
    for (const item of data?.items ?? []) {
      map.set(String(item.number), item);
    }
    return map;
  }, [data]);

  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!data || !modeMeta) return <p className="muted small" role="status">{t('loading')}</p>;

  const pillToneClass =
    modeMeta.tone === 'gold'
      ? 'st-pill--gold'
      : modeMeta.tone === 'indigo'
        ? 'st-pill--indigo'
        : modeMeta.tone === 'violet'
          ? 'st-pill--violet'
          : modeMeta.tone === 'amber'
            ? 'st-pill--amber'
            : '';

  return (
    <div className="st-analytics3">
      {/* Scoring Mode & Honesty / English Isolation Banner */}
      <section className="st-card exr-section" style={{ padding: 18 }}>
        <header className="exr-head" style={{ gap: 12 }}>
          <div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 6 }}>
              <span className="st-pill st-pill--indigo">
                {t(`studio_subject_${data.subject}`, data.subject)}
              </span>
              <span className={`st-pill ${pillToneClass}`}>
                {t(modeMeta.badgeKey)}
              </span>
            </div>
            <p className="muted small" style={{ margin: 0 }}>
              {t(modeMeta.disclaimerKey)}
            </p>
          </div>
          <span className="exr-exports" role="group" aria-label={t('exr_export', 'Download report')}>
            {(['csv', 'xlsx', 'pdf'] as const).map((type) => (
              <button
                key={type}
                type="button"
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                disabled={exportBusy !== null}
                onClick={() => void download(type)}
              >
                <Download size={13} aria-hidden="true" />{' '}
                {exportBusy === type ? '…' : type.toUpperCase()}
              </button>
            ))}
          </span>
        </header>

        {exportError && (
          <div className="studio-alert is-bad" role="alert" style={{ marginTop: 10 }}>
            {exportError}
          </div>
        )}

        {/* English Isolated Summary (NO Rasch indicators!) */}
        {modeMeta.isEnglish && data.english_summary && (
          <div className="st-an3-summary-grid" style={{ marginTop: 14 }}>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_english_band', 'O‘rtacha IELTS Band')}</span>
              <div style={{ fontSize: '1.35rem', fontWeight: 900 }}>
                {data.english_summary.average_band_score ?? '—'}
              </div>
              <span className="small muted">
                {data.english_summary.scored_count} {t('an_talaba_full')}
              </span>
            </div>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_cefr_dist', 'CEFR darajalari')}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                {Object.keys(data.english_summary.cefr_distribution).length === 0 ? (
                  <span className="muted small">—</span>
                ) : (
                  Object.entries(data.english_summary.cefr_distribution).map(([lvl, cnt]) => (
                    <span key={lvl} className="st-pill st-pill--indigo">
                      {lvl}: {cnt}
                    </span>
                  ))
                )}
              </div>
            </div>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_skill_averages', 'Bo‘limlar o‘rtachasi')}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                {Object.keys(data.english_summary.skill_averages).length === 0 ? (
                  <span className="muted small">—</span>
                ) : (
                  Object.entries(data.english_summary.skill_averages).map(([skill, val]) => (
                    <span key={skill} className="st-pill st-pill--emerald">
                      {skill}: {val}
                    </span>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* Non-English RASH Summary */}
        {!modeMeta.isEnglish && data.rash_summary && (
          <div className="st-an3-summary-grid" style={{ marginTop: 14 }}>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_avg_calibrated', 'Kalibrlangan ball')}</span>
              <div style={{ fontSize: '1.35rem', fontWeight: 900 }}>
                {data.rash_summary.average_calibrated_score ?? '—'}
              </div>
              <span className="small muted">
                {data.rash_summary.official_count > 0
                  ? `${t('scoring_state_official_equivalent')}: ${data.rash_summary.official_count}`
                  : t('an3_not_official_uzbmb', 'Rasmiy UZBMB emas (Mock / Kalibrlash)')}
              </span>
            </div>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_avg_raw', 'O‘rtacha xom ball')}</span>
              <div style={{ fontSize: '1.35rem', fontWeight: 900 }}>
                {data.rash_summary.average_raw_score ?? '—'}
              </div>
              <span className="small muted">
                {t('an3_completion_rate', 'Yakunlash')}: {data.rash_summary.completion_rate}%
              </span>
            </div>
            <div className="st-card" style={{ padding: 12 }}>
              <span className="small muted">{t('an3_grade_bands', 'Darajalar taqsimoti')}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                {Object.entries(data.rash_summary.grade_distribution).map(([band, count]) => (
                  <span key={band} className="st-pill">
                    {band}: {count}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Completion + Time Metrics */}
      <section className="st-card exr-section" aria-labelledby="exr-completion">
        <header className="exr-head">
          <h2 id="exr-completion">{t('exr_completion', 'Completion')}</h2>
          <span className="st-pill">
            {t('an3_avg_time', 'O‘rtacha vaqt')}: {formatDurationSeconds(data.average_time_seconds)}
          </span>
        </header>
        <div className="exr-counts">
          {STATES.map((s) => (
            <span key={s} className={`exr-count is-${s}`}>
              <b>{data.completion.counts[s] ?? 0}</b> {t(`exr_state_${s}`, s)}
            </span>
          ))}
        </div>

        {/* Pending grading quick queue */}
        {data.pending_grading_queue && data.pending_grading_queue.length > 0 && (
          <div className="st-card" style={{ padding: 12, margin: '12px 0' }}>
            <strong>{t('an3_pending_queue', 'Yozma javob tekshiruvi kutilayotganlar')} ({data.pending_grading_queue.length})</strong>
            <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>
              {data.pending_grading_queue.map((pq) => (
                <div key={pq.attempt_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span className="small">
                    <strong>{pq.student}</strong> · {pq.submitted_at ? pq.submitted_at.slice(0, 16).replace('T', ' ') : '—'}
                  </span>
                  <div style={{ display: 'flex', gap: 6 }}>
                    {pq.essay_submission_ids[0] && (
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                        onClick={() => setDrawerEssayId(pq.essay_submission_ids[0])}
                      >
                        {t('studio_quick_review')}
                      </button>
                    )}
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      onClick={() => setReview({ attemptId: pq.attempt_id, name: pq.student })}
                    >
                      {t('exr_review')}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {data.completion.students.length === 0 ? (
          <p className="muted small">{t('exr_no_students', 'No assigned students yet.')}</p>
        ) : (
          <ul className="exr-students">
            {data.completion.students.map((s) => (
              <li key={s.student_id}>
                <span className="exr-students__name">{s.student}</span>
                <span className={`pt-status is-${s.state === 'completed' ? 'published' : s.state === 'not_started' ? 'archived' : 'draft'}`}>
                  {t(`exr_state_${s.state}`, s.state)}
                </span>
                <span className="exr-students__pct">
                  {s.percentage !== null ? `${Math.round(s.percentage)}%` : '—'}
                </span>
                {modeMeta.isEnglish && s.english_skills?.cefr_level && (
                  <span className="st-pill st-pill--indigo">
                    {s.english_skills.cefr_level}
                    {s.english_skills.band_score != null ? ` (${s.english_skills.band_score})` : ''}
                  </span>
                )}
                {!modeMeta.isEnglish && s.rash?.calibrated_score && (
                  <span className="st-pill st-pill--amber">
                    {s.rash.calibrated_score} ({s.rash.level || '—'})
                  </span>
                )}
                {s.attempt_id && s.integrity_score != null && (
                  <IntegrityTrustBadge data={s} compact />
                )}
                <span className="muted small">{formatDurationSeconds(s.time_spent_seconds)}</span>
                {s.attempt_id && s.state !== 'in_progress' && (
                  <span className="exr-students__actions">
                    <button
                      type="button"
                      className="btn sm ghost"
                      onClick={() => setReview({ attemptId: s.attempt_id as number, name: s.student })}
                    >
                      {t('exr_review', 'Review answers')}
                    </button>
                    <button
                      type="button"
                      className="btn sm ghost"
                      disabled={exportBusy !== null}
                      onClick={() => void download('pdf', s.attempt_id as number)}
                    >
                      PDF
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Interactive Student x Question Matrix (All 5 subjects) */}
      {data.student_question_matrix && data.student_question_matrix.rows.length > 0 && (
        <section className="st-card exr-section" aria-labelledby="an3-matrix-title">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
            <div>
              <h2 id="an3-matrix-title" style={{ margin: 0 }}>
                {t('an3_matrix_title', 'O‘quvchi × Savol Matritsasi')}
              </h2>
              <p className="muted small" style={{ margin: '4px 0 0' }}>
                {t('an3_matrix_hint', 'Batafsil tahlil uchun savol ustuniga (#N) yoki o‘quvchi qatoriga bosing.')}
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <div style={{ position: 'relative' }}>
                <Search size={14} style={{ position: 'absolute', left: 8, top: '50%', transform: 'translateY(-50%)', color: 'var(--st-text-muted)' }} aria-hidden="true" />
                <input
                  type="search"
                  value={matrixSearch}
                  onChange={(e) => setMatrixSearch(e.target.value)}
                  placeholder={t('an3_search_student', 'O‘quvchini qidirish...')}
                  style={{ paddingLeft: 28, height: 32, borderRadius: 8 }}
                />
              </div>
              {matrixTopics.length > 0 && (
                <select value={matrixTopic} onChange={(e) => setMatrixTopic(e.target.value)} style={{ height: 32, borderRadius: 8 }}>
                  <option value="">{t('rash_all_topics', 'Barcha mavzular')}</option>
                  {matrixTopics.map((tp) => (
                    <option key={tp} value={tp}>{tp}</option>
                  ))}
                </select>
              )}
              {(data.students_needing_support?.length ?? 0) > 0 && (
                <button
                  type="button"
                  className={`st-chip ${supportOnly ? 'is-active' : ''}`}
                  onClick={() => setSupportOnly((v) => !v)}
                >
                  {t('an3_support_filter', 'Yordam kerak (<60%)')} ({data.students_needing_support?.length})
                </button>
              )}
            </div>
          </div>

          <div className="st-matrix-legend">
            <span className="st-mx-dot is-correct">✓ {t('exr_correct', 'To‘g‘ri')}</span>
            <span className="st-mx-dot is-partial">◐ {t('exr_partial', 'Qisman')}</span>
            <span className="st-mx-dot is-incorrect">✗ {t('exr_incorrect', 'Xato')}</span>
            <span className="st-mx-dot is-unanswered">· {t('exr_unanswered', 'Bo‘sh')}</span>
          </div>

          <div className="st-matrix-scroll">
            <table className="st-matrix-table">
              <thead>
                <tr>
                  <th className="st-matrix-sticky">{t('th_student')}</th>
                  <th>%</th>
                  {matrixColumns.map((col) => {
                    const itemStat = itemByNumber.get(col.number);
                    const diffTone = classifyDifficultyTone(itemStat?.difficulty_p, itemStat?.difficulty_label);
                    return (
                      <th key={col.number}>
                        <button
                          type="button"
                          className={`st-matrix-colbtn is-${diffTone}`}
                          onClick={() => setSelectedQuestion(col)}
                          title={col.topic || `#${col.number}`}
                        >
                          <span>#{col.number}</span>
                          {itemStat?.difficulty_p != null && (
                            <small>p={itemStat.difficulty_p.toFixed(2)}</small>
                          )}
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {matrixRows.map((row) => (
                  <tr key={row.attempt_id}>
                    <th className="st-matrix-sticky">
                      <button
                        type="button"
                        className="st-matrix-studentbtn"
                        onClick={() => setReview({ attemptId: row.attempt_id, name: row.student })}
                      >
                        <span>{row.student}</span>
                        <small className="muted">
                          {row.correct}/{row.total} · {formatDurationSeconds(row.time_spent_seconds)}
                        </small>
                      </button>
                    </th>
                    <td>
                      <strong className={row.accuracy < 60 ? 'is-low' : 'is-ok'}>
                        {Math.round(row.accuracy)}%
                      </strong>
                    </td>
                    {matrixColumns.map((col) => {
                      const cell = classifyMatrixCell(row.cells[col.number]);
                      return (
                        <td key={col.number}>
                          <button
                            type="button"
                            className={`st-matrix-cell ${cell.toneClass}`}
                            onClick={() => setReview({ attemptId: row.attempt_id, name: row.student })}
                            aria-label={`${row.student} #${col.number}: ${cell.state}`}
                          >
                            {cell.symbol}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Question-level Drill-down Panel */}
          {selectedQuestion && (() => {
            const stat = itemByNumber.get(selectedQuestion.number);
            const optionBlock = data.options.find((o) => String(o.number) === selectedQuestion.number);
            const diffTone = classifyDifficultyTone(stat?.difficulty_p, stat?.difficulty_label);
            return (
              <div className="st-card st-an3-drill" style={{ marginTop: 14, padding: 14 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                    <strong>#{selectedQuestion.number}</strong>
                    {selectedQuestion.topic && <span className="st-pill">{selectedQuestion.topic}</span>}
                    {stat?.difficulty_label && (
                      <span className={`st-pill st-pill--${diffTone === 'hard' ? 'amber' : diffTone === 'easy' ? 'emerald' : 'indigo'}`}>
                        {t(`an3_diff_${stat.difficulty_label}`, stat.difficulty_label)}
                        {stat.difficulty_p != null ? ` (p=${stat.difficulty_p.toFixed(2)})` : ''}
                      </span>
                    )}
                    {!modeMeta.isEnglish && stat?.difficulty_logit !== undefined && (
                      <span className="st-pill st-pill--violet">
                        Logit: {stat.difficulty_logit.toFixed(2)}
                      </span>
                    )}
                  </div>
                  <button type="button" className="btn sm ghost" onClick={() => setSelectedQuestion(null)} aria-label={t('close')}>
                    <X size={15} />
                  </button>
                </div>
                {stat?.text && <p style={{ marginTop: 8, marginBottom: 8 }}>{stat.text}</p>}
                {optionBlock && (
                  <div className="exr-option">
                    {optionBlock.options.map((o) => {
                      const pct = optionBlock.total ? Math.round((o.count / optionBlock.total) * 100) : 0;
                      return (
                        <div key={o.letter} className={`exr-bar${o.is_correct ? ' is-key' : ''}`}>
                          <span className="exr-bar__label">{o.letter}{o.is_correct ? ' ✓' : ''}</span>
                          <span className="lp-bar" aria-hidden="true">
                            <span className={o.is_correct ? '' : 'is-weak'} style={{ width: `${pct}%` }} />
                          </span>
                          <span className="small">{o.count} ({pct}%)</span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })()}
        </section>
      )}

      {/* Most Missed Questions with difficulty & topic */}
      {data.most_missed.some((m) => m.missed > 0) && (
        <section className="st-card exr-section" aria-labelledby="exr-missed">
          <h2 id="exr-missed">{t('exr_most_missed', 'Most frequently missed')}</h2>
          <ol className="exr-missed">
            {data.most_missed.filter((m) => m.missed > 0).map((m) => {
              const stat = itemByNumber.get(String(m.number));
              return (
                <li key={m.question_id}>
                  <b>#{m.number}</b> {m.text}
                  {m.topic && <span className="st-pill" style={{ marginInlineStart: 6 }}>{m.topic}</span>}
                  {stat?.difficulty_label && (
                    <span className="muted small" style={{ marginInlineStart: 6 }}>
                      [{t(`an3_diff_${stat.difficulty_label}`, stat.difficulty_label)}]
                    </span>
                  )}
                  <span className="muted small">
                    {' '}· {t('exr_missed_by', 'missed by {n} of {total}').replace('{n}', String(m.missed)).replace('{total}', String(m.total))}
                  </span>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      {/* Option Distribution */}
      {data.options.some((q) => q.total > 0) && (
        <section className="st-card exr-section" aria-labelledby="exr-options">
          <h2 id="exr-options">{t('exr_options', 'Answer choices')}</h2>
          <div className="exr-options">
            {data.options.map((q) => (
              <div key={q.question_id} className="exr-option">
                <p className="small"><b>#{q.number}</b> {q.text}</p>
                {q.options.map((o) => {
                  const pct = q.total ? Math.round((o.count / q.total) * 100) : 0;
                  return (
                    <div key={o.letter} className={`exr-bar${o.is_correct ? ' is-key' : ''}`}>
                      <span className="exr-bar__label">{o.letter}{o.is_correct ? ' ✓' : ''}</span>
                      <span className="lp-bar" aria-hidden="true">
                        <span className={o.is_correct ? '' : 'is-weak'} style={{ width: `${pct}%` }} />
                      </span>
                      <span className="small">{o.count}</span>
                    </div>
                  );
                })}
                {q.blank > 0 && (
                  <p className="muted small">{t('exr_blank', 'Unanswered: {n}').replace('{n}', String(q.blank))}</p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {review && (
        <StudentReview
          key={review.attemptId}
          testId={testId}
          groupId={groupId}
          attemptId={review.attemptId}
          name={review.name}
          onClose={() => setReview(null)}
        />
      )}

      {drawerEssayId !== null && (
        <EssayReviewDrawer
          submissionId={drawerEssayId}
          onClose={() => setDrawerEssayId(null)}
          onSaved={() => { void loadReport(); }}
        />
      )}
    </div>
  );
}

function StudentReview({ testId, groupId, attemptId, name, onClose }: {
  testId: number; groupId: number | null; attemptId: number; name: string; onClose: () => void;
}) {
  const { t } = useLang();
  const [data, setData] = useState<Review>();
  const [error, setError] = useState('');
  const [activeAttempt, setActiveAttempt] = useState(attemptId);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let active = true;
    const scope = groupId ? `?group=${groupId}` : '';
    api<Review>(`${BASE}/${testId}/report/students/${activeAttempt}/${scope}`)
      .then((payload) => { if (active) setData(payload); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : t('error')); });
    return () => { active = false; };
  }, [testId, groupId, activeAttempt, t]);

  const pendingAttempt = data?.attempt_id !== activeAttempt;
  const questions = data ? (showAll ? data.questions : data.mistakes) : [];
  const isEnglish = Boolean(data?.is_english || String(data?.subject || '').toLowerCase() === 'english');

  return (
    <Modal
      open
      title={t('exr_review', 'Review answers')}
      subtitle={name}
      onClose={onClose}
      maxWidth={760}
      footer={<button type="button" className="btn secondary" onClick={onClose}>{t('close', 'Close')}</button>}
    >
      {error && <Alert tone="danger">{error}</Alert>}
      {pendingAttempt && !error && <p role="status">{t('loading')}</p>}
      {data && (
        <>
          {(data.recent_attempts?.length ?? 0) > 1 && (
            <label className="studio-field">
              {t('exr_recent_attempts')}
              <select
                value={activeAttempt}
                onChange={(event) => {
                  setActiveAttempt(Number(event.currentTarget.value));
                  setError('');
                }}
              >
                {data.recent_attempts.map((attempt) => (
                  <option key={attempt.id} value={attempt.id}>
                    {new Date(attempt.started_at).toLocaleString()} · #{attempt.id}
                  </option>
                ))}
              </select>
            </label>
          )}
          {!pendingAttempt && (
            <>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
                {isEnglish && data.english_skills?.cefr_level && (
                  <span className="st-pill st-pill--indigo">
                    CEFR: {data.english_skills.cefr_level}
                    {data.english_skills.band_score != null ? ` · Band ${data.english_skills.band_score}` : ''}
                  </span>
                )}
                {!isEnglish && data.rash_assessment?.score != null && (
                  <span className="st-pill st-pill--amber">
                    {data.rash_assessment.score} ({data.rash_assessment.level || '—'})
                  </span>
                )}
                {data.time_spent_seconds != null && (
                  <span className="st-pill">
                    {formatDurationSeconds(data.time_spent_seconds)}
                  </span>
                )}
              </div>
              <dl className="pt-preview">
                <dt>{t('exr_correct', 'Correct')}</dt><dd>{data.counts.correct}</dd>
                <dt>{t('exr_incorrect', 'Incorrect')}</dt><dd>{data.counts.incorrect}</dd>
                <dt>{t('exr_unanswered', 'Unanswered')}</dt><dd>{data.counts.unanswered}</dd>
                {(data.counts.partial_multipart ?? 0) > 0 && (
                  <>
                    <dt>{t('exr_partial')}</dt><dd>{data.counts.partial_multipart}</dd>
                  </>
                )}
                {data.counts.written > 0 && (
                  <>
                    <dt>{t('exr_written', 'Written responses')}</dt><dd>{data.counts.written}</dd>
                  </>
                )}
              </dl>
              <label className="rc-check">
                <input type="checkbox" checked={showAll} onChange={(event) => setShowAll(event.currentTarget.checked)} />
                {t('exr_show_all_questions')}
              </label>
              {questions.length === 0 ? (
                <p className="muted">{t('exr_no_mistakes', 'No incorrect or unanswered questions.')}</p>
              ) : (
                <ul className="exr-mistakes">
                  {questions.map((question) => (
                    <li key={question.question_id} className={`is-${question.state}`}>
                      <p><b>#{question.number}</b> {question.text}</p>
                      <p className="small">{t('exr_student_answer', 'Student answer')}: {question.answer || '—'}</p>
                      {question.key && <p className="small">{t('exr_key', 'Correct answer')}: <b>{question.key}</b></p>}
                      {question.awarded_points != null && (
                        <p className="small">{t('exr_awarded_points')} {question.awarded_points}/{question.maximum_points}</p>
                      )}
                      {question.teacher_feedback && <p className="small">{question.teacher_feedback}</p>}
                      {question.explanation && <p className="small muted">{question.explanation}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </Modal>
  );
}
