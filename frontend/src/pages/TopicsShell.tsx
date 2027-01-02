import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Award,
  BookOpen,
  CheckCircle2,
  Crown,
  Flame,
  KeyRound,
  Lock,
  Play,
  Sparkles,
  Target,
  Zap,
} from 'lucide-react';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';
import TeacherCodeUnlockModal from '../components/TeacherCodeUnlockModal';
import { Modal } from '../components/ui';
import { useAuth } from '../auth/authState';
import { getActiveSubjectCode, localizedSubjectLabel } from '../ecosystem/subjectState';
import { api, Tests } from '../lib/api';
import { useLang } from '../i18n/LangContext';
import { formatDateLocalized } from '../lib/dateFormat';

interface TopicPackRow {
  id: number;
  title: string;
  question_count: number;
  is_free: boolean;
  is_locked: boolean;
  is_teacher_bonus?: boolean;
  best_score_percent: number | null;
  difficulty: 'easy' | 'medium' | 'hard' | string;
  time_limit_minutes: number;
  exam_type?: string;
}

interface TopicRow {
  slug?: string;
  topic_slug: string;
  title?: string;
  topic_title: string;
  category?: string;
  section_title: string;
  mastery_score: number;
  mastery_pct: number;
  mastery_percent?: number;
  elo_theta: number;
  attempts_count: number;
  attempted_count?: number;
  topic_tests_count?: number;
  available_questions: number;
  available_questions_count?: number;
  locked_questions_count?: number;
  packs?: TopicPackRow[];
}

interface HomeworkRow {
  id: number;
  title: string;
  topic_slugs: string[];
  question_count: number;
  difficulty: string;
  due_at: string | null;
}

interface TopicsOverviewPayload {
  subject_code: string;
  topics: TopicRow[];
  weakest_topics: Array<{
    topic_slug: string;
    topic_title: string;
    mastery_pct: number;
    elo_theta: number;
    attempts_count: number;
  }>;
  assigned_homework: HomeworkRow[];
}

interface DrillErrorState {
  code: string;
  message: string;
  requiresPlan: boolean;
}

const RAW_CODE_RE = /^[A-Z0-9_]{3,}$/;

function extractErrorCode(e: unknown): string {
  if (typeof e === 'object' && e !== null) {
    const errObj = e as { code?: unknown; message?: unknown; body?: Record<string, unknown> };
    const body = errObj.body;
    if (body && typeof body.code === 'string' && body.code.trim()) {
      return body.code.trim().toUpperCase();
    }
    if (typeof errObj.code === 'string' && errObj.code.trim()) {
      return errObj.code.trim().toUpperCase();
    }
    if (typeof errObj.message === 'string' && RAW_CODE_RE.test(errObj.message.trim())) {
      return errObj.message.trim();
    }
  }
  if (e instanceof Error && RAW_CODE_RE.test(e.message.trim())) {
    return e.message.trim();
  }
  return '';
}

function resolveDrillError(e: unknown, t: (k: string, fb?: string) => string): DrillErrorState {
  const code = extractErrorCode(e);
  if (code === 'DRILL_REQUIRES_PLAN') {
    return {
      code,
      message: t('eco_err_drill_requires_plan'),
      requiresPlan: true,
    };
  }
  if (code === 'NO_DRILL_QUESTIONS') {
    return {
      code,
      message: t('eco_err_no_drill_questions'),
      requiresPlan: false,
    };
  }
  const rawMsg = e instanceof Error ? e.message.trim() : '';
  if (!rawMsg || RAW_CODE_RE.test(rawMsg)) {
    return {
      code: code || 'DRILL_ERROR',
      message: t('eco_err_drill_generic'),
      requiresPlan: false,
    };
  }
  return {
    code: code || 'DRILL_ERROR',
    message: rawMsg,
    requiresPlan: false,
  };
}

function resolveTopicTitle(slug: string, title: string, t: (k: string, fb?: string) => string): string {
  const cleanTitle = (title || '').trim();
  if (cleanTitle && cleanTitle.toLowerCase() !== slug.toLowerCase()) {
    return cleanTitle;
  }
  const key = `topic_label_${slug.replace(/-/g, '_')}`;
  const translated = t(key, '');
  if (translated && translated !== key) {
    return translated;
  }
  const humanized = slug.replace(/[-_]+/g, ' ').trim();
  return humanized ? humanized.charAt(0).toUpperCase() + humanized.slice(1) : cleanTitle || slug;
}

export default function TopicsShell() {
  const { t, lang } = useLang();
  const { user } = useAuth();
  const navigate = useNavigate();
  const activeSubject = getActiveSubjectCode(user);

  const [loaded, setLoaded] = useState<{ key: string; data: TopicsOverviewPayload | null } | null>(null);
  const [difficulty, setDifficulty] = useState<'all' | 'easy' | 'medium' | 'hard'>('all');
  const [questionCount, setQuestionCount] = useState<10 | 15 | 20>(15);
  const [starting, setStarting] = useState(false);
  const [startingPackId, setStartingPackId] = useState<number | null>(null);
  const [errState, setErrState] = useState<DrillErrorState | null>(null);
  const [activeTopic, setActiveTopic] = useState<TopicRow | null>(null);
  const [codeModalOpen, setCodeModalOpen] = useState(false);

  const loadKey = `${activeSubject}:${lang}`;
  const data = loaded?.key === loadKey ? loaded.data : null;

  const [prevSubject, setPrevSubject] = useState(activeSubject);
  if (activeSubject !== prevSubject) {
    setPrevSubject(activeSubject);
    setErrState(null);
    setActiveTopic(null);
  }

  const refreshTopics = useCallback(() => {
    let alive = true;
    api<TopicsOverviewPayload>(`/api/v1/ecosystem/topics/?subject=${encodeURIComponent(activeSubject)}`)
      .then((res) => {
        if (alive) setLoaded({ key: loadKey, data: res });
      })
      .catch(() => {
        if (alive) setLoaded({ key: loadKey, data: null });
      });
    return () => {
      alive = false;
    };
  }, [activeSubject, loadKey]);

  useEffect(() => refreshTopics(), [refreshTopics]);

  const startDrill = async (mode: 'recommended' | 'manual', slugs?: string[], countOverride?: number) => {
    setStarting(true);
    setErrState(null);
    try {
      const res = await api<{ attempt_id: number; route: string }>('/api/v1/ecosystem/topics/start-drill/', {
        method: 'POST',
        body: JSON.stringify({
          subject: activeSubject,
          mode,
          topic_slugs: slugs,
          difficulty,
          question_count: countOverride ?? questionCount,
        }),
      });
      setActiveTopic(null);
      navigate(res.route || `/take/${res.attempt_id}`);
    } catch (e) {
      setErrState(resolveDrillError(e, t));
    } finally {
      setStarting(false);
    }
  };

  const startPack = async (pack: TopicPackRow) => {
    if (pack.is_locked) {
      setErrState({
        code: 'DRILL_REQUIRES_PLAN',
        message: t('eco_err_drill_requires_plan'),
        requiresPlan: true,
      });
      return;
    }
    setStartingPackId(pack.id);
    setErrState(null);
    try {
      const res = await Tests.start(String(pack.id), 'practice');
      const aid =
        (res as { attempt_id?: number; id?: number }).attempt_id ??
        (res as { id?: number }).id;
      if (aid) {
        setActiveTopic(null);
        navigate(`/take/${aid}`);
      }
    } catch (e) {
      setErrState(resolveDrillError(e, t));
    } finally {
      setStartingPackId(null);
    }
  };

  const totalAccessibleSubjectQuestions = (data?.topics ?? []).reduce(
    (acc, item) => acc + (item.available_questions_count ?? item.available_questions ?? 0),
    0,
  );

  const difficultyLabel = (d: string) => {
    if (d === 'easy') return t('eco_diff_easy');
    if (d === 'hard') return t('eco_diff_hard');
    return t('eco_diff_medium');
  };

  return (
    <div className="max-w-5xl mx-auto px-3 sm:px-4 py-4 space-y-4">
      <UnifiedResultStrip />

      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-slate-100 m-0 flex items-center gap-2">
            <BookOpen size={22} className="text-indigo-500" />
            <span>{t('eco_topics_title')}</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mt-0.5 m-0">
            {localizedSubjectLabel(activeSubject, lang)} · {t('eco_topics_subtitle')}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs font-bold">
          <select
            value={difficulty}
            onChange={(e) => setDifficulty(e.target.value as 'all' | 'easy' | 'medium' | 'hard')}
            aria-label={t('eco_diff_label')}
            className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2 min-h-[44px]"
          >
            <option value="all">{t('all')}</option>
            <option value="easy">{t('eco_diff_easy')}</option>
            <option value="medium">{t('eco_diff_medium')}</option>
            <option value="hard">{t('eco_diff_hard')}</option>
          </select>
          <select
            value={questionCount}
            onChange={(e) => setQuestionCount(Number(e.target.value) as 10 | 15 | 20)}
            aria-label={t('eco_qcount_label')}
            className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2 min-h-[44px] tabular-nums"
          >
            <option value={10}>10</option>
            <option value={15}>15</option>
            <option value={20}>20</option>
          </select>
        </div>
      </header>

      {errState && (
        <div
          role="alert"
          className="rounded-2xl border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-xs font-bold text-rose-800 dark:text-rose-200 flex flex-wrap items-center justify-between gap-3"
        >
          <span>{errState.message}</span>
          <div className="flex flex-wrap items-center gap-2">
            {errState.requiresPlan ? (
              <>
                <Link
                  to="/subscribe"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white px-3.5 min-h-[40px] text-xs font-bold no-underline"
                >
                  <Crown size={14} aria-hidden />
                  <span>{t('eco_cta_choose_plan')}</span>
                </Link>
                <button
                  type="button"
                  onClick={() => setCodeModalOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100 px-3.5 min-h-[40px] text-xs font-bold cursor-pointer"
                >
                  <KeyRound size={14} aria-hidden />
                  <span>{t('dsh_enter_teacher_code')}</span>
                </button>
              </>
            ) : (
              <Link
                to="/tests"
                className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-3.5 min-h-[40px] text-xs font-bold no-underline"
              >
                <Play size={13} aria-hidden />
                <span>{t('eco_cta_go_exams')}</span>
              </Link>
            )}
          </div>
        </div>
      )}

      {/* Teacher Assigned Homework Banner */}
      {(data?.assigned_homework?.length ?? 0) > 0 && (
        <section className="rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="text-xs font-extrabold uppercase text-amber-800 dark:text-amber-200 flex items-center gap-1.5">
              <Flame size={14} /> {t('eco_hw_banner_title')}
            </div>
            <div className="text-sm font-bold text-slate-900 dark:text-slate-100">
              {data!.assigned_homework[0].title}
              {data!.assigned_homework[0].due_at && (
                <span className="ml-2 text-xs font-normal text-slate-600 dark:text-slate-300">
                  · {formatDateLocalized(data!.assigned_homework[0].due_at, lang)}
                </span>
              )}
            </div>
          </div>
          <button
            type="button"
            disabled={starting}
            onClick={() =>
              void startDrill(
                'manual',
                data!.assigned_homework[0].topic_slugs,
                data!.assigned_homework[0].question_count,
              )
            }
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold px-4 min-h-[44px] cursor-pointer"
          >
            <Play size={13} /> {t('eco_hw_start_btn')}
          </button>
        </section>
      )}

      {/* Top 3 Weakest Topics + 70/30 Recommended Drill */}
      <section className="rounded-2xl border border-indigo-200/80 dark:border-indigo-900/60 bg-indigo-50/50 dark:bg-indigo-950/25 p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <div className="flex items-center gap-1.5 text-xs font-extrabold text-indigo-800 dark:text-indigo-200">
            <Target size={15} />
            <span>{t('eco_weak3_title')}</span>
          </div>
          <div className="flex flex-wrap gap-1.5 tabular-nums">
            {(data?.weakest_topics?.length ?? 0) > 0 ? (
              data!.weakest_topics.map((wt) => (
                <span
                  key={wt.topic_slug}
                  className="px-2.5 py-1 rounded-full text-xs font-bold bg-white/80 dark:bg-slate-900 border border-indigo-200 dark:border-indigo-800"
                >
                  {resolveTopicTitle(wt.topic_slug, wt.topic_title, t)} · {wt.mastery_pct}%
                </span>
              ))
            ) : (
              <span className="text-xs text-slate-600 dark:text-slate-300">
                {t('eco_weak3_empty')}
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          disabled={starting || (data !== null && totalAccessibleSubjectQuestions === 0)}
          onClick={() => void startDrill('recommended')}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs sm:text-sm font-bold px-4 min-h-[44px] cursor-pointer"
        >
          <Sparkles size={15} /> {t('eco_rec_drill_btn')}
        </button>
      </section>

      {/* Topics Mastery Card Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {(data?.topics ?? []).map((topic) => {
          const slug = topic.slug || topic.topic_slug;
          const displayTitle = resolveTopicTitle(slug, topic.title || topic.topic_title, t);
          const masteryPct = topic.mastery_percent ?? topic.mastery_pct ?? 0;
          const packsCount = topic.topic_tests_count ?? topic.packs?.length ?? 0;
          const availQ = topic.available_questions_count ?? topic.available_questions ?? 0;
          const lockedQ = topic.locked_questions_count ?? 0;
          const hasAnyContent = availQ > 0 || packsCount > 0 || lockedQ > 0;
          const onlyLocked = availQ === 0 && lockedQ > 0 && packsCount === 0;

          const metaLabel = !hasAnyContent
            ? t('eco_topic_coming_soon')
            : packsCount > 0
              ? t('eco_topic_packs_and_questions')
                  .replace('{tests}', String(packsCount))
                  .replace('{questions}', String(availQ + lockedQ))
              : availQ > 0
                ? t('eco_topic_questions_only').replace('{questions}', String(availQ))
                : t('eco_topic_locked_questions').replace('{questions}', String(lockedQ));

          return (
            <div
              key={slug}
              className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 flex flex-col gap-3 transition-colors hover:border-indigo-300 dark:hover:border-indigo-700"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
                    {topic.category || topic.section_title}
                  </div>
                  <h2 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 m-0 mt-0.5">
                    {displayTitle}
                  </h2>
                </div>
                {onlyLocked && (
                  <span className="shrink-0 inline-flex items-center gap-1 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 px-2 py-0.5 text-[10px] font-bold">
                    <Lock size={11} aria-hidden /> PRO
                  </span>
                )}
              </div>

              <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 tabular-nums">
                {metaLabel}
              </div>

              <div className="space-y-1 tabular-nums">
                <div className="flex items-center justify-between text-xs font-bold">
                  <span>{t('eco_mastery_label')}</span>
                  <span className="text-emerald-600 dark:text-emerald-400">{masteryPct}%</span>
                </div>
                <div className="h-2 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-emerald-500 transition-all"
                    style={{ width: `${Math.min(100, Math.max(0, masteryPct))}%` }}
                  />
                </div>
              </div>

              <button
                type="button"
                disabled={starting || !hasAnyContent}
                onClick={() => setActiveTopic(topic)}
                className="mt-auto inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-45 disabled:cursor-not-allowed text-xs font-bold px-3 min-h-[44px] cursor-pointer"
              >
                {!hasAnyContent ? (
                  <span>{t('eco_topic_coming_soon')}</span>
                ) : onlyLocked ? (
                  <>
                    <Lock size={12} aria-hidden />
                    <span>{t('eco_topic_unlock_btn')}</span>
                  </>
                ) : (
                  <>
                    <Play size={12} aria-hidden />
                    <span>{t('eco_start_drill_btn')}</span>
                  </>
                )}
              </button>
            </div>
          );
        })}
      </div>

      {/* Topic Drawer / Modal: Topic Packs + Quick Adaptive Drill */}
      {activeTopic && (
        <Modal
          open
          title={resolveTopicTitle(
            activeTopic.slug || activeTopic.topic_slug,
            activeTopic.title || activeTopic.topic_title,
            t,
          )}
          onClose={() => setActiveTopic(null)}
          maxWidth={620}
        >
          <div className="space-y-5">
            {/* 1) Dedicated Topic Test Packs */}
            <section className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-300 m-0 flex items-center gap-1.5">
                  <BookOpen size={14} className="text-indigo-500" aria-hidden />
                  <span>{t('eco_drawer_packs_title')}</span>
                </h3>
                <span className="text-xs font-bold text-slate-500 tabular-nums">
                  {activeTopic.packs?.length ?? 0}
                </span>
              </div>

              {(activeTopic.packs?.length ?? 0) === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 m-0 rounded-xl border border-dashed border-slate-300 dark:border-slate-700 p-3">
                  {t('eco_drawer_packs_empty')}
                </p>
              ) : (
                <div className="space-y-2">
                  {activeTopic.packs!.map((pack) => (
                    <div
                      key={pack.id}
                      className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/60 p-3 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="text-sm font-bold text-slate-900 dark:text-slate-100">
                          {pack.title}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-bold tabular-nums">
                          <span className="px-2 py-0.5 rounded-md bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                            {t('eco_topic_questions_only').replace('{questions}', String(pack.question_count))}
                          </span>
                          <span className="px-2 py-0.5 rounded-md bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                            {difficultyLabel(pack.difficulty)}
                          </span>
                          {pack.is_free ? (
                            <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                              {t('dsh_plan_free')}
                            </span>
                          ) : pack.is_teacher_bonus ? (
                            <span className="px-2 py-0.5 rounded-md bg-indigo-500/15 text-indigo-700 dark:text-indigo-300">
                              {t('eco_pack_teacher_bonus')}
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-700 dark:text-amber-300">
                              {t('dsh_plan_pro')}
                            </span>
                          )}
                          {pack.best_score_percent !== null && pack.best_score_percent !== undefined && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-600/15 text-emerald-700 dark:text-emerald-300">
                              <Award size={11} aria-hidden />
                              {t('eco_pack_best_score').replace('{pct}', String(Math.round(pack.best_score_percent)))}
                            </span>
                          )}
                        </div>
                      </div>

                      {pack.is_locked ? (
                        <div className="flex items-center gap-2">
                          <Link
                            to="/subscribe"
                            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white px-3.5 min-h-[44px] text-xs font-bold no-underline"
                          >
                            <Lock size={13} aria-hidden />
                            <span>{t('eco_cta_choose_plan')}</span>
                          </Link>
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={startingPackId === pack.id}
                          onClick={() => void startPack(pack)}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 min-h-[44px] text-xs font-bold cursor-pointer"
                        >
                          <Play size={13} aria-hidden />
                          <span>{t('eco_pack_start_btn')}</span>
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* 2) Quick Adaptive Drill (10 / 15 / 20 questions) */}
            <section className="rounded-xl border border-indigo-200 dark:border-indigo-900/60 bg-indigo-50/50 dark:bg-indigo-950/25 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-extrabold uppercase tracking-wide text-indigo-800 dark:text-indigo-200 m-0 flex items-center gap-1.5">
                  <Zap size={14} aria-hidden />
                  <span>{t('eco_drawer_quick_drill_title')}</span>
                </h3>
                <span className="text-xs font-bold text-indigo-700 dark:text-indigo-300 tabular-nums">
                  {t('eco_topic_questions_only').replace(
                    '{questions}',
                    String(activeTopic.available_questions_count ?? activeTopic.available_questions ?? 0),
                  )}
                </span>
              </div>

              {(activeTopic.available_questions_count ?? activeTopic.available_questions ?? 0) > 0 ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    {([10, 15, 20] as const).map((cnt) => (
                      <button
                        key={cnt}
                        type="button"
                        onClick={() => setQuestionCount(cnt)}
                        className={`rounded-xl px-3.5 min-h-[40px] text-xs font-bold tabular-nums cursor-pointer border transition-colors ${
                          questionCount === cnt
                            ? 'bg-indigo-600 text-white border-indigo-600'
                            : 'bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-700'
                        }`}
                      >
                        {t('eco_topic_questions_only').replace('{questions}', String(cnt))}
                      </button>
                    ))}
                  </div>
                  <p className="text-[11px] text-slate-600 dark:text-slate-300 m-0 flex items-center gap-1.5">
                    <CheckCircle2 size={13} className="text-emerald-600 shrink-0" aria-hidden />
                    <span>{t('eco_instant_practice_hint')}</span>
                  </p>
                  <button
                    type="button"
                    disabled={starting}
                    onClick={() =>
                      void startDrill('manual', [activeTopic.slug || activeTopic.topic_slug], questionCount)
                    }
                    className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white px-4 min-h-[44px] text-xs font-extrabold cursor-pointer"
                  >
                    <Play size={14} aria-hidden />
                    <span>{t('eco_drawer_start_drill_btn').replace('{count}', String(questionCount))}</span>
                  </button>
                </>
              ) : (activeTopic.locked_questions_count ?? 0) > 0 ? (
                <div className="space-y-2.5">
                  <p className="text-xs text-slate-700 dark:text-slate-200 m-0">
                    {t('eco_err_drill_requires_plan')}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Link
                      to="/subscribe"
                      className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white px-4 min-h-[44px] text-xs font-bold no-underline"
                    >
                      <Crown size={14} aria-hidden />
                      <span>{t('eco_cta_choose_plan')}</span>
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setActiveTopic(null);
                        setCodeModalOpen(true);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-4 min-h-[44px] text-xs font-bold cursor-pointer"
                    >
                      <KeyRound size={14} aria-hidden />
                      <span>{t('dsh_enter_teacher_code')}</span>
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
                  {t('eco_err_no_drill_questions')}
                </p>
              )}
            </section>
          </div>
        </Modal>
      )}

      <TeacherCodeUnlockModal
        isOpen={codeModalOpen}
        onClose={() => setCodeModalOpen(false)}
        onUnlocked={() => {
          setCodeModalOpen(false);
          setErrState(null);
          refreshTopics();
        }}
      />
    </div>
  );
}
