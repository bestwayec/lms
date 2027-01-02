import { useEffect, useState } from 'react';
import { Award, CheckCircle2, HelpCircle, Target, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { formatDateTimeLocalized } from '../lib/dateFormat';
import { formatGradeLabel } from '../lib/gradeFormat';
import { EcosystemApi } from './api';
import { localizedSubjectLabel } from './subjectState';
import type { UnifiedExamResultDTO } from './types';

interface ResultDetailDrawerProps {
  resultId: number | null;
  initialResult?: UnifiedExamResultDTO | null;
  onClose: () => void;
}

export default function ResultDetailDrawer({
  resultId,
  initialResult = null,
  onClose,
}: ResultDetailDrawerProps) {
  const { t, lang } = useLang();
  const [fetched, setFetched] = useState<{ id: number; data: UnifiedExamResultDTO } | null>(null);
  const [loadingId, setLoadingId] = useState<number | null>(null);

  useEffect(() => {
    if (!resultId) return;
    let alive = true;
    EcosystemApi.getResultDetail(resultId)
      .then((res) => {
        if (alive) setFetched({ id: resultId, data: res });
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setLoadingId((curr) => (curr === resultId ? null : curr));
      });
    return () => {
      alive = false;
    };
  }, [resultId]);

  const detail = fetched && fetched.id === resultId ? fetched.data : initialResult;
  const loading = loadingId === resultId && Boolean(resultId);

  useEffect(() => {
    if (!resultId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [resultId, onClose]);

  if (!resultId && !initialResult) return null;

  const row = detail ?? initialResult;
  const missed = row?.missed_item_ids ?? [];
  const weakTopics = row?.weak_topic_ids ?? [];

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/60 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={t('eco_result_drawer_title', 'Natija tafsilotlari')}
      onClick={onClose}
    >
      <div
        className="h-full w-full max-w-md overflow-y-auto bg-white dark:bg-slate-950 border-l border-slate-200 dark:border-slate-800 p-5 shadow-2xl flex flex-col gap-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-4">
          <div className="min-w-0">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 m-0">
              {row ? localizedSubjectLabel(row.subject_code, lang) : t('eco_result_drawer_title', 'Natija tafsilotlari')}
            </p>
            <h2 className="text-lg font-extrabold text-slate-900 dark:text-slate-100 mt-1 m-0 break-words">
              {row?.title || t('eco_result_drawer_title', 'Natija tafsilotlari')}
            </h2>
            {row?.completed_at && (
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 m-0">
                {formatDateTimeLocalized(row.completed_at, lang)}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('close', 'Yopish')}
            className="shrink-0 w-9 h-9 rounded-xl border border-slate-200 dark:border-slate-800 inline-flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X size={17} />
          </button>
        </div>

        {loading && !row && (
          <div className="space-y-3" aria-busy="true">
            <div className="h-16 rounded-xl bg-slate-100 dark:bg-slate-900 animate-pulse" />
            <div className="h-24 rounded-xl bg-slate-100 dark:bg-slate-900 animate-pulse" />
          </div>
        )}

        {row && (
          <>
            <div className="grid grid-cols-2 gap-3 tabular-nums">
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3 bg-slate-50/70 dark:bg-slate-900/60">
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                  {t('eco_rasch_grade', 'Rasch daraja')}
                </span>
                <div className="flex items-baseline gap-2 mt-1">
                  <span className="text-2xl font-black text-emerald-600 dark:text-emerald-400">
                    {formatGradeLabel(row.grade_label, t) || '—'}
                  </span>
                  {row.t_score_75 !== null && row.t_score_75 !== undefined && (
                    <span className="text-xs font-bold text-slate-500 dark:text-slate-400">
                      {row.t_score_75.toFixed(1)} / 75
                    </span>
                  )}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3 bg-slate-50/70 dark:bg-slate-900/60">
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                  {t('eco_raw_score', 'Xom ball')}
                </span>
                <div className="text-2xl font-black text-slate-900 dark:text-slate-100 mt-1">
                  {row.raw_score.toFixed(1)}
                  <span className="text-sm font-semibold text-slate-400"> / {row.max_score.toFixed(1)}</span>
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                  {t('eco_score_pct', 'Natija foizi')}
                </span>
                <div className="text-xl font-extrabold text-slate-900 dark:text-slate-100 mt-1">
                  {row.score_pct.toFixed(1)}%
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                  {t('eco_accuracy_pct', 'Aniqlik')}
                </span>
                <div className="text-xl font-extrabold text-slate-900 dark:text-slate-100 mt-1">
                  {row.accuracy_pct.toFixed(1)}%
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-indigo-200/70 dark:border-indigo-900/60 bg-indigo-50/60 dark:bg-indigo-950/30 p-4">
              <div className="flex items-center gap-2 text-xs font-extrabold text-indigo-700 dark:text-indigo-300 mb-1.5">
                <HelpCircle size={15} />
                <span>{t('eco_why_this_grade', 'Nega shu daraja?')}</span>
              </div>
              <p className="text-sm leading-relaxed text-slate-700 dark:text-slate-200 m-0">
                {row.why_this_grade}
              </p>
              {row.explanation &&
                typeof row.explanation.dtm_scores === 'object' &&
                row.explanation.dtm_scores !== null && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] font-bold tabular-nums text-indigo-800 dark:text-indigo-200">
                    <span>{t('eco_dtm_label', 'DTM (T × max / 65)')}:</span>
                    {Object.entries(row.explanation.dtm_scores as Record<string, number>).map(([m, val]) => (
                      <span key={m} className="px-2 py-0.5 rounded-md bg-indigo-500/15">
                        {m} → {val}
                      </span>
                    ))}
                  </div>
                )}
            </div>

            {weakTopics.length > 0 && (
              <div>
                <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 dark:text-slate-300 mb-2">
                  <Target size={14} className="text-amber-500" />
                  <span>{t('eco_weak_topics', 'Zaif mavzular')}</span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {weakTopics.map((topic) => (
                    <span
                      key={topic}
                      className="px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/25"
                    >
                      {topic}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 dark:text-slate-300 mb-2">
                {missed.length > 0 ? (
                  <Award size={14} className="text-rose-500" />
                ) : (
                  <CheckCircle2 size={14} className="text-emerald-500" />
                )}
                <span>{t('eco_missed_items', 'Xato qilingan savollar')}</span>
              </div>
              {missed.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
                  {t('eco_no_missed_items', "Xato savollar yo'q.")}
                </p>
              ) : (
                <div className="flex flex-wrap gap-1.5 tabular-nums">
                  {missed.map((qid) => (
                    <span
                      key={qid}
                      className="px-2 py-0.5 rounded-lg text-xs font-bold bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-500/25"
                    >
                      #{qid}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
