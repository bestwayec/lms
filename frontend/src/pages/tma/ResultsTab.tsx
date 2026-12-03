import { lazy, Suspense, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import TmaSiteLink from './TmaSiteLink';
import { useLang } from '../../i18n/LangContext';
import { TmaApi, type TmaResultItem } from './api';

const LeaderboardTab = lazy(() => import('./LeaderboardTab'));

export default function ResultsTab() {
  const { t, lang } = useLang();
  const [results, setResults] = useState<TmaResultItem[] | null>(null);
  const [showLeaderboard, setShowLeaderboard] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let current = true;
    TmaApi.results()
      .then((response) => { if (current) setResults(response.results); })
      .catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [retry]);

  return (
    <section className="tma-slide">
      <h2 className="tma-h3">{t('tma_nav_results')}</h2>
      <div className="tma-chips-row">
        <button type="button" className={`tma-chip ${!showLeaderboard ? 'on' : ''}`}
          aria-pressed={!showLeaderboard} onClick={() => setShowLeaderboard(false)}>
          {t('tma_nav_results')}
        </button>
        <button type="button" className={`tma-chip ${showLeaderboard ? 'on' : ''}`}
          aria-pressed={showLeaderboard} onClick={() => setShowLeaderboard(true)}>
          {t('tma_nav_rating')}
        </button>
      </div>
      {showLeaderboard ? (
        <Suspense fallback={<div className="tma-skel" role="status" aria-label={t('loading')} />}>
          <LeaderboardTab />
        </Suspense>
      ) : failed ? (
        <div className="tma-err" role="alert">
          {t('tma_loading_error')}{' '}
          <button type="button" className="tma-chip" onClick={() => { setFailed(false); setRetry((n) => n + 1); }}>
            {t('retry')}
          </button>
        </div>
      ) : !results ? (
        <div className="tma-skel" role="status" aria-label={t('loading')} />
      ) : !results.length ? (
        <p className="tma-empty">{t('tma_no_results')}</p>
      ) : (
        <div className="tma-list">
          {results.map((result) => {
            if (!result.id) return null;
            const contents = <>
              <div className="tma-grow">
                <p className="tma-title">{result.test_title}</p>
                {result.calculated_at && <time className="tma-sub" dateTime={result.calculated_at}>
                  {new Date(result.calculated_at).toLocaleDateString(lang)}
                </time>}
              </div>
              <strong>{Math.round(Number(result.percentage))}%</strong>
            </>;
            return result.is_rash
              ? <Link className="tma-card tma-press tma-row" key={result.id} to={`/tma/results/${result.id}`}>{contents}</Link>
              : <TmaSiteLink className="tma-card tma-press tma-row" key={result.id} to={`/results/${result.id}`}>{contents}</TmaSiteLink>;
          })}
        </div>
      )}
    </section>
  );
}
