import RashEssayReview from '../components/RashEssayReview';
import { useCallback, useEffect, useState } from 'react';
import TestAddictiveResults, {
  type BranchInfoData,
  type ShareDataInfo,
  type SubjectAnalysisData,
} from '../components/TestAddictiveResults';
import CefrResultSummary, { type CefrSummary } from './tests/CefrResultSummary';
import QuestionReview from '../components/QuestionReview';
import QuestionIssueButton from '../components/QuestionIssueButton';
import type { ReviewQuestion } from '../lib/review';
import ResultBreakdown from '../components/ResultBreakdown';
import FeedbackPrompt from '../components/FeedbackPrompt';
import { Link, useParams } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  AiTutor,
  type ResultDiagnosticsResponse,
  Results as ResultsApi,
} from '../lib/api';
import {
  formatDuration,
  listResultsPage,
  num,
  type ResultListItem,
  TestsApi,
} from '../lib/testing';

function getBmbBadge(grade?: string, pct?: number, t?: (k: string) => string): {
  grade: string;
  color: string;
  desc: string;
  bg: string;
} {
  let g = grade;
  const p = pct ?? 0;
  if (!g) {
    if (p >= 86) g = 'A+';
    else if (p >= 75) g = 'A';
    else if (p >= 68) g = 'B+';
    else if (p >= 60) g = 'B';
    else if (p >= 53) g = 'C+';
    else if (p >= 46) g = 'C';
    else g = 'Fail';
  }
  switch (g) {
    case 'A+':
      return { grade: 'A+', color: 'var(--success-text)', desc: t ? t('bmb_grade_ap') : 'Maksimal imtiyoz (86–100%)', bg: 'rgba(16, 185, 129, 0.15)' };
    case 'A':
      return { grade: 'A', color: 'var(--success-text)', desc: t ? t('bmb_grade_a') : 'Yuqori daraja (75–85%)', bg: 'rgba(5, 150, 105, 0.15)' };
    case 'B+':
      return { grade: 'B+', color: 'var(--info-text)', desc: t ? t('bmb_grade_bp') : 'Yaxshi daraja (68–74%)', bg: 'rgba(2, 132, 199, 0.15)' };
    case 'B':
      return { grade: 'B', color: 'var(--info-text)', desc: t ? t('bmb_grade_b') : 'Qoniqarli daraja (60–67%)', bg: 'rgba(59, 130, 246, 0.15)' };
    case 'C+':
      return { grade: 'C+', color: 'var(--warning-text)', desc: t ? t('bmb_grade_cp') : 'O‘rtacha daraja (53–59%)', bg: 'rgba(245, 158, 11, 0.15)' };
    case 'C':
      return { grade: 'C', color: 'var(--warning-text)', desc: t ? t('bmb_grade_c') : 'Cheklangan daraja (46–52%)', bg: 'rgba(217, 119, 6, 0.15)' };
    default:
      return { grade: 'Fail', color: 'var(--danger-text)', desc: t ? t('bmb_grade_fail') : 'Sertifikat berilmaydi (<46%)', bg: 'rgba(239, 68, 68, 0.15)' };
  }
}

type QuestionDetail = ReviewQuestion & {
  points: number;
  current_rasch_weight?: number;
  difficulty_logit?: number;
  total_attempts?: number;
  correct_attempts?: number;
};

interface SectionScoreItem {
  section_code: string;
  section_name: string;
  earned: string | number;
  maximum: string | number;
  weight: string | number;
}

interface ResultDetailData extends ResultListItem {
  exam_type?: string;
  show_estimate_notice?: boolean;
  teacher_feedback?: { kind: string; text: string }[];
  exam_profile?: { profile: string; version: string; status: string; kind: string; official_levels: { level: string; min: number; max: number | null }[] | null } | null;
  test?: number;
  cefr_summary?: CefrSummary | null;
  trial_part?: { section_code: string; section_name: string; part: string } | null;
  bmb_grade?: string;
  rasch_score?: string | number;
  max_rasch_score?: string | number;
  rasch_grade?: string;
  rasch_explanation?: string;
  total_questions?: number;
  correct_answers?: number;
  wrong_answers?: number;
  unanswered?: number;
  question_details?: QuestionDetail[];
  grading_status?: string;
  certificate_status?: string;
  objective_score?: string | number;
  writing_score?: string | number;
  scoring_version?: string;
  rash_assessment?: {
    state: string; score: string | null; level: string; essay_raw: string | null;
    objective_standardized: string | null; essay_standardized: string | null; revision: number;
    model_type?: string; objective_steps?: number[];
  } | null;
  rubric_version?: string;
  section_scores?: SectionScoreItem[];
  subject_analysis?: SubjectAnalysisData | null;
  branch_info?: BranchInfoData | null;
  share_data?: ShareDataInfo | null;
  attempt_id?: number | string;
  test_subject?: string;
  certificate_info?: {
    certificate_number: string;
    status: string;
    issued_at?: string;
  } | null;
}

export default function Results() {
  const { t } = useLang();
  // Deep link parity with legacy /results/<id>/: /results/:id preselects it.
  const { id: idParam } = useParams();
  const [results, setResults] = useState<ResultListItem[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [openId, setOpenId] = useState<number | null>(
    idParam && /^\d+$/.test(idParam) ? Number(idParam) : null,
  );
  const [detail, setDetail] = useState<ResultDetailData | null>(null);
  const [detailErr, setDetailErr] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadPage = useCallback(
    async (p: number) => {
      setLoading(true);
      setErr(null);
      try {
        const out = await listResultsPage(p);
        setResults((out.results ?? []) as ResultListItem[]);
        setCount(out.count ?? 0);
        setHasNext(Boolean(out.next));
        setHasPrev(Boolean(out.previous));
      } catch (e) {
        setErr(e instanceof Error ? e.message : t('err_retry_js'));
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    loadPage(page);
  }, [page, loadPage]);

  const toggleDetail = async (id: number) => {
    if (openId === id) {
      setOpenId(null);
      setDetail(null);
      return;
    }
    setOpenId(id);
    await loadDetail(id);
  };

  const loadDetail = async (id: number) => {
    setDetail(null);
    setDetailErr(null);
    setDetailLoading(true);
    try {
      const d = (await ResultsApi.detail(
        String(id),
      )) as unknown as ResultDetailData;
      setDetail(d);
    } catch (e) {
      setDetailErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setDetailLoading(false);
    }
  };

  // Deep-linked /results/:id — fetch its detail on mount.
  useEffect(() => {
    if (openId !== null) void loadDetail(openId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (idParam && /^\d+$/.test(idParam)) {
    return (
      <div style={{ maxWidth: 900, margin: '0 auto', padding: '16px 0' }}>
        <div style={{ marginBottom: 16 }}>
          <Link
            to="/results"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              padding: '8px 16px',
              borderRadius: 12,
              background: 'rgba(255, 255, 255, 0.06)',
              border: '1px solid rgba(255, 255, 255, 0.12)',
              color: '#94A3B8',
              fontSize: 14,
              fontWeight: 600,
              textDecoration: 'none',
            }}
          >
            ← {t('result_back_list')}
          </Link>
        </div>

        {detailLoading && (
          <div style={{ padding: 40, textAlign: 'center', color: '#94A3B8' }}>
            {t('result_loading')}
          </div>
        )}

        {detailErr && (
          <div className="error" style={{ padding: 20 }}>
            {detailErr}{' '}
            <button className="btn sm ghost" onClick={() => loadDetail(Number(idParam))}>
              {t('error_retry')}
            </button>
          </div>
        )}

        {detail && <ResultDetailBody detail={detail} />}
      </div>
    );
  }

  return (
    <div>
      <header className="gx-page-header">
        <h1>{t('my_results')}</h1>
        <div className="gx-page-actions">
          <Link className="btn" to="/certificates">{t('my_certificates')}</Link>
          <Link className="btn" to="/verify/">{t('take_verify_link')}</Link>
        </div>
      </header>

      {loading && <p className="muted">{t('loading')}</p>}
      {err && (
        <p className="error">
          {err}{' '}
          <button className="btn sm ghost" onClick={() => loadPage(page)}>
            {t('essay_error_retry')}
          </button>
        </p>
      )}

      {!loading && !err && results.length === 0 && (
        <div
          className="card"
          style={{
            padding: '48px 24px',
            textAlign: 'center',
            maxWidth: 600,
            margin: '36px auto',
            borderRadius: 24,
            background: 'linear-gradient(180deg, rgba(30, 41, 59, 0.45) 0%, rgba(15, 23, 42, 0.6) 100%)',
            border: '1px solid rgba(148, 163, 184, 0.15)',
            boxShadow: '0 20px 40px -15px rgba(0, 0, 0, 0.4)',
          }}
        >
          <div
            style={{
              width: 80,
              height: 80,
              margin: '0 auto 20px',
              borderRadius: '50%',
              background: 'linear-gradient(135deg, rgba(245, 158, 11, 0.15), rgba(217, 119, 6, 0.05))',
              border: '2px solid rgba(245, 158, 11, 0.35)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 38,
              boxShadow: '0 0 30px rgba(245, 158, 11, 0.2)',
            }}
          >
            🏆
          </div>
          <h3
            style={{
              fontSize: '22px',
              fontWeight: 800,
              margin: '0 0 10px',
              color: 'var(--ink, #f8fafc)',
              letterSpacing: '-0.02em',
            }}
          >
            {t('no_results_title') || "Hali natijalar mavjud emas"}
          </h3>
          <p
            className="muted"
            style={{
              fontSize: '15px',
              lineHeight: 1.6,
              maxWidth: 460,
              margin: '0 auto 24px',
              color: 'var(--text-secondary)',
            }}
          >
            {t('result_empty_desc')}
          </p>
          <Link
            className="btn primary"
            to="/tests"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 28px',
              fontSize: 16,
              fontWeight: 700,
              borderRadius: 14,
              boxShadow: '0 8px 24px rgba(2, 132, 199, 0.35)',
              textDecoration: 'none',
              transition: 'transform 0.15s ease',
            }}
          >
            <span>🚀</span>
            <span>{t('result_go_tests')}</span>
          </Link>
        </div>
      )}

      <div style={{ display: 'grid', gap: 12 }}>
        {results.map((r) => {
          const pct = num(r.percentage, 0);
          const open = openId === r.id;
          // BMB grade, Rasch and "Milliy Sertifikat" labels belong to Ona tili only.
          const rash = r.scoring_version?.startsWith('rash:');
          const bmbScale = !rash && r.test_subject !== 'english' && r.exam_type !== 'cefr_multilevel';
          const calibrationPending = r.certificate_status === 'calibration_pending';
          return (
            <div key={r.id} className="card">
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 12,
                  alignItems: 'center',
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <strong>{String(r.test_title ?? `Test #${r.test ?? r.id}`)}</strong>
                    {bmbScale && r.rasch_score !== undefined && r.rasch_score !== null && Number(r.rasch_score) > 0 && (
                      <span
                        style={{
                          padding: '2px 8px',
                          borderRadius: '6px',
                          fontWeight: 800,
                          fontSize: '0.78rem',
                          color: 'var(--warning-text)',
                          background: 'rgba(245, 158, 11, 0.16)',
                          border: '1px solid rgba(245, 158, 11, 0.45)',
                        }}
                        title={`Rasch dinamik bali: ${r.rasch_score}`}
                      >
                        ⚡️ Rash: {Number(r.rasch_score).toFixed(1)}
                      </span>
                    )}
                    {bmbScale && typeof r.bmb_grade === 'string' && r.bmb_grade.length > 0 && (() => {
                      const bmb = getBmbBadge(r.bmb_grade as string | undefined, pct, t);
                      return (
                        <span
                          style={{
                            padding: '2px 8px',
                            borderRadius: '4px',
                            fontWeight: 700,
                            fontSize: '0.78rem',
                            color: bmb.color,
                            background: bmb.bg,
                            border: `1px solid ${bmb.color}40`,
                          }}
                          title={bmb.desc}
                        >
                          BMB: {bmb.grade}
                        </span>
                      );
                    })()}
                  </div>
                  <p className="muted small">
                    {String(r.course_title ?? '')}
                    {r.calculated_at
                      ? ` · ${new Date(String(r.calculated_at)).toLocaleString()}`
                      : ''}
                  </p>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <p
                    className="stat-value small"
                    style={{ color: r.is_passed || !bmbScale || calibrationPending ? undefined : 'var(--danger)' }}
                  >
                    {Math.round(pct)}%
                    {bmbScale && r.certificate_status === 'rules_unverified' && (
                      <span className="muted small"> {t('raw_score_not_official')}</span>
                    )}
                  </p>
                  {rash ? (
                    <span className="badge blue">{t('rash_objective_raw')}</span>
                  ) : r.grading_status === 'pending_grading' ? (
                    <span className="badge blue">{t('take_pending_title')}</span>
                  ) : bmbScale && r.certificate_status === 'rules_unverified' ? (
                    <span className="badge blue">{t('raw_score_not_official')}</span>
                  ) : !bmbScale ? null : (
                    <span className={`badge ${r.is_passed ? 'green' : 'rose'}`}>
                      {r.is_passed ? t('status_passed') : t('status_failed')}
                    </span>
                  )}
                </div>
              </div>
              <div className="progress" style={{ margin: '8px 0' }}>
                <div style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
              </div>
              <div className="toolbar">
                <span className="muted small">
                  {t('score')}: {String(r.score ?? '0')}/{String(r.max_score ?? '0')} ball
                  {' · '}
                  {t('rd_time_spent')}: {formatDuration(r.time_taken_seconds)}
                </span>
                <button className="btn sm ghost" onClick={() => toggleDetail(r.id)}>
                  {open ? t('take_hide_detail') : t('details')}
                </button>
              </div>

              {open && (
                <div style={{ marginTop: 12 }}>
                  {detailLoading && <p className="muted">{t('loading')}</p>}
                  {detailErr && <p className="error">{detailErr}</p>}
                  {detail && detail.id === r.id && (
                    <ResultDetailBody detail={detail} />
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {(hasNext || hasPrev) && (
        <div className="toolbar" style={{ marginTop: 16 }}>
          <button
            className="btn sm"
            disabled={!hasPrev}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            ← {t('back')}
          </button>
          <span className="muted small">
            {page} · {t('total_tests')}: {count}
          </span>
          <button
            className="btn sm"
            disabled={!hasNext}
            onClick={() => setPage((p) => p + 1)}
          >
            {t('next')} →
          </button>
        </div>
      )}
    </div>
  );
}

function ResultDetailBody({ detail }: { detail: ResultDetailData }) {
  const { t } = useLang();
  const pct = num(detail.percentage, 0);
  const pending = detail.grading_status === 'pending_grading';

  const [_retesting, setRetesting] = useState(false);
  const [retestErr, setRetestErr] = useState<string | null>(null);

  const handleStartRetest = async () => {
    const targetId = (detail as any).attempt_id || detail.id;
    setRetesting(true);
    setRetestErr(null);
    try {
      const res = await TestsApi.generateRetest(targetId);
      if (res.has_mistakes && res.attempt_id) {
        window.location.href = `/take/${res.attempt_id}`;
      } else {
        alert(res.message || "Barcha savollar to'g'ri yechilgan!");
      }
    } catch (e: unknown) {
      setRetestErr(e instanceof Error ? e.message : "Qayta test yaratishda xatolik yuz berdi.");
    } finally {
      setRetesting(false);
    }
  };

  // 24/7 AI Tutor Diagnostics
  const [showDiag, setShowDiag] = useState(false);
  const [diagLoading, setDiagLoading] = useState(false);
  const [diagData, setDiagData] = useState<ResultDiagnosticsResponse | null>(null);
  const [diagErr, setDiagErr] = useState<string | null>(null);

  const toggleDiagnostics = async () => {
    if (showDiag) {
      setShowDiag(false);
      return;
    }
    setShowDiag(true);
    if (!diagData && !diagLoading) {
      setDiagLoading(true);
      setDiagErr(null);
      try {
        const res = await AiTutor.getDiagnostics(detail.id);
        setDiagData(res);
      } catch (e) {
        setDiagErr(e instanceof Error ? e.message : t('err_retry_js'));
      } finally {
        setDiagLoading(false);
      }
    }
  };

  // Free trial of one part: one short line + the plans button, then the same per-question review.
  if (detail.trial_part) {
    return (
      <div className="cefr-result-detail">
        <FeedbackPrompt />
        <h2 className="cefr-result-title">{detail.test_title}</h2>
        <div className="card cefr-result">
          <p className="cefr-result-overall">
            <span className="muted">
              {detail.trial_part.section_name} · {t('cd_part')} {detail.trial_part.part}
            </span>
            <strong>
              {detail.correct_answers ?? 0} / {detail.total_questions ?? 0}
            </strong>
          </p>
          <p className="muted trial-line">{t('trial_result_note')}</p>
          <Link to="/pricing" className="ui-btn ui-btn--primary">{t('trial_see_plans')}</Link>
        </div>
        <QuestionReview
          questions={detail.question_details ?? []}
          resultId={detail.id}
          renderIssue={(q) => <QuestionIssueButton testId={detail.test} question={q} />}
        />
      </div>
    );
  }

  // CEFR Multi-level has its own 0–75 scale per section: no percentage hero,
  // BMB grade or IELTS band — the same summary the exam screen shows.
  if (detail.exam_type === 'cefr_multilevel' && detail.cefr_summary) {
    return (
      <div className="cefr-result-detail">
        {pending && (
          <div className="card" style={{ padding: 24, textAlign: 'center' }}>
            <h3>{t('take_pending_title')}</h3>
            <p className="muted">{t('take_pending_msg')}</p>
          </div>
        )}
        <FeedbackPrompt />
        <h2 className="cefr-result-title">{detail.test_title}</h2>
        <CefrResultSummary data={detail.cefr_summary} showEstimateNotice={detail.show_estimate_notice} />
        <QuestionReview
          questions={detail.question_details ?? []}
          resultId={detail.id}
          renderIssue={(q) => <QuestionIssueButton testId={detail.test} question={q} />}
        />
      </div>
    );
  }

  return (
    <div>
      {pending && (
        <div className="card" style={{ padding: 24, textAlign: 'center', marginBottom: 20 }}>
          <h3>{t('take_pending_title')}</h3>
          <p className="muted">{t('take_pending_msg')}</p>
          <p className="muted small">
            {t('take_objective_done')} · {t('take_writing_pending')}
          </p>
        </div>
      )}

      {retestErr && (
        <div style={{ marginBottom: 16, padding: '10px 14px', borderRadius: 10, background: '#FEF2F2', border: '1px solid #FCA5A5', color: 'var(--danger-text)', fontSize: 13, fontWeight: 600 }}>
          {retestErr}
        </div>
      )}

      {detail.exam_profile && (
        <aside className="result-practice-note card" role="note">
          <strong>{t('res_practice_title', 'Practice estimate')}</strong>
          <p className="small">{detail.exam_profile.official_levels
            ? t('res_practice_ms', 'This score is a GRANDEC practice estimate. Official National Certificate levels are set by UZBMB on a Rasch-scaled score: A+ from 70, A 65–69.9, B+ 60–64.9, B 55–59.9, C+ 50–54.9, C 46–49.9.')
            : t('res_practice_att', 'This score is a GRANDEC attestation practice estimate. Official results come only from the attestation authority.')}</p>
          <span className="muted small">{detail.exam_profile.version}</span>
        </aside>
      )}

      {(detail.question_details?.length ?? 0) > 0 && (
        <ResultBreakdown details={detail.question_details ?? []} feedback={detail.teacher_feedback} />
      )}

      {detail.rash_assessment?.state === 'final' && <aside className="result-practice-note card" role="status">
        <strong>{t(detail.rash_assessment.model_type === 'rasch_pcm_1pl' ? 'rash_pcm_mock_result' : 'rash_mock_result')}</strong>
        <p className="stat-value small">{detail.rash_assessment.score} {detail.rash_assessment.level && `· ${detail.rash_assessment.level}`}</p>
        <p className="small muted">{t('rash_objective_standardized')} {detail.rash_assessment.objective_standardized}
          {detail.rash_assessment.essay_standardized && <> · {t('rash_essay_standardized')} {detail.rash_assessment.essay_standardized}</>}</p>
      </aside>}
      {detail.rash_assessment?.objective_steps?.length === 2 && <p className="small">
        {t('rash_pcm_objective_steps')} <strong>{detail.rash_assessment.objective_steps.join('/')}</strong>
      </p>}
      {detail.scoring_version?.startsWith('rash:') && detail.rash_assessment?.state !== 'practice' && detail.attempt_id
        && <RashEssayReview key={detail.attempt_id} attemptId={detail.attempt_id} />}
      <FeedbackPrompt />
      <TestAddictiveResults
        score={Number(detail.score ?? 0)}
        maxScore={Number(detail.max_score ?? 0)}
        percentage={pct}
        correctCount={Number(detail.correct_answers ?? 0)}
        wrongCount={Number(detail.wrong_answers ?? 0)}
        unansweredCount={Number(detail.unanswered ?? 0)}
        timeSpentSeconds={Number(detail.time_taken_seconds ?? 0)}
        raschScore={detail.rasch_score}
        raschGrade={detail.rasch_grade}
        bmbGrade={detail.bmb_grade}
        courseTitle={detail.test_title}
        subject={detail.test_subject || ((detail.test_title || '').toLowerCase().includes('english') || (detail.test_title || '').toLowerCase().includes('cefr') || (detail.test_title || '').toLowerCase().includes('ielts') ? 'english' : 'uzbek')}
        attemptId={String(detail.attempt_id || detail.id)}
        questions={detail.question_details ?? []}
        resultId={detail.id}
        testId={detail.test}
        rashResult={Boolean(detail.scoring_version?.startsWith('rash:'))}
        calibrationPending={detail.rash_assessment?.state === 'calibration_pending'}
        showEstimateNotice={detail.show_estimate_notice}
        onRetest={handleStartRetest}
        subjectAnalysis={detail.subject_analysis}
        branchInfo={detail.branch_info}
        shareData={detail.share_data}
      >
        {/* Certificate info */}
        {detail.certificate_info && (
          <div
            style={{
              padding: '14px 18px',
              borderRadius: 14,
              background: 'rgba(16, 185, 129, 0.08)',
              border: '1.5px solid rgba(16, 185, 129, 0.3)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 10,
              marginBottom: 16,
            }}
          >
            <div>
              <strong style={{ color: 'var(--success-text)', fontSize: '0.95rem' }}>
                {detail.rash_assessment ? t('rash_mock_certificate') : '📜 Rasmiy Elektron Sertifikat Mavjud!'}
              </strong>
              <p style={{ margin: '2px 0 0', fontSize: '0.85rem', color: 'var(--muted)' }}>
                {t('mc_number')}: <strong>{detail.certificate_info.certificate_number}</strong> ({detail.certificate_info.status})
              </p>
            </div>
            <Link
              to="/certificates"
              className="btn sm"
              style={{
                background: '#10b981',
                color: '#fff',
                fontWeight: 800,
                borderRadius: 10,
                textDecoration: 'none',
              }}
            >
              {t('my_certificates')} →
            </Link>
          </div>
        )}

        {/* 24/7 AI Tutor Diagnostics Accordion */}
        <div
          style={{
            background: 'var(--card)',
            border: '1px solid var(--border)',
            borderRadius: 18,
            padding: '16px 20px',
            marginBottom: 16,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <div>
              <strong style={{ fontSize: '0.98rem', display: 'flex', alignItems: 'center', gap: 6, color: 'var(--ink)' }}>
                <span>🧠</span> {t('result_diag_title')}
              </strong>
              <p className="muted small" style={{ margin: '2px 0 0' }}>
                {t('result_diag_desc')}
              </p>
            </div>
            <button
              type="button"
              className="btn sm"
              onClick={toggleDiagnostics}
              style={{
                borderColor: '#f59e0b',
                color: 'var(--warning-text)',
                fontWeight: 800,
                borderRadius: 10,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <span>{showDiag ? `▲ ${t('close')}` : `▼ ${t('result_diag_show')}`}</span>
            </button>
          </div>

          {showDiag && (
            <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--border)' }}>
              {diagLoading && <p className="muted small">🤖 {t('result_diag_loading')}</p>}
              {diagErr && <p className="error small">{diagErr}</p>}
              {diagData && (
                <div style={{ display: 'grid', gap: 12 }}>
                  <div
                    style={{
                      background: 'rgba(245, 158, 11, 0.08)',
                      border: '1px solid rgba(245, 158, 11, 0.25)',
                      borderRadius: '12px',
                      padding: '14px',
                    }}
                  >
                    <strong style={{ color: 'var(--warning-text)', display: 'block', marginBottom: 4 }}>
                      💡 {t('result_diag_summary')}
                    </strong>
                    <p style={{ margin: 0, fontSize: '0.9rem', lineHeight: 1.55 }}>
                      {diagData.general_advice}
                    </p>
                  </div>

                  {(diagData.weak_topics ?? []).length > 0 && (
                    <div>
                      <h5 style={{ margin: '8px 0', fontSize: '0.9rem' }}>
                        {t('result_weak_topics').replace('{n}', String(diagData.weak_topics.length))}
                      </h5>
                      <div style={{ display: 'grid', gap: 8 }}>
                        {diagData.weak_topics.map((wt, idx) => {
                          const sevColor =
                            wt.severity === 'high'
                              ? '#ef4444'
                              : wt.severity === 'medium'
                                ? '#f59e0b'
                                : '#3b82f6';
                          return (
                            <div
                              key={idx}
                              style={{
                                background: 'rgba(255, 255, 255, 0.02)',
                                border: '1px solid var(--border)',
                                borderRadius: '10px',
                                padding: '10px 14px',
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                <strong style={{ fontSize: '0.88rem' }}>{wt.topic}</strong>
                                <span
                                  style={{
                                    fontSize: '0.75rem',
                                    padding: '2px 8px',
                                    borderRadius: '6px',
                                    color: sevColor,
                                    background: `${sevColor}20`,
                                    fontWeight: 700,
                                  }}
                                >
                                  {t('result_mistake_count').replace('{n}', String(wt.incorrect_count))} ·{' '}
                                  {wt.severity === 'high'
                                    ? t('result_severity_high')
                                    : wt.severity === 'medium'
                                      ? t('result_severity_medium')
                                      : t('result_severity_review')}
                                </span>
                              </div>
                              <p className="muted small" style={{ margin: '4px 0 0', fontSize: '0.82rem' }}>
                                👉 {wt.recommendation}
                              </p>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Section Scores if present */}
        {(detail.section_scores ?? []).length > 0 && (
          <div
            className="card"
            style={{
              marginBottom: 16,
              background: 'rgba(59, 130, 246, 0.04)',
              border: '1px solid rgba(59, 130, 246, 0.25)',
              borderRadius: '16px',
              padding: '16px 20px',
            }}
          >
            <h4 style={{ margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.98rem', color: 'var(--info-text)' }}>
              <span>📊</span> Bo‘limlar kesimidagi rasmiy ballar
            </h4>
            <div style={{ display: 'grid', gap: 10 }}>
              {(detail.section_scores ?? []).map((s) => {
                const earnedNum = Number(s.earned) || 0;
                const maxNum = Number(s.maximum) || 1;
                const secPct = Math.round((earnedNum / maxNum) * 100);
                const barColor = secPct >= 70 ? '#10b981' : secPct >= 50 ? '#f59e0b' : '#ef4444';
                return (
                  <div
                    key={s.section_code || s.section_name}
                    style={{
                      background: 'var(--card)',
                      border: '1px solid var(--border)',
                      borderRadius: '10px',
                      padding: '10px 14px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 6 }}>
                      <strong style={{ fontSize: '0.9rem', color: 'var(--ink)' }}>
                        {s.section_name || s.section_code}
                      </strong>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="badge" style={{ fontSize: '0.8rem', fontWeight: 700 }}>
                          {String(s.earned)} / {String(s.maximum)} ball
                        </span>
                        <span
                          style={{
                            fontWeight: 800,
                            fontSize: '0.85rem',
                            color: barColor,
                          }}
                        >
                          {secPct}%
                        </span>
                      </div>
                    </div>
                    <div className="progress" style={{ height: '6px', margin: 0 }}>
                      <div style={{ width: `${Math.min(100, Math.max(0, secPct))}%`, background: barColor }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </TestAddictiveResults>
    </div>
  );
}
