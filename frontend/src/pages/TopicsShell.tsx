import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { BookOpen, Flame, Play, Sparkles, Target } from 'lucide-react';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';
import { useAuth } from '../auth/authState';
import { getActiveSubjectCode, localizedSubjectLabel } from '../ecosystem/subjectState';
import { api } from '../lib/api';
import { useLang } from '../i18n/LangContext';
import { formatDateLocalized } from '../lib/dateFormat';

interface TopicRow {
  topic_slug: string;
  topic_title: string;
  section_title: string;
  mastery_score: number;
  mastery_pct: number;
  elo_theta: number;
  attempts_count: number;
  available_questions: number;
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

export default function TopicsShell() {
  const { t, lang } = useLang();
  const { user } = useAuth();
  const navigate = useNavigate();
  const activeSubject = getActiveSubjectCode(user);

  const [loaded, setLoaded] = useState<{ key: string; data: TopicsOverviewPayload | null } | null>(null);
  const [difficulty, setDifficulty] = useState<'all' | 'easy' | 'medium' | 'hard'>('all');
  const [questionCount, setQuestionCount] = useState<10 | 15 | 20>(15);
  const [starting, setStarting] = useState(false);
  const [err, setErr] = useState('');
  const loadKey = `${activeSubject}:${lang}`;
  const data = loaded?.key === loadKey ? loaded.data : null;

  const [prevSubject, setPrevSubject] = useState(activeSubject);
  if (activeSubject !== prevSubject) {
    setPrevSubject(activeSubject);
    setErr('');
  }

  useEffect(() => {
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
  }, [activeSubject, lang, loadKey]);

  const startDrill = async (mode: 'recommended' | 'manual', slugs?: string[], countOverride?: number) => {
    setStarting(true);
    setErr('');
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
      navigate(res.route || `/take/${res.attempt_id}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto px-3 sm:px-4 py-4 space-y-4">
      <UnifiedResultStrip />

      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-slate-100 m-0 flex items-center gap-2">
            <BookOpen size={22} className="text-indigo-500" />
            <span>{t('eco_topics_title', 'Mavzuli testlar')}</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mt-0.5 m-0">
            {localizedSubjectLabel(activeSubject, lang)} · {t('eco_topics_subtitle', 'EWMA va Elo asosida adaptiv mavzu mashqlari.')}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs font-bold">
          <select
            value={difficulty}
            onChange={(e) => setDifficulty(e.target.value as 'all' | 'easy' | 'medium' | 'hard')}
            aria-label={t('eco_diff_label', 'Qiyinlik')}
            className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2"
          >
            <option value="all">{t('all', 'Barchasi')}</option>
            <option value="easy">{t('eco_diff_easy', 'Oson')}</option>
            <option value="medium">{t('eco_diff_medium', "O'rta")}</option>
            <option value="hard">{t('eco_diff_hard', 'Qiyin')}</option>
          </select>
          <select
            value={questionCount}
            onChange={(e) => setQuestionCount(Number(e.target.value) as 10 | 15 | 20)}
            aria-label={t('eco_qcount_label', 'Savollar soni')}
            className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-2 tabular-nums"
          >
            <option value={10}>10</option>
            <option value={15}>15</option>
            <option value={20}>20</option>
          </select>
        </div>
      </header>

      {err && (
        <div role="alert" className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-3.5 py-2.5 text-xs font-bold text-rose-700 dark:text-rose-300">
          {err}
        </div>
      )}

      {/* Teacher Assigned Homework Banner */}
      {(data?.assigned_homework?.length ?? 0) > 0 && (
        <section className="rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="text-xs font-extrabold uppercase text-amber-800 dark:text-amber-200 flex items-center gap-1.5">
              <Flame size={14} /> {t('eco_hw_banner_title', 'Ustoz bergan uy vazifasi')}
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
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold px-4 py-2 cursor-pointer"
          >
            <Play size={13} /> {t('eco_hw_start_btn', 'Uy vazifasini boshlash')}
          </button>
        </section>
      )}

      {/* Top 3 Weakest Topics + 70/30 Recommended Drill */}
      <section className="rounded-2xl border border-indigo-200/80 dark:border-indigo-900/60 bg-indigo-50/50 dark:bg-indigo-950/25 p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <div className="flex items-center gap-1.5 text-xs font-extrabold text-indigo-800 dark:text-indigo-200">
            <Target size={15} />
            <span>{t('eco_weak3_title', 'Eng zaif 3 mavzu')}</span>
          </div>
          <div className="flex flex-wrap gap-1.5 tabular-nums">
            {(data?.weakest_topics?.length ?? 0) > 0 ? (
              data!.weakest_topics.map((wt) => (
                <span
                  key={wt.topic_slug}
                  className="px-2.5 py-1 rounded-full text-xs font-bold bg-white/80 dark:bg-slate-900 border border-indigo-200 dark:border-indigo-800"
                >
                  {wt.topic_title} · {wt.mastery_pct}%
                </span>
              ))
            ) : (
              <span className="text-xs text-slate-600 dark:text-slate-300">
                {t('eco_weak3_empty', 'Hali yetarli ma’lumot yo‘q — birinchi mashqni boshlang!')}
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          disabled={starting}
          onClick={() => void startDrill('recommended')}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs sm:text-sm font-bold px-4 py-2.5 cursor-pointer"
        >
          <Sparkles size={15} /> {t('eco_rec_drill_btn', 'Tavsiya etilgan mashq (70/30)')}
        </button>
      </section>

      {/* Topics Mastery Card Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {(data?.topics ?? []).map((topic) => (
          <div
            key={topic.topic_slug}
            className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 flex flex-col gap-3"
          >
            <div>
              <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
                {topic.section_title}
              </div>
              <h2 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 m-0 mt-0.5">
                {topic.topic_title}
              </h2>
            </div>

            <div className="space-y-1 tabular-nums">
              <div className="flex items-center justify-between text-xs font-bold">
                <span>{t('eco_mastery_label', "O'zlashtirish")}</span>
                <span className="text-emerald-600 dark:text-emerald-400">{topic.mastery_pct}%</span>
              </div>
              <div className="h-2 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full rounded-full bg-emerald-500 transition-all"
                  style={{ width: `${Math.min(100, Math.max(0, topic.mastery_pct))}%` }}
                />
              </div>
            </div>

            <button
              type="button"
              disabled={starting}
              onClick={() => void startDrill('manual', [topic.topic_slug])}
              className="mt-auto inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-bold px-3 py-2 cursor-pointer"
            >
              <Play size={12} /> {t('eco_start_drill_btn', 'Mashqni boshlash')}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
