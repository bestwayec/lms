import { useEffect, useState } from 'react';
import ScoringSummaryCard from '../../components/ScoringSummaryCard';
import MistakeNotebookSection from '../../components/MistakeNotebookSection';
import TmaAssignedSection from '../../components/tma/TmaAssignedSection';
import TmaSiteLink from './TmaSiteLink';
import { useLang } from '../../i18n/LangContext';
import { RashApi, type MistakeVaultData } from '../../lib/rash';
import type { TmaAssignedItem } from '../../lib/assignmentHub';
import { TmaApi, tmaErrorMessage } from './api';
import type { TmaProfile, TmaResultItem, TmaTestSummary } from './api';

const DIFF_CLASS: Record<string, string> = {
  easy: 'tma-diff-easy',
  medium: 'tma-diff-medium',
  hard: 'tma-diff-hard',
};

type SubjectFilter = 'all' | 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english';
const SUBJECT_PILLS: SubjectFilter[] = ['all', 'uzbek', 'chemistry', 'biology', 'law', 'english'];

export default function Home({
  profile,
  role = 'student',
  onProfileLoaded,
  onOpenTest,
  onNavigateClassroom,
  onNavigateSubjects,
  onOpenResultsTab,
  onOpenEssay,
}: {
  profile: TmaProfile | null;
  role?: 'admin' | 'teacher' | 'student';
  onProfileLoaded: (p: TmaProfile) => void;
  onOpenTest: (testId: number) => void;
  onNavigateClassroom?: () => void;
  onNavigateSubjects?: () => void;
  onOpenResultsTab?: () => void;
  onOpenEssay?: (topicId?: number) => void;
}) {
  const { t } = useLang();
  const [subject, setSubject] = useState<SubjectFilter>('all');
  const [tests, setTests] = useState<TmaTestSummary[] | null>(null);
  const [results, setResults] = useState<TmaResultItem[] | null>(null);
  const [assignedItems, setAssignedItems] = useState<TmaAssignedItem[]>([]);
  const [vaultSummary, setVaultSummary] = useState<MistakeVaultData | null>(null);
  const [showRevision, setShowRevision] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([
      profile ? Promise.resolve(profile) : TmaApi.profile(),
      TmaApi.tests(subject),
      TmaApi.results(subject),
      role === 'student' ? TmaApi.assignedItems('all').catch(() => ({ results: [] })) : Promise.resolve({ results: [] }),
    ])
      .then(([p, ts, rs, hwRes]) => {
        if (!alive) return;
        if (!profile) onProfileLoaded(p);
        setTests(ts.tests ?? []);
        setResults(rs.results ?? []);
        setAssignedItems(hwRes.results ?? []);
      })
      .catch((e) => {
        if (alive && !tests) setError(tmaErrorMessage(e, t('tma_loading_error')));
      });

    if (role === 'student') {
      RashApi.mistakeVault({ subject: subject === 'all' ? undefined : subject })
        .then((v) => {
          if (alive) setVaultSummary(v);
        })
        .catch(() => {});
    }

    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subject]);

  if (error) return <div className="tma-err">{error}</div>;
  if (!profile || !tests || !results) {
    return (
      <div className="tma-list">
        <div className="tma-skel" />
        <div className="tma-skel" />
      </div>
    );
  }

  const streak = profile.current_streak ?? profile.stats.current_streak ?? 0;
  const weeklyXp = profile.weekly_xp ?? profile.stats.weekly_xp ?? 0;
  const league = profile.weekly_league ?? profile.stats.weekly_league ?? 'Bronze';

  const diffLabel = (diff: string) => {
    if (diff === 'easy' || diff === 'medium' || diff === 'hard') return t(`tl_diff_${diff}`);
    return diff;
  };

  if (showRevision) {
    return (
      <div className="tma-slide" style={{ display: 'grid', gap: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <h2 className="tma-h3" style={{ margin: 0 }}>{t('tma_revision_title')}</h2>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            onClick={() => setShowRevision(false)}
          >
            {t('tma_result_close')}
          </button>
        </div>
        <MistakeNotebookSection
          subject={subject}
          onSubjectChange={(next) => setSubject(next)}
        />
        <TmaSiteLink to="/learning?subject=all" className="st-btn-3d st-btn-3d--emerald">
          {t('tma_open_web_revision')} →
        </TmaSiteLink>
      </div>
    );
  }

  return (
    <div className="tma-slide" style={{ display: 'grid', gap: 14 }}>
      {/* Student Mistake Notebook & Leitner Spaced Repetition Card */}
      {role === 'student' && (
        <section
          className="st-card"
          style={{
            display: 'grid',
            gap: 10,
            borderTop: '3px solid var(--st-emerald)',
            padding: 14,
          }}
          aria-label={t('tma_revision_title')}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8, flexWrap: 'wrap' }}>
            <div>
              <strong style={{ fontSize: 15 }}>{t('tma_revision_title')}</strong>
              <p className="tma-sub" style={{ margin: '2px 0 0' }}>{t('tma_revision_sub')}</p>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <span className="st-pill st-pill--amber st-font-mono">
                {t('tma_due_badge').replace('{n}', String(vaultSummary?.due_count ?? 0))}
              </span>
              <span className="st-pill st-pill--neutral st-font-mono">
                {vaultSummary?.unresolved_count ?? 0} {t('tma_mistake_badge')}
              </span>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              onClick={() => setShowRevision(true)}
            >
              {t('tma_open_web_mistakes')}
            </button>
            <TmaSiteLink to="/learning?subject=all" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              {t('tma_open_web_revision')}
            </TmaSiteLink>
          </div>
        </section>
      )}

      {/* Streak & League Spotlight */}
      {role === 'student' && (
        <div
          className="st-card"
          style={{
            background: 'var(--tma-streak-bg)',
            borderColor: 'var(--tma-streak-border)',
            padding: 14,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 24 }}>🔥</span>
              <div>
                <p style={{ margin: 0, fontWeight: 800, fontSize: 14.5, color: 'var(--tma-streak-title)' }}>
                  {streak} {t('tma_days_suffix')} · {t('tma_streak_label')}
                </p>
                <p style={{ margin: '2px 0 0', fontSize: 12, color: 'var(--tma-streak-sub)' }}>
                  +{weeklyXp} {t('tma_lb_weekly_xp')}
                </p>
              </div>
            </div>
            <span className="st-pill st-pill--gold">🏆 {league}</span>
          </div>
        </div>
      )}

      {/* 5-Subject Filter Pill Strip */}
      <div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
          <h2 className="tma-h3" style={{ margin: 0 }}>{t('available_tests')}</h2>
          <span className="tma-sub st-font-mono">
            {tests.length} {t('tma_available_count')}
          </span>
        </div>
        <div className="st-chip-row" role="tablist" aria-label={t('all_subjects')}>
          {SUBJECT_PILLS.map((sf) => (
            <button
              key={sf}
              type="button"
              role="tab"
              aria-selected={subject === sf}
              className={`st-chip${subject === sf ? ' is-active' : ''}`}
              style={{ minHeight: 34, padding: '0 12px', fontSize: 12.5 }}
              onClick={() => setSubject(sf)}
            >
              {sf === 'all' ? t('tma_filter_all') : t(`subject_${sf}`)}
            </button>
          ))}
        </div>
      </div>

      {/* Dedicated "Tayinlanganlar" (Assigned to Me) Section */}
      {role === 'student' && (
        <TmaAssignedSection
          items={assignedItems}
          subject={subject}
          onOpenTest={onOpenTest}
          onOpenEssay={onOpenEssay}
          limit={4}
        />
      )}

      {/* Quick Test Cards */}
      <div className="tma-list" style={{ marginBottom: 4 }}>
        {tests.length === 0 && <div className="tma-empty">{t('tma_no_tests')}</div>}
        {tests.slice(0, 10).map((item) => {
          const isEn = Boolean(item.is_english || item.subject === 'english');
          const subj = item.subject || 'uzbek';
          return (
            <button key={item.id} type="button" onClick={() => onOpenTest(item.id)} className="tma-card tma-press" style={{ padding: 12 }}>
              <div className="tma-row">
                <div className="tma-grow">
                  <p className="tma-title">{item.title}</p>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginTop: 5 }}>
                    <span className={`st-pill ${isEn ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                      {t(`subject_${subj}`, subj)}
                    </span>
                    <span className={`st-pill ${isEn ? 'st-pill--indigo' : 'st-pill--neutral'}`}>
                      {isEn ? t('cat_badge_english') : t('cat_badge_rasch')}
                    </span>
                    <span className={`tma-badge ${DIFF_CLASS[item.difficulty] ?? ''}`}>
                      {diffLabel(item.difficulty)}
                    </span>
                    <span className="tma-sub st-font-mono">
                      {item.total_questions} {t('tma_questions_count')} ·{' '}
                      {item.time_limit_minutes ? `${item.time_limit_minutes} ${t('tma_minutes_short')}` : t('tma_unlimited')}
                    </span>
                  </div>
                </div>
                <span aria-hidden="true" style={{ color: 'var(--tma-muted)', fontSize: 14 }}>→</span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Classroom & Subject Centers Entry */}
      {onNavigateClassroom && (
        <button type="button" onClick={onNavigateClassroom} className="tma-card tma-press tma-classroom-entry">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 22 }}>🏫</span>
              <div>
                <p style={{ margin: 0, fontWeight: 700, fontSize: 14, color: 'var(--tma-info-title)' }}>
                  {t('my_classrooms')}
                </p>
                <p style={{ margin: '2px 0 0', fontSize: 12, color: 'var(--tma-info-sub)' }}>
                  {t('tma_classroom_subtitle')}
                </p>
              </div>
            </div>
            <span style={{ color: 'var(--tma-info-sub)', fontWeight: 700, fontSize: 14 }}>→</span>
          </div>
        </button>
      )}

      {onNavigateSubjects && (
        <button type="button" onClick={onNavigateSubjects} className="tma-card tma-press tma-uzbek-entry" style={{ marginBottom: 0 }}>
          <span className="tma-uzbek-entry__icon" aria-hidden="true">📘</span>
          <span className="tma-uzbek-entry__text">
            <b>{t('rash2_subject_centers')}</b>
            <span>{t('rash2_subject_center_intro')}</span>
          </span>
          <span aria-hidden="true">→</span>
        </button>
      )}

      {/* English Learning Center Quick Access */}
      <div className="tma-card" style={{ padding: 14 }}>
        <div style={{ display: 'grid', gap: 8 }}>
          <div>
            <strong style={{ fontSize: '0.92rem' }}>{t('english_center_title')}</strong>
            <p style={{ margin: '2px 0 0', fontSize: 12, color: 'var(--tma-muted)' }}>
              {role === 'teacher' ? t('tma_eng_teacher_hint') : t('tma_eng_student_hint')}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {role === 'teacher' ? (
              <TmaSiteLink to="/teacher/english" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
                {t('ten_workspace_title')} →
              </TmaSiteLink>
            ) : (
              <>
                <TmaSiteLink to="/english" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
                  {t('english_center_title')}
                </TmaSiteLink>
                <TmaSiteLink to="/vocabulary" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                  {t('voc_studio_title')}
                </TmaSiteLink>
                <TmaSiteLink to="/grammar" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                  {t('gram_studio_title')}
                </TmaSiteLink>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Top Stats */}
      <div className="tma-grid2" style={{ marginBottom: 0 }}>
        <div className="tma-stat">
          <p>{t('tma_tests')}</p>
          <b>{profile.stats.tests_taken ?? 0}</b>
        </div>
        <div className="tma-stat">
          <p>{t('tma_stats_essays')}</p>
          <b style={{ color: 'var(--tma-green)' }}>{profile.stats.essays_written ?? 0}</b>
        </div>
        <div className="tma-stat">
          <p>{t('tma_stats_passed')}</p>
          <b style={{ color: 'var(--tma-green)' }}>{profile.stats.tests_passed ?? 0}</b>
        </div>
        <div className="tma-stat">
          <p>{t('tma_stats_certs')}</p>
          <b style={{ color: 'var(--tma-gold)' }}>{profile.stats.certificates ?? 0}</b>
        </div>
      </div>

      {/* Recent Results with distinct Rasch vs English cards */}
      <div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
          <h3 className="tma-h3" style={{ margin: 0 }}>{t('recent_results')}</h3>
          {onOpenResultsTab && (
            <button type="button" onClick={onOpenResultsTab} style={{ background: 'none', border: 0, color: 'var(--st-emerald)', fontWeight: 800, fontSize: 12.5, cursor: 'pointer' }}>
              {t('dsh_recent_all')} →
            </button>
          )}
        </div>
        <div className="tma-list" style={{ marginBottom: 0 }}>
          {results.length === 0 && <div className="tma-empty">{t('tma_no_results')}</div>}
          {results.slice(0, 5).map((r, i) => (
            <div key={r.id ?? i} className="tma-card" style={{ padding: 12, display: 'grid', gap: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <div className="tma-grow">
                  <p className="tma-title">{r.test_title}</p>
                  <p className="tma-sub st-font-mono">
                    {r.correct_answers}/{r.total_questions} {t('tma_correct')}
                  </p>
                </div>
                <span className={`tma-score ${r.is_passed ? 'tma-ok' : 'tma-bad'} st-font-mono`}>{Math.round(r.percentage)}%</span>
              </div>
              <ScoringSummaryCard
                compact
                data={{
                  ...r,
                  test_subject: r.subject,
                  score: r.correct_answers,
                  max_score: r.total_questions,
                }}
              />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
