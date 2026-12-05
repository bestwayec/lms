import { useEffect, useState } from 'react';
import { Alert, Modal } from '../ui';
import { useLang } from '../../i18n/LangContext';
import { api, downloadPrivateFile } from '../../lib/api';

type State = 'completed' | 'pending_grading' | 'expired' | 'in_progress' | 'not_started';
type Report = {
  completion: {
    counts: Record<State, number>;
    total: number;
    students: { student_id: number; student: string; state: State; attempt_id: number | null; percentage: number | null }[];
  };
  options: { question_id: number; number: number; text: string; blank: number; total: number;
    options: { letter: string; text: string; is_correct: boolean; count: number }[] }[];
  most_missed: { question_id: number; number: number; text: string; missed: number; total: number; topic: string }[];
};
type ReviewQuestion = {
  question_id: number; number: number | string; text: string; state: string;
  answer: string; key: string; explanation: string; topic: string;
  awarded_points: string | null; maximum_points: string | null; teacher_feedback: string;
};
type Review = {
  attempt_id: number; student: string; percentage: number | null;
  counts: Record<'correct' | 'incorrect' | 'unanswered' | 'written', number> & { partial_multipart?: number };
  mistakes: ReviewQuestion[];
  questions: ReviewQuestion[];
  recent_attempts: { id: number; started_at: string; status: string; percentage: number | string }[];
};

const STATES: State[] = ['completed', 'pending_grading', 'expired', 'in_progress', 'not_started'];
const BASE = '/api/v1/teacher/studio/tests';

/** Completion, option distribution, most-missed questions, per-student drill-down and exports. */
export default function ExamReport({ testId, groupId }: { testId: number; groupId: number | null }) {
  const { t } = useLang();
  const [data, setData] = useState<Report>();
  const [error, setError] = useState('');
  const [review, setReview] = useState<{ attemptId: number; name: string } | null>(null);
  const query = groupId ? `group=${groupId}` : '';

  useEffect(() => {
    let live = true;
    api<Report>(`${BASE}/${testId}/report/${query ? `?${query}` : ''}`)
      .then((r) => { if (live) setData(r); })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : t('error')); });
    return () => { live = false; };
  }, [testId, query, t]);

  const download = (type: 'csv' | 'xlsx' | 'pdf', attemptId?: number) => {
    const params = new URLSearchParams({ type });
    if (groupId) params.set('group', String(groupId));
    if (attemptId) params.set('attempt', String(attemptId));
    const name = attemptId ? `test-${testId}-attempt-${attemptId}.${type}` : `test-${testId}-report.${type}`;
    downloadPrivateFile(`${BASE}/${testId}/report/export/?${params}`, name).catch((e: unknown) => setError(e instanceof Error ? e.message : t('error')));
  };

  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!data) return <p className="muted small" role="status">{t('loading')}</p>;
  return (
    <>
      <section className="card exr-section" aria-labelledby="exr-completion">
        <header className="exr-head">
          <h2 id="exr-completion">{t('exr_completion', 'Completion')}</h2>
          <span className="exr-exports" role="group" aria-label={t('exr_export', 'Download report')}>
            <span className="muted small">{t('exr_export', 'Download report')}:</span>
            {(['csv', 'xlsx', 'pdf'] as const).map((type) => (
              <button key={type} type="button" className="btn sm secondary" onClick={() => download(type)}>{type.toUpperCase()}</button>
            ))}
          </span>
        </header>
        <div className="exr-counts">
          {STATES.map((s) => <span key={s} className={`exr-count is-${s}`}><b>{data.completion.counts[s]}</b> {t(`exr_state_${s}`, s)}</span>)}
        </div>
        {data.completion.students.length === 0
          ? <p className="muted small">{t('exr_no_students', 'No assigned students yet.')}</p>
          : <ul className="exr-students">
            {data.completion.students.map((s) => (
              <li key={s.student_id}>
                <span className="exr-students__name">{s.student}</span>
                <span className={`pt-status is-${s.state === 'completed' ? 'published' : s.state === 'not_started' ? 'archived' : 'draft'}`}>{t(`exr_state_${s.state}`, s.state)}</span>
                <span className="exr-students__pct">{s.percentage !== null ? `${Math.round(s.percentage)}%` : '—'}</span>
                {s.attempt_id && s.state !== 'in_progress' && (
                  <span className="exr-students__actions">
                    <button type="button" className="btn sm ghost" onClick={() => setReview({ attemptId: s.attempt_id as number, name: s.student })}>{t('exr_review', 'Review answers')}</button>
                    <button type="button" className="btn sm ghost" onClick={() => download('pdf', s.attempt_id as number)}>PDF</button>
                  </span>
                )}
              </li>
            ))}
          </ul>}
      </section>

      {data.most_missed.length > 0 && (
        <section className="card exr-section" aria-labelledby="exr-missed">
          <h2 id="exr-missed">{t('exr_most_missed', 'Most frequently missed')}</h2>
          <ol className="exr-missed">
            {data.most_missed.filter((m) => m.missed > 0).map((m) => (
              <li key={m.question_id}><b>#{m.number}</b> {m.text}
                <span className="muted small"> · {t('exr_missed_by', 'missed by {n} of {total}').replace('{n}', String(m.missed)).replace('{total}', String(m.total))}</span></li>
            ))}
          </ol>
        </section>
      )}

      {data.options.some((q) => q.total > 0) && (
        <section className="card exr-section" aria-labelledby="exr-options">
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
                      <span className="lp-bar" aria-hidden="true"><span className={o.is_correct ? '' : 'is-weak'} style={{ width: `${pct}%` }} /></span>
                      <span className="small">{o.count}</span>
                    </div>
                  );
                })}
                {q.blank > 0 && <p className="muted small">{t('exr_blank', 'Unanswered: {n}').replace('{n}', String(q.blank))}</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      {review && <StudentReview key={review.attemptId} testId={testId} groupId={groupId}
        attemptId={review.attemptId} name={review.name} onClose={() => setReview(null)} />}
    </>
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
  return (
    <Modal open title={t('exr_review', 'Review answers')} subtitle={name} onClose={onClose} maxWidth={720}
      footer={<button type="button" className="btn secondary" onClick={onClose}>{t('close', 'Close')}</button>}>
      {error && <Alert tone="danger">{error}</Alert>}
      {pendingAttempt && !error && <p role="status">{t('loading')}</p>}
      {data && <>
        {(data.recent_attempts?.length ?? 0) > 1 && <label className="studio-field">
          {t('exr_recent_attempts')}
          <select value={activeAttempt} onChange={(event) => {
            setActiveAttempt(Number(event.currentTarget.value));
            setError('');
          }}>
            {data.recent_attempts.map((attempt) => (
              <option key={attempt.id} value={attempt.id}>
                {new Date(attempt.started_at).toLocaleString()} · #{attempt.id}
              </option>
            ))}
          </select>
        </label>}
        {!pendingAttempt && <>
          <dl className="pt-preview">
            <dt>{t('exr_correct', 'Correct')}</dt><dd>{data.counts.correct}</dd>
            <dt>{t('exr_incorrect', 'Incorrect')}</dt><dd>{data.counts.incorrect}</dd>
            <dt>{t('exr_unanswered', 'Unanswered')}</dt><dd>{data.counts.unanswered}</dd>
            {(data.counts.partial_multipart ?? 0) > 0 && <><dt>{t('exr_partial')}</dt><dd>{data.counts.partial_multipart}</dd></>}
            {data.counts.written > 0 && <><dt>{t('exr_written', 'Written responses')}</dt><dd>{data.counts.written}</dd></>}
          </dl>
          <label className="rc-check">
            <input type="checkbox" checked={showAll} onChange={(event) => setShowAll(event.currentTarget.checked)} />
            {t('exr_show_all_questions')}
          </label>
          {questions.length === 0
            ? <p className="muted">{t('exr_no_mistakes', 'No incorrect or unanswered questions.')}</p>
            : <ul className="exr-mistakes">
              {questions.map((question) => (
                <li key={question.question_id} className={`is-${question.state}`}>
                  <p><b>#{question.number}</b> {question.text}</p>
                  <p className="small">{t('exr_student_answer', 'Student answer')}: {question.answer || '—'}</p>
                  {question.key && <p className="small">{t('exr_key', 'Correct answer')}: <b>{question.key}</b></p>}
                  {question.awarded_points != null && <p className="small">{t('exr_awarded_points')} {question.awarded_points}/{question.maximum_points}</p>}
                  {question.teacher_feedback && <p className="small">{question.teacher_feedback}</p>}
                  {question.explanation && <p className="small muted">{question.explanation}</p>}
                </li>
              ))}
            </ul>}
        </>}
      </>}
    </Modal>
  );
}
