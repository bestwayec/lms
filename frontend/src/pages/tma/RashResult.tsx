import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../../lib/api';
import { useLang } from '../../i18n/LangContext';
import RashEssayReview from '../../components/RashEssayReview';
import ResultBreakdown from '../../components/ResultBreakdown';
import type { ReviewQuestion } from '../../lib/review';
import './Tma.css';

interface Assessment {
  scoring_version: string;
  test_title: string;
  attempt_id: number;
  correct_answers: number;
  total_questions: number;
  question_details?: ReviewQuestion[];
  teacher_feedback?: { kind: string; text: string }[];
  rash_assessment?: { state: string; level: string; score: string | null; model_type?: string; objective_steps?: number[] };
}

export default function RashResult() {
  const { id = '' } = useParams();
  const { t } = useLang();
  const [result, setResult] = useState<Assessment>();
  const [failed, setFailed] = useState(false);
  const [revision, retry] = useState(0);

  useEffect(() => {
    let active = true;
    api<Assessment>('/api/results/' + id + '/detail/').then((next) => {
      if (active && next.scoring_version.startsWith('rash:')) setResult(next);
      else if (active) setFailed(true);
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [id, revision]);

  return (
    <div className="tma-root">
      <main className="tma-wrap tma-main" id="main-content">
        <Link className="tma-btn tma-btn-card" to="/tma/?tab=results">{t('my_results')}</Link>
        {failed ? (
          <p className="tma-err" role="alert">
            {t('tma_loading_error')}{' '}
            <button className="tma-chip" onClick={() => { setFailed(false); retry(revision + 1); }}>{t('retry')}</button>
          </p>
        ) : !result ? <p role="status">{t('loading')}</p> : <>
          <h1 className="tma-h3">{result.test_title}</h1>
          <div className="tma-card">
            <p>{t('rash_objective_raw')} <strong>{result.correct_answers}/{result.total_questions}</strong></p>
            {result.rash_assessment?.objective_steps?.length === 2 && <p>
              {t('rash_pcm_objective_steps')} <strong>{result.rash_assessment.objective_steps.join('/')}</strong>
            </p>}
            {result.rash_assessment?.state === 'final' && (
              <p>{t(result.rash_assessment.model_type === 'rasch_pcm_1pl' ? 'rash_pcm_mock_result' : 'rash_mock_result')} <strong>{result.rash_assessment.score} {result.rash_assessment.level}</strong></p>
            )}
          </div>
          {result.rash_assessment?.state !== 'practice' && <RashEssayReview key={result.attempt_id} attemptId={result.attempt_id} />}
          {!!result.question_details?.length && <ResultBreakdown details={result.question_details} feedback={result.teacher_feedback} />}
        </>}
      </main>
    </div>
  );
}
