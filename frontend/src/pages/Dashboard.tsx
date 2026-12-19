import { useCallback, useEffect, useMemo, useState, useRef, lazy, Suspense } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  AuthExpiredError,
  DashboardApi,
  GamificationApi,
  PaymentsApi,
  MockTests,
  StudentGroupDetailApi,
  type DashboardData,
  type DashboardRecent,
  type DashboardWeakPart,
  type PaymentReceiptItem,
  type StreakInfoResponse,
} from '../lib/api';
import { formatDisplayName, initialsOf } from '../lib/displayName';
import { measuredParts } from '../lib/dashboardMetrics';
import { splitRadarLabel } from '../lib/radarLabel';
import { essayKind, essayStatus, scoreLabel } from '../lib/essays';
import { useSubject } from '../lib/useSubject';
import { daysLeft, useEntitlement, useTier } from '../lib/useTier';
import { Target, KeyRound, Trophy, Settings, Users } from 'lucide-react';
import { hapticImpact, hapticNotify } from '../lib/haptics';
import { useToast } from '../context/toastState';
import ReferralCard from '../components/ReferralCard';
import { openTelegramUrl } from './tma/telegram';

const GoalModal = lazy(() => import('../components/GoalModal'));
const OnboardingModal = lazy(() => import('../components/OnboardingModal'));
const DailyBlitzModal = lazy(() => import('../components/DailyBlitzModal'));

export interface SubjectGoalConfig {
  goalText: string;
  badgeClass: string;
  badgeStyle: { color: string; backgroundColor: string; borderColor: string };
}

const SUBJECT_GOAL_CONFIG: Record<string, SubjectGoalConfig> = {
  chemistry: {
    goalText: 'dsh_track_chemistry',
    badgeClass: 'text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
    badgeStyle: { color: 'var(--text-primary)', backgroundColor: 'rgba(16, 185, 129, 0.12)', borderColor: 'rgba(16, 185, 129, 0.3)' },
  },
  uzbek: {
    goalText: 'dsh_track_uzbek',
    badgeClass: 'text-sky-600 dark:text-sky-400 bg-sky-500/10 border-sky-500/30',
    badgeStyle: { color: 'var(--text-primary)', backgroundColor: 'rgba(14, 165, 233, 0.12)', borderColor: 'rgba(14, 165, 233, 0.3)' },
  },
  biology: {
    goalText: 'dsh_track_biology',
    badgeClass: 'text-teal-600 dark:text-teal-400 bg-teal-500/10 border-teal-500/30',
    badgeStyle: { color: 'var(--text-primary)', backgroundColor: 'rgba(6, 182, 212, 0.12)', borderColor: 'rgba(6, 182, 212, 0.3)' },
  },
  law: {
    goalText: 'dsh_track_law',
    badgeClass: 'text-purple-600 dark:text-purple-400 bg-purple-500/10 border-purple-500/30',
    badgeStyle: { color: 'var(--text-primary)', backgroundColor: 'rgba(139, 92, 246, 0.12)', borderColor: 'rgba(139, 92, 246, 0.3)' },
  },
  english: {
    goalText: 'dsh_track_english',
    badgeClass: 'text-blue-600 dark:text-blue-400 bg-blue-500/10 border-blue-500/20',
    badgeStyle: { color: 'var(--text-primary)', backgroundColor: 'rgba(59, 130, 246, 0.12)', borderColor: 'rgba(59, 130, 246, 0.3)' },
  },
};

function resolveTrackBadgeKey(userExamTarget?: string, subject?: string): string {
  const currentSub = subject || 'uzbek';
  const cfg = SUBJECT_GOAL_CONFIG[currentSub] || SUBJECT_GOAL_CONFIG.uzbek;
  const target = String(userExamTarget || '').toLowerCase();

  if (currentSub === 'english') {
    if (target === 'ielts') return 'dsh_track_english_ielts';
    if (target === 'cefr' || target === 'multilevel') return 'dsh_track_english_cefr';
    return cfg.goalText;
  }
  if (currentSub === 'chemistry') {
    if (target.includes('dtm')) return 'dsh_track_chemistry_dtm';
    return cfg.goalText;
  }
  if (currentSub === 'biology') {
    if (target.includes('dtm') || target.includes('cbt')) return 'dsh_track_biology_cbt';
    return cfg.goalText;
  }
  if (currentSub === 'law') {
    if (target.includes('bmba')) return 'dsh_track_law_bmba';
    return cfg.goalText;
  }
  // uzbek
  if (target === 'bmba' || target === 'dtm') return 'dsh_track_uzbek_dtm';
  return cfg.goalText;
}

/** Student dashboard: one main action, daily goal, real indicators, recent results, weak parts, goal. */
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
  const [streakData, setStreakData] = useState<StreakInfoResponse | null>(null);
  const [blitzModalOpen, setBlitzModalOpen] = useState(false);
  const [goalModalOpen, setGoalModalOpen] = useState(false);
  const [pinCode, setPinCode] = useState('');
  const [pinBoxes, setPinBoxes] = useState<string[]>(['', '', '', '', '', '']);
  const pinRefs = useRef<(HTMLInputElement | null)[]>([]);
  const [pinBusy, setPinBusy] = useState(false);
  const [pinErr, setPinErr] = useState<string | null>(null);

  const handlePinBoxChange = (idx: number, val: string) => {
    const char = val.slice(-1).toUpperCase();
    const next = [...pinBoxes];
    next[idx] = char;
    setPinBoxes(next);
    setPinCode(next.join(''));
    if (pinErr) setPinErr(null);
    if (char && idx < 5) {
      pinRefs.current[idx + 1]?.focus();
    }
  };

  const handlePinKeyDown = (idx: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !pinBoxes[idx] && idx > 0) {
      pinRefs.current[idx - 1]?.focus();
    }
  };

  const handlePinPaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData('text').replace(/\s+/g, '').slice(0, 6).toUpperCase();
    const next = [...pinBoxes];
    for (let i = 0; i < 6; i++) {
      next[i] = pasted[i] || '';
    }
    setPinBoxes(next);
    setPinCode(next.join(''));
    if (pinErr) setPinErr(null);
    const focusIdx = Math.min(5, pasted.length);
    pinRefs.current[focusIdx]?.focus();
  };

  const handleJoinByPin = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = (pinCode || pinBoxes.join('')).replace(/\s+/g, '').toUpperCase();
    if (!clean) return;
    setPinBusy(true);
    setPinErr(null);
    hapticImpact('light');
    try {
      if (clean.toLowerCase().startsWith('group_')) {
        navigate(`/groups/${clean.replace(/group_/i, '')}`);
        return;
      }
      if (/^\d+$/.test(clean)) {
        navigate(`/tests/${clean}`);
        return;
      }
      const res = await MockTests.join(clean);
      if (res && res.attempt_id) {
        hapticNotify('success');
        navigate(`/take/${res.attempt_id}`);
        return;
      }
      navigate(`/tests?code=${encodeURIComponent(clean)}`);
    } catch {
      setPinErr(t('dsh_pin_not_found'));
      hapticNotify('error');
    } finally {
      setPinBusy(false);
    }
  };

  const toast = useToast();
  const [groupCodeInput, setGroupCodeInput] = useState('');
  const [groupJoining, setGroupJoining] = useState(false);
  const [groupJoinError, setGroupJoinError] = useState<string | null>(null);

  const handleJoinGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    const code = groupCodeInput.trim().toUpperCase();
    if (!code) return;
    setGroupJoining(true);
    setGroupJoinError(null);
    try {
      const res = await StudentGroupDetailApi.joinByCode(code);
      toast.success(res.message || t('dsh_group_joined_ok'));
      const gid = (res.group as any)?.id || (res as any).group_id;
      if (gid) {
        navigate(`/groups/${gid}`);
      } else {
        window.location.reload();
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : t('dsh_group_join_err');
      setGroupJoinError(msg);
      toast.error(msg);
    } finally {
      setGroupJoining(false);
    }
  };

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
      .then((d) => { if (alive) { setLoadedDashboard({ subject, data: d }); setFailedSubject(null); } })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof AuthExpiredError) navigate('/login');
        else setFailedSubject(subject);
      });
    return () => {
      alive = false;
    };
  }, [subject, navigate]);

  useEffect(() => {
    GamificationApi.streak().then(setStreakData).catch(() => {});
    return load();
  }, [load]);

  const name = formatDisplayName(user?.full_name, user?.email) || t('user_default');
  const days = tier.isPaid && !tier.isAdmin ? daysLeft(entitlement?.expires_at) : null;
  const expiring = days !== null && days <= 5 && entitlement?.source === 'subscription';
  const ind = data?.indicators;
  const hasActivity = Boolean(ind && (ind.tests_taken > 0 || ind.essays.count > 0));

  // Daily Goal calculation
  const trackBadgeLabel = t(resolveTrackBadgeKey(data?.daily_goal?.target_exam || user?.exam_target || user?.target_exam, subject));

  const dateOf = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(lang) : '');
  const sectionName = useCallback(
    (code: string, fallback: string) => t(`omr_section_${code}`, fallback || code),
    [t],
  );

  const partLabel = useCallback((w: DashboardWeakPart) => {
    if (w.label) return w.label;
    return (
      [
        w.section_code ? sectionName(w.section_code, w.section_name) : '',
        w.part ? `${t('rv_part')} ${w.part}` : '',
      ]
        .filter(Boolean)
        .join(', ') + ` (${t(`rv_type_${w.question_type}`, w.question_type)})`
    );
  }, [sectionName, t]);

  const weakPracticeUrl = (w: DashboardWeakPart) =>
    `/tests?skill=${encodeURIComponent(w.section_code || '')}&type=${encodeURIComponent(w.question_type || '')}&mode=practice`;

  const recentSummary = (r: DashboardRecent): string => {
    if (r.trial) return `${t('dsh_trial_tag')}: ${r.correct}/${r.total}`;
    if (r.sections.length > 1) {
      return r.sections.map((s) => `${sectionName(s.code, s.name)} ${Math.round(s.score)}/${s.max}`).join(' · ');
    }
    if (r.kind === 'bmb') {
      return `${Math.round(r.percentage)}%${r.grade ? ` · ${t('dsh_grade')} ${r.grade}` : ''}`;
    }
    return `${r.correct}/${r.total}`;
  };

  const indicators: { label: string; value: string; note?: string }[] = [];
  if (ind) {
    indicators.push({ label: t('dsh_ind_tests'), value: String(ind.tests_taken) });
    if (subject === 'english') {
      indicators.push({
        label: t('dsh_ind_listening'),
        value: ind.best_sections.LISTENING != null ? String(ind.best_sections.LISTENING) : '—',
        note: ind.best_sections.LISTENING != null ? t('dsh_ind_of_75') : undefined,
      });
      indicators.push({
        label: t('dsh_ind_reading'),
        value: ind.best_sections.READING != null ? String(ind.best_sections.READING) : '—',
        note: ind.best_sections.READING != null ? t('dsh_ind_of_75') : undefined,
      });
    } else {
      indicators.push({
        label: t('dsh_ind_avg'),
        value: ind.average_percentage != null ? `${Math.round(ind.average_percentage)}%` : '—',
      });
      indicators.push({ label: t('dsh_ind_best_grade'), value: ind.best_grade || '—' });
    }
    indicators.push({
      label: t('dsh_ind_essays'),
      value: String(ind.essays.count),
      note:
        ind.essays.last_score != null && ind.essays.last_max
          ? t('dsh_ind_essay_last').replace('{score}', String(Math.round(ind.essays.last_score))).replace('{max}', String(ind.essays.last_max))
          : undefined,
    });
  }

  const rawCandidate = (user?.first_name || name.split(' ')[0] || '').trim();
  const firstName =
    rawCandidate.length > 1
      ? rawCandidate.charAt(0).toUpperCase() + rawCandidate.slice(1)
      : t('dsh_scholar_name');

  const goalQuestions = useMemo(() => {
    const fromApi = Number(data?.daily_goal?.goal_questions);
    if (Number.isFinite(fromApi) && fromApi > 0) return fromApi;
    const fromSummary = (user?.daily_plan_summary as Record<string, unknown> | undefined)?.goal_questions;
    if (Number.isFinite(Number(fromSummary)) && Number(fromSummary) > 0) return Number(fromSummary);
    const fromMins = Number(user?.daily_goal_minutes);
    if (Number.isFinite(fromMins) && fromMins > 0) return fromMins;
    return 30;
  }, [data?.daily_goal?.goal_questions, user?.daily_plan_summary, user?.daily_goal_minutes]);

  const completedQuestions = useMemo(() => {
    const fromApi = Number(data?.daily_goal?.completed_questions);
    if (Number.isFinite(fromApi)) return fromApi;
    return 0;
  }, [data?.daily_goal?.completed_questions]);

  const questionsProgressPct = Math.min(
    100,
    Math.round((completedQuestions / Math.max(1, goalQuestions)) * 100)
  );


  const radarTopics = useMemo(() => measuredParts(data?.weak_parts || []).map((w) => ({
    label: partLabel(w),
    percentage: w.percentage,
    practiceUrl: weakPracticeUrl(w),
  })), [data?.weak_parts, partLabel]);

  const [now] = useState(() => new Date());
  const monthNamesByLang: Record<string, string[]> = {
    uz: ['YANVAR', 'FEVRAL', 'MART', 'APREL', 'MAY', 'IYUN', 'IYUL', 'AVGUST', 'SENTYABR', 'OKTYABR', 'NOYABR', 'DEKABR'],
    en: ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'],
    ru: ['ЯНВАРЯ', 'ФЕВРАЛЯ', 'МАРТА', 'АПРЕЛЯ', 'МАЯ', 'ИЮНЯ', 'ИЮЛЯ', 'АВГУСТА', 'СЕНТЯБРЯ', 'ОКТЯБРЯ', 'НОЯБРЯ', 'ДЕКАБРЯ'],
  };
  const monthArr = monthNamesByLang[lang] || monthNamesByLang.uz;
  const formattedToday =
    lang === 'en'
      ? `${monthArr[now.getMonth()]} ${now.getDate()}`
      : lang === 'ru'
      ? `${now.getDate()} ${monthArr[now.getMonth()]}`
      : `${now.getDate()}-${monthArr[now.getMonth()]}`;
  const todayBadgeText = t('dsh_bento_header').replace('{date}', formattedToday);
  const currentHour = now.getHours();
  const greetingPrefix =
    currentHour < 11
      ? t('dsh_greet_morning')
      : currentHour < 18
      ? t('dsh_greet_afternoon')
      : t('dsh_greet_evening');
  const currentSubjectConfig = SUBJECT_GOAL_CONFIG[subject] || SUBJECT_GOAL_CONFIG.uzbek;
  const targetGoalText = trackBadgeLabel || currentSubjectConfig.goalText;
  const remainingQuestions = Math.max(0, goalQuestions - completedQuestions);


  const weekdayLabels = t('dsh_weekdays_short').split(',');
  const weekDays = (streakData?.week_days || []).map((day, i) => ({
    label: weekdayLabels[i] || day.day,
    active: day.is_active,
  }));

  const radarData = useMemo(() => {
    const categories = radarTopics.map((part) => ({ name: part.label, score: part.percentage }));
    const cx = 100;
    const cy = 100;
    const r = 68;
    const points = categories.map((cat, i) => {
      const angle = -Math.PI / 2 + (i * 2 * Math.PI) / categories.length;
      const dist = (cat.score / 100) * r;
      return {
        x: cx + dist * Math.cos(angle),
        y: cy + dist * Math.sin(angle),
        labelX: cx + (r + 26) * Math.cos(angle),
        labelY: cy + (r + 16) * Math.sin(angle),
        name: cat.name,
        score: cat.score,
      };
    });
    const polygonStr = points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    return { categories, points, polygonStr };
  }, [radarTopics]);

  const userInitials = initialsOf(user?.full_name, user?.email) || '?';

  return (
    <div className="dsh max-w-[1440px] mx-auto w-full px-2 sm:px-4 py-2">
      {/* ======================================================================
          GRANDEC 2.0 BENTO GRID (2x2 Layout)
          ====================================================================== */}
      {isStudent && data && !failed && (
        <section className="bento-grid dsh-work-grid" aria-label={todayBadgeText}>
          {/* BENTO BOX 1: Yuqori Chap — Katta Salomlashuv va Kunlik Reja Kartasi */}
          <div className="bento-card dsh-today">
            {/* Header row: badge and settings icon */}
            <div className="flex items-center justify-between mb-4">
              <span className="pill-badge font-mono text-[11px] uppercase tracking-wider text-amber-600 dark:text-amber-400 bg-amber-500/10 border-amber-500/30">
                {todayBadgeText}
              </span>
              <button
                type="button"
                onClick={() => {
                  hapticImpact('light');
                  setGoalModalOpen(true);
                }}
                className="btn ghost dsh-today__settings"
                title={t('dsh_goal_title')}
                aria-label={t('dsh_goal_title')}
              >
                <Settings size={17} />
              </button>
            </div>

            {/* Greeting and Goal Subtitle */}
            <div className="mb-5">
              <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white tracking-tight leading-snug">
                {greetingPrefix}, {firstName}!
              </h1>
              <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                <span className="text-xs sm:text-sm font-semibold text-slate-500 dark:text-slate-400">
                  {t('dsh_your_goal')}
                </span>
                <span className={`text-xs sm:text-sm font-bold px-2.5 py-0.5 rounded-md border ${currentSubjectConfig.badgeClass}`} style={currentSubjectConfig.badgeStyle}>
                  {targetGoalText}
                </span>
              </div>
            </div>

            <div className="dsh-today__progress">
              <div className="dsh-today__count">
                <span>{t('dsh_questions_today')}</span>
                <strong>{completedQuestions}/{goalQuestions}</strong>
              </div>
              <div
                className="dsh-today__meter"
                role="progressbar"
                aria-label={t('dsh_questions_today')}
                aria-valuenow={Math.min(100, Math.max(0, questionsProgressPct))}
              >
                <span style={{ width: `${Math.min(100, Math.max(0, questionsProgressPct))}%` }} />
              </div>
              <p className="muted small">
                <strong>{t('dsh_questions_left_prefix').replace('{n}', String(remainingQuestions))}</strong>
                {' — '}{t('dsh_questions_left_suffix')}
              </p>
              <div className="dsh-today__actions" style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <Link to={data.resume?.route || '/tests?subject=all'} className="st-btn-3d st-btn-3d--emerald">
                  {data.resume?.title || t('dsh_continue_plan_cta')} <span aria-hidden="true">→</span>
                </Link>
                <Link to="/learning?subject=all" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                  {t('dsh_revision_cta')}
                </Link>
                <Link to="/learning?subject=all#mistakes" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                  {t('dsh_mistakes_cta')}
                </Link>
                <Link to="/my-homework" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                  {t('my_homework_title')}
                </Link>
              </div>
              <div className="dsh-today__week" role="list" aria-label={t('next92_weekly_activity')}>
                {weekDays.map((day, index) => (
                  <span key={`${day.label}-${index}`} role="listitem" className={day.active ? 'is-active' : undefined}>
                    {day.label} <span aria-hidden="true">{day.active ? '✓' : '·'}</span>
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* BENTO BOX 2: Yuqori O'ng — 2 ta Ixcham Karta Ustma-ust */}
          <div className="dsh-next-tools">
            {/* Yuqori qism — "TEZKOR KIRISH • Test kodini kiriting" */}
            <div className="bento-card p-5 flex flex-col justify-between flex-1">
              <div>
                <div className="flex items-center gap-2 mb-1.5">
                  <KeyRound size={16} className="text-indigo-600 dark:text-indigo-400" />
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 font-mono">
                    {t('dsh_quick_entry_title')}
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-400 mb-3.5">
                  {t('dsh_quick_entry_desc')}
                </p>
              </div>

              <form onSubmit={handleJoinByPin} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
                {/* 6 ta alohida katakchali PIN-kod Inputi */}
                <div className="dsh-pin">
                  {[0, 1, 2, 3, 4, 5].map((idx) => {
                    const char = pinBoxes[idx] || '';
                    return (
                      <input
                        key={idx}
                        ref={(el) => {
                          pinRefs.current[idx] = el;
                        }}
                        type="text"
                        inputMode="text"
                        maxLength={1}
                        value={char}
                        onChange={(e) => handlePinBoxChange(idx, e.target.value)}
                        onKeyDown={(e) => handlePinKeyDown(idx, e)}
                        onPaste={handlePinPaste}
                        aria-label={`PIN ${idx + 1}`}
                        placeholder="•"
                        disabled={pinBusy}
                        style={{
                          width: '100%',
                          height: 44,
                          minWidth: 0,
                          padding: 0,
                          textAlign: 'center',
                          fontFamily: '"JetBrains Mono", monospace',
                          fontSize: '1.15rem',
                          fontWeight: 700,
                        }}
                        className="text-center font-bold rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 outline-none uppercase font-mono transition-all"
                      />
                    );
                  })}
                </div>
                <button
                  type="submit"
                  disabled={pinBusy || !(pinCode || pinBoxes.join('')).trim()}
                  className="bento-btn bento-btn-indigo shrink-0 text-xs font-bold h-11 px-5"
                >
                  <span>{pinBusy ? '…' : t('dsh_start_btn')}</span>
                </button>
              </form>
              {pinErr && (
                <p className="text-xs text-rose-500 font-bold mt-2">⚠️ {pinErr}</p>
              )}
            </div>

            {/* Pastki qism — "⚡ Kunlik Blits (60 soniya ichida 5 ta savol)" */}
            <div
              className="bento-card p-5 flex flex-col justify-between flex-1 border relative overflow-hidden"
              style={{
                borderColor: 'rgba(251, 191, 36, 0.4)',
                background: 'linear-gradient(135deg, rgba(251, 191, 36, 0.05) 0%, rgba(217, 119, 6, 0.08) 100%)',
              }}
            >
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-extrabold text-amber-600 dark:text-amber-400 tracking-wide uppercase">
                  ⚡ {t('dsh_blitz_title')}
                </span>
                <span className="pill-badge text-[11px] font-mono font-bold" style={{ borderColor: 'rgba(251, 191, 36, 0.4)', background: 'rgba(251, 191, 36, 0.2)', color: 'var(--warning-text)' }}>
                  +25 XP
                </span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300 mb-4 font-medium">
                {t('dsh_blitz_desc')}
              </p>
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => {
                    hapticImpact('medium');
                    setBlitzModalOpen(true);
                  }}
                  className="bento-btn bento-btn-gold text-xs h-9 px-4 font-bold"
                >
                  <span>{t('dsh_start_btn')} →</span>
                </button>
              </div>
            </div>
          </div>

          {/* BENTO BOX 3: Pastki Chap — "TAHLIL • AI Zaif mavzular radari" */}
          <div className="bento-card p-5 sm:p-6 flex flex-col justify-between">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <Target size={17} className="text-indigo-600 dark:text-indigo-400" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 font-mono">
                  {t('dsh_radar_card_title')}
                </h2>
              </div>
              <Link
                to="/results"
                style={{ textDecoration: 'none' }}
                className="text-xs font-bold text-amber-600 dark:text-amber-400 hover:underline no-underline"
              >
                {t('dsh_full_analysis_cta')}
              </Link>
            </div>

            {radarTopics.length === 0 ? (
              <div className="ui-empty" role="status"><p>{t('dsh_analysis_empty')}</p><Link className="btn" to="/tests">{t('nav_tests')}</Link></div>
            ) : <div className="grid grid-cols-1 sm:grid-cols-12 gap-5 items-center">
              {/* Axes use the same measured labels and percentages as the list. */}
              {radarTopics.length >= 3 && <div className="sm:col-span-6 flex items-center justify-center">
                <div className="relative flex items-center justify-center w-full" style={{ maxWidth: 260, aspectRatio: '290 / 270' }}>
                  <svg
                    className="dsh-radar w-full h-full overflow-visible"
                    viewBox="-45 -35 290 270"
                    preserveAspectRatio="xMidYMid meet"
                    role="img"
                    aria-label={t('dsh_radar_card_title')}
                  >
                    <defs>
                      <linearGradient id="spiderFill" x1="0%" y1="0%" x2="100%" y2="100%">
                        <stop offset="0%" stopColor="#6366F1" stopOpacity="0.45" />
                        <stop offset="100%" stopColor="#4F46E5" stopOpacity="0.15" />
                      </linearGradient>
                    </defs>
                    {/* Concentric Pentagons */}
                    {[0.25, 0.5, 0.75, 1.0].map((scale) => {
                      const pts = radarData.categories.map((_, i) => i)
                        .map((i) => {
                          const a = -Math.PI / 2 + (i * 2 * Math.PI) / radarData.categories.length;
                          const x = 100 + 68 * scale * Math.cos(a);
                          const y = 100 + 68 * scale * Math.sin(a);
                          return `${x.toFixed(1)},${y.toFixed(1)}`;
                        })
                        .join(' ');
                      return (
                        <polygon
                          key={scale}
                          points={pts}
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1"
                          className="text-slate-200 dark:text-slate-800"
                        />
                      );
                    })}

                    {/* Spokes */}
                    {radarData.categories.map((_, i) => {
                      const a = -Math.PI / 2 + (i * 2 * Math.PI) / radarData.categories.length;
                      const x = 100 + 68 * Math.cos(a);
                      const y = 100 + 68 * Math.sin(a);
                      return (
                        <line
                          key={i}
                          x1="100"
                          y1="100"
                          x2={x}
                          y2={y}
                          stroke="currentColor"
                          strokeWidth="1"
                          className="text-slate-200 dark:text-slate-800"
                        />
                      );
                    })}

                    {/* Data Polygon */}
                    <polygon
                      points={radarData.polygonStr}
                      fill="url(#spiderFill)"
                      stroke="#6366F1"
                      strokeWidth="2.5"
                    />

                    {/* Vertices Dots & Labels */}
                    {radarData.points.map((p, idx) => {
                      const lines = splitRadarLabel(p.name);
                      const startDy = lines.length > 1 ? -5.5 : 0;
                      return (
                        <g key={idx}>
                          <circle cx={p.x} cy={p.y} r="3.5" fill="#6366F1" stroke="#ffffff" strokeWidth="1.5" />
                          <text
                            x={p.labelX}
                            y={p.labelY}
                            textAnchor="middle"
                            dominantBaseline="central"
                            className="dsh-radar-label font-bold fill-slate-700 dark:fill-slate-200 font-mono"
                          >
                            {lines.map((line, li) => (
                              <tspan key={li} x={p.labelX} dy={li === 0 ? startDy : 11}>
                                {line}
                              </tspan>
                            ))}
                          </text>
                        </g>
                      );
                    })}
                  </svg>
                </div>
              </div>}

              {/* Measured weak parts */}
              <div className={`${radarTopics.length >= 3 ? 'sm:col-span-6' : 'sm:col-span-12'} space-y-3`}>
                {radarTopics.slice(0, 3).map((item) => {
                  const critical = item.percentage < 50;
                  return (
                    <div
                      key={item.label}
                      className="dsh-weak-card p-3 rounded-xl border border-slate-200 bg-white dark:bg-slate-900/80 dark:border-slate-700/60"
                    >
                      <div className="flex items-center justify-between gap-2 text-xs mb-2">
                        <span className="font-bold text-slate-800 dark:text-white truncate min-w-0">{item.label}</span>
                        <span
                          className={`shrink-0 font-mono font-bold text-[11px] px-2 py-0.5 rounded-md border ${
                            critical
                              ? 'bg-rose-500/15 border-rose-500/40 text-rose-600 dark:text-rose-300'
                              : 'bg-amber-500/15 border-amber-500/40 text-amber-700 dark:text-amber-300'
                          }`}
                        >
                          {item.percentage}%
                        </span>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden mb-2.5">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-rose-500 to-amber-500"
                          style={{ width: `${item.percentage}%` }}
                        />
                      </div>
                      <div className="flex justify-end">
                        <Link
                          to={item.practiceUrl}
                          style={{ textDecoration: 'none' }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold border border-amber-500/40 bg-amber-500/10 text-amber-700 hover:bg-amber-500/20 dark:bg-amber-400/15 dark:text-amber-300 dark:border-amber-400/40 transition-colors no-underline"
                        >
                          <span>🎯 {t('dsh_fix_mistake_cta')}</span>
                        </Link>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>}
          </div>

          {/* BENTO BOX 4: Pastki O'ng — Real Guruh Holati yoki Kod Kiritish */}
          {!user?.primary_group_id ? (
            <div className="bento-card p-5 sm:p-6 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <Users size={17} className="text-amber-500" />
                    <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 font-mono">
                      {t('dsh_group_card_header')}
                    </h2>
                  </div>
                  <span className="pill-badge text-[10px] uppercase font-bold text-amber-600 dark:text-amber-400 bg-amber-500/10 border-amber-500/20">
                    {t('dsh_group_not_member_badge')}
                  </span>
                </div>

                <h3 className="text-base sm:text-lg font-extrabold text-slate-900 dark:text-white mb-2">
                  👥 {t('dsh_group_not_member_title')}
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed mb-4">
                  {t('dsh_group_not_member_desc')}
                </p>

                <form onSubmit={handleJoinGroup} className="space-y-3">
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={groupCodeInput}
                      onChange={(e) => {
                        setGroupCodeInput(e.target.value.toUpperCase());
                        if (groupJoinError) setGroupJoinError(null);
                      }}
                      placeholder="GRP-104 / MOCK42"
                      maxLength={12}
                      className="dsh-group-code flex-1 h-11 px-3.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/60 text-slate-900 dark:text-white font-mono font-bold text-sm tracking-wider uppercase placeholder:normal-case placeholder:font-sans placeholder:font-normal placeholder:text-xs placeholder:text-slate-400 focus:outline-none focus:border-amber-500 focus:ring-1 focus:ring-amber-500 transition-all"
                    />
                    <button
                      type="submit"
                      disabled={groupJoining || !groupCodeInput.trim()}
                      className="bento-btn bento-btn-gold h-11 px-5 text-xs font-bold whitespace-nowrap disabled:opacity-50"
                    >
                      {groupJoining ? '…' : t('arena_join')}
                    </button>
                  </div>
                  {groupJoinError && (
                    <p className="text-[11px] font-semibold text-rose-500 dark:text-rose-400">
                      ⚠️ {groupJoinError}
                    </p>
                  )}
                </form>
              </div>

              <div className="pt-4 mt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  {t('jg_leaderboard_card_title')}:
                </span>
                <Link
                  to="/leaderboard"
                  style={{ textDecoration: 'none' }}
                  className="text-xs font-bold text-amber-600 dark:text-amber-400 hover:underline inline-flex items-center gap-1 no-underline"
                >
                  <span>🌍 {t('jg_leaderboard_card_cta')} →</span>
                </Link>
              </div>
            </div>
          ) : (
            <div className="bento-card p-5 sm:p-6 flex flex-col justify-between">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Trophy size={17} className="text-amber-500" />
                  <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 font-mono">
                    {t('dsh_group_card_header')}
                  </h2>
                </div>
                <Link
                  to={`/groups/${user.primary_group_id}`}
                  style={{ textDecoration: 'none' }}
                  className="text-xs font-bold text-amber-600 dark:text-amber-400 hover:underline no-underline"
                >
                  {t('jg_to_cabinet')} →
                </Link>
              </div>

              <div className="my-auto py-4">
                <div className="flex items-center gap-3 p-3.5 rounded-xl border border-amber-500/30 bg-amber-500/10 mb-3">
                  <div className="w-10 h-10 rounded-xl bg-amber-500 text-slate-950 font-black flex items-center justify-center shrink-0">
                    {userInitials}
                  </div>
                  <div className="min-w-0 flex-1">
                    <h4 className="text-sm font-bold text-slate-900 dark:text-white truncate">
                      {user?.full_name || firstName}
                    </h4>
                    <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                      ID: #{user.primary_group_id}
                    </p>
                  </div>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {t('dsh_group_member_desc')}
                </p>
              </div>

              <div className="pt-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
                <Link
                  to={`/groups/${user.primary_group_id}`}
                  style={{ textDecoration: 'none' }}
                  className="bento-btn bento-btn-gold text-xs h-9 px-4 font-bold inline-flex items-center gap-1.5 no-underline"
                >
                  <span>{t('jg_to_cabinet')} →</span>
                </Link>
                <Link
                  to="/leaderboard"
                  style={{ textDecoration: 'none' }}
                  className="text-xs font-bold text-slate-500 dark:text-slate-400 hover:underline no-underline"
                >
                  {t('jg_leaderboard_card_cta')}
                </Link>
              </div>
            </div>
          )}
        </section>
      )}

      {isStudent && (
        <section
          className="bento-card p-4 sm:p-5 mb-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-sky-500/30"
          style={{ background: 'linear-gradient(135deg, rgba(14, 165, 233, 0.08), rgba(59, 130, 246, 0.05))' }}
          aria-label="Telegram Kursxona"
        >
          <div className="min-w-0">
            <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-sky-600 dark:text-sky-400">
              ✈️ Telegram Kursxona &amp; Mini App
            </span>
            <p className="text-sm font-bold text-slate-900 dark:text-white mt-0.5 mb-0">
              {user?.telegram_chat_id
                ? 'Telegram bot ulangan — testlar, natijalar va guruh bildirishnomalari faol.'
                : "Yangi testlar va tezkor natijalarni Telegram'da olish uchun botga ulaning."}
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <a
              href="https://t.me/uz_essaygrader_bot/app"
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                if (openTelegramUrl('https://t.me/uz_essaygrader_bot/app')) e.preventDefault();
              }}
              className="bento-btn bento-btn-indigo text-xs font-bold px-3.5 min-h-[40px] sm:min-h-[36px] inline-flex items-center justify-center no-underline"
            >
              📱 Mini App
            </a>
            <a
              href={user?.id ? `https://t.me/uz_essaygrader_bot?start=link_${user.id}` : 'https://t.me/uz_essaygrader_bot'}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                const url = user?.id ? `https://t.me/uz_essaygrader_bot?start=link_${user.id}` : 'https://t.me/uz_essaygrader_bot';
                if (openTelegramUrl(url)) e.preventDefault();
              }}
              className="bento-btn bento-btn-gold text-xs font-bold px-3.5 min-h-[40px] sm:min-h-[36px] inline-flex items-center justify-center no-underline"
            >
              ✈️ {user?.telegram_chat_id ? 'Telegram Bot' : 'Botga ulanish'}
            </a>
          </div>
        </section>
      )}

      {isStudent && subject === 'english' && (
        <section className="bento-card p-4 sm:p-5 mb-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-indigo-500/30 bg-indigo-50/50 dark:bg-indigo-950/30">
          <div className="min-w-0">
            <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-300">
              {t('english_center_title', 'English Learning Center')}
            </span>
            <p className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              {user?.english_track === 'cefr_multilevel'
                ? 'CEFR Multi-level (BMB)'
                : user?.english_track === 'ielts_general'
                ? 'IELTS General Training'
                : user?.english_track === 'general_english'
                ? 'General English'
                : 'IELTS Academic'}
              {user?.target_band ? ` · Band ${user.target_band}` : user?.target_cefr_level ? ` · ${user.target_cefr_level}` : ''}
            </p>
          </div>
          <Link
            to="/english"
            className="bento-btn bento-btn-indigo text-xs font-bold px-4 h-9 inline-flex items-center justify-center shrink-0 no-underline"
          >
            {t('eng_open_center', 'English Center ga kirish')} →
          </Link>
        </section>
      )}
      {pendingReceipt && (
        <div className="dsh-banner" role="status">
          <span>
            <b>{t('dsh_receipt_title')}</b> · {pendingReceipt.plan.toUpperCase()}
          </span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">
            {t('dsh_receipt_view')}
          </Link>
        </div>
      )}
      {expiring && days !== null && (
        <div className="dsh-banner" role="status">
          <span>{t('dsh_expiry').replace('{n}', String(days))}</span>
          <Link to="/subscribe" className="ui-btn ui-btn--sm">
            {t('dsh_expiry_renew')}
          </Link>
        </div>
      )}

      {failed && (
        <div className="dsh-card dsh-empty" role="alert">
          <p>{t('dsh_error')}</p>
          <button type="button" className="ui-btn" onClick={() => { setFailedSubject(null); load(); }}>
            {t('error_retry')}
          </button>
        </div>
      )}

      {/* Structured Multi-Card Shimmer Skeleton */}
      {!data && !failed && (
        <div className="dsh-skeleton-grid" aria-busy="true" aria-label={t('loading')}>
          {/* Hero Skeleton */}
          <div className="dsh-skeleton" style={{ padding: 20, minHeight: 88, display: 'grid', gap: 10 }}>
            <div className="dsh-skeleton-line" style={{ width: '48%', height: 18 }} />
            <div className="dsh-skeleton-line" style={{ width: '75%', height: 12 }} />
          </div>

          {/* 4 Metric Card Skeletons */}
          <div className="dsh-stats">
            {[0, 1, 2, 3].map((idx) => (
              <div key={idx} className="dsh-skeleton" style={{ padding: 16, minHeight: 84, display: 'grid', gap: 8 }}>
                <div className="dsh-skeleton-line" style={{ width: '55%', height: 12 }} />
                <div className="dsh-skeleton-line" style={{ width: '40%', height: 26 }} />
              </div>
            ))}
          </div>

          {/* 2 Panel Skeletons */}
          <div className="dsh-skeleton-panels">
            {[0, 1].map((idx) => (
              <div key={idx} className="dsh-skeleton" style={{ padding: 18, minHeight: 150, display: 'grid', gap: 12 }}>
                <div className="dsh-skeleton-line" style={{ width: '42%', height: 16 }} />
                <div className="dsh-skeleton-line" style={{ width: '90%', height: 14 }} />
                <div className="dsh-skeleton-line" style={{ width: '82%', height: 14 }} />
                <div className="dsh-skeleton-line" style={{ width: '65%', height: 14 }} />
              </div>
            ))}
          </div>
        </div>
      )}

      {data && !hasActivity && !failed && (
        <section className="dsh-card dsh-empty">
          <h2>{t('dsh_empty_title')}</h2>
          <p>{t(subject === 'english' ? 'dsh_empty_english' : 'dsh_empty_uzbek')}</p>
        </section>
      )}

      {isStudent && (
        <section className="dsh-card" aria-labelledby="dsh-5subj-head">
          <div className="dsh-card__head">
            <h2 id="dsh-5subj-head">{t('dsh_5subjects_title')}</h2>
            <Link to="/tests?subject=all">{t('cat_filter_all')}</Link>
          </div>
          <div className="dsh-subjects-bar">
            {(['uzbek', 'chemistry', 'biology', 'law', 'english'] as const).map((subj) => {
              const isEn = subj === 'english';
              return (
                <Link
                  key={subj}
                  to={isEn ? '/tests?subject=english' : `/tests?subject=${subj}`}
                  className="dsh-subj-tile"
                >
                  <strong>{t(`subject_${subj}`)}</strong>
                  <span className={`st-pill ${isEn ? 'st-pill--indigo' : 'st-pill--emerald'}`} style={{ justifySelf: 'start' }}>
                    {isEn ? t('cat_badge_english') : t('cat_badge_rasch')}
                  </span>
                </Link>
              );
            })}
          </div>
        </section>
      )}

      {data && hasActivity && (
        <>
          <section className="dsh-stats" aria-label={t('dsh_ind_tests')}>
            {indicators.map((i) => (
              <div key={i.label} className="dsh-stat">
                <span className="dsh-stat__label">{i.label}</span>
                <strong className="dsh-stat__value">{i.value}</strong>
                {i.note && <span className="dsh-stat__note">{i.note}</span>}
              </div>
            ))}
          </section>

          {data.recent.length > 0 && (
            <section className="dsh-card">
              <div className="dsh-card__head">
                <h2>{t('dsh_recent_title')}</h2>
                <Link to="/results">{t('dsh_recent_all')}</Link>
              </div>
              <ul className="dsh-list">
                {data.recent.map((r) => (
                  <li key={r.result_id}>
                    <div className="dsh-list__main">
                      <strong>{r.title}</strong>
                      <span>{recentSummary(r)}</span>
                      <small>{dateOf(r.finished_at)}</small>
                    </div>
                    <Link to={`/results/${r.result_id}`} className="ui-btn ui-btn--sm">
                      {t('details')}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {data.goal && (
            <section className="dsh-card">
              <div className="dsh-card__head">
                <h2>{t('dsh_goal_title')}</h2>
              </div>
              <p className="dsh-goal">
                <b>{t('dsh_goal_target').replace('{target}', data.goal.target)}</b>
                <span>
                  {data.goal.current
                    ? t('dsh_goal_current').replace('{current}', data.goal.current)
                    : t('dsh_goal_none')}
                </span>
                {data.goal.reached === true && <span className="dsh-goal__ok">{t('dsh_goal_reached')}</span>}
                {data.goal.reached === false && <span>{t('dsh_goal_gap')}</span>}
              </p>
            </section>
          )}
        </>
      )}

      {data && isStudent && !hasActivity && (data.recommended_practice || []).length > 0 && (
        <section className="dsh-card">
          <div className="dsh-card__head">
            <h2>{t('dsh_weak_title')}</h2>
            <small>{t('cat_practice_banner_desc')}</small>
          </div>
          <ul className="dsh-list">
            {(data.recommended_practice || []).map((w) => {
              const targetUrl = weakPracticeUrl(w);
              return (
                <li
                  key={`${w.section_code}|${w.part}|${w.question_type}`}
                  className="dsh-weak-item"
                  onClick={() => navigate(targetUrl)}
                >
                  <div className="dsh-list__main">
                    <strong>{partLabel(w)}</strong>
                    <span style={{ fontSize: 12, color: 'var(--st-text-muted)' }}>
                      {t('cat_test_fallback_desc')}
                    </span>
                  </div>
                  <Link
                    to={targetUrl}
                    className="dsh-weak-pill"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {t('dsh_fix_mistake_cta')} →
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {data && isStudent && (
        <section className="dsh-card">
          <div className="dsh-card__head">
            <h2>{t('dsh_essays_title')}</h2>
            <Link to="/essays">{t('dsh_essays_all')}</Link>
          </div>
          {data.indicators.essays.recent.length === 0 ? (
            <div className="dsh-empty-row">
              <p>{t('dsh_essays_empty')}</p>
              <Link to="/essays" className="ui-btn ui-btn--sm">
                {t('es_write')}
              </Link>
            </div>
          ) : (
            <ul className="dsh-list">
              {data.indicators.essays.recent.map((e) => {
                const st = essayStatus(e.status);
                const href = st === 'draft' && e.topic_id ? `/essays/write/${e.topic_id}` : `/essays/result/${e.id}`;
                return (
                  <li key={e.id}>
                    <div className="dsh-list__main">
                      <strong className="clamp-2">{e.title || t('es_untitled')}</strong>
                      <span>
                        {t(`es_kind_${essayKind(e)}`)} · {t(`es_status_${st}`)}
                        {st === 'graded' && scoreLabel(e, t) ? ` · ${scoreLabel(e, t)}` : ''}
                      </span>
                    </div>
                    <Link to={href} className="ui-btn ui-btn--sm">
                      {t('details')}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}

      {isStudent && <ReferralCard variant="compact" />}

      {onboardingOpen && (
        <Suspense fallback={null}>
          <OnboardingModal isOpen={onboardingOpen} onClose={() => setOnboardingDismissed(true)} onSuccess={() => setOnboardingDismissed(true)} />
        </Suspense>
      )}

      {blitzModalOpen && (
        <Suspense fallback={null}>
          <DailyBlitzModal
            isOpen={blitzModalOpen}
            onClose={() => setBlitzModalOpen(false)}
            subject={subject}
            onCompleted={() => {
              GamificationApi.streak().then(setStreakData).catch(() => {});
              load();
            }}
          />
        </Suspense>
      )}

      {goalModalOpen && (
        <Suspense fallback={null}>
          <GoalModal
            isOpen={goalModalOpen}
            onClose={() => setGoalModalOpen(false)}
            onSaved={() => load()}
            currentExam={data?.daily_goal?.target_exam || user?.target_exam || user?.exam_target}
            currentGrade={data?.daily_goal?.target_grade || user?.target_grade}
            currentQuestions={goalQuestions}
            subject={subject as any}
          />
        </Suspense>
      )}
    </div>
  );
}
