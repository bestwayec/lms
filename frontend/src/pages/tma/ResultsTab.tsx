import { lazy, Suspense, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import ScoringSummaryCard from '../../components/ScoringSummaryCard';
import TmaSiteLink from './TmaSiteLink';
import { useLang } from '../../i18n/LangContext';
import { TmaApi, type TmaAttemptResult, type TmaResultItem } from './api';

const LeaderboardTab = lazy(() => import('./LeaderboardTab'));

type SubjectFilter = 'all' | 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english';
const SUBJECT_PILLS: SubjectFilter[] = ['all', 'uzbek', 'chemistry', 'biology', 'law', 'english'];

export default function ResultsTab() {
  const { t, lang } = useLang();
  const [subject, setSubject] = useState<SubjectFilter>('all');
  const [results, setResults] = useState<TmaResultItem[] | null>(null);
  const [showLeaderboard, setShowLeaderboard] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  const [selectedAttemptId, setSelectedAttemptId] = useState<number | null>(null);
  const [attemptDetail, setAttemptDetail] = useState<TmaAttemptResult | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailErr, setDetailErr] = useState<string | null>(null);

  const selectSubject = (next: SubjectFilter) => {
    setFailed(false);
    setResults(null);
    setSubject(next);
  };

  useEffect(() => {
    let current = true;
    TmaApi.results(subject)
      .then((response) => {
        if (current) {
          setFailed(false);
          setResults(response.results ?? []);
        }
      })
      .catch(() => {
        if (current) setFailed(true);
      });
    return () => {
      current = false;
    };
  }, [subject, retry]);

  const openAttemptBreakdown = (attemptId: number) => {
    setSelectedAttemptId(attemptId);
    setAttemptDetail(null);
    setDetailErr(null);
    setDetailLoading(true);
    TmaApi.attemptResult(attemptId)
      .then(setAttemptDetail)
      .catch((e) => setDetailErr(e instanceof Error ? e.message : t('tma_loading_error')))
      .finally(() => setDetailLoading(false));
  };

  if (selectedAttemptId !== null) {
    return (
      <section className="tma-slide" style={{ display: 'grid', gap: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <h2 className="tma-h3" style={{ margin: 0 }}>{t('tma_result_detail_title')}</h2>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            onClick={() => {
              setSelectedAttemptId(null);
              setAttemptDetail(null);
            }}
          >
            {t('tma_result_close')}
          </button>
        </div>

        {detailLoading && <div className="tma-skel" role="status" aria-label={t('loading')} />}
        {detailErr && <div className="tma-err" role="alert">{detailErr}</div>}

        {attemptDetail && (
          <div style={{ display: 'grid', gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800, color: 'var(--tma-ink)' }}>
              {attemptDetail.test_title}
            </h3>

            <ScoringSummaryCard
              data={{
                ...attemptDetail,
                test_subject: attemptDetail.subject,
                max_score: attemptDetail.max_score ?? attemptDetail.total_questions,
              }}
            />

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <TmaSiteLink
                to={`/learning?subject=${encodeURIComponent(attemptDetail.subject || 'all')}#mistakes`}
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              >
                {t('tma_open_web_mistakes')}
              </TmaSiteLink>
              <TmaSiteLink
                to={`/learning?subject=${encodeURIComponent(attemptDetail.subject || 'all')}`}
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              >
                {t('tma_open_web_revision')}
              </TmaSiteLink>
            </div>

            <div className="tma-card" style={{ display: 'grid', gap: 10 }}>
              <h4 style={{ margin: 0, fontSize: 14, fontWeight: 800 }}>{t('tma_question_breakdown')}</h4>
              {!attemptDetail.question_details || attemptDetail.question_details.length === 0 ? (
                <p className="tma-sub" style={{ margin: 0 }}>{t('tma_no_questions_detail')}</p>
              ) : (
                <div style={{ display: 'grid', gap: 8 }}>
                  {attemptDetail.question_details.map((qd, idx) => (
                    <div
                      key={qd.id ?? idx}
                      style={{
                        padding: 10,
                        borderRadius: 12,
                        background: 'var(--tma-elevated)',
                        border: `1px solid ${qd.is_correct ? 'var(--st-emerald-border)' : 'var(--st-danger-border)'}`,
                        display: 'grid',
                        gap: 4,
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                        <strong style={{ fontSize: 12.5 }}>
                          #{qd.order ?? idx + 1}
                        </strong>
                        <span className={`st-pill ${qd.is_correct ? 'st-pill--emerald' : 'st-pill--danger'}`}>
                          {qd.is_correct ? '✓' : '✕'}
                        </span>
                      </div>
                      <p style={{ margin: 0, fontSize: 13, lineHeight: 1.4 }}>{qd.question_text}</p>
                      {qd.explanation && (
                        <p className="tma-sub" style={{ margin: 0 }}>{qd.explanation}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </section>
    );
  }

  return (
    <section className="tma-slide">
      <h2 className="tma-h3">{t('tma_nav_results')}</h2>
      <div className="tma-chips-row">
        <button
          type="button"
          className={`tma-chip ${!showLeaderboard ? 'on' : ''}`}
          aria-pressed={!showLeaderboard}
          onClick={() => setShowLeaderboard(false)}
        >
          {t('tma_nav_results')}
        </button>
        <button
          type="button"
          className={`tma-chip ${showLeaderboard ? 'on' : ''}`}
          aria-pressed={showLeaderboard}
          onClick={() => setShowLeaderboard(true)}
        >
          {t('tma_nav_rating')}
        </button>
      </div>

      {!showLeaderboard && (
        <div className="st-chip-row" style={{ marginBottom: 12 }} role="tablist" aria-label={t('all_subjects')}>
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

      {showLeaderboard ? (
        <Suspense fallback={<div className="tma-skel" role="status" aria-label={t('loading')} />}>
          <LeaderboardTab />
        </Suspense>
      ) : failed ? (
        <div className="tma-err" role="alert">
          {t('tma_loading_error')}{' '}
          <button
            type="button"
            className="tma-chip"
            onClick={() => {
              setFailed(false);
              setRetry((n) => n + 1);
            }}
          >
            {t('retry')}
          </button>
        </div>
      ) : !results ? (
        <div className="tma-skel" role="status" aria-label={t('loading')} />
      ) : !results.length ? (
        <p className="tma-empty">{t('tma_no_results')}</p>
      ) : (
        <div className="tma-list">
          {results.map((result, idx) => {
            const subj = result.subject || 'uzbek';
            const cardBody = (
              <div style={{ display: 'grid', gap: 10 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                  <div className="tma-grow">
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 4 }}>
                      <span className={`st-pill ${result.is_english ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                        {t(`subject_${subj}`, subj)}
                      </span>
                    </div>
                    <p className="tma-title">{result.test_title}</p>
                    {result.calculated_at && (
                      <time className="tma-sub" dateTime={result.calculated_at}>
                        {new Date(result.calculated_at).toLocaleDateString(lang)}
                      </time>
                    )}
                  </div>
                  <span className="st-font-mono" style={{ fontSize: 15, fontWeight: 800 }}>
                    {Math.round(Number(result.percentage))}%
                  </span>
                </div>

                <ScoringSummaryCard
                  compact
                  data={{
                    ...result,
                    test_subject: result.subject,
                    score: result.correct_answers,
                    max_score: result.total_questions,
                  }}
                />
              </div>
            );

            if (result.attempt_id) {
              return (
                <button
                  key={result.id ?? result.attempt_id ?? idx}
                  type="button"
                  className="tma-card tma-press"
                  onClick={() => openAttemptBreakdown(result.attempt_id as number)}
                >
                  {cardBody}
                </button>
              );
            }

            if (result.id && result.is_rash) {
              return (
                <Link className="tma-card tma-press" key={result.id} to={`/tma/results/${result.id}`} style={{ display: 'block', textDecoration: 'none' }}>
                  {cardBody}
                </Link>
              );
            }

            return result.id ? (
              <TmaSiteLink className="tma-card tma-press" key={result.id} to={`/results/${result.id}`} style={{ display: 'block', textDecoration: 'none' }}>
                {cardBody}
              </TmaSiteLink>
            ) : null;
          })}
        </div>
      )}
    </section>
  );
}
