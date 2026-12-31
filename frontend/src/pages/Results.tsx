import RashEssayReview from '../components/RashEssayReview';
import { useCallback, useEffect, useMemo, useState } from 'react';
import TestAddictiveResults, {
  type BranchInfoData,
  type ShareDataInfo,
  type SubjectAnalysisData,
} from '../components/TestAddictiveResults';
import ScoringSummaryCard from '../components/ScoringSummaryCard';
import CognitiveDiagnosticsCard, {
  type BmbCombinedBreakdownData,
  type CognitiveDiagnosticsData,
} from '../components/CognitiveDiagnosticsCard';
import AiResultAnalysisCard from '../components/AiResultAnalysisCard';
import WeakTopicsPracticeCard from '../components/WeakTopicsPracticeCard';
import PostExamNextActionCard from '../components/PostExamNextActionCard';
import CefrResultSummary, { type CefrSummary } from './tests/CefrResultSummary';
import QuestionReview from '../components/QuestionReview';
import QuestionIssueButton from '../components/QuestionIssueButton';
import type { ReviewQuestion } from '../lib/review';
import ResultBreakdown from '../components/ResultBreakdown';
import FeedbackPrompt from '../components/FeedbackPrompt';
import { Link, useParams } from 'react-router-dom';
import { Award } from 'lucide-react';
import QrCertificateModal from '../components/QrCertificateModal';
import IntegrityTrustBadge, { type IntegrityBadgeData } from '../components/IntegrityTrustBadge';
import { useLang } from '../i18n/LangContext';
import {
  AiTutor,
  Certificates,
  type QrCertificatePayload,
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
import { resolveScoringPresentation } from '../lib/resultPresentation';
import type { Subject } from '../lib/useSubject';

type SubjectFilter = 'all' | Subject;
const SUBJECT_FILTERS: SubjectFilter[] = ['all', 'uzbek', 'chemistry', 'biology', 'law', 'english'];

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
  exam_profile?: {
    profile: string;
    version: string;
    status: string;
    kind: string;
    official_levels: { level: string; min: number; max: number | null }[] | null;
  } | null;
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
  scoring_state?: string;
  official_national_equivalence?: boolean;
  enable_rash?: boolean;
  is_english?: boolean;
  english_skills?: {
    band_score?: string | number | null;
    cefr_level?: string | null;
    section_scores?: Record<string, unknown> | null;
  } | null;
  rash_assessment?: {
    state: string;
    score: string | null;
    level: string;
    theta?: string | number | null;
    person_se?: string | number | null;
    scoring_state?: string | null;
    scoring_tier?: string | null;
    official_national_equivalence?: boolean | null;
    essay_raw: string | null;
    objective_standardized: string | null;
    essay_standardized: string | null;
    revision: number;
    model_type?: string;
    objective_steps?: number[];
  } | null;
  rubric_version?: string;
  section_scores?: SectionScoreItem[];
  subject_analysis?: SubjectAnalysisData | null;
  branch_info?: BranchInfoData | null;
  share_data?: ShareDataInfo | null;
  test_subject?: string;
  certificate_info?: {
    certificate_number: string;
    status: string;
    issued_at?: string;
  } | null;
  qr_certificate?: QrCertificatePayload | null;
  cognitive_diagnostics?: CognitiveDiagnosticsData | null;
  bmb_combined_breakdown?: BmbCombinedBreakdownData | null;
  integrity?: IntegrityBadgeData | null;
}

function resolveResultSubject(r: ResultListItem): Subject {
  if (r.is_english || ['ielts', 'ielts_mock', 'cefr_multilevel', 'english_diagnostic'].includes(String(r.exam_type || '').toLowerCase())) {
    return 'english';
  }
  const s = String(r.test_subject || '').toLowerCase();
  if (s === 'chemistry' || s === 'biology' || s === 'law' || s === 'english' || s === 'uzbek') {
    return s;
  }
  const title = String(r.test_title || '').toLowerCase();
  if (title.includes('kimyo')) return 'chemistry';
  if (title.includes('biolog')) return 'biology';
  if (title.includes('huquq')) return 'law';
  if (title.includes('ielts') || title.includes('cefr') || title.includes('english')) return 'english';
  return 'uzbek';
}

export default function Results() {
  const { t } = useLang();
  const { id: idParam } = useParams();
  const [results, setResults] = useState<ResultListItem[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [subjectFilter, setSubjectFilter] = useState<SubjectFilter>('all');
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
      const d = (await ResultsApi.detail(String(id))) as unknown as ResultDetailData;
      setDetail(d);
    } catch (e) {
      setDetailErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setDetailLoading(false);
    }
  };

  useEffect(() => {
    if (openId !== null) void loadDetail(openId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const filteredResults = useMemo(() => {
    if (subjectFilter === 'all') return results;
    return results.filter((r) => resolveResultSubject(r) === subjectFilter);
  }, [results, subjectFilter]);

  if (idParam && /^\d+$/.test(idParam)) {
    return (
      <div style={{ maxWidth: 920, margin: '0 auto', padding: '16px 0' }}>
        <div style={{ marginBottom: 16 }}>
          <Link to="/results" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
            ← {t('result_back_list')}
          </Link>
        </div>

        {detailLoading && (
          <div className="st-card" style={{ padding: 40, textAlign: 'center', color: 'var(--st-text-muted)' }}>
            {t('result_loading')}
          </div>
        )}

        {detailErr && (
          <div className="st-card" style={{ borderColor: 'var(--st-danger-border)', padding: 20 }}>
            <p style={{ margin: '0 0 10px', color: 'var(--st-danger)' }}>{detailErr}</p>
            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => loadDetail(Number(idParam))}>
              {t('error_retry')}
            </button>
          </div>
        )}

        {detail && <ResultDetailBody detail={detail} />}
      </div>
    );
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <header className="gx-page-header" style={{ marginBottom: 0 }}>
        <h1 className="st-font-display" style={{ fontSize: 'clamp(1.65rem, 3vw, 2.25rem)', margin: 0 }}>
          {t('my_results')}
        </h1>
        <div className="gx-page-actions">
          <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to="/learning?subject=all#mistakes">
            {t('dsh_mistakes_cta')}
          </Link>
          <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to="/certificates">
            {t('my_certificates')}
          </Link>
          <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to="/verify/">
            {t('take_verify_link')}
          </Link>
        </div>
      </header>

      <div className="st-chip-row" role="tablist" aria-label={t('all_subjects')}>
        {SUBJECT_FILTERS.map((sf) => (
          <button
            key={sf}
            type="button"
            role="tab"
            aria-selected={subjectFilter === sf}
            className={`st-chip${subjectFilter === sf ? ' is-active' : ''}`}
            onClick={() => setSubjectFilter(sf)}
          >
            {sf === 'all' ? t('cat_filter_all') : t(`subject_${sf}`)}
          </button>
        ))}
      </div>

      {loading && <p className="muted">{t('loading')}</p>}
      {err && (
        <div className="st-card" role="alert" style={{ borderColor: 'var(--st-danger-border)' }}>
          <p style={{ margin: '0 0 8px', color: 'var(--st-danger)' }}>{err}</p>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => loadPage(page)}>
            {t('essay_error_retry')}
          </button>
        </div>
      )}

      {!loading && !err && filteredResults.length === 0 && (
        <div className="st-card" style={{ padding: '40px 24px', textAlign: 'center', display: 'grid', justifyItems: 'center', gap: 12 }}>
          <div style={{ fontSize: 36 }}>🏆</div>
          <h3 style={{ margin: 0, fontSize: 20, fontWeight: 800 }}>
            {t('no_results_title')}
          </h3>
          <p style={{ margin: 0, maxWidth: 440, fontSize: 14.5, color: 'var(--st-text-secondary)' }}>
            {t('result_empty_desc')}
          </p>
          <Link className="st-btn-3d st-btn-3d--emerald" to="/tests?subject=all">
            {t('result_go_tests')}
          </Link>
        </div>
      )}

      <div style={{ display: 'grid', gap: 14 }}>
        {filteredResults.map((r) => {
          const open = openId === r.id;
          const subj = resolveResultSubject(r);
          const pres = resolveScoringPresentation(r);

          return (
            <article key={r.id} className="st-card" style={{ display: 'grid', gap: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
                    <span className={`st-pill ${pres.isEnglish ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                      {t(`subject_${subj}`)}
                    </span>
                    <strong style={{ fontSize: 15.5, color: 'var(--st-text-primary)' }}>
                      {String(r.test_title ?? `Test #${r.test ?? r.id}`)}
                    </strong>
                  </div>
                  <p className="muted small" style={{ margin: 0 }}>
                    {String(r.course_title ?? '')}
                    {r.calculated_at ? ` · ${new Date(String(r.calculated_at)).toLocaleString()}` : ''}
                  </p>
                </div>

                <Link
                  to={`/results/${r.id}`}
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                >
                  {t('details')} →
                </Link>
              </div>

              <ScoringSummaryCard data={r} compact />

              <div className="toolbar" style={{ paddingTop: 4 }}>
                <span className="muted small st-font-mono">
                  {t('rd_time_spent')}: {formatDuration(r.time_taken_seconds)}
                </span>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => void toggleDetail(r.id)}
                >
                  {open ? t('take_hide_detail') : t('details')}
                </button>
              </div>

              {open && (
                <div style={{ marginTop: 8, paddingTop: 12, borderTop: '1px solid var(--st-border-subtle)' }}>
                  {detailLoading && <p className="muted">{t('loading')}</p>}
                  {detailErr && <p className="error">{detailErr}</p>}
                  {detail && detail.id === r.id && <ResultDetailBody detail={detail} />}
                </div>
              )}
            </article>
          );
        })}
      </div>

      {(hasNext || hasPrev) && (
        <div className="toolbar" style={{ marginTop: 8 }}>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            disabled={!hasPrev}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            ← {t('back')}
          </button>
          <span className="muted small st-font-mono">
            {page} · {t('total_tests')}: {count}
          </span>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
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
  const pres = resolveScoringPresentation(detail);
  const pending = pres.isPendingGrading;
  const resolvedSubject = resolveResultSubject(detail);

  const [_retesting, setRetesting] = useState(false);
  const [retestErr, setRetestErr] = useState<string | null>(null);

  const handleStartRetest = async () => {
    const targetId = detail.attempt_id || detail.id;
    setRetesting(true);
    setRetestErr(null);
    try {
      const res = await TestsApi.generateRetest(targetId);
      if (res.has_mistakes && res.attempt_id) {
        window.location.href = `/take/${res.attempt_id}`;
      } else {
        setRetestErr(res.message || t('res_all_correct'));
      }
    } catch (e: unknown) {
      setRetestErr(e instanceof Error ? e.message : t('res_retest_failed'));
    } finally {
      setRetesting(false);
    }
  };

  const [showDiag, setShowDiag] = useState(false);
  const [diagLoading, setDiagLoading] = useState(false);
  const [diagData, setDiagData] = useState<ResultDiagnosticsResponse | null>(null);
  const [diagErr, setDiagErr] = useState<string | null>(null);
  const [qrCert, setQrCert] = useState<QrCertificatePayload | null>(detail.qr_certificate ?? null);
  const [qrCertOpen, setQrCertOpen] = useState(false);
  const [qrCertLoading, setQrCertLoading] = useState(false);
  const [qrCertErr, setQrCertErr] = useState<string | null>(null);

  const handleOpenQrCertificate = async () => {
    setQrCertErr(null);
    if (qrCert?.verification_code) {
      setQrCertOpen(true);
      return;
    }
    setQrCertLoading(true);
    try {
      const issued = await Certificates.issueForResult(detail.id);
      setQrCert(issued);
      setQrCertOpen(true);
    } catch (e) {
      setQrCertErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setQrCertLoading(false);
    }
  };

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

  if (detail.trial_part) {
    return (
      <div className="cefr-result-detail">
        <FeedbackPrompt />
        <h2 className="cefr-result-title">{detail.test_title}</h2>
        <div className="st-card cefr-result">
          <p className="cefr-result-overall">
            <span className="muted">
              {detail.trial_part.section_name} · {t('cd_part')} {detail.trial_part.part}
            </span>
            <strong>
              {detail.correct_answers ?? 0} / {detail.total_questions ?? 0}
            </strong>
          </p>
          <p className="muted trial-line">{t('trial_result_note')}</p>
          <Link to="/pricing" className="st-btn-3d st-btn-3d--emerald">{t('trial_see_plans')}</Link>
        </div>
        <QuestionReview
          questions={detail.question_details ?? []}
          resultId={detail.id}
          attemptId={detail.attempt_id ?? null}
          renderIssue={(q) => <QuestionIssueButton testId={detail.test} question={q} />}
        />
      </div>
    );
  }

  if (detail.exam_type === 'cefr_multilevel' && detail.cefr_summary) {
    return (
      <div className="cefr-result-detail" style={{ display: 'grid', gap: 16 }}>
        <ScoringSummaryCard data={detail} />

      <WeakTopicsPracticeCard resultId={detail.id} />

      <PostExamNextActionCard resultId={detail.id} />

      <AiResultAnalysisCard resultId={detail.id} />
        {pending && (
          <div className="st-card" style={{ borderColor: 'var(--st-streak-border)', textAlign: 'center' }}>
            <h3 style={{ margin: '0 0 6px' }}>{t('take_pending_title')}</h3>
            <p className="muted" style={{ margin: 0 }}>{t('take_pending_msg')}</p>
          </div>
        )}
        <FeedbackPrompt />
        <h2 className="cefr-result-title">{detail.test_title}</h2>
        <CefrResultSummary data={detail.cefr_summary} showEstimateNotice={detail.show_estimate_notice} />
        <QuestionReview
          questions={detail.question_details ?? []}
          resultId={detail.id}
          attemptId={detail.attempt_id ?? null}
          renderIssue={(q) => <QuestionIssueButton testId={detail.test} question={q} />}
        />
      </div>
    );
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <ScoringSummaryCard data={detail} />

      {detail.integrity && (
        <div>
          <IntegrityTrustBadge data={detail.integrity} />
        </div>
      )}

      <CognitiveDiagnosticsCard
        diagnostics={detail.cognitive_diagnostics}
        bmbCombined={detail.bmb_combined_breakdown}
      />

      <PostExamNextActionCard resultId={detail.id} />

      <WeakTopicsPracticeCard resultId={detail.id} />

      <AiResultAnalysisCard resultId={detail.id} />

      {pending && (
        <div className="st-card" style={{ borderColor: 'var(--st-streak-border)', textAlign: 'center' }}>
          <h3 style={{ margin: '0 0 6px' }}>{t('take_pending_title')}</h3>
          <p className="muted" style={{ margin: '0 0 4px' }}>{t('take_pending_msg')}</p>
          <p className="muted small" style={{ margin: 0 }}>
            {t('take_objective_done')} · {t('take_writing_pending')}
          </p>
        </div>
      )}

      {retestErr && (
        <div className="st-card" style={{ borderColor: 'var(--st-danger-border)', color: 'var(--st-danger)', fontWeight: 700, fontSize: 13.5 }}>
          {retestErr}
        </div>
      )}

      {!pres.isEnglish && detail.exam_profile && (
        <aside className="st-card" role="note" style={{ borderLeft: '3px solid var(--st-streak)' }}>
          <strong style={{ display: 'block', marginBottom: 4 }}>{t('res_practice_title')}</strong>
          <p className="small" style={{ margin: '0 0 4px', color: 'var(--st-text-secondary)' }}>
            {detail.exam_profile.official_levels ? t('res_practice_ms') : t('res_practice_att')}
          </p>
          <span className="muted small">{detail.exam_profile.version}</span>
        </aside>
      )}

      {(detail.question_details?.length ?? 0) > 0 && (
        <ResultBreakdown details={detail.question_details ?? []} feedback={detail.teacher_feedback} />
      )}

      {!pres.isEnglish && detail.rash_assessment?.state === 'final' && (
        <aside className="st-card" role="status">
          <strong>{t(detail.rash_assessment.model_type === 'rasch_pcm_1pl' ? 'rash_pcm_mock_result' : 'rash_mock_result')}</strong>
          <p className="stat-value small" style={{ margin: '6px 0' }}>
            {detail.rash_assessment.score} {detail.rash_assessment.level && `· ${detail.rash_assessment.level}`}
          </p>
          <p className="small muted" style={{ margin: 0 }}>
            {t('rash_objective_standardized')} {detail.rash_assessment.objective_standardized}
            {detail.rash_assessment.essay_standardized && (
              <> · {t('rash_essay_standardized')} {detail.rash_assessment.essay_standardized}</>
            )}
          </p>
        </aside>
      )}

      {!pres.isEnglish && detail.rash_assessment?.objective_steps?.length === 2 && (
        <p className="small">
          {t('rash_pcm_objective_steps')} <strong>{detail.rash_assessment.objective_steps.join('/')}</strong>
        </p>
      )}

      {!pres.isEnglish &&
        detail.scoring_version?.startsWith('rash:') &&
        detail.rash_assessment?.state !== 'practice' &&
        detail.attempt_id && <RashEssayReview key={detail.attempt_id} attemptId={detail.attempt_id} />}

      <FeedbackPrompt />

      <TestAddictiveResults
        score={Number(detail.score ?? 0)}
        maxScore={Number(detail.max_score ?? 0)}
        percentage={pct}
        correctCount={Number(detail.correct_answers ?? 0)}
        wrongCount={Number(detail.wrong_answers ?? 0)}
        unansweredCount={Number(detail.unanswered ?? 0)}
        timeSpentSeconds={Number(detail.time_taken_seconds ?? 0)}
        raschScore={!pres.isEnglish || detail.enable_rash ? detail.rasch_score : undefined}
        raschGrade={!pres.isEnglish || detail.enable_rash ? detail.rasch_grade : undefined}
        bmbGrade={pres.rasch?.isOfficialEquivalent ? detail.bmb_grade : undefined}
        courseTitle={detail.test_title}
        subject={resolvedSubject}
        isEnglish={pres.isEnglish}
        attemptId={detail.attempt_id ? String(detail.attempt_id) : undefined}
        questions={detail.question_details ?? []}
        resultId={detail.id}
        testId={detail.test}
        rashResult={!pres.isEnglish && Boolean(detail.scoring_version?.startsWith('rash:'))}
        calibrationPending={!pres.isEnglish && detail.rash_assessment?.state === 'calibration_pending'}
        showEstimateNotice={detail.show_estimate_notice}
        onRetest={handleStartRetest}
        subjectAnalysis={detail.subject_analysis}
        branchInfo={detail.branch_info}
        shareData={detail.share_data}
      >
        <div
          className="st-card"
          style={{
            borderColor: 'var(--st-emerald-border)',
            background: 'var(--st-emerald-soft)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 12,
            marginBottom: 16,
          }}
        >
          <div>
            <strong style={{ color: 'var(--st-emerald)', fontSize: '0.96rem', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Award size={17} aria-hidden="true" />
              <span>{t('nm_cert_card_title')}</span>
            </strong>
            <p style={{ margin: '3px 0 0', fontSize: '0.84rem', color: 'var(--st-text-secondary)' }}>
              {qrCert?.verification_code
                ? `${t('nm_cert_verify_code')}: ${qrCert.verification_code}`
                : t('nm_cert_card_desc')}
            </p>
            {qrCertErr && (
              <p role="alert" style={{ margin: '4px 0 0', fontSize: '0.82rem', color: 'var(--st-danger)', fontWeight: 600 }}>
                {qrCertErr}
              </p>
            )}
          </div>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            disabled={qrCertLoading}
            onClick={() => void handleOpenQrCertificate()}
            style={{ minHeight: 44 }}
          >
            <Award size={16} aria-hidden="true" />
            <span>{qrCertLoading ? t('loading') : t('nm_cert_download_share_btn')}</span>
          </button>
        </div>

        <QrCertificateModal
          isOpen={qrCertOpen}
          onClose={() => setQrCertOpen(false)}
          certificate={qrCert}
        />

        {detail.certificate_info && (
          <div
            className="st-card"
            style={{
              borderColor: 'var(--st-emerald-border)',
              background: 'var(--st-emerald-soft)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 10,
              marginBottom: 16,
            }}
          >
            <div>
              <strong style={{ color: 'var(--st-emerald)', fontSize: '0.95rem' }}>
                {pres.rasch?.isOfficialEquivalent
                  ? t('scoring_state_official_equivalent')
                  : t('rash_mock_certificate')}
              </strong>
              <p style={{ margin: '2px 0 0', fontSize: '0.85rem', color: 'var(--st-text-secondary)' }}>
                {t('mc_number')}: <strong>{detail.certificate_info.certificate_number}</strong> ({detail.certificate_info.status})
              </p>
              {!pres.rasch?.isOfficialEquivalent && (
                <p style={{ margin: '4px 0 0', fontSize: '0.78rem', color: 'var(--st-text-muted)' }}>
                  {t('rash_cert_disclaimer')}
                </p>
              )}
            </div>
            <Link to="/certificates" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
              {t('my_certificates')} →
            </Link>
          </div>
        )}

        <div className="st-card" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <div>
              <strong style={{ fontSize: '0.98rem', display: 'flex', alignItems: 'center', gap: 6, color: 'var(--st-text-primary)' }}>
                <span>🧠</span> {t('result_diag_title')}
              </strong>
              <p className="muted small" style={{ margin: '2px 0 0' }}>
                {t('result_diag_desc')}
              </p>
            </div>
            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={toggleDiagnostics}>
              {showDiag ? `▲ ${t('close')}` : `▼ ${t('result_diag_show')}`}
            </button>
          </div>

          {showDiag && (
            <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--st-border-subtle)' }}>
              {diagLoading && <p className="muted small">🤖 {t('result_diag_loading')}</p>}
              {diagErr && <p className="error small">{diagErr}</p>}
              {diagData && (
                <div style={{ display: 'grid', gap: 12 }}>
                  <div
                    style={{
                      background: 'var(--st-streak-soft)',
                      border: '1px solid var(--st-streak-border)',
                      borderRadius: 12,
                      padding: 14,
                    }}
                  >
                    <strong style={{ color: 'var(--st-streak)', display: 'block', marginBottom: 4 }}>
                      💡 {t('result_diag_summary')}
                    </strong>
                    <p style={{ margin: 0, fontSize: '0.9rem', lineHeight: 1.55 }}>{diagData.general_advice}</p>
                  </div>

                  {(diagData.weak_topics ?? []).length > 0 && (
                    <div>
                      <h5 style={{ margin: '8px 0', fontSize: '0.9rem' }}>
                        {t('result_weak_topics').replace('{n}', String(diagData.weak_topics.length))}
                      </h5>
                      <div style={{ display: 'grid', gap: 8 }}>
                        {diagData.weak_topics.map((wt, idx) => {
                          const sevClass =
                            wt.severity === 'high'
                              ? 'st-pill--danger'
                              : wt.severity === 'medium'
                                ? 'st-pill--amber'
                                : 'st-pill--indigo';
                          return (
                            <div
                              key={idx}
                              style={{
                                background: 'var(--st-bg-elevated)',
                                border: '1px solid var(--st-border-subtle)',
                                borderRadius: 10,
                                padding: '10px 14px',
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                <strong style={{ fontSize: '0.88rem' }}>{wt.topic}</strong>
                                <span className={`st-pill ${sevClass}`}>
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

        {(detail.section_scores ?? []).length > 0 && (
          <div className="st-card" style={{ marginBottom: 16 }}>
            <h4 style={{ margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.98rem' }}>
              <span>📊</span> {t('result_sections_breakdown')}
            </h4>
            <div style={{ display: 'grid', gap: 10 }}>
              {(detail.section_scores ?? []).map((s) => {
                const earnedNum = Number(s.earned) || 0;
                const maxNum = Number(s.maximum) || 1;
                const secPct = Math.round((earnedNum / maxNum) * 100);
                const barColor = secPct >= 70 ? 'var(--st-emerald)' : secPct >= 50 ? 'var(--st-streak)' : 'var(--st-danger)';
                return (
                  <div
                    key={s.section_code || s.section_name}
                    style={{
                      background: 'var(--st-bg-elevated)',
                      border: '1px solid var(--st-border-subtle)',
                      borderRadius: 10,
                      padding: '10px 14px',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 6 }}>
                      <strong style={{ fontSize: '0.9rem' }}>{s.section_name || s.section_code}</strong>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="st-pill st-font-mono">
                          {String(s.earned)} / {String(s.maximum)}
                        </span>
                        <span className="st-font-mono" style={{ fontWeight: 800, fontSize: '0.85rem', color: barColor }}>
                          {secPct}%
                        </span>
                      </div>
                    </div>
                    <div className="progress" style={{ height: 6, margin: 0 }}>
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
