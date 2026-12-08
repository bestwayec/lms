import { useEffect, useState } from 'react';
import { useLang } from '../../i18n/LangContext';
import TmaAssignedSection from '../../components/tma/TmaAssignedSection';
import type { TmaAssignedItem } from '../../lib/assignmentHub';
import { TmaApi, tmaErrorMessage } from './api';
import type { TmaTestSummary } from './api';
import Essays from './Essays';

const DIFF_CLASS: Record<string, string> = {
  easy: 'tma-diff-easy',
  medium: 'tma-diff-medium',
  hard: 'tma-diff-hard',
};

type SubjectFilter = 'all' | 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english';
type Mode = 'all' | 'topic_test' | 'attestation' | 'full_mock' | 'national_cert' | 'essays';

const SUBJECT_PILLS: SubjectFilter[] = ['all', 'uzbek', 'chemistry', 'biology', 'law', 'english'];

export default function TestsTab({
  onOpenTest,
  setBackHandler,
  initialMode = 'all',
}: {
  onOpenTest: (testId: number) => void;
  setBackHandler: (fn: (() => void) | null) => void;
  initialMode?: Mode;
}) {
  const { t } = useLang();
  const [subject, setSubject] = useState<SubjectFilter>('all');
  const [mode, setMode] = useState<Mode>(initialMode);
  const [tests, setTests] = useState<TmaTestSummary[] | null>(null);
  const [assignedItems, setAssignedItems] = useState<TmaAssignedItem[]>([]);
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);
  const loading = tests === null && error === null;

  const selectSubject = (next: SubjectFilter) => {
    setTests(null);
    setError(null);
    setSubject(next);
  };

  useEffect(() => {
    let alive = true;
    Promise.all([
      TmaApi.tests(subject),
      TmaApi.assignedItems('all').catch(() => ({ results: [] })),
    ])
      .then(([ts, hwRes]) => {
        if (!alive) return;
        setTests(ts.tests ?? []);
        setAssignedItems(hwRes.results ?? []);
        setError(null);
      })
      .catch((e) => {
        if (alive) setError(tmaErrorMessage(e, t('tma_loading_error')));
      });
    return () => {
      alive = false;
    };
  }, [subject, t]);

  const filtered = (tests ?? []).filter((item) => {
    const matchCat = mode === 'all' || item.assessment_category === mode;
    const matchSearch = !search.trim() || item.title.toLowerCase().includes(search.toLowerCase());
    return matchCat && matchSearch;
  });

  const diffLabel = (diff: string) => {
    if (diff === 'easy' || diff === 'medium' || diff === 'hard') return t(`tl_diff_${diff}`);
    return diff;
  };

  return (
    <div className="tma-slide">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
        <h2 style={{ fontSize: 18, fontWeight: 800, margin: 0 }}>{t('tma_tests')}</h2>
        {mode !== 'essays' && (
          <span className="st-pill st-pill--amber st-font-mono">
            {filtered.length} {t('tma_tests_count')}
          </span>
        )}
      </div>

      {/* 5-Subject Filter Pill Strip (wired directly to /tma/api/tests/?subject=...) */}
      {mode !== 'essays' && (
        <div className="st-chip-row" style={{ marginBottom: 10 }} role="tablist" aria-label={t('all_subjects')}>
          {SUBJECT_PILLS.map((sf) => (
            <button
              key={sf}
              type="button"
              role="tab"
              aria-selected={subject === sf}
              className={`st-chip${subject === sf ? ' is-active' : ''}`}
              style={{ minHeight: 34, padding: '0 12px', fontSize: 12.5 }}
              onClick={() => selectSubject(sf)}
            >
              {sf === 'all' ? t('tma_filter_all') : t(`subject_${sf}`)}
            </button>
          ))}
        </div>
      )}

      {/* Assessment Category Chips Bar */}
      <div className="tma-chips-row">
        <button type="button" className={`tma-chip ${mode === 'all' ? 'on' : ''}`} onClick={() => setMode('all')}>
          {t('all_categories')}
        </button>
        <button type="button" className={`tma-chip ${mode === 'topic_test' ? 'on' : ''}`} onClick={() => setMode('topic_test')}>
          {t('cat_topic_test')}
        </button>
        <button type="button" className={`tma-chip ${mode === 'attestation' ? 'on' : ''}`} onClick={() => setMode('attestation')}>
          {t('cat_attestation')}
        </button>
        <button type="button" className={`tma-chip ${mode === 'full_mock' ? 'on' : ''}`} onClick={() => setMode('full_mock')}>
          {t('cat_full_mock')}
        </button>
        <button type="button" className={`tma-chip ${mode === 'national_cert' ? 'on' : ''}`} onClick={() => setMode('national_cert')}>
          {t('cat_national_cert')}
        </button>
        <button type="button" className={`tma-chip ${mode === 'essays' ? 'on' : ''}`} onClick={() => setMode('essays')}>
          {t('cat_essays')}
        </button>
      </div>

      {mode === 'essays' ? (
        <Essays setBackHandler={setBackHandler} />
      ) : (
        <>
          <div style={{ marginBottom: 12 }}>
            <input
              className="tma-input"
              placeholder={t('tma_search_tests')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          {error && <div className="tma-err">{error}</div>}

          {loading && (
            <div className="tma-list">
              <div className="tma-skel" />
              <div className="tma-skel" />
            </div>
          )}

          {!loading && (
            <div style={{ display: 'grid', gap: 14 }}>
              {mode === 'all' && !search.trim() && (
                <TmaAssignedSection
                  items={assignedItems}
                  subject={subject}
                  onOpenTest={onOpenTest}
                  onOpenEssay={() => setMode('essays')}
                />
              )}

              <div className="tma-list">
              {filtered.length === 0 && (
                <div className="tma-empty">{search ? t('tma_search_empty') : t('tma_no_tests')}</div>
              )}
              {filtered.map((item) => {
                const isEn = Boolean(item.is_english || item.subject === 'english');
                const subj = item.subject || 'uzbek';
                return (
                  <button key={item.id} type="button" onClick={() => onOpenTest(item.id)} className="tma-card tma-press">
                    <div className="tma-row">
                      <div className="tma-grow">
                        <p className="tma-title">{item.title}</p>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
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
            </div>
          )}
        </>
      )}
    </div>
  );
}
