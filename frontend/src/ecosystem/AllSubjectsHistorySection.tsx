import { useEffect, useState } from 'react';
import { ChevronRight, History } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { formatDateLocalized } from '../lib/dateFormat';
import { formatGradeLabel } from '../lib/gradeFormat';
import { EcosystemApi } from './api';
import ResultDetailDrawer from './ResultDetailDrawer';
import { localizedSubjectLabel } from './subjectState';
import type { ResultsHistoryDTO, UnifiedExamResultDTO } from './types';

export default function AllSubjectsHistorySection() {
  const { t, lang } = useLang();
  const [filter, setFilter] = useState<string>('all');
  const [loaded, setLoaded] = useState<{ key: string; data: ResultsHistoryDTO | null } | null>(null);
  const [selected, setSelected] = useState<UnifiedExamResultDTO | null>(null);
  const loadKey = `${filter}:${lang}`;

  useEffect(() => {
    let alive = true;
    EcosystemApi.getResultsHistory(filter, 50)
      .then((res) => {
        if (alive) setLoaded({ key: loadKey, data: res });
      })
      .catch(() => {
        if (alive) setLoaded({ key: loadKey, data: null });
      });
    return () => {
      alive = false;
    };
  }, [filter, lang, loadKey]);

  const loading = loaded?.key !== loadKey;
  const history = loaded?.key === loadKey ? loaded.data : null;

  const subjectCodes = Object.keys(history?.subject_counts ?? {});
  const rows = history?.results ?? [];

  return (
    <section
      className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 sm:p-5"
      aria-labelledby="all-history-heading"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <History size={18} className="text-indigo-500" />
          <h2 id="all-history-heading" className="text-base sm:text-lg font-extrabold text-slate-900 dark:text-slate-100 m-0">
            {t('eco_history_title', 'Barcha fanlar natijalar arxivi')}
          </h2>
        </div>
        <span className="text-xs font-bold text-slate-500 dark:text-slate-400 tabular-nums">
          {history?.total ?? 0} {t('eco_attempts_count', 'Urinishlar')}
        </span>
      </div>

      <p className="text-xs text-slate-500 dark:text-slate-400 mb-3 m-0">
        {t('eco_history_subtitle', "Fanni almashtirsangiz ham, avvalgi barcha natijalaringiz shu yerda saqlanadi.")}
      </p>

      <div className="flex flex-wrap gap-1.5 mb-4">
        <button
          type="button"
          onClick={() => setFilter('all')}
          className={`px-3 py-1 rounded-full text-xs font-bold border cursor-pointer transition-colors ${
            filter === 'all'
              ? 'bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 border-transparent'
              : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
          }`}
        >
          {t('all', 'Barchasi')} ({history?.total ?? 0})
        </button>
        {subjectCodes.map((code) => (
          <button
            key={code}
            type="button"
            onClick={() => setFilter(code)}
            className={`px-3 py-1 rounded-full text-xs font-bold border cursor-pointer transition-colors ${
              filter === code
                ? 'bg-emerald-600 text-white border-transparent'
                : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
            }`}
          >
            {localizedSubjectLabel(code, lang)} ({history?.subject_counts[code] ?? 0})
          </button>
        ))}
      </div>

      {loading ? (
        <div className="space-y-2">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-14 rounded-xl bg-slate-100 dark:bg-slate-800 animate-pulse" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-500 dark:text-slate-400 m-0 py-4 text-center">
          {t('eco_no_results_yet', 'Hali natija yo‘q')}
        </p>
      ) : (
        <div className="divide-y divide-slate-200 dark:divide-slate-800">
          {rows.map((row) => (
            <button
              key={row.id}
              type="button"
              onClick={() => setSelected(row)}
              className="w-full py-3 flex items-center justify-between gap-3 text-left hover:bg-slate-50 dark:hover:bg-slate-800/40 px-2 rounded-xl transition-colors cursor-pointer"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    {localizedSubjectLabel(row.subject_code, lang)}
                  </span>
                  <span className="text-sm font-bold text-slate-900 dark:text-slate-100 truncate">
                    {row.title}
                  </span>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 m-0">
                  {formatDateLocalized(row.completed_at, lang)} · {t(`eco_mode_${row.source_mode}`, row.source_mode)}
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0 tabular-nums">
                <div className="text-right">
                  <div className="text-sm font-black text-emerald-600 dark:text-emerald-400">
                    {row.grade_label ? formatGradeLabel(row.grade_label, t) : `${row.score_pct.toFixed(0)}%`}
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">
                    {row.score_pct.toFixed(1)}%
                  </div>
                </div>
                <ChevronRight size={15} className="text-slate-400" />
              </div>
            </button>
          ))}
        </div>
      )}

      <ResultDetailDrawer
        resultId={selected?.id ?? null}
        initialResult={selected}
        onClose={() => setSelected(null)}
      />
    </section>
  );
}
