import { useEffect, useState } from 'react';
import { BookPlus, TrendingUp, Target } from 'lucide-react';
import { api } from '../lib/api';
import { useLang } from '../i18n/LangContext';

interface PostExamInsightsDTO {
  group_id: number;
  group_name: string;
  submitted_count: number;
  pending_count: number;
  weak_topics: Array<{ topic_slug: string; missed_count: number; error_rate_pct: number }>;
  growth_delta: {
    curr_avg_t_score: number | null;
    prev_avg_t_score: number | null;
    delta_t_score: number | null;
  };
}

export default function PostExamInsightsCard({
  groupId,
  testId,
  liveSessionId,
}: {
  groupId: number;
  testId?: number;
  liveSessionId?: number;
}) {
  const { t } = useLang();
  const [insights, setInsights] = useState<PostExamInsightsDTO | null>(null);
  const [assigning, setAssigning] = useState(false);
  const [toast, setToast] = useState('');

  useEffect(() => {
    let alive = true;
    const qs = testId ? `?test_id=${testId}` : '';
    api<PostExamInsightsDTO>(`/api/v1/ecosystem/teacher/groups/${groupId}/post-exam-insights/${qs}`)
      .then((res) => {
        if (alive) setInsights(res);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [groupId, testId]);

  if (!insights) return null;

  const delta = insights.growth_delta.delta_t_score;

  const handleAssign = async () => {
    setAssigning(true);
    setToast('');
    try {
      await api(`/api/v1/ecosystem/teacher/groups/${groupId}/assign-weak-homework/`, {
        method: 'POST',
        body: JSON.stringify({
          test_id: testId,
          ...(liveSessionId ? { live_session_id: liveSessionId } : {}),
          topic_slugs: insights.weak_topics.map((w) => w.topic_slug),
          question_count: 15,
          difficulty: 'mixed',
        }),
      });
      setToast(t('eco_hw_assigned_ok', 'Uy vazifasi guruhga yuborildi!'));
    } catch (e) {
      setToast(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setAssigning(false);
    }
  };

  return (
    <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs font-extrabold text-amber-800 dark:text-amber-200">
          <Target size={15} />
          <span>{t('eco_post_exam_title', 'Imtihondan keyingi tahlil')}</span>
          {delta !== null && (
            <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full tabular-nums ${
              delta >= 0 ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300' : 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
            }`}>
              <TrendingUp size={12} /> {delta >= 0 ? `+${delta}` : delta} T
            </span>
          )}
        </div>

        <button
          type="button"
          disabled={assigning}
          onClick={() => void handleAssign()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white text-xs font-bold px-3 py-1.5 cursor-pointer"
        >
          <BookPlus size={13} />
          <span>{t('eco_assign_weak_hw_btn', 'Zaif mavzulardan uy vazifasi berish')}</span>
        </button>
      </div>

      {insights.weak_topics.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-xs tabular-nums">
          {insights.weak_topics.map((wt) => (
            <span key={wt.topic_slug} className="px-2.5 py-0.5 rounded-full bg-white/80 dark:bg-slate-900 border border-amber-500/25 font-semibold">
              {wt.topic_slug} · {wt.error_rate_pct}% ({wt.missed_count})
            </span>
          ))}
        </div>
      )}

      {toast && <div role="status" className="text-xs font-bold text-emerald-700 dark:text-emerald-300">{toast}</div>}
    </div>
  );
}
