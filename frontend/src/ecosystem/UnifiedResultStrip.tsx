import { useEffect, useState } from 'react';
import { Award, ChevronRight, Percent, Target, TrendingUp } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { EcosystemApi } from './api';
import { ecosystemKeys, queryClient } from './queryClient';
import ResultDetailDrawer from './ResultDetailDrawer';
import { getActiveSubjectCode, localizedSubjectLabel } from './subjectState';
import { formatGradeLabel } from '../lib/gradeFormat';
import type { ResultsSummaryDTO, UnifiedExamResultDTO } from './types';

export default function UnifiedResultStrip() {
  const { user } = useAuth();
  const { t, lang } = useLang();
  const activeSubject = getActiveSubjectCode(user);
  const key = ecosystemKeys.resultsSummary(activeSubject);

  const [loaded, setLoaded] = useState<{ subject: string; data: ResultsSummaryDTO | null }>(() => ({
    subject: activeSubject,
    data: queryClient.getQueryData<ResultsSummaryDTO>(key) ?? null,
  }));
  const [selected, setSelected] = useState<UnifiedExamResultDTO | null>(null);

  const [prevSubject, setPrevSubject] = useState(activeSubject);
  if (activeSubject !== prevSubject) {
    setPrevSubject(activeSubject);
    setSelected(null);
  }

  useEffect(() => {
    const syncFromCache = () => {
      const cached = queryClient.getQueryData<ResultsSummaryDTO>(
        ecosystemKeys.resultsSummary(activeSubject),
      );
      setLoaded({ subject: activeSubject, data: cached ?? null });
    };
    const unsubscribe = queryClient.subscribe(syncFromCache);

    let alive = true;
    const cached = queryClient.getQueryData<ResultsSummaryDTO>(
      ecosystemKeys.resultsSummary(activeSubject),
    );
    EcosystemApi.getResultsSummary(activeSubject)
      .then((res) => {
        queryClient.setQueryData(ecosystemKeys.resultsSummary(activeSubject), res);
        if (alive) setLoaded({ subject: activeSubject, data: res });
      })
      .catch(() => {
        if (alive && !cached) setLoaded({ subject: activeSubject, data: null });
      });

    return () => {
      alive = false;
      unsubscribe();
    };
  }, [activeSubject, lang]);

  const summary = loaded.subject === activeSubject ? loaded.data : null;
  const latest = summary?.latest_result ?? null;
  const total = summary?.total_attempts ?? 0;

  return (
    <>
      <section
        className="w-full rounded-2xl border border-slate-200 dark:border-slate-800 bg-white/90 dark:bg-slate-900/70 px-3.5 py-2.5 mb-4 flex flex-wrap items-center justify-between gap-2.5"
        aria-label={t('eco_result_strip_label', 'Oxirgi natija paneli')}
      >
        <div className="flex flex-wrap items-center gap-3 sm:gap-5 min-w-0 tabular-nums">
          <div className="flex items-center gap-2 min-w-0">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-500/12 text-emerald-600 dark:text-emerald-400">
              <Award size={16} />
            </span>
            <div className="min-w-0">
              <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {localizedSubjectLabel(activeSubject, lang)}
              </span>
              <span className="block text-sm font-black text-slate-900 dark:text-slate-100 leading-tight truncate">
                {formatGradeLabel(latest?.grade_label, t) || (total > 0 ? `${summary?.avg_score_pct.toFixed(0)}%` : t('eco_no_results_yet', 'Hali natija yo‘q'))}
                {latest?.t_score_75 !== null && latest?.t_score_75 !== undefined ? (
                  <span className="ml-1.5 text-xs font-semibold text-slate-500 dark:text-slate-400">
                    {latest.t_score_75.toFixed(1)}/75
                  </span>
                ) : null}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-4 text-xs text-slate-600 dark:text-slate-300">
            <span className="inline-flex items-center gap-1 font-semibold">
              <Percent size={13} className="text-indigo-500" />
              <span>{t('eco_score_short', 'Ball')}:</span>
              <strong className="text-slate-900 dark:text-slate-100">{(summary?.avg_score_pct ?? 0).toFixed(1)}%</strong>
            </span>
            <span className="inline-flex items-center gap-1 font-semibold">
              <Target size={13} className="text-emerald-500" />
              <span>{t('eco_accuracy_pct', 'Aniqlik')}:</span>
              <strong className="text-slate-900 dark:text-slate-100">{(summary?.avg_accuracy_pct ?? 0).toFixed(1)}%</strong>
            </span>
            <span className="hidden sm:inline-flex items-center gap-1 font-semibold">
              <TrendingUp size={13} className="text-amber-500" />
              <span>{t('eco_attempts_count', 'Urinishlar')}:</span>
              <strong className="text-slate-900 dark:text-slate-100">{total}</strong>
            </span>
          </div>
        </div>

        <button
          type="button"
          disabled={!latest}
          onClick={() => latest && setSelected(latest)}
          className="inline-flex items-center gap-1 rounded-xl border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
        >
          <span>{t('eco_result_details_btn', 'Tafsilotlar')}</span>
          <ChevronRight size={14} />
        </button>
      </section>

      <ResultDetailDrawer
        resultId={selected?.id ?? null}
        initialResult={selected}
        onClose={() => setSelected(null)}
      />
    </>
  );
}
