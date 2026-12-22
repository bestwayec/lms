import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CalendarDays, Flame, Settings, Target } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  AuthExpiredError,
  DashboardApi,
  PaymentsApi,
  type DashboardData,
  type DashboardWeakPart,
  type PaymentReceiptItem,
} from '../lib/api';
import { formatDisplayName } from '../lib/displayName';
import { hapticImpact } from '../lib/haptics';
import { useSubject } from '../lib/useSubject';
import { daysLeft, useEntitlement, useTier } from '../lib/useTier';

const GoalModal = lazy(() => import('../components/GoalModal'));
const OnboardingModal = lazy(() => import('../components/OnboardingModal'));

const SUBJECT_ACCENT: Record<string, string> = {
  uzbek: '#0ea5e9',
  chemistry: '#10b981',
  biology: '#14b8a6',
  law: '#8b5cf6',
  english: '#6366f1',
};

const ENGLISH_GOAL_LABELS: Record<string, string> = {
  ielts_academic: 'IELTS Academic',
  ielts_general: 'IELTS General',
  cefr_multilevel: 'CEFR Multi-level',
  general_english: 'CEFR Multi-level',
};

function examGoalLabel(subject: string, examTarget: string, englishTrack?: string | null, t?: (k: string, f?: string) => string): string {
  const tr = t || ((_k: string, f?: string) => f || '');
  if (subject === 'english') {
    if (englishTrack && ENGLISH_GOAL_LABELS[englishTrack]) return ENGLISH_GOAL_LABELS[englishTrack];
    if (examTarget === 'multilevel') return tr('exam_target_multilevel', 'CEFR Multi-level');
    return 'IELTS Academic';
  }
  const key = `exam_target_${examTarget}`;
  const fallback = examTarget && examTarget !== 'undecided' ? examTarget : tr('exam_target_undecided', 'Belgilanmagan');
  return tr(key, fallback);
}

/**
 * Goal-oriented Student Home:
 *  1) One Target Card — subject + exam goal + current level vs target + today's progress.
 *  2) Today's three concrete steps — (1) rework mistakes, (2) main practice / section, (3) RASH/Mock exam.
 * Only the student's own subject is linked; no "?subject=all" or foreign-subject shortcuts.
 */
export default function Dashboard() {
  const { user } = useAuth();
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const subject = useSubject();
  const tier = useTier();
  const entitlement = useEntitlement();

  const [loadedDashboard, setLoadedDashboard] = useState<{ subject: string; data: DashboardData } | null>(null);
  const [failedSubject, setFailedSubject] = useState<string | null>(null);
  const data = loadedDashboard?.subject === subject ? loadedDashboard.data : null;
  const failed = failedSubject === subject;
  const [pendingReceipt, setPendingReceipt] = useState<PaymentReceiptItem | null>(null);
  const [onboardingDismissed, setOnboardingDismissed] = useState(false);
  const [goalModalOpen, setGoalModalOpen] = useState(false);

  const role = (user?.role || '').toLowerCase();
  const isStudent = !(role === 'teacher' || role === 'admin' || role === 'superadmin' || role === 'center_admin' || user?.is_superuser);
  const onboardingOpen = Boolean(isStudent && user && !onboardingDismissed && user.onboarding_completed === false);

  useEffect(() => {
    let alive = true;
    PaymentsApi.myReceipts()
      .then(({ results }) => alive && setPendingReceipt(results.find((r) => r.status === 'pending') ?? null))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [user?.id]);

  const load = useCallback(() => {
    let alive = true;
    DashboardApi.get(subject)
      .then((d) => {
        if (alive) {
          setLoadedDashboard({ subject, data: d });
          setFailedSubject(null);
        }
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof AuthExpiredError) navigate('/login');
        else setFailedSubject(subject);
      });
    return () => {
      alive = false;
    };
  }, [subject, navigate]);

  useEffect(() => load(), [load]);

  const name = formatDisplayName(user?.full_name, user?.email) || t('user_default');
  const rawCandidate = (user?.first_name || name.split(' ')[0] || '').trim();
  const firstName = rawCandidate.length > 1 ? rawCandidate.charAt(0).toUpperCase() + rawCandidate.slice(1) : t('dsh_scholar_name');

  const days = tier.isPaid && !tier.isAdmin ? daysLeft(entitlement?.expires_at) : null;
  const expiring = days !== null && days <= 5 && entitlement?.source === 'subscription';

  const hubRoute = subject === 'english' ? '/english' : `/${subject}`;
  const accent = SUBJECT_ACCENT[subject] || SUBJECT_ACCENT.uzbek;

  const dateLabel = useMemo(() => {
    const now = new Date();
    try {
      return now.toLocaleDateString(lang === 'ru' ? 'ru-RU' : lang === 'en' ? 'en-GB' : 'uz-UZ', {
        day: 'numeric',
        month: 'long',
        weekday: 'long',
      });
    } catch {
      return now.toLocaleDateString();
    }
  }, [lang]);

  const goalQuestions = useMemo(() => {
    const fromApi = Number(data?.daily_goal?.goal_questions);
    if (Number.isFinite(fromApi) && fromApi > 0) return fromApi;
    const fromMins = Number(user?.daily_goal_minutes);
    if (Number.isFinite(fromMins) && fromMins > 0) return fromMins;
    return 30;
  }, [data?.daily_goal?.goal_questions, user?.daily_goal_minutes]);

  const completedQuestions = useMemo(() => {
    const fromApi = Number(data?.daily_goal?.completed_questions);
    return Number.isFinite(fromApi) ? fromApi : 0;
  }, [data?.daily_goal?.completed_questions]);

  const progressPct = Math.min(100, Math.max(0, Math.round((completedQuestions / Math.max(1, goalQuestions)) * 100)));
  const remainingQuestions = Math.max(0, goalQuestions - completedQuestions);

  // ---- Target Card values -------------------------------------------------
  const examTarget = data?.goal?.exam_target || data?.daily_goal?.target_exam || user?.exam_target || 'undecided';
  const goalText = examGoalLabel(subject, examTarget, user?.english_track, t);

  const rashBest = data?.rash_best ?? null;
  const cefrBest = data?.indicators?.best_overall ?? null;
  const currentLevel =
    rashBest?.level ||
    data?.goal?.current ||
    (subject === 'english' ? (cefrBest?.level || '') : '') ||
    data?.indicators?.best_grade ||
    '';
  const currentNote = rashBest
    ? `RASH T = ${rashBest.score.toFixed(2)}`
    : data?.indicators?.average_percentage != null
      ? `${t('dsh_ind_avg', "O'rtacha")}: ${Math.round(data.indicators.average_percentage)}%`
      : '';

  const targetValue =
    data?.goal?.target ||
    (subject === 'english'
      ? user?.target_band != null
        ? `Band ${Number(user.target_band).toFixed(1)}`
        : user?.target_cefr_level || ''
      : user?.target_grade || '');
  const targetNote = data?.goal?.reached === true
    ? t('dsh_goal_reached', "Maqsadga erishdingiz!")
    : data?.goal?.months
      ? t('shome_months_left', '{n} oy muddat').replace('{n}', String(data.goal.months))
      : user?.target_timeline_months
        ? t('shome_months_left', '{n} oy muddat').replace('{n}', String(user.target_timeline_months))
        : '';

  // ---- Today's three concrete steps --------------------------------------
  const partLabel = useCallback(
    (w: DashboardWeakPart) => {
      if (w.label) return w.label;
      return [w.section_code ? t(`omr_section_${w.section_code}`, w.section_name || w.section_code) : '']
        .filter(Boolean)
        .join(', ');
    },
    [t],
  );
  const practiceUrlFor = (w: DashboardWeakPart) =>
    `/tests?subject=${subject}&skill=${encodeURIComponent(w.section_code || '')}&type=${encodeURIComponent(w.question_type || '')}&mode=practice`;

  const dueMistakes = data?.mistakes?.due ?? 0;
  const weak = data?.weak_parts?.[0];
  const recommended = data?.recommended_practice?.[0];
  const focusPart = weak || recommended;

  const practiceStep = (() => {
    if (!data) return null;
    if (data.resume) {
      return {
        title: t('shome_step_practice', 'Asosiy mashq / bo‘lim'),
        desc: `${t('shome_step_resume', 'Davom etayotgan test')}: ${data.resume.title}`,
        cta: t('dsh_continue_plan_cta', 'Davom ettirish'),
        to: data.resume.route,
      };
    }
    if (focusPart) {
      return {
        title: t('shome_step_practice', 'Asosiy mashq / bo‘lim'),
        desc: `${t('shome_step_focus', "Bugungi zaif bo‘lim")}: ${partLabel(focusPart)}`,
        cta: t('shome_step_practice_cta', 'Mashqni boshlash'),
        to: practiceUrlFor(focusPart),
      };
    }
    return {
      title: t('shome_step_practice', 'Asosiy mashq / bo‘lim'),
      desc: t('shome_step_practice_fallback', "Faningiz bo‘yicha mashq testlarini boshlang."),
      cta: t('shome_step_practice_cta', 'Mashqni boshlash'),
      to: `/tests?subject=${subject}`,
    };
  })();

  const steps = [
    {
      key: 'mistakes',
      title: t('shome_step_mistakes', 'Xatolarni qayta ishlash'),
      desc:
        dueMistakes > 0
          ? t('shome_step_mistakes_due', '{n} ta xato takrorlashga tayyor — Leitner tizimi bo‘yicha mustahkamlang.').replace('{n}', String(dueMistakes))
          : t('shome_step_mistakes_none', "Takrorlash navbati bo‘sh. Testlarda xato qilsangiz, savollar avtomatik xatolar daftariga tushadi."),
      cta: t('shome_step_mistakes_cta', 'Xatolar daftari'),
      to: `/learning?subject=${subject}#mistakes`,
      badge: dueMistakes > 0 ? String(dueMistakes) : null,
    },
    practiceStep
      ? { key: 'practice', ...practiceStep, badge: null as string | null }
      : null,
    {
      key: 'mock',
      title: t('shome_step_mock', 'RASH / Mock imtihon'),
      desc:
        subject === 'english'
          ? t('shome_step_mock_english', "IELTS/CEFR to‘liq mock topshirib, haqiqiy band yoki darajangizni aniqlang.")
          : t('shome_step_mock_rash', "1PL RASH mock topshirib, T-bali (50 + 10θ) va A+…C darajangizni oling."),
      cta: t('shome_step_mock_cta', 'Mock boshlash'),
      to: `/tests?subject=${subject}&category=full_mock`,
      badge: null as string | null,
    },
  ].filter(Boolean) as {
    key: string;
    title: string;
    desc: string;
    cta: string;
    to: string;
    badge: string | null;
  }[];

  return (
    <div className="shome">
      {isStudent && failed && (
        <div className="shome-card" role="alert">
          <p>{t('dsh_error')}</p>
          <button type="button" className="btn secondary sm" onClick={() => { setFailedSubject(null); load(); }}>
            {t('error_retry')}
          </button>
        </div>
      )}

      {isStudent && !data && !failed && (
        <div className="shome-card shome-loading" role="status" aria-live="polite">
          {t('loading')}
        </div>
      )}

      {isStudent && data && !failed && (
        <>
          {/* 1) TARGET CARD: subject + exam goal + current level vs target + today's progress */}
          <section className="shome-target" aria-labelledby="shome-target-title" style={{ ['--shome-accent' as string]: accent }}>
            <div className="shome-target__head">
              <div>
                <span className="shome-target__date"><CalendarDays size={14} aria-hidden="true" /> {dateLabel}</span>
                <h1 id="shome-target-title">{t('dsh_greet_hi', 'Salom')}, {firstName}!</h1>
              </div>
              <div className="shome-target__actions">
                <Link className="btn secondary sm" to={hubRoute}>
                  {t('shome_open_hub', 'Fan markazi')} →
                </Link>
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => {
                    hapticImpact('light');
                    setGoalModalOpen(true);
                  }}
                  title={t('dsh_goal_title', 'Maqsad')}
                >
                  <Settings size={15} aria-hidden="true" /> {t('shome_change_goal', "Maqsadni o‘zgartirish")}
                </button>
              </div>
            </div>

            <div className="shome-target__meta">
              <span className="shome-chip shome-chip--subject">
                <span aria-hidden="true" className="shome-chip__dot" />
                {t(`subject_${subject}`, subject)}
              </span>
              <span className="shome-chip shome-chip--goal">
                <Target size={14} aria-hidden="true" /> {t('shome_exam_goal', 'Imtihon maqsadi')}: <strong>{goalText}</strong>
              </span>
              {typeof data.indicators?.streak === 'number' && data.indicators.streak > 0 && (
                <span className="shome-chip shome-chip--streak">
                  <Flame size={14} aria-hidden="true" /> {data.indicators.streak} {t('dsh_days_unit', 'kun')}
                </span>
              )}
            </div>

            <div className="shome-target__grid">
              <div className="shome-level">
                <span className="shome-level__label">{t('shome_current_level', 'Hozirgi daraja')}</span>
                <strong className="shome-level__value">{currentLevel || '—'}</strong>
                {currentNote && <span className="shome-level__note">{currentNote}</span>}
              </div>
              <div className="shome-level shome-level--target">
                <span className="shome-level__label">{t('shome_target_level', 'Maqsad')}</span>
                <strong className="shome-level__value">{targetValue || '—'}</strong>
                {targetNote && <span className="shome-level__note">{targetNote}</span>}
              </div>
              <div className="shome-today">
                <div className="shome-today__top">
                  <span className="shome-today__label">{t('shome_today_progress', 'Bugungi progress')}</span>
                  <strong>{completedQuestions}/{goalQuestions} {t('shome_questions_unit', 'savol')}</strong>
                </div>
                <div
                  className="shome-today__bar"
                  role="progressbar"
                  aria-label={t('shome_today_progress', 'Bugungi progress')}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={progressPct}
                >
                  <span style={{ width: `${progressPct}%` }} />
                </div>
                <p className="shome-today__note">
                  <strong>{t('shome_left', '{n} ta savol qoldi').replace('{n}', String(remainingQuestions))}</strong>
                  {data.daily_goal ? ` · ${data.daily_goal.completed_minutes}/${data.daily_goal.goal_minutes} ${t('minutes_short', 'daq')}` : ''}
                </p>
              </div>
            </div>
          </section>

          {/* 2) TODAY'S THREE CONCRETE STEPS */}
          <section className="shome-steps" aria-labelledby="shome-steps-title">
            <h2 id="shome-steps-title">{t('shome_today_steps', 'Bugungi 3 ta qadam')}</h2>
            <ol className="shome-steps__list">
              {steps.map((step, idx) => (
                <li key={step.key} className={`shome-step shome-step--${step.key}`}>
                  <span className="shome-step__num" aria-hidden="true">{idx + 1}</span>
                  <div className="shome-step__body">
                    <div className="shome-step__title-row">
                      <h3>{step.title}</h3>
                      {step.badge && <span className="shome-step__badge">{step.badge}</span>}
                    </div>
                    <p>{step.desc}</p>
                    <Link to={step.to} className={idx === 0 ? 'st-btn-3d st-btn-3d--emerald st-btn-3d--sm' : 'btn secondary sm'}>
                      {step.cta} →
                    </Link>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </>
      )}

      {isStudent && pendingReceipt && (
        <div className="dsh-banner" role="status">
          <span>
            <b>{t('dsh_receipt_title')}</b> · {pendingReceipt.plan.toUpperCase()}
          </span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">{t('dsh_receipt_view')}</Link>
        </div>
      )}
      {isStudent && expiring && days !== null && (
        <div className="dsh-banner" role="status">
          <span>{t('dsh_expiry').replace('{n}', String(days))}</span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">{t('dsh_expiry_renew')}</Link>
        </div>
      )}

      {!isStudent && (
        <section className="shome-card">
          <h1>{t('tb_title_home', 'Boshqaruv Paneli')}</h1>
          <p className="muted">{t('shome_staff_hint', "O‘quvchi sahifasi faqat o‘quvchilar uchun. Ish stolingizga o‘ting.")}</p>
          <Link className="btn primary sm" to="/teacher">{t('teacher_cabinet', "O'qituvchi Kabineti")} →</Link>
        </section>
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
            currentQuestions={goalQuestions}
            subject={subject}
          />
        </Suspense>
      )}
    </div>
  );
}
