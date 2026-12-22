import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Alert, EmptyState } from '../components/ui';
import MistakeNotebookSection from '../components/MistakeNotebookSection';
import SubjectCentersNav from '../components/SubjectCentersNav';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { RashApi } from '../lib/rash';
import { areaLabelKey, getSubjectConfig, type RashSubject } from '../lib/subjectConfig';

const PeriodicTableModal = lazy(() => import('../components/PeriodicTableModal'));
const SolubilityTableModal = lazy(() => import('../components/SolubilityTableModal'));
const CalculatorModal = lazy(() => import('../components/CalculatorModal'));

type TestCard = { id: number; title: string; questions: number; time_limit_minutes: number; attempted: boolean };
type RashLibraryCard = TestCard & { mode: string; is_assigned: boolean; is_pro: boolean };
type ActiveAttemptRow = { attempt_id: number; test_id: number; title: string; started_at: string | null };
type StudentCertRow = {
  id: number;
  certificate_number: string;
  test_title: string;
  score: string | null;
  level: string;
  status: string;
  verify_url: string;
  download_url: string;
};
type Track = { key: string; category: string; count: number; tests: TestCard[] };
type Area = { area: string; correct: number; answered: number; accuracy: number };
type HistoryRow = {
  result_id: number;
  test_id?: number;
  title: string;
  category: string;
  score_kind?: 'calibrated_rash' | 'raw_practice';
  percentage: number;
  objective_raw?: number;
  total_questions?: number;
  calibrated_score?: number | null;
  rash_level?: string;
  rash_state?: string;
  calculated_at: string;
};
type Center = {
  subject?: string;
  learning: {
    progress: { results_total: number; average_30d: number | null; trend: number | null };
    topics: { topic: string; correct: number; answered: number; accuracy: number }[];
    weak_topics: { topic: string; accuracy: number }[];
    review_due: number;
    review_total: number;
  };
  areas: Area[];
  topics?: string[];
  tracks: Track[];
  assigned_exams?: RashLibraryCard[];
  pro_exams?: RashLibraryCard[];
  practice_exams?: RashLibraryCard[];
  full_mock_exams?: RashLibraryCard[];
  active_attempts?: ActiveAttemptRow[];
  certificates?: StudentCertRow[];
  essays: {
    graded_count: number;
    criteria: { criterion: number; name: string; average: number; count: number; maximum: number }[];
    recent: { id: number; title: string; score: number | null; max_score: number; status: string; teacher_verified: boolean }[];
    assignments: { id: number; topic_id: number; title: string; due_at: string | null }[];
  };
  history: HistoryRow[];
  raw_practice_history?: HistoryRow[];
  calibrated_grade_history?: HistoryRow[];
  recently_resolved_mistakes?: { question_id: number; question_text: string; resolved_at: string | null }[];
  recommendations?: { topic: string; accuracy: number; reason: string; action: string }[];
  bookmarks: number;
  profiles: Record<string, { version: string; status: string; tasks: number; minutes: number }>;
};

/**
 * Unified student workspace for all four 1PL RASH subjects (uzbek, chemistry, biology, law).
 * Every subject gets the same structure from subjectConfig.ts: its own name, sections,
 * exam tools (essay studio / periodic + solubility tables + calculator), calibrated RASH
 * results, smart revision and the mistake notebook (Leitner).
 */
export default function SubjectHub({ subject = 'uzbek' }: { subject?: RashSubject }) {
  const config = getSubjectConfig(subject);
  const { t } = useLang();
  const navigate = useNavigate();
  const [data, setData] = useState<Center>();
  const [error, setError] = useState('');
  const [librarySearch, setLibrarySearch] = useState('');
  const [retryBusy, setRetryBusy] = useState(false);
  const [openModal, setOpenModal] = useState<string | null>(null);

  const handleRetryMistakes = async (overrideTopic?: string) => {
    setRetryBusy(true);
    try {
      const res = await RashApi.retryMistakes({ subject, topic: overrideTopic });
      if (res.has_mistakes && res.attempt_id) {
        navigate(`/take/${res.attempt_id}`);
      }
    } finally {
      setRetryBusy(false);
    }
  };

  // Switching subject must clear the previous subject's data before the fetch
  // lands. Adjusting during render (instead of in an effect) keeps that in the
  // same pass, so there is no extra render of stale content. A language switch
  // still refetches but no longer blanks the hub.
  const [loadedSubject, setLoadedSubject] = useState(subject);
  if (loadedSubject !== subject) {
    setLoadedSubject(subject);
    setData(undefined);
    setError('');
  }

  useEffect(() => {
    let current = true;
    api<Center>(`/api/v1/subjects/${subject}/center/`)
      .then((r) => {
        if (current) setData(r);
      })
      .catch((e: unknown) => {
        if (current) setError(e instanceof Error ? e.message : t('error'));
      });
    return () => {
      current = false;
    };
  }, [subject, t]);

  const isUzbek = subject === 'uzbek';
  const ms = data?.profiles[config.profileKey] ?? (isUzbek ? data?.profiles.ms_uzbek : undefined);
  const att = data?.profiles.attestation_general;
  const calibratedHistory = data?.calibrated_grade_history ?? [];
  const rawHistory = data?.raw_practice_history ?? data?.history ?? [];
  const latestRash = calibratedHistory[0];

  const qLower = librarySearch.trim().toLowerCase();
  const combinedExams: RashLibraryCard[] = useMemo(() => {
    const seen = new Set<number>();
    const merged: RashLibraryCard[] = [];
    for (const group of [data?.assigned_exams, data?.practice_exams, data?.full_mock_exams, data?.pro_exams]) {
      for (const item of group ?? []) {
        if (seen.has(item.id)) continue;
        seen.add(item.id);
        if (!qLower || item.title.toLowerCase().includes(qLower)) merged.push(item);
      }
    }
    return merged;
  }, [data, qLower]);
  const nonEmptyTracks = (data?.tracks ?? []).filter((tr) => tr.tests.length > 0);

  const topicStats = useMemo(() => {
    const map = new Map<string, { topic: string; correct: number; answered: number; accuracy: number }>();
    for (const row of data?.learning.topics ?? []) map.set(row.topic, row);
    return map;
  }, [data?.learning.topics]);
  const weakTopics = useMemo(() => new Set((data?.learning.weak_topics ?? []).map((w) => w.topic)), [data?.learning.weak_topics]);
  const sections = useMemo(() => {
    const configured = config.topics.filter((tp) => tp !== 'aralash');
    // Include any topic reported by the backend that is not yet in the static list.
    const extra = Array.from(topicStats.keys()).filter((tp) => !config.topics.includes(tp));
    return [...configured, ...extra];
  }, [config.topics, topicStats]);

  return (
    <div className="uzc-page" data-subject={subject}>
      <SubjectCentersNav />
      <header className="uzc-head">
        <div>
          <span
            className="st-pill"
            style={{
              background: `${config.accent}1f`,
              color: 'var(--text-primary)',
              border: `1px solid ${config.accent}55`,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              marginBottom: 8,
              fontWeight: 800,
            }}
          >
            <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 99, background: config.accent }} />
            {t(config.shortLabelKey, config.shortFallback)} · {t('hub_rash_badge', '1PL RASH')}
          </span>
          <h1>{t(config.titleKey, config.titleFallback)}</h1>
          <p className="muted">{t(config.subtitleKey, config.subtitleFallback)}</p>
          <p className="small muted" style={{ margin: '4px 0 0' }}>{t(config.engineKey, config.engineFallback)}</p>
        </div>
        <nav className="uzc-tools" aria-label={t('uzc_tools', 'Tools')}>
          {config.tools.map((tool) =>
            tool.kind === 'modal' ? (
              <button
                key={tool.key}
                type="button"
                className="btn secondary sm"
                onClick={() => setOpenModal(tool.key)}
              >
                {t(tool.labelKey, tool.fallback)}
              </button>
            ) : (
              <Link key={tool.key} className="btn secondary sm" to={tool.to || '#'}>
                {t(tool.labelKey, tool.fallback)}
              </Link>
            ),
          )}
        </nav>
      </header>

      {error && <Alert tone="danger">{error}</Alert>}
      {!data && !error && <p role="status">{t('loading')}</p>}

      {data && (
        <>
          {/* Latest calibrated RASH result card */}
          <section className="card" style={{ marginBottom: 16, borderColor: `${config.accent}55` }} aria-labelledby="hub-latest-rash">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <div>
                <h2 id="hub-latest-rash" style={{ margin: '0 0 4px' }}>{t('hub_latest_rash', 'Oxirgi RASH natijasi')}</h2>
                {latestRash ? (
                  <p className="small muted" style={{ margin: 0 }}>
                    {latestRash.title} · {new Date(latestRash.calculated_at).toLocaleDateString()}
                  </p>
                ) : (
                  <p className="small muted" style={{ margin: 0 }}>
                    {t('hub_latest_rash_empty', "Kalibratsiyalangan RASH natijasi hali yo'q. RASH mock topshirib, T-bali va darajangizni oling.")}
                  </p>
                )}
              </div>
              {latestRash ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
                  <div style={{ textAlign: 'center' }}>
                    <div style={{ fontSize: 30, fontWeight: 900, lineHeight: 1, fontVariantNumeric: 'tabular-nums', color: 'var(--text-primary)' }}>
                      {latestRash.calibrated_score?.toFixed(2) ?? '—'}
                    </div>
                    <div className="small muted">{t('hub_rash_t_score', 'RASH T-bali')}</div>
                  </div>
                  <span
                    className="st-pill"
                    style={{ fontSize: 18, fontWeight: 900, padding: '6px 14px', background: `${config.accent}1f`, border: `1px solid ${config.accent}66`, color: 'var(--text-primary)' }}
                  >
                    {latestRash.rash_level || '—'}
                  </span>
                  <Link className="btn sm primary" to={`/results/${latestRash.result_id}`}>
                    {t('details', 'Batafsil')} →
                  </Link>
                </div>
              ) : (
                <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to={`/tests?subject=${subject}`}>
                  {t('hub_start_rash', 'RASH mock boshlash')} →
                </Link>
              )}
            </div>
          </section>

          {/* Active attempts */}
          {(data.active_attempts?.length ?? 0) > 0 && (
            <section className="card" style={{ marginBottom: 16 }}>
              <h2 style={{ marginTop: 0 }}>{t('rash_lib_tab_active', 'Davom etayotgan urinishlar')}</h2>
              <ul className="uzc-tests">
                {data.active_attempts!.map((attRow) => (
                  <li key={attRow.attempt_id}>
                    <Link to={`/take/${attRow.attempt_id}`}><strong>{attRow.title}</strong></Link>
                    <Link className="btn sm primary" to={`/take/${attRow.attempt_id}`}>
                      {t('rash_resume_exam', 'Davom ettirish')} →
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Exam library */}
          <section className="card" style={{ marginBottom: 16 }} aria-labelledby="uzc-rash-library">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 10 }}>
              <h2 id="uzc-rash-library">{t('tests', 'Testlar')}</h2>
              <input
                type="search"
                value={librarySearch}
                onChange={(e) => setLibrarySearch(e.target.value)}
                placeholder={t('rash_search_exams', 'Imtihon qidirish...')}
                style={{ minWidth: 210 }}
              />
            </div>
            {combinedExams.length === 0 ? (
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 14, flexWrap: 'wrap', padding: '18px 16px', borderRadius: 12, background: 'var(--st-bg-elevated, var(--bg-elevated))', border: '1px solid var(--st-border-subtle, var(--border))' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                  <span aria-hidden="true" style={{ fontSize: 22 }}>📚</span>
                  <p className="muted small" style={{ margin: 0 }}>{t('uzc_track_empty', 'No published tests in this track yet.')}</p>
                </div>
                <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to={`/tests?subject=${subject}`}>
                  {t('uzc_open_catalogue', 'Open catalogue')} →
                </Link>
              </div>
            ) : (
              <ul className="uzc-tests">
                {combinedExams.map((exam) => (
                  <li key={exam.id}>
                    <Link to={`/tests/${exam.id}`}>{exam.title}</Link>
                    <span className="muted small">
                      {exam.is_assigned ? t('rash_lib_tab_assigned', 'Biriktirilgan') : (exam.mode === 'full' ? t('rash_mode_full', 'To‘liq RASH') : t('rash_mode_practice', 'RASH Mashq'))}
                      {' · '}{exam.questions} {t('questions', 'savol')}
                      {exam.time_limit_minutes > 0 && ` · ${exam.time_limit_minutes} ${t('minutes_short', 'min')}`}
                      {exam.attempted && ` · ${t('uzc_attempted', 'taken')}`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Certificates */}
          {(data.certificates?.length ?? 0) > 0 && (
            <section className="card" style={{ marginBottom: 16 }}>
              <h2 style={{ marginTop: 0 }}>{t('rash_lib_tab_certificates', 'Sertifikatlar')}</h2>
              <ul className="uzc-tests">
                {data.certificates!.map((c) => (
                  <li key={c.id}>
                    <div>
                      <strong>{c.test_title}</strong> · <code>{c.certificate_number}</code> ({c.score ?? '—'} {c.level})
                    </div>
                    <Link className="btn sm secondary" to={c.verify_url}>{t('verify', 'Tekshirish')}</Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Exam tracks */}
          {nonEmptyTracks.length > 0 && (
            <section className="uzc-tracks" aria-label={t('uzc_tracks', 'Exam tracks')}>
              {nonEmptyTracks.map((track) => (
                <article key={track.key} className="card uzc-track">
                  <header>
                    <h2>
                      {subject === 'law' && track.key === 'national_certificate'
                        ? t('rash2_law_practice')
                        : t(`uzc_track_${track.key}`, track.key)}
                    </h2>
                    <span className="muted small">{t('uzc_n_tests', '{n} tests').replace('{n}', String(track.count))}</span>
                  </header>
                  {track.key === 'national_certificate' && ms && (
                    <p className="small muted">{t('uzc_profile_ms', 'Official layout: {n} tasks, {m} minutes').replace('{n}', String(ms.tasks)).replace('{m}', String(ms.minutes))}</p>
                  )}
                  {track.key === 'attestation' && att && (
                    <p className="small muted">{t('uzc_profile_att', 'Practice approximation: {n} tasks, {m} minutes').replace('{n}', String(att.tasks)).replace('{m}', String(att.minutes))}</p>
                  )}
                  <ul className="uzc-tests">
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
                  </ul>
                  <Link className="btn sm" to={`/tests?subject=${subject}`}>{t('uzc_open_catalogue', 'Open catalogue')}</Link>
                </article>
              ))}
            </section>
          )}

          <div className="uzc-grid">
            {/* Progress by area (subject-specific area taxonomy) */}
            <section className="card uzc-section" aria-labelledby="uzc-areas">
              <h2 id="uzc-areas">{t('uzc_areas', 'Progress by area')}</h2>
              {data.areas.length === 0
                ? <EmptyState icon="📘" title={t('uzc_areas_empty', 'No released results yet')} description={t('uzc_areas_empty_hint', 'Finish a test with released results to see your accuracy by area.')} />
                : <ul className="lp-topics">
                  {data.areas.map((area) => (
                    <li key={area.area}>
                      <span className="lp-topics__name">{t(areaLabelKey(area.area), area.area)}</span>
                      <span className="lp-bar" aria-hidden="true"><span className={area.accuracy < 60 ? 'is-weak' : ''} style={{ width: `${area.accuracy}%` }} /></span>
                      <span className="lp-topics__val">{area.accuracy}% · {area.correct}/{area.answered}</span>
                    </li>
                  ))}
                </ul>}
              {data.recommendations && data.recommendations.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  <p className="small"><strong>{t('rash_recommendations', 'Tavsiya etilgan mashqlar (aniqlik asosida)')}:</strong></p>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                    {data.recommendations.map((rec) => (
                      <button
                        key={rec.topic}
                        type="button"
                        className="btn sm secondary"
                        disabled={retryBusy}
                        onClick={() => void handleRetryMistakes(rec.topic)}
                      >
                        {t(`topic_${rec.topic}`, rec.topic)} ({rec.accuracy}%) → {t('rash_retry_short', 'Mashq')}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {/* Sections (topics) of this subject */}
            <section className="card uzc-section" aria-labelledby="hub-sections">
              <h2 id="hub-sections">{t('hub_sections_title', "Bo'limlar")}</h2>
              <p className="muted small" style={{ marginTop: -4 }}>{t('hub_sections_sub', "Mavzular bo'yicha aniqlik — zaif bo'limlarni bir bosishda mashq qiling.")}</p>
              <ul className="lp-topics">
                {sections.map((topic) => {
                  const st = topicStats.get(topic);
                  const weak = weakTopics.has(topic);
                  return (
                    <li key={topic}>
                      <span className="lp-topics__name">
                        {t(`topic_${topic}`, topic)}
                        {weak && <span className="st-pill st-pill--amber" style={{ marginLeft: 6, fontSize: 10 }}>{t('uzc_weak', 'weak')}</span>}
                      </span>
                      {st ? (
                        <>
                          <span className="lp-bar" aria-hidden="true"><span className={st.accuracy < 60 ? 'is-weak' : ''} style={{ width: `${st.accuracy}%` }} /></span>
                          <span className="lp-topics__val">{st.accuracy}% · {st.correct}/{st.answered}</span>
                        </>
                      ) : (
                        <span className="muted small" style={{ gridColumn: 'span 2' }}>{t('hub_section_untried', 'Hali ishlanmagan')}</span>
                      )}
                      {weak && (
                        <button
                          type="button"
                          className="btn sm secondary"
                          disabled={retryBusy}
                          onClick={() => void handleRetryMistakes(topic)}
                          aria-label={`${t('rash_retry_short', 'Mashq')}: ${t(`topic_${topic}`, topic)}`}
                        >
                          {t('rash_retry_short', 'Mashq')}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>

            {/* Smart revision */}
            <section className="card uzc-section" aria-labelledby="uzc-revision">
              <h2 id="uzc-revision">{t('uzc_revision', 'Smart Revision')}</h2>
              <dl className="pt-preview tabular-nums">
                <dt>{t('lp_review_due', 'Due for review')}</dt><dd>{data.learning.review_due}</dd>
                <dt>{t('uzc_saved_questions', 'Saved and missed questions')}</dt><dd>{data.bookmarks}</dd>
                <dt>{t('lp_avg_30d', '30-day average')}</dt><dd>{data.learning.progress.average_30d !== null ? `${data.learning.progress.average_30d}%` : '—'}</dd>
              </dl>
              {data.recently_resolved_mistakes && data.recently_resolved_mistakes.length > 0 && (
                <div style={{ marginBottom: 10 }}>
                  <p className="small"><strong>{t('rash_recently_resolved', 'Yaqinda tuzatilgan xatolar')}:</strong></p>
                  <ul className="uzc-tests">
                    {data.recently_resolved_mistakes.slice(0, 4).map((m) => (
                      <li key={m.question_id} className="small muted">✓ {m.question_text}</li>
                    ))}
                  </ul>
                </div>
              )}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn primary sm" disabled={retryBusy} onClick={() => void handleRetryMistakes()}>
                  {t('rash_retry_mistakes_btn', 'Xatolarni qayta ishlash')}
                </button>
                <Link className="btn secondary sm" to={`/learning?subject=${subject}`}>{t('lp_start_review', 'Start review')}</Link>
              </div>
            </section>

            {/* Essay progress: full essay studio for Ona tili; only shown for others when data exists */}
            {(config.hasEssay || data.essays.assignments.length > 0 || data.essays.graded_count > 0) && (
              <section className="card uzc-section" aria-labelledby="uzc-essays">
                <h2 id="uzc-essays">{t('uzc_essays', 'Essay progress')}</h2>
                {config.hasEssay && (
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                    <Link className="btn primary sm" to="/essays/studio">{t('uzc_tool_essay', 'Esse studiyasi')} →</Link>
                    <span className="st-pill st-pill--gold">{t('hub_essay_24', '24 ballik AI esse')}</span>
                  </div>
                )}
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
            )}

            {/* Exam history: calibrated RASH results + raw practice */}
            <section className="card uzc-section" aria-labelledby="uzc-history">
              <h2 id="uzc-history">{t('uzc_history', 'Exam history')}</h2>
              {calibratedHistory.length > 0 && (
                <div style={{ marginBottom: 12 }}>
                  <p className="small"><strong>{t('rash_calibrated_history', 'Kalibratsiyalangan RASH Mock natijalari')}</strong></p>
                  <ul className="uzc-tests">
                    {calibratedHistory.map((h) => (
                      <li key={h.result_id}>
                        <Link to={`/results/${h.result_id}`}>{h.title}</Link>
                        <span className="small">
                          <strong>{h.calibrated_score?.toFixed(2)}</strong> ({h.rash_level || '—'}) · {new Date(h.calculated_at).toLocaleDateString()}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="small"><strong>{t('rash_raw_practice_history', 'Amaliyot (xom foiz) natijalari')}</strong></p>
              {rawHistory.length === 0
                ? <p className="muted small">{t('rash2_subject_history_empty')}</p>
                : <ul className="uzc-tests">
                  {rawHistory.map((h) => (
                    <li key={h.result_id}>
                      <Link to={`/results/${h.result_id}`}>{h.title}</Link>
                      <span className="muted small">
                        {Math.round(h.percentage)}% (raw) · {new Date(h.calculated_at).toLocaleDateString()}
                      </span>
                    </li>
                  ))}
                </ul>}
              <p className="muted small">{t('studio_profile_note', 'Scores on GRANDEC are practice estimates, not official UZBMB results.')}</p>
            </section>
          </div>

          {/* Unified Student Mistake Notebook 2.0 (Leitner) */}
          <div style={{ marginTop: 16 }}>
            <MistakeNotebookSection id="uzc-mistakes" subject={subject} lockedSubject />
          </div>
        </>
      )}

      {/* Chemistry exam tools: periodic table, solubility table, calculator */}
      {openModal && (
        <Suspense fallback={null}>
          {openModal === 'periodic' && <PeriodicTableModal isOpen onClose={() => setOpenModal(null)} />}
          {openModal === 'solubility' && <SolubilityTableModal isOpen onClose={() => setOpenModal(null)} />}
          {openModal === 'calculator' && <CalculatorModal isOpen onClose={() => setOpenModal(null)} />}
        </Suspense>
      )}
    </div>
  );
}
