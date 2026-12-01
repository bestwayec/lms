import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Alert, EmptyState } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

type TestCard = { id: number; title: string; questions: number; time_limit_minutes: number; attempted: boolean };
type Track = { key: string; category: string; count: number; tests: TestCard[] };
type Area = { area: string; correct: number; answered: number; accuracy: number };
type Center = {
  learning: {
    progress: { results_total: number; average_30d: number | null; trend: number | null };
    topics: { topic: string; correct: number; answered: number; accuracy: number }[];
    weak_topics: { topic: string; accuracy: number }[];
    review_due: number;
    review_total: number;
  };
  areas: Area[];
  tracks: Track[];
  essays: {
    graded_count: number;
    criteria: { criterion: number; name: string; average: number; count: number; maximum: number }[];
    recent: { id: number; title: string; score: number | null; max_score: number; status: string; teacher_verified: boolean }[];
    assignments: { id: number; topic_id: number; title: string; due_at: string | null }[];
  };
  history: { result_id: number; title: string; category: string; percentage: number; calculated_at: string }[];
  bookmarks: number;
  profiles: Record<string, { version: string; status: string; tasks: number; minutes: number }>;
};

const TOOLS = [
  { key: 'essay', to: '/essays/studio' },
  { key: 'omr', to: '/tests/scan-omr' },
  { key: 'results', to: '/results' },
  { key: 'revision', to: '/learning' },
  { key: 'path', to: '/learning' },
];

/** Ona tili va adabiyot workspace built from the student's own released records. */
export default function UzbekCenter() {
  const { t } = useLang();
  const [data, setData] = useState<Center>();
  const [error, setError] = useState('');

  useEffect(() => {
    let current = true;
    api<Center>('/api/v1/subjects/uzbek/center/')
      .then((r) => { if (current) setData(r); })
      .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    return () => { current = false; };
  }, [t]);

  const ms = data?.profiles.ms_uzbek;
  const att = data?.profiles.attestation_general;
  return (
    <div className="uzc-page">
      <header className="uzc-head">
        <div>
          <p className="uzc-eyebrow">{t('subject_uzbek', 'Ona tili va adabiyot')}</p>
          <h1>{t('uzc_title', 'Uzbek language and literature center')}</h1>
          <p className="muted">{t('uzc_subtitle', 'National Certificate and attestation practice, topic tests, essays and revision in one place.')}</p>
        </div>
        <nav className="uzc-tools" aria-label={t('uzc_tools', 'Tools')}>
          {TOOLS.map((tool) => <Link key={tool.key} className="btn secondary sm" to={tool.to}>{t(`uzc_tool_${tool.key}`, tool.key)}</Link>)}
        </nav>
      </header>

      {error && <Alert tone="danger">{error}</Alert>}
      {!data && !error && <p role="status">{t('loading')}</p>}

      {data && <>
        <section className="uzc-tracks" aria-label={t('uzc_tracks', 'Exam tracks')}>
          {data.tracks.map((track) => (
            <article key={track.key} className="card uzc-track">
              <header>
                <h2>{t(`uzc_track_${track.key}`, track.key)}</h2>
                <span className="muted small">{t('uzc_n_tests', '{n} tests').replace('{n}', String(track.count))}</span>
              </header>
              {track.key === 'national_certificate' && ms && (
                <p className="small muted">{t('uzc_profile_ms', 'Official layout: {n} tasks, {m} minutes').replace('{n}', String(ms.tasks)).replace('{m}', String(ms.minutes))}</p>
              )}
              {track.key === 'attestation' && att && (
                <p className="small muted">{t('uzc_profile_att', 'Practice approximation: {n} tasks, {m} minutes').replace('{n}', String(att.tasks)).replace('{m}', String(att.minutes))}</p>
              )}
              {track.tests.length === 0
                ? <p className="small muted">{t('uzc_track_empty', 'No published tests in this track yet.')}</p>
                : <ul className="uzc-tests">
                  {track.tests.map((test) => (
                    <li key={test.id}>
                      <Link to={`/tests/${test.id}`}>{test.title}</Link>
                      <span className="muted small">
                        {t('uzc_test_meta', '{q} questions').replace('{q}', String(test.questions))}
                        {test.time_limit_minutes > 0 && ` · ${test.time_limit_minutes} ${t('minutes_short', 'min')}`}
                        {test.attempted && ` · ${t('uzc_attempted', 'taken')}`}
                      </span>
                    </li>
                  ))}
                </ul>}
              <Link className="btn sm" to="/tests">{t('uzc_open_catalogue', 'Open catalogue')}</Link>
            </article>
          ))}
        </section>

        <div className="uzc-grid">
          <section className="card uzc-section" aria-labelledby="uzc-areas">
            <h2 id="uzc-areas">{t('uzc_areas', 'Progress by area')}</h2>
            {data.areas.length === 0
              ? <EmptyState icon="📘" title={t('uzc_areas_empty', 'No released results yet')} description={t('uzc_areas_empty_hint', 'Finish a test with released results to see your accuracy by area.')} />
              : <ul className="lp-topics">
                {data.areas.map((area) => (
                  <li key={area.area}>
                    <span className="lp-topics__name">{t(`uzc_area_${area.area}`, area.area)}</span>
                    <span className="lp-bar" aria-hidden="true"><span className={area.accuracy < 60 ? 'is-weak' : ''} style={{ width: `${area.accuracy}%` }} /></span>
                    <span className="lp-topics__val">{area.accuracy}% · {area.correct}/{area.answered}</span>
                  </li>
                ))}
              </ul>}
            {data.learning.weak_topics.length > 0 && (
              <p className="small">
                <b>{t('uzc_weak', 'Needs practice')}:</b>{' '}
                {data.learning.weak_topics.map((w) => `${t(`topic_${w.topic}`, w.topic)} (${w.accuracy}%)`).join(', ')}
              </p>
            )}
          </section>

          <section className="card uzc-section" aria-labelledby="uzc-revision">
            <h2 id="uzc-revision">{t('uzc_revision', 'Smart Revision')}</h2>
            <dl className="pt-preview">
              <dt>{t('lp_review_due', 'Due for review')}</dt><dd>{data.learning.review_due}</dd>
              <dt>{t('uzc_saved_questions', 'Saved and missed questions')}</dt><dd>{data.bookmarks}</dd>
              <dt>{t('lp_avg_30d', '30-day average')}</dt><dd>{data.learning.progress.average_30d !== null ? `${data.learning.progress.average_30d}%` : '—'}</dd>
            </dl>
            <Link className="btn primary sm" to="/learning">{t('lp_start_review', 'Start review')}</Link>
          </section>

          <section className="card uzc-section" aria-labelledby="uzc-essays">
            <h2 id="uzc-essays">{t('uzc_essays', 'Essay progress')}</h2>
            {data.essays.assignments.length > 0 && (
              <ul className="uzc-tests">
                {data.essays.assignments.map((a) => (
                  <li key={a.id}>
                    <Link to={`/essays/studio/${a.topic_id}`}>{a.title}</Link>
                    <span className="muted small">{a.due_at ? new Date(a.due_at).toLocaleDateString() : t('uzc_no_due', 'No deadline')}</span>
                  </li>
                ))}
              </ul>
            )}
            {data.essays.criteria.length === 0
              ? <p className="muted small">{t('uzc_essays_empty', 'Criterion scores appear after your first graded essay.')}</p>
              : <ul className="lp-topics">
                {data.essays.criteria.map((c) => {
                  const pct = c.maximum ? Math.round((c.average / c.maximum) * 100) : 0;
                  return (
                    <li key={c.criterion}>
                      <span className="lp-topics__name">{c.criterion}. {c.name}</span>
                      <span className="lp-bar" aria-hidden="true"><span className={pct < 60 ? 'is-weak' : ''} style={{ width: `${pct}%` }} /></span>
                      <span className="lp-topics__val">{c.average} / {c.maximum}</span>
                    </li>
                  );
                })}
              </ul>}
            <p className="muted small">{t('uzc_essay_note', 'AI scores are practice estimates. Scores marked “teacher” are verified by your teacher.')}</p>
            {data.essays.recent.map((s) => (
              <p key={s.id} className="small">
                <Link to={`/essays/result/${s.id}`}>{s.title || t('uzc_untitled', 'Essay')}</Link>
                {' · '}{s.score !== null ? `${s.score}/${s.max_score}` : '—'}
                {s.teacher_verified && <span className="pt-status is-published">{t('uzc_teacher', 'teacher')}</span>}
              </p>
            ))}
          </section>

          <section className="card uzc-section" aria-labelledby="uzc-history">
            <h2 id="uzc-history">{t('uzc_history', 'Exam history')}</h2>
            {data.history.length === 0
              ? <p className="muted small">{t('uzc_history_empty', 'Your graded Uzbek results will appear here.')}</p>
              : <ul className="uzc-tests">
                {data.history.map((h) => (
                  <li key={h.result_id}>
                    <Link to={`/results/${h.result_id}`}>{h.title}</Link>
                    <span className="muted small">{Math.round(h.percentage)}% · {new Date(h.calculated_at).toLocaleDateString()}</span>
                  </li>
                ))}
              </ul>}
            <p className="muted small">{t('studio_profile_note', 'Scores on GRANDEC are practice estimates, not official UZBMB results.')}</p>
          </section>
        </div>
      </>}
    </div>
  );
}
