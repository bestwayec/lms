import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Award,
  Clock,
  Hash,
  RotateCcw,
  Settings,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  AuthExpiredError,
  DashboardApi,
  PaymentsApi,
  type DashboardData,
  type PaymentReceiptItem,
} from '../lib/api';
import { formatDisplayName } from '../lib/displayName';
import { useSubject } from '../lib/useSubject';
import { daysLeft, useEntitlement, useTier } from '../lib/useTier';
import TargetPickerModal, { type StudentTargetData } from '../components/TargetPickerModal';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';

const GoalModal = lazy(() => import('../components/GoalModal'));
const OnboardingModal = lazy(() => import('../components/OnboardingModal'));

interface AvailableExamItem {
  id: number;
  title: string;
  subject: string;
  exam_type: string;
  question_count: number;
  duration_minutes: number;
  is_rasch: boolean;
  is_bmb: boolean;
  is_english: boolean;
  audience_mode: string;
}

type EnrichedDashboardData = DashboardData & {
  student_target?: StudentTargetData;
  available_exams?: AvailableExamItem[];
  indicators?: DashboardData['indicators'] & {
    accuracy_percentage?: number | null;
    latest_rasch_grade?: string | null;
  };
};

const SUBJECT_ACCENT: Record<string, string> = {
  uzbek: '#10b981',
  chemistry: '#0ea5e9',
  biology: '#14b8a6',
  law: '#8b5cf6',
  english: '#6366f1',
};

/**
 * Modern Student Dashboard (Pillar 2):
 *  1) Hero Target Card — selected target + 1-click "Maqsadni o'zgartirish" + primary green "Imtihonni boshlash →" CTA.
 *  2) Available Exams / Practice Grid — published exams matching the selected target subject.
 *  3) Compact Progress Summary — latest Rasch grade, average score %, accuracy %, and "Xatolar ustida mashq".
 */
export default function Dashboard() {
  const { user } = useAuth();
  const { t } = useLang();
  const navigate = useNavigate();
  const subject = useSubject();
  const tier = useTier();
  const entitlement = useEntitlement();

  const [loaded, setLoaded] = useState<{ subject: string; data: EnrichedDashboardData } | null>(null);
  const [failedSubject, setFailedSubject] = useState<string | null>(null);
  const [pendingReceipt, setPendingReceipt] = useState<PaymentReceiptItem | null>(null);
  const [targetModalOpen, setTargetModalOpen] = useState(false);
  const [goalModalOpen, setGoalModalOpen] = useState(false);
  const [onboardingDismissed, setOnboardingDismissed] = useState(false);

  const role = (user?.role || '').toLowerCase();
  const isStudent = !(role === 'teacher' || role === 'admin' || role === 'superadmin' || role === 'center_admin' || user?.is_superuser);
  const onboardingOpen = Boolean(isStudent && user && !onboardingDismissed && user.onboarding_completed === false);

  const data = loaded?.subject === subject ? loaded.data : null;
  const failed = failedSubject === subject;

  const days = tier.isPaid && !tier.isAdmin ? daysLeft(entitlement?.expires_at) : null;
  const expiring = days !== null && days <= 5 && entitlement?.source === 'subscription';

  const load = useCallback((overrideSubject?: string) => {
    const active = overrideSubject || subject;
    let alive = true;
    DashboardApi.get(active)
      .then((d) => {
        if (alive) {
          setLoaded({ subject: active, data: d as EnrichedDashboardData });
          setFailedSubject(null);
        }
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof AuthExpiredError) navigate('/login');
        else setFailedSubject(active);
      });
    return () => {
      alive = false;
    };
  }, [subject, navigate]);

  useEffect(() => load(), [load]);

  useEffect(() => {
    let alive = true;
    PaymentsApi.myReceipts()
      .then(({ results }) => alive && setPendingReceipt(results.find((r) => r.status === 'pending') ?? null))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [user?.id]);

  const name = formatDisplayName(user?.full_name, user?.email) || t('user_default', "O'quvchi");
  const firstName = (user?.first_name || name.split(' ')[0] || '').trim() || t('user_default', "O'quvchi");
  const accent = SUBJECT_ACCENT[subject] || '#10b981';

  const fallbackExamLabel = t('dsh_exam_national_cert', 'Milliy sertifikat');
  const fallbackSubjLabel = t(`subject_${subject}`, 'Ona tili');
  const fallbackGrade = user?.target_grade || 'A+';
  const target: StudentTargetData = data?.student_target ?? {
    target_exam_type: 'milliy_sertifikat',
    target_subject: subject === 'english' ? 'ingliz_tili' : subject === 'chemistry' ? 'kimyo' : subject === 'biology' ? 'biologiya' : subject === 'law' ? 'huquq' : 'ona_tili',
    target_grade: fallbackGrade,
    api_subject: subject,
    exam_type_label: fallbackExamLabel,
    subject_label: fallbackSubjLabel,
    label_uz: t('dsh_target_fallback_label', '{subject} · {exam} · Maqsad: {grade}')
      .replace('{subject}', fallbackSubjLabel)
      .replace('{exam}', fallbackExamLabel)
      .replace('{grade}', fallbackGrade),
    is_configured: false,
  };

  const exams = data?.available_exams ?? [];
  const firstExam = exams[0];
  const resumeRoute = data?.resume?.route;
  const startExamRoute = resumeRoute || (firstExam ? `/tests/${firstExam.id}` : `/tests?subject=${target.api_subject}`);
  const startExamLabel = resumeRoute ? t('dsh_resume_exam', 'Imtihonni davom ettirish') : t('dsh_start_exam', 'Imtihonni boshlash');

  const avgPct = data?.indicators?.average_percentage;
  const accPct = data?.indicators?.accuracy_percentage;
  const latestGrade = data?.indicators?.latest_rasch_grade || data?.rash_best?.level || data?.indicators?.best_grade;
  const dueMistakes = data?.mistakes?.due ?? 0;

  return (
    <div className="shome">
      <UnifiedResultStrip />
      {failed && (
        <div className="shome-card" role="alert">
          <p>{t('dsh_error', "Ma'lumotlarni yuklab bo'lmadi.")}</p>
          <button type="button" className="btn secondary sm" onClick={() => { setFailedSubject(null); load(); }}>
            {t('error_retry', 'Qayta urinish')}
          </button>
        </div>
      )}

      {!data && !failed && (
        <div className="shome-card shome-loading" role="status" aria-live="polite" style={{ display: 'grid', gap: 12 }}>
          <div className="g-skeleton" style={{ height: 26, width: '48%' }} />
          <div className="g-skeleton" style={{ height: 18, width: '72%' }} />
          <span className="sr-only">{t('loading', 'Yuklanmoqda...')}</span>
        </div>
      )}

      {data && !failed && (
        <>
          {/* 1) Hero Target Card */}
          <section
            className="shome-hero shome-target"
            aria-labelledby="shome-hero-title"
            style={{ ['--shome-accent' as string]: accent }}
          >
            <div className="shome-hero__top">
              <div style={{ minWidth: 0 }}>
                <p className="shome-hero__eyebrow">{t('dsh_hello_name', 'Salom, {name}').replace('{name}', firstName)}</p>
                <h1 id="shome-hero-title" className="shome-hero__title">
                  {target.subject_label} · {target.exam_type_label}
                </h1>
                <div className="shome-hero__chips shome-target__actions">
                  <span className="shome-chip shome-chip--target">
                    <Target size={14} aria-hidden="true" />
                    <span>{t('dsh_target_label', 'Maqsad')}: <strong>{target.target_grade}</strong></span>
                  </span>
                  <button
                    type="button"
                    className="shome-chip shome-chip--action"
                    onClick={() => setTargetModalOpen(true)}
                  >
                    <Sparkles size={13} aria-hidden="true" />
                    <span>{t('dsh_change_target', 'Maqsadni o‘zgartirish')}</span>
                  </button>
                  <button
                    type="button"
                    className="shome-chip shome-chip--action"
                    onClick={() => setGoalModalOpen(true)}
                  >
                    <Settings size={13} aria-hidden="true" />
                    <span>{t('dsh_daily_plan', 'Kunlik reja')}</span>
                  </button>
                </div>
              </div>

              <div className="shome-hero__cta-wrap shome-target__actions">
                <Link to={startExamRoute} className="st-btn-3d st-btn-3d--emerald shome-hero__cta">
                  <span>{startExamLabel}</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </Link>
              </div>
            </div>
          </section>

          {/* 2) Compact Progress Summary */}
          <section className="shome-metrics" aria-label={t('dsh_metrics_aria', 'Qisqa natijalar xulosasi')}>
            <div className="shome-metric shome-level">
              <span className="shome-metric__label">
                <Award size={14} aria-hidden="true" /> {t('dsh_latest_rasch', 'Oxirgi Rasch daraja')}
              </span>
              <strong className="shome-metric__value shome-level__value tabular-nums">{latestGrade || '—'}</strong>
              {data.rash_best?.score != null ? (
                <span className="shome-metric__sub shome-level__note tabular-nums">{t('dsh_tscore', 'T-ball')}: {data.rash_best.score.toFixed(1)}</span>
              ) : (data.indicators?.tests_taken ?? 0) > 0 ? (
                <span className="shome-metric__sub shome-level__note tabular-nums">
                  {t('dsh_exams_count', '{count} ta imtihon').replace('{count}', String(data.indicators?.tests_taken))}
                </span>
              ) : null}
            </div>

            <div className="shome-metric">
              <span className="shome-metric__label">
                <TrendingUp size={14} aria-hidden="true" /> {t('dsh_avg_score', 'O‘rtacha ball')}
              </span>
              <strong className="shome-metric__value tabular-nums">
                {avgPct != null ? `${Math.round(avgPct)}%` : '—'}
              </strong>
              <span className="shome-metric__sub tabular-nums">
                {data.indicators?.best_percentage != null
                  ? t('dsh_best_pct', 'Eng yuqori: {pct}%').replace('{pct}', String(Math.round(data.indicators.best_percentage)))
                  : t('dsh_no_result_yet', 'Hali natija yo‘q')}
              </span>
            </div>

            <div className="shome-metric">
              <span className="shome-metric__label">
                <Target size={14} aria-hidden="true" /> {t('dsh_accuracy', 'Aniqlik')}
              </span>
              <strong className="shome-metric__value tabular-nums">
                {accPct != null ? `${Math.round(accPct)}%` : '—'}
              </strong>
              <span className="shome-metric__sub">{t('dsh_accuracy_sub', 'To‘g‘ri javoblar ulushi')}</span>
            </div>

            <div className="shome-metric shome-metric--action">
              <span className="shome-metric__label">
                <RotateCcw size={14} aria-hidden="true" /> {t('dsh_practice_mistakes', 'Xatolar ustida mashq')}
              </span>
              <strong className="shome-metric__value tabular-nums">
                {t('dsh_items_count', '{count} ta').replace('{count}', String(dueMistakes))}
              </strong>
              <Link
                to={tier.isPaid || tier.isAdmin ? `/tests?subject=${target.api_subject}&mode=practice` : '/subscribe'}
                className="btn secondary sm"
                style={{ alignSelf: 'flex-start', marginTop: 4 }}
              >
                {tier.isPaid || tier.isAdmin ? t('dsh_start_practice', 'Mashqni boshlash →') : t('dsh_unlock_pro', 'PRO bilan ochish →')}
              </Link>
            </div>
          </section>

          {/* 3) Available Exams / Practice Grid */}
          <section className="shome-exams" aria-labelledby="shome-exams-title">
            <div className="shome-exams__head">
              <h2 id="shome-exams-title">{t('dsh_available_exams_title', 'Maqsadingizga mos imtihonlar')}</h2>
              <Link to={`/tests?subject=${target.api_subject}`} className="btn ghost sm">
                {t('dsh_all_exams', 'Barcha imtihonlar →')}
              </Link>
            </div>

            {exams.length === 0 ? (
              <div className="shome-empty">
                <p>{t('dsh_available_exams_empty', "Ushbu fan bo'yicha hozircha nashr etilgan imtihon yo'q.")}</p>
                <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                  <Link to="/tests" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
                    <span>{t('dsh_start_exam', 'Imtihonni boshlash')}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                  <button type="button" className="btn secondary sm" onClick={() => setTargetModalOpen(true)}>
                    {t('dsh_pick_other_subject', 'Boshqa fan tanlash')}
                  </button>
                </div>
              </div>
            ) : (
              <div className="shome-exams__grid">
                {exams.map((exam) => (
                  <article key={exam.id} className="shome-exam-card">
                    <div className="shome-exam-card__badges">
                      {exam.is_bmb && <span className="st-pill st-pill--indigo">BMB</span>}
                      {exam.is_rasch && <span className="st-pill st-pill--emerald">1PL Rasch</span>}
                      {exam.is_english && <span className="st-pill st-pill--amber">IELTS / CEFR</span>}
                    </div>
                    <h3 className="shome-exam-card__title">{exam.title}</h3>
                    <div className="shome-exam-card__meta tabular-nums">
                      <span>
                        <Hash size={13} aria-hidden="true" /> {t('dsh_q_count', '{count} savol').replace('{count}', String(exam.question_count))}
                      </span>
                      {exam.duration_minutes > 0 && (
                        <span>
                          <Clock size={13} aria-hidden="true" /> {t('dsh_min_count', '{count} daq').replace('{count}', String(exam.duration_minutes))}
                        </span>
                      )}
                    </div>
                    <Link to={`/tests/${exam.id}`} className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" style={{ marginTop: 'auto', justifyContent: 'center' }}>
                      <span>{t('start_btn', 'Boshlash')}</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </Link>
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      {pendingReceipt && (
        <div className="dsh-banner" role="status">
          <span>
            <b>{t('dsh_receipt_title')}</b> · {pendingReceipt.plan.toUpperCase()}
          </span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">{t('dsh_receipt_view')}</Link>
        </div>
      )}
      {expiring && days !== null && (
        <div className="dsh-banner" role="status">
          <span>{t('dsh_expiry').replace('{n}', String(days))}</span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">{t('dsh_expiry_renew')}</Link>
        </div>
      )}

      {onboardingOpen && (
        <Suspense fallback={null}>
          <OnboardingModal
            isOpen={onboardingOpen}
            onClose={() => setOnboardingDismissed(true)}
            onSuccess={() => setOnboardingDismissed(true)}
          />
        </Suspense>
      )}

      {goalModalOpen && (
        <Suspense fallback={null}>
          <GoalModal
            isOpen={goalModalOpen}
            onClose={() => setGoalModalOpen(false)}
            onSaved={() => { load(); }}
            currentExam={data?.daily_goal?.target_exam || user?.target_exam || user?.exam_target}
            currentGrade={data?.daily_goal?.target_grade || user?.target_grade}
            currentQuestions={Number(data?.daily_goal?.goal_questions || user?.daily_goal_minutes || 30)}
            subject={subject}
          />
        </Suspense>
      )}

      {targetModalOpen && (
        <TargetPickerModal
          open={targetModalOpen}
          initial={target}
          onClose={() => setTargetModalOpen(false)}
          onSaved={(saved) => {
            load(saved.api_subject);
          }}
        />
      )}
    </div>
  );
}
