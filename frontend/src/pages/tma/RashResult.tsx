import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../../lib/api';
import { useLang } from '../../i18n/LangContext';
import ScoringSummaryCard from '../../components/ScoringSummaryCard';
import RashEssayReview from '../../components/RashEssayReview';
import ResultBreakdown from '../../components/ResultBreakdown';
import TmaSiteLink from './TmaSiteLink';
import FooterCredit from '../../components/FooterCredit';
import type { ReviewQuestion } from '../../lib/review';
import type { ResultPresentationInput } from '../../lib/resultPresentation';
import './Tma.css';

interface Assessment extends ResultPresentationInput {
  scoring_version: string;
  test_title: string;
  attempt_id: number;
  correct_answers: number;
  total_questions: number;
  question_details?: ReviewQuestion[];
  teacher_feedback?: { kind: string; text: string }[];
  rash_assessment?: {
    state: string;
    level: string;
    score: string | null;
    theta?: string | number | null;
    person_se?: string | number | null;
    scoring_state?: string | null;
    scoring_tier?: string | null;
    official_national_equivalence?: boolean | null;
    model_type?: string;
    objective_steps?: number[];
  };
}

export default function RashResult() {
  const { id = '' } = useParams();
  const { t } = useLang();
  const [result, setResult] = useState<Assessment>();
  const [failed, setFailed] = useState(false);
  const [revision, retry] = useState(0);

  useEffect(() => {
    let active = true;
    api<Assessment>('/api/results/' + id + '/detail/')
      .then((next) => {
        if (active) setResult(next);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [id, revision]);

  return (
    <div className="tma-root">
      <main className="tma-wrap tma-main" id="main-content">
        <Link className="tma-btn tma-btn-card" to="/tma/?tab=results" style={{ marginBottom: 14, textDecoration: 'none' }}>
          ← {t('my_results')}
        </Link>
        {failed ? (
          <p className="tma-err" role="alert">
            {t('tma_loading_error')}{' '}
            <button
              type="button"
              className="tma-chip"
              onClick={() => {
                setFailed(false);
                retry(revision + 1);
              }}
            >
              {t('retry')}
            </button>
          </p>
        ) : !result ? (
          <p role="status">{t('loading')}</p>
        ) : (
          <div style={{ display: 'grid', gap: 12 }}>
            <h1 className="tma-h3" style={{ fontSize: 17, textTransform: 'none', color: 'var(--tma-ink)', margin: 0 }}>
              {result.test_title}
            </h1>

            <ScoringSummaryCard
              data={{
                ...result,
                score: result.score ?? result.correct_answers,
                max_score: result.max_score ?? result.total_questions,
              }}
            />

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 140px), 1fr))', gap: 8 }}>
              <TmaSiteLink
                to={`/learning?subject=${encodeURIComponent(result.test_subject || result.subject || 'all')}#mistakes`}
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              >
                {t('tma_open_web_mistakes')}
              </TmaSiteLink>
              <TmaSiteLink
                to={`/learning?subject=${encodeURIComponent(result.test_subject || result.subject || 'all')}`}
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              >
                {t('tma_open_web_revision')}
              </TmaSiteLink>
            </div>

            {!result.is_english && result.rash_assessment?.objective_steps?.length === 2 && (
              <div className="tma-card">
                <p style={{ margin: 0, fontSize: 13.5, fontVariantNumeric: 'tabular-nums' }}>
                  {t('rash_pcm_objective_steps')}{' '}
                  <strong>{result.rash_assessment.objective_steps.join('/')}</strong>
                </p>
              </div>
            )}

            {!result.is_english &&
              (result.test_subject || result.subject || 'uzbek') === 'uzbek' &&
              result.scoring_version?.startsWith('rash:') &&
              result.rash_assessment?.state !== 'practice' && (
                <RashEssayReview key={result.attempt_id} attemptId={result.attempt_id} />
              )}

            {!!result.question_details?.length && (
              <ResultBreakdown details={result.question_details} feedback={result.teacher_feedback} />
            )}
          </div>
        )}
        <FooterCredit compact />
      </main>
    </div>
  );
}
