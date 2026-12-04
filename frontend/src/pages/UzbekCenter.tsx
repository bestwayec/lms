import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Alert, EmptyState } from '../components/ui';
import SubjectCentersNav from '../components/SubjectCentersNav';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { RashApi, type MistakeVaultData } from '../lib/rash';
import type { Subject } from '../lib/useSubject';

type TestCard = { id: number; title: string; questions: number; time_limit_minutes: number; attempted: boolean };
type RashLibraryCard = TestCard & { mode: string; is_assigned: boolean; is_pro: boolean };
type ActiveAttemptRow = { attempt_id: number; test_id: number; title: string; started_at: string | null };
type PendingReviewRow = {
  result_id: number;
  attempt_id: number | null;
  title: string;
  state: string;
  objective_raw: number | null;
  created_at: string | null;
};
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
  learning: {
    progress: { results_total: number; average_30d: number | null; trend: number | null };
    topics: { topic: string; correct: number; answered: number; accuracy: number }[];
    weak_topics: { topic: string; accuracy: number }[];
    review_due: number;
    review_total: number;
  };
  areas: Area[];
  tracks: Track[];
  assigned_exams?: RashLibraryCard[];
  pro_exams?: RashLibraryCard[];
  practice_exams?: RashLibraryCard[];
  full_mock_exams?: RashLibraryCard[];
  active_attempts?: ActiveAttemptRow[];
  pending_reviews?: PendingReviewRow[];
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

type LibraryTab = 'assigned' | 'pro' | 'practice' | 'full_mock' | 'active' | 'pending' | 'certificates';

const TOOLS = [
  { key: 'essay', to: '/essays/studio' },
  { key: 'omr', to: '/tests/scan-omr' },
  { key: 'results', to: '/results' },
  { key: 'revision', to: '/learning' },
  { key: 'path', to: '/learning' },
];

/** Shared student workspace for subjects with Rasch practice. */
export default function UzbekCenter({ subject = 'uzbek' }: { subject?: Exclude<Subject, 'english'> }) {
  const { t } = useLang();
  const navigate = useNavigate();
  const [data, setData] = useState<Center>();
  const [error, setError] = useState('');

  // Student RASH Library 2.0 state
  const [libraryTab, setLibraryTab] = useState<LibraryTab>('assigned');
  const [librarySearch, setLibrarySearch] = useState('');

  // Mistake Notebook 2.0 state
  const [vault, setVault] = useState<MistakeVaultData | null>(null);
  const [topicFilter, setTopicFilter] = useState('');
  const [examFilter, setExamFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<'unresolved' | 'due' | 'bookmarked' | 'resolved' | 'all'>('unresolved');
  const [retryBusy, setRetryBusy] = useState(false);
  const [vaultMsg, setVaultMsg] = useState('');

  useEffect(() => {
    let current = true;
    api<Center>(`/api/v1/subjects/${subject}/center/`)
      .then((r) => {
        if (!current) return;
        setData(r);
        if ((r.assigned_exams?.length ?? 0) === 0 && (r.practice_exams?.length ?? 0) > 0) {
          setLibraryTab('practice');
        }
      })
      .catch((e: unknown) => {
        if (current) setError(e instanceof Error ? e.message : t('error'));
      });
    return () => {
      current = false;
    };
  }, [subject, t]);

  const loadMistakes = useCallback(() => {
    RashApi.mistakeVault({
      subject,
      topic: topicFilter || undefined,
      test_id: examFilter || undefined,
      status: statusFilter,
    })
      .then(setVault)
      .catch(() => {});
  }, [subject, topicFilter, examFilter, statusFilter]);

  useEffect(() => {
    loadMistakes();
  }, [loadMistakes]);

  const toggleMistakeFlag = async (questionId: number, patch: { is_bookmarked?: boolean; is_resolved?: boolean }) => {
    try {
      await RashApi.mistakeAction(questionId, patch);
      loadMistakes();
    } catch {
      setVaultMsg(t('error_retry'));
    }
  };

  const recordSpacedReview = async (questionId: number, remembered: boolean) => {
    try {
      const res = await RashApi.recordMistakeReview(questionId, remembered);
      setVaultMsg(
        remembered
          ? `${t('rash_spaced_advanced', 'Takrorlash jadvali yangilandi')}: Box ${res.box} (${res.interval_days} ${t('days_short', 'kun')})`
          : `${t('rash_spaced_reset', 'Qayta mashq qutisiga qaytarildi')}: Box 1 (1 ${t('days_short', 'kun')})`,
      );
      loadMistakes();
    } catch {
      setVaultMsg(t('error_retry'));
    }
  };

  const handleRetryMistakes = async (overrideTopic?: string) => {
    setRetryBusy(true);
    setVaultMsg('');
    try {
      const res = await RashApi.retryMistakes({
        subject,
        topic: overrideTopic ?? (topicFilter || undefined),
        test_id: examFilter ? Number(examFilter) : undefined,
        bookmarked_only: !overrideTopic && statusFilter === 'bookmarked',
      });
      if (res.has_mistakes && res.attempt_id) {
        navigate(`/take/${res.attempt_id}`);
      } else {
        setVaultMsg(res.message || t('rash_no_retry_mistakes', 'Qayta ishlash uchun ochiq xatolar topilmadi.'));
      }
    } catch (e) {
      setVaultMsg(e instanceof Error ? e.message : t('error_retry'));
    } finally {
      setRetryBusy(false);
    }
  };

  const isUzbek = subject === 'uzbek';
  const ms = isUzbek ? data?.profiles.ms_uzbek : undefined;
  const att = data?.profiles.attestation_general;
  const calibratedHistory = data?.calibrated_grade_history ?? [];
  const rawHistory = data?.raw_practice_history ?? data?.history ?? [];

  const qLower = librarySearch.trim().toLowerCase();
  const filterCards = (cards?: RashLibraryCard[]) =>
    (cards ?? []).filter((c) => !qLower || c.title.toLowerCase().includes(qLower));

  return (
    <div className="uzc-page">
      <SubjectCentersNav />
      <header className="uzc-head">
        <div>
          <h1>{isUzbek ? t('uzc_title') : t(`studio_subject_${subject}`)}</h1>
          <p className="muted">{isUzbek ? t('uzc_subtitle') : t('rash2_subject_center_intro')}</p>
        </div>
        <nav className="uzc-tools" aria-label={t('uzc_tools', 'Tools')}>
          {TOOLS.filter((tool) => isUzbek || !['essay', 'omr'].includes(tool.key)).map((tool) => (
            <Link key={tool.key} className="btn secondary sm" to={tool.to === '/learning' ? `${tool.to}?subject=${subject}` : tool.to}>
              {t(`uzc_tool_${tool.key}`, tool.key)}
            </Link>
          ))}
        </nav>
      </header>

      {error && <Alert tone="danger">{error}</Alert>}
      {!data && !error && <p role="status">{t('loading')}</p>}

      {data && <>
        {/* Student RASH 2.0 Separated Library & Status Center */}
        <section className="card" style={{ marginBottom: 16 }} aria-labelledby="uzc-rash-library">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 10 }}>
            <h2 id="uzc-rash-library">{t('rash_student_library', 'RASH Imtihonlar Kutubxonasi')}</h2>
            <input
              type="search"
              value={librarySearch}
              onChange={(e) => setLibrarySearch(e.target.value)}
              placeholder={t('rash_search_exams', 'Imtihon qidirish...')}
              style={{ minWidth: 210 }}
            />
          </div>
          <div role="tablist" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
            {(
              [
                ['assigned', data.assigned_exams?.length ?? 0, 'Biriktirilgan'],
                ['pro', data.pro_exams?.length ?? 0, 'PRO'],
                ['practice', data.practice_exams?.length ?? 0, 'RASH Mashq'],
                ['full_mock', data.full_mock_exams?.length ?? 0, 'To‘liq RASH Sinov'],
                ['active', data.active_attempts?.length ?? 0, 'Faol urinishlar'],
                ['pending', data.pending_reviews?.length ?? 0, 'Tekshiruv kutilmoqda'],
                ['certificates', data.certificates?.length ?? 0, 'Sertifikatlar'],
              ] as [LibraryTab, number, string][]
            ).map(([key, count, fallback]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={libraryTab === key}
                className={`btn sm ${libraryTab === key ? 'primary' : 'secondary'}`}
                onClick={() => setLibraryTab(key)}
              >
                {t(`rash_lib_tab_${key}`, fallback)} ({count})
              </button>
            ))}
          </div>

          {(libraryTab === 'assigned' || libraryTab === 'pro' || libraryTab === 'practice' || libraryTab === 'full_mock') && (() => {
            const list =
              libraryTab === 'assigned'
                ? filterCards(data.assigned_exams)
                : libraryTab === 'pro'
                  ? filterCards(data.pro_exams)
                  : libraryTab === 'practice'
                    ? filterCards(data.practice_exams)
                    : filterCards(data.full_mock_exams);
            return list.length === 0 ? (
              <p className="muted small">{t('uzc_track_empty', 'No published tests in this track yet.')}</p>
            ) : (
              <ul className="uzc-tests">
                {list.map((exam) => (
                  <li key={exam.id}>
                    <Link to={`/tests/${exam.id}`}>{exam.title}</Link>
                    <span className="muted small">
                      {exam.mode === 'full' ? t('rash_mode_full', 'To‘liq RASH') : t('rash_mode_practice', 'RASH Mashq')}
                      {' · '}{exam.questions} {t('questions', 'savol')}
                      {exam.time_limit_minutes > 0 && ` · ${exam.time_limit_minutes} ${t('minutes_short', 'min')}`}
                      {exam.attempted && ` · ${t('uzc_attempted', 'taken')}`}
                    </span>
                  </li>
                ))}
              </ul>
            );
          })()}

          {libraryTab === 'active' && (
            (data.active_attempts?.length ?? 0) === 0 ? (
              <p className="muted small">{t('rash_no_active_attempts', 'Hozircha davom etayotgan urinishlar yo‘q.')}</p>
            ) : (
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
            )
          )}

          {libraryTab === 'pending' && (
            (data.pending_reviews?.length ?? 0) === 0 ? (
              <p className="muted small">{t('rash_no_pending_reviews', 'Tekshirilishini kutayotgan natijalar yo‘q.')}</p>
            ) : (
              <ul className="uzc-tests">
                {data.pending_reviews!.map((pr) => (
                  <li key={pr.result_id}>
                    <Link to={`/results/${pr.result_id}`}>{pr.title}</Link>
                    <span className="muted small">
                      {pr.state} {pr.objective_raw !== null ? `· ${pr.objective_raw}/49` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            )
          )}

          {libraryTab === 'certificates' && (
            (data.certificates?.length ?? 0) === 0 ? (
              <p className="muted small">{t('rash_certs_empty', 'Hozircha tasdiqlangan GRANDEC mock sertifikatlari mavjud emas.')}</p>
            ) : (
              <ul className="uzc-tests">
                {data.certificates!.map((c) => (
                  <li key={c.id}>
                    <div>
                      <strong>{c.test_title}</strong> · <code>{c.certificate_number}</code> ({c.score ?? '—'} {c.level})
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <Link className="btn sm secondary" to={c.verify_url}>{t('verify', 'Tekshirish')}</Link>
                    </div>
                  </li>
                ))}
              </ul>
            )
          )}
        </section>

        <section className="uzc-tracks" aria-label={t('uzc_tracks', 'Exam tracks')}>
          {data.tracks.map((track) => (
            <article key={track.key} className="card uzc-track">
              <header>
                <h2>{subject === 'law' && track.key === 'national_certificate'
                  ? t('rash2_law_practice') : t(`uzc_track_${track.key}`, track.key)}</h2>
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
              <Link className="btn sm" to={`/tests?subject=${subject}`}>{t('uzc_open_catalogue', 'Open catalogue')}</Link>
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

          <section className="card uzc-section" aria-labelledby="uzc-revision">
            <h2 id="uzc-revision">{t('uzc_revision', 'Smart Revision')}</h2>
            <dl className="pt-preview">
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
              <Link className="btn secondary sm" to="/learning">{t('lp_start_review', 'Start review')}</Link>
            </div>
          </section>

          {(isUzbek || data.essays.assignments.length > 0 || data.essays.graded_count > 0) && <section className="card uzc-section" aria-labelledby="uzc-essays">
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
          </section>}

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

        {/* Student Mistake Notebook 2.0 (Transparent Spaced Review + Isolated Retry) */}
        <section className="card" style={{ marginTop: 16 }} aria-labelledby="uzc-mistakes">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <div>
              <h2 id="uzc-mistakes">{t('rash_mistake_notebook', 'Xatolar Daftari 2.0 (Mistake Notebook)')}</h2>
              <p className="muted small">
                {t(
                  'rash_mistake_notebook_hint',
                  'Noto‘g‘ri va javobsiz qolgan savollar avtomatik yig‘iladi. Leitner oraliq takrorlash (1/3/7/14/30 kun) va qayta ishlash asl natija va sertifikat ballini o‘zgartirmaydi.',
                )}
              </p>
            </div>
            <button
              type="button"
              className="btn primary sm"
              disabled={retryBusy || !vault || vault.mistakes.length === 0}
              onClick={() => void handleRetryMistakes()}
            >
              {retryBusy ? '…' : t('rash_retry_mistakes_btn', 'Xatolarni qayta ishlash')}
            </button>
          </div>

          {vaultMsg && <p className="small muted" role="status" style={{ marginTop: 8 }}>{vaultMsg}</p>}

          {vault && (
            <>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12, marginBottom: 12 }}>
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}>
                  <option value="unresolved">{t('rash_mistakes_unresolved', 'Hal qilinmagan')} ({vault.unresolved_count})</option>
                  <option value="due">{t('rash_mistakes_due', 'Takrorlash vaqti kelgan')} ({vault.due_count ?? 0})</option>
                  <option value="bookmarked">{t('rash_mistakes_bookmarked', 'Saqlangan')} ({vault.bookmarked_count})</option>
                  <option value="resolved">{t('rash_mistakes_resolved', 'Hal qilingan')} ({vault.resolved_count})</option>
                  <option value="all">{t('all', 'Barchasi')}</option>
                </select>
                <select value={topicFilter} onChange={(e) => setTopicFilter(e.target.value)}>
                  <option value="">{t('rash_all_topics', 'Barcha mavzular')}</option>
                  {vault.weak_topics.map((wt) => (
                    <option key={wt.topic} value={wt.topic}>{wt.topic} ({wt.error_count})</option>
                  ))}
                </select>
                <select value={examFilter} onChange={(e) => setExamFilter(e.target.value)}>
                  <option value="">{t('rash_all_exams', 'Barcha imtihonlar')}</option>
                  {vault.available_exams.map((ex) => (
                    <option key={ex.test_id} value={ex.test_id}>{ex.title}</option>
                  ))}
                </select>
              </div>

              {vault.mistakes.length === 0 ? (
                <p className="muted small">{t('rash_mistakes_empty', 'Tanlangan filtr bo‘yicha xatolar topilmadi.')}</p>
              ) : (
                <div style={{ display: 'grid', gap: 10 }}>
                  {vault.mistakes.slice(0, 25).map((m) => (
                    <article
                      key={`${m.question_id}-${m.attempt_id}`}
                      style={{
                        border: '1px solid var(--border, #e5e7eb)',
                        borderRadius: 10,
                        padding: 12,
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <strong className="small">
                          #{m.rash_label || m.question_number} · {m.test_title} · {m.topic}
                          {m.box !== undefined && (
                            <span className="muted">
                              {' '}· Box {m.box} ({m.interval_days ?? 1}d{m.is_due ? ' · due' : ''})
                            </span>
                          )}
                        </strong>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className={`btn sm ${m.is_bookmarked ? 'primary' : 'secondary'}`}
                            onClick={() => void toggleMistakeFlag(m.question_id, { is_bookmarked: !m.is_bookmarked })}
                          >
                            {m.is_bookmarked ? '★' : '☆'} {t('rash_bookmark', 'Saqlash')}
                          </button>
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => void recordSpacedReview(m.question_id, true)}
                          >
                            ✓ {t('rash_remembered_btn', 'Esladim')}
                          </button>
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => void recordSpacedReview(m.question_id, false)}
                          >
                            ↻ {t('rash_needs_practice_btn', 'Qayta mashq')}
                          </button>
                          <button
                            type="button"
                            className={`btn sm ${m.is_resolved ? 'primary' : 'secondary'}`}
                            onClick={() => void toggleMistakeFlag(m.question_id, { is_resolved: !m.is_resolved })}
                          >
                            {m.is_resolved ? '✓ ' + t('rash_resolved', 'Tuzatildi') : t('rash_mark_resolved', 'Tuzatildi deb belgilash')}
                          </button>
                        </div>
                      </div>
                      {m.passage_excerpt && (
                        <p className="muted small" style={{ marginTop: 6 }}>
                          <em>{m.passage_title}{m.fragment ? ` [${m.fragment}]` : ''}:</em> {m.passage_excerpt}
                        </p>
                      )}
                      <p className="small" style={{ marginTop: 6 }}>{m.question_text}</p>
                      <p className="small" style={{ marginTop: 6 }}>
                        <span>{t('rash_your_answer', 'Sizning javobingiz')}: <strong>{m.is_unanswered ? t('rash_unanswered', 'Javobsiz') : m.student_answer}</strong></span>
                        {' · '}
                        <span>{t('rash_correct_answer', 'To‘g‘ri javob')}: <strong>{m.correct_answer || '—'}</strong></span>
                      </p>
                      {m.explanation && <p className="muted small" style={{ marginTop: 4 }}>{m.explanation}</p>}
                      {m.teacher_feedback && <p className="small" style={{ marginTop: 4 }}><strong>{t('rash_teacher_feedback', 'Ustoz izohi')}:</strong> {m.teacher_feedback}</p>}
                    </article>
                  ))}
                </div>
              )}
            </>
          )}
        </section>
      </>}
    </div>
  );
}
