import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Award,
  CheckCircle2,
  Crown,
  FileText,
  Lock,
  Radio,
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
  type EssayPeriodQuota,
  type PaymentReceiptItem,
} from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';
import { formatDisplayName } from '../lib/displayName';
import { formatGradeLabel } from '../lib/gradeFormat';
import { useSubject } from '../lib/useSubject';
import { daysLeft, useEntitlement, useTier } from '../lib/useTier';
import TargetPickerModal, { type StudentTargetData } from '../components/TargetPickerModal';
import QuickCodeRedeemCard from '../components/QuickCodeRedeemCard';
import TeacherCodeUnlockModal from '../components/TeacherCodeUnlockModal';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';

const OnboardingModal = lazy(() => import('../components/OnboardingModal'));
const GoalModal = lazy(() => import('../components/GoalModal'));

interface LiveNationalMockSummary {
  id: number;
  title: string;
  subject: string;
  ends_at: string;
  is_free: boolean;
}

interface DashboardPlanAccess {
  plan_type: string;
  plan_name: string;
  is_paid: boolean;
  expires_at: string | null;
  essay_quota?: EssayPeriodQuota;
}

interface NormalizedWeakTopic {
  topic_slug: string;
  topic_title: string;
  section_title?: string;
  mastery_pct: number;
  attempts_count: number;
}

type EnrichedDashboardData = DashboardData & {
  student_target?: StudentTargetData;
  plan_access?: DashboardPlanAccess;
  live_national_mock?: LiveNationalMockSummary | null;
  error_notebook_due?: number;
  weak_topics?: NormalizedWeakTopic[];
  indicators?: DashboardData['indicators'] & {
    accuracy_percentage?: number | null;
    latest_rasch_grade?: string | null;
    latest_rasch_score?: number | null;
    latest_percentage?: number | null;
    latest_attempt_at?: string | null;
  };
};

const SUBJECT_ACCENT: Record<string, string> = {
  uzbek: '#10b981',
  chemistry: '#0ea5e9',
  biology: '#14b8a6',
  law: '#8b5cf6',
  english: '#6366f1',
};

interface NextStepAction {
  badge: string;
  title: string;
  subtitle: string;
  ctaLabel: string;
  route: string;
  tone: 'emerald' | 'amber' | 'indigo';
  kind: 'resume' | 'live_mock' | 'error_notebook' | 'full_exam';
}

/**
 * Zero-Confusion Student Dashboard (Stage 3):
 *  1) Top Plan & Access Bar — current plan (Bepul/Pro/Premium), DD.MM.YYYY expiry,
 *     AI Essay quota (X/10 Pro, To'liq Premium, locked Free), 1-click Teacher Code button,
 *     and Upgrade button when Free.
 *  2) Single Primary "Keyingi qadam" Hero Card — ONE dynamic action based on live data:
 *     in-progress attempt -> live National Mock -> due Error Notebook -> start full exam.
 *  3) Clean Compact Progress Strip — latest Rasch score + Milliy Sertifikat level (A+..C),
 *     weak-topic shortcut, and concise recent attempts list (max 5 rows, DD.MM.YYYY).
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
  const [codeModalOpen, setCodeModalOpen] = useState(false);
  const [codeBanner, setCodeBanner] = useState<string | null>(null);
  const [onboardingDismissed, setOnboardingDismissed] = useState(false);

  const role = (user?.role || '').toLowerCase();
  const isStudent = !(
    role === 'teacher' ||
    role === 'admin' ||
    role === 'superadmin' ||
    role === 'center_admin' ||
    user?.is_superuser
  );
  const onboardingOpen = Boolean(isStudent && user && !onboardingDismissed && user.onboarding_completed === false);

  const data = loaded?.subject === subject ? loaded.data : null;
  const failed = failedSubject === subject;

  const days = tier.isPaid && !tier.isAdmin ? daysLeft(entitlement?.expires_at) : null;
  const expiring = days !== null && days <= 5 && entitlement?.source === 'subscription';

  const load = useCallback(
    (overrideSubject?: string) => {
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
    },
    [subject, navigate],
  );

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

  // Never leak synthetic .tma emails in greetings
  const safeName = formatDisplayName(user?.full_name, user?.email) || t('user_default', "O'quvchi");
  const firstName = (user?.first_name || safeName.split(' ')[0] || '').trim() || t('user_default', "O'quvchi");
  const accent = SUBJECT_ACCENT[subject] || '#10b981';

  const fallbackExamLabel = t('dsh_exam_national_cert', 'Milliy sertifikat');
  const fallbackSubjLabel = t(`subject_${subject}`, 'Ona tili');
  const fallbackGrade = user?.target_grade || 'A+';
  const target: StudentTargetData = data?.student_target ?? {
    target_exam_type: 'milliy_sertifikat',
    target_subject:
      subject === 'english'
        ? 'ingliz_tili'
        : subject === 'chemistry'
          ? 'kimyo'
          : subject === 'biology'
            ? 'biologiya'
            : subject === 'law'
              ? 'huquq'
              : 'ona_tili',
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

  // Resolve Plan & Access Bar data
  const rawPlanType = (
    data?.plan_access?.plan_type ||
    entitlement?.plan_type ||
    tier.code ||
    'free'
  ).toLowerCase();
  const isPremium = rawPlanType === 'premium' || rawPlanType === 'family';
  const isPro = rawPlanType === 'pro';
  const isFreePlan = !tier.isPaid && !tier.isAdmin && !isPro && !isPremium;
  const planBadgeLabel = isPremium
    ? t('dsh_plan_premium')
    : isPro
      ? t('dsh_plan_pro')
      : tier.isAdmin
        ? t('dsh_plan_premium')
        : t('dsh_plan_free');
  const expiresAtIso = data?.plan_access?.expires_at || entitlement?.expires_at || null;
  const expiresAtFormatted = expiresAtIso ? formatDateDMY(expiresAtIso) : '';

  const essayQuota: EssayPeriodQuota | undefined =
    data?.plan_access?.essay_quota || entitlement?.essay_quota;
  const essayQuotaText = (() => {
    if (essayQuota?.unlimited || isPremium || tier.isAdmin) {
      return t('dsh_essay_full');
    }
    if (essayQuota && !essayQuota.locked && typeof essayQuota.limit === 'number' && essayQuota.limit > 0) {
      return t('dsh_essay_quota_ratio')
        .replace('{remaining}', String(essayQuota.remaining ?? 0))
        .replace('{limit}', String(essayQuota.limit));
    }
    if (isPro) {
      const lim = entitlement?.text_essay?.limit ?? 10;
      const rem = entitlement?.text_essay?.remaining ?? lim;
      return t('dsh_essay_quota_ratio')
        .replace('{remaining}', String(rem))
        .replace('{limit}', String(lim));
    }
    return t('dsh_essay_locked');
  })();
  const essayQuotaLocked = !essayQuota?.unlimited && !isPremium && !tier.isAdmin && (essayQuota?.locked || isFreePlan);

  // Resolve SINGLE Primary "Keyingi qadam" Hero Action (zero choice paralysis)
  const dueErrorCount = data?.error_notebook_due ?? data?.mistakes?.due ?? 0;
  const nextStep: NextStepAction = (() => {
    if (data?.resume?.route) {
      return {
        badge: t('dsh_next_step_label'),
        title: t('dsh_resume_exam'),
        subtitle: data.resume.title,
        ctaLabel: t('dsh_resume_exam'),
        route: data.resume.route,
        tone: 'emerald',
        kind: 'resume',
      };
    }
    if (data?.live_national_mock) {
      return {
        badge: t('dsh_live_mock_badge'),
        title: data.live_national_mock.title,
        subtitle: t('dsh_live_mock_desc'),
        ctaLabel: t('dsh_start_live_mock'),
        route: '/tests?tab=mocks',
        tone: 'amber',
        kind: 'live_mock',
      };
    }
    if (dueErrorCount > 0) {
      return {
        badge: t('dsh_next_step_label'),
        title: t('dsh_error_notebook_cta').replace('{count}', String(dueErrorCount)),
        subtitle: t('dsh_error_notebook_desc'),
        ctaLabel: t('dsh_error_notebook_cta').replace('{count}', String(dueErrorCount)),
        route: '/tests?tab=errors',
        tone: 'indigo',
        kind: 'error_notebook',
      };
    }
    return {
      badge: t('dsh_next_step_label'),
      title: `${target.subject_label} · ${target.exam_type_label}`,
      subtitle: t('dsh_full_exam_desc'),
      ctaLabel: t('dsh_start_full_exam', 'Imtihonni boshlash'),
      route: '/tests',
      tone: 'emerald',
      kind: 'full_exam',
    };
  })();

  const latestGradeRaw =
    data?.indicators?.latest_rasch_grade ||
    data?.rash_best?.level ||
    data?.indicators?.best_grade ||
    null;
  const latestGrade = formatGradeLabel(latestGradeRaw, t) || null;
  const latestRaschScore = data?.indicators?.latest_rasch_score ?? data?.rash_best?.score ?? null;
  const latestPercentage = data?.indicators?.latest_percentage ?? data?.indicators?.average_percentage ?? null;
  const latestAttemptAt = data?.indicators?.latest_attempt_at ?? data?.rash_best?.calculated_at ?? null;
  const weakTopicTop = data?.weak_topics?.[0] ?? null;
  const weakTop = data?.weak_parts?.[0] ?? null;
  const recentAttempts = (data?.recent ?? []).slice(0, 5);

  return (
    <div className="shome" style={{ overflowX: 'hidden', display: 'grid', gap: 16 }}>
      <UnifiedResultStrip />

      {/* 1) Top Plan & Access Bar (Instant Clarity — teacher code lives in QuickCodeRedeemCard directly below) */}
      <section
        aria-label={t('dsh_plan_bar_aria')}
        className="st-card"
        style={{
          padding: '14px 16px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 10, minWidth: 0 }}>
          <span
            className={`st-pill ${isPremium ? 'st-pill--amber' : isPro ? 'st-pill--emerald' : 'st-pill--indigo'}`}
            style={{ fontWeight: 800, display: 'inline-flex', alignItems: 'center', gap: 5 }}
          >
            <Crown size={14} aria-hidden="true" />
            <span>{planBadgeLabel}</span>
          </span>

          {expiresAtFormatted && !isFreePlan && (
            <span className="muted small tabular-nums">
              {t('dsh_plan_expires').replace('{date}', expiresAtFormatted)}
            </span>
          )}

          <span
            className="st-pill tabular-nums"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              background: essayQuotaLocked ? 'var(--bg-elevated)' : 'var(--brand-tint)',
              color: essayQuotaLocked ? 'var(--text-secondary)' : 'var(--brand-primary)',
              border: '1px solid var(--border-subtle)',
              fontWeight: 700,
              fontSize: 12.5,
            }}
          >
            {essayQuotaLocked ? (
              <Lock size={13} aria-hidden="true" />
            ) : (
              <FileText size={13} aria-hidden="true" />
            )}
            <span>
              {t('dsh_essay_quota_label')}: {essayQuotaText}
            </span>
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {isFreePlan && (
            <Link
              to="/subscribe"
              className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
              style={{
                minHeight: 44,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                textDecoration: 'none',
                whiteSpace: 'nowrap',
              }}
            >
              <Sparkles size={15} aria-hidden="true" />
              <span>{t('dsh_upgrade_btn')}</span>
            </Link>
          )}
        </div>
      </section>

      {codeBanner && (
        <div
          role="status"
          className="st-card"
          style={{
            padding: '10px 14px',
            borderColor: 'var(--success-border, rgba(16,185,129,0.4))',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            fontSize: 13.5,
            fontWeight: 600,
            color: 'var(--success-text)',
          }}
        >
          <CheckCircle2 size={16} aria-hidden="true" />
          <span>{codeBanner}</span>
        </div>
      )}

      <QuickCodeRedeemCard
        onUnlocked={(res) => {
          setCodeBanner(res.message || t('tac_redeem_ok'));
          load();
        }}
      />

      {failed && (
        <div className="shome-card" role="alert">
          <p>{t('dsh_error', "Ma'lumotlarni yuklab bo'lmadi.")}</p>
          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 44 }}
            onClick={() => {
              setFailedSubject(null);
              load();
            }}
          >
            {t('error_retry', 'Qayta urinish')}
          </button>
        </div>
      )}

      {!data && !failed && (
        <div
          className="shome-card shome-loading"
          role="status"
          aria-live="polite"
          style={{ display: 'grid', gap: 12 }}
        >
          <div className="g-skeleton" style={{ height: 26, width: '48%' }} />
          <div className="g-skeleton" style={{ height: 18, width: '72%' }} />
          <span className="sr-only">{t('loading', 'Yuklanmoqda...')}</span>
        </div>
      )}

      {data && !failed && (
        <>
          {/* 2) Single Primary "Keyingi qadam" Hero Card (No Choice Paralysis) */}
          <section
            className="shome-hero shome-target"
            aria-labelledby="shome-hero-title"
            style={{ ['--shome-accent' as string]: accent }}
          >
            <div className="shome-hero__top">
              <div style={{ minWidth: 0, display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                  <span
                    className={`st-pill ${
                      nextStep.kind === 'live_mock' ? 'st-pill--amber' : 'st-pill--emerald'
                    }`}
                    style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 700 }}
                  >
                    {nextStep.kind === 'live_mock' && <Radio size={13} aria-hidden="true" />}
                    <span>{nextStep.badge}</span>
                  </span>
                  <span className="shome-hero__eyebrow" style={{ margin: 0 }}>
                    {t('dsh_hello_name', 'Salom, {name}').replace('{name}', firstName)}
                  </span>
                </div>

                <h1 id="shome-hero-title" className="shome-hero__title" style={{ margin: 0 }}>
                  {nextStep.title}
                </h1>
                <p className="muted small" style={{ margin: 0 }}>
                  {nextStep.subtitle}
                </p>

                <div className="shome-hero__chips shome-target__actions">
                  <span className="shome-chip shome-chip--target">
                    <Target size={14} aria-hidden="true" />
                    <span>
                      {t('dsh_target_label', 'Maqsad')}: <strong>{target.target_grade}</strong>
                    </span>
                  </span>
                  <button
                    type="button"
                    className="shome-chip shome-chip--action"
                    style={{ minHeight: 44 }}
                    onClick={() => setTargetModalOpen(true)}
                  >
                    <Sparkles size={13} aria-hidden="true" />
                    <span>{t('dsh_change_target', 'Maqsadni o‘zgartirish')}</span>
                  </button>
                  <button
                    type="button"
                    className="shome-chip shome-chip--action"
                    style={{ minHeight: 44 }}
                    onClick={() => setGoalModalOpen(true)}
                  >
                    <Settings size={13} aria-hidden="true" />
                    <span>{t('dsh_daily_plan', 'Kunlik reja')}</span>
                  </button>
                </div>
              </div>

              <div className="shome-hero__cta-wrap shome-target__actions">
                <Link
                  to={nextStep.route}
                  className={`st-btn-3d st-btn-3d--${nextStep.tone} shome-hero__cta`}
                  style={{ minHeight: 48, textDecoration: 'none' }}
                >
                  <span>{nextStep.ctaLabel}</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </Link>
              </div>
            </div>
          </section>

          {/* 3) Clean Compact Progress Strip */}
          <section
            aria-label={t('dsh_metrics_aria', 'Qisqa natijalar xulosasi')}
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))',
              gap: 12,
            }}
          >
            {/* Latest Rasch score + Milliy Sertifikat grade */}
            <div className="shome-metric shome-level">
              <span className="shome-metric__label">
                <Award size={14} aria-hidden="true" /> {t('dsh_latest_rasch', 'Oxirgi Rasch daraja')}
              </span>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
                <strong className="shome-metric__value shome-level__value tabular-nums">
                  {latestGrade || (latestPercentage != null && (data.indicators?.tests_taken ?? 0) > 0 ? `${Math.round(latestPercentage)}%` : '—')}
                </strong>
                {latestRaschScore != null && (
                  <span className="st-pill st-pill--emerald tabular-nums" style={{ fontWeight: 700 }}>
                    {t('dsh_tscore', 'T-ball')}: {latestRaschScore.toFixed(1)}
                  </span>
                )}
              </div>
              <span className="shome-metric__sub tabular-nums">
                {(data.indicators?.tests_taken ?? 0) > 0
                  ? `${t('dsh_exams_count', '{count} ta imtihon').replace(
                      '{count}',
                      String(data.indicators?.tests_taken),
                    )}${latestAttemptAt ? ` · ${formatDateDMY(latestAttemptAt)}` : ''}`
                  : t('dsh_no_result_yet', 'Hali natija yo‘q')}
              </span>
            </div>

            {/* Weak-topic practice shortcut (unified with /topics canonical mastery) */}
            <div className="shome-metric shome-metric--action">
              <span className="shome-metric__label">
                <RotateCcw size={14} aria-hidden="true" /> {t('dsh_weak_topic_title')}
              </span>
              <strong style={{ fontSize: 15, fontWeight: 700 }} className="tabular-nums">
                {weakTopicTop
                  ? `${weakTopicTop.topic_title} · ${weakTopicTop.mastery_pct}%`
                  : weakTop
                    ? weakTop.section_name || weakTop.section_code || t('dsh_practice_mistakes')
                    : dueErrorCount > 0
                      ? t('dsh_error_notebook_cta').replace('{count}', String(dueErrorCount))
                      : t('dsh_weak_topic_none')}
              </strong>
              <Link
                to={
                  weakTopicTop
                    ? '/topics'
                    : dueErrorCount > 0
                      ? '/tests?tab=errors'
                      : `/tests?subject=${target.api_subject}`
                }
                className="btn secondary sm"
                style={{ alignSelf: 'flex-start', marginTop: 6, minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6, textDecoration: 'none' }}
              >
                <TrendingUp size={14} aria-hidden="true" />
                <span>{t('dsh_start_practice', 'Mashqni boshlash →')}</span>
              </Link>
            </div>
          </section>

          {/* Concise Recent Attempts List (max 5 rows, DD.MM.YYYY, zero .tma leaks) */}
          <section className="st-card" aria-labelledby="shome-recent-title" style={{ padding: 16, display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
              <h2 id="shome-recent-title" style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>
                {t('dsh_recent_attempts_title')}
              </h2>
              <Link
                to="/results"
                className="btn ghost sm"
                style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', textDecoration: 'none' }}
              >
                {t('dsh_all_results')}
              </Link>
            </div>

            {recentAttempts.length === 0 ? (
              <p className="muted small" style={{ margin: 0 }}>
                {t('dsh_recent_attempts_empty')}
              </p>
            ) : (
              <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 8 }}>
                {recentAttempts.map((item) => (
                  <li key={item.result_id}>
                    <Link
                      to={`/results/${item.result_id}`}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 10,
                        padding: '10px 12px',
                        minHeight: 48,
                        borderRadius: 12,
                        border: '1px solid var(--border-subtle)',
                        background: 'var(--bg-elevated)',
                        color: 'inherit',
                        textDecoration: 'none',
                        flexWrap: 'wrap',
                      }}
                    >
                      <div style={{ minWidth: 0, flex: '1 1 180px' }}>
                        <div style={{ fontWeight: 700, fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {item.title}
                        </div>
                        <span className="muted small tabular-nums">
                          {item.finished_at ? formatDateDMY(item.finished_at) : '—'}
                        </span>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                        {item.grade && (
                          <span className="st-pill st-pill--emerald" style={{ fontWeight: 800 }}>
                            {formatGradeLabel(item.grade, t)}
                          </span>
                        )}
                        <strong className="tabular-nums" style={{ fontSize: 14 }}>
                          {Math.round(item.percentage)}%
                        </strong>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {pendingReceipt && (
        <div className="dsh-banner" role="status">
          <span>
            <b>{t('dsh_receipt_title')}</b> · {pendingReceipt.plan.toUpperCase()}
          </span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm" style={{ minHeight: 44 }}>
            {t('dsh_receipt_view')}
          </Link>
        </div>
      )}
      {expiring && days !== null && (
        <div className="dsh-banner" role="status">
          <span>{t('dsh_expiry').replace('{n}', String(days))}</span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm" style={{ minHeight: 44 }}>
            {t('dsh_expiry_renew')}
          </Link>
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

      {goalModalOpen && (
        <Suspense fallback={null}>
          <GoalModal
            isOpen={goalModalOpen}
            onClose={() => setGoalModalOpen(false)}
            onSaved={() => {
              load();
            }}
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            {...({
              currentExam: (data as any)?.daily_goal?.target_exam || (user as any)?.target_exam || (user as any)?.exam_target,
              currentGrade: (data as any)?.daily_goal?.target_grade || (user as any)?.target_grade,
              currentQuestions: Number((data as any)?.daily_goal?.goal_questions || (user as any)?.daily_goal_minutes || 30),
              subject,
            } as any)}
          />
        </Suspense>
      )}

      <TeacherCodeUnlockModal
        isOpen={codeModalOpen}
        onClose={() => setCodeModalOpen(false)}
        onUnlocked={(res) => {
          setCodeBanner(res.message || t('tac_redeem_ok'));
          setCodeModalOpen(false);
          load();
        }}
      />
    </div>
  );
}
