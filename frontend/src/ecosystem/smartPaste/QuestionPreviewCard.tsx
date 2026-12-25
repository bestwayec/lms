import { useState } from 'react';
import { AlertTriangle, BookOpen, Check, Edit3, Tag, X } from 'lucide-react';
import FormulaText from '../../components/FormulaText';
import { useLang } from '../../i18n/LangContext';
import type {
  SmartPasteDiagnostic,
  SmartPasteQuestion,
  SmartPasteTopicOption,
} from './types';

interface QuestionPreviewCardProps {
  question: SmartPasteQuestion;
  index: number;
  errors: SmartPasteDiagnostic[];
  warnings: SmartPasteDiagnostic[];
  topics: SmartPasteTopicOption[];
  highlighted?: boolean;
  onUpdate: (index: number, next: SmartPasteQuestion) => void;
}

export default function QuestionPreviewCard({
  question,
  index,
  errors,
  warnings,
  topics,
  highlighted = false,
  onUpdate,
}: QuestionPreviewCardProps) {
  const { t } = useLang();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<SmartPasteQuestion>(question);

  const hasError = errors.length > 0;
  const hasWarn = !hasError && warnings.length > 0;

  const openEdit = () => {
    setDraft(JSON.parse(JSON.stringify(question)) as SmartPasteQuestion);
    setEditing(true);
  };

  const saveEdit = () => {
    onUpdate(index, draft);
    setEditing(false);
  };

  const typeBadge = (() => {
    switch (question.type) {
      case 'single_choice':
        return t('sp_type_single_choice');
      case 'matching':
        return t('sp_type_matching');
      case 'open_dual':
        return t('sp_type_open_dual');
      case 'open_short':
        return t('sp_type_open_short');
      case 'open_multistep':
        return t('sp_type_open_multistep');
      case 'essay':
        return t('sp_type_essay');
    }
  })();

  return (
    <article
      id={`sp-q-card-${question.number}`}
      className={`rounded-xl border p-3.5 transition-all bg-white dark:bg-slate-900/70 ${
        hasError
          ? 'border-rose-400 dark:border-rose-600 ring-1 ring-rose-300/60'
          : highlighted
            ? 'border-emerald-500 ring-2 ring-emerald-400/50'
            : hasWarn
              ? 'border-amber-300 dark:border-amber-700'
              : 'border-slate-200 dark:border-slate-800'
      }`}
    >
      <div className="flex items-start justify-between gap-2 mb-2 flex-wrap">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="inline-flex items-center justify-center rounded-lg bg-slate-100 dark:bg-slate-800 px-2 py-0.5 text-xs font-extrabold tabular-nums text-slate-800 dark:text-slate-100">
            #{question.number}
          </span>
          <span className="rounded-md bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 px-2 py-0.5 text-[11px] font-bold">
            {typeBadge}
          </span>
          <span className="rounded-md bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 px-2 py-0.5 text-[11px] font-bold tabular-nums">
            {question.points} {t('sp_points_short')}
          </span>
          {question.passage_ref && (
            <span className="inline-flex items-center gap-1 rounded-md bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 px-2 py-0.5 text-[11px] font-bold">
              <BookOpen size={11} aria-hidden />
              {question.passage_ref}
            </span>
          )}
          {question.topic_slug && (
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 px-2 py-0.5 text-[11px] font-semibold">
              <Tag size={11} aria-hidden />
              {question.topic_slug}
            </span>
          )}
        </div>

        {!editing ? (
          <button
            type="button"
            onClick={openEdit}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1 text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
          >
            <Edit3 size={12} aria-hidden />
            <span>{t('sp_quick_fix_btn')}</span>
          </button>
        ) : (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={saveEdit}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 text-white px-2.5 py-1 text-xs font-bold hover:bg-emerald-700 cursor-pointer"
            >
              <Check size={12} aria-hidden />
              <span>{t('sp_apply_fix_btn')}</span>
            </button>
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2 py-1 text-xs font-bold text-slate-600 dark:text-slate-300 cursor-pointer"
            >
              <X size={12} aria-hidden />
              <span>{t('cancel')}</span>
            </button>
          </div>
        )}
      </div>

      {hasError && (
        <div
          role="alert"
          className="mb-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-800 px-2.5 py-1.5 text-xs text-rose-700 dark:text-rose-200 space-y-0.5"
        >
          {errors.map((e, i) => (
            <div key={`${e.code}-${i}`} className="flex items-start gap-1.5">
              <AlertTriangle size={13} className="shrink-0 mt-0.5" aria-hidden />
              <span>{e.message}</span>
            </div>
          ))}
        </div>
      )}

      {!hasError && warnings.length > 0 && (
        <div className="mb-2 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 px-2.5 py-1 text-[11px] text-amber-800 dark:text-amber-200">
          {warnings[0].message}
        </div>
      )}

      {!editing ? (
        <div className="space-y-2">
          <div className="text-sm font-medium text-slate-900 dark:text-slate-100 leading-relaxed">
            <FormulaText text={question.text || '—'} />
          </div>

          {question.type === 'single_choice' && (question.options?.length ?? 0) > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-1">
              {(question.options ?? []).map((opt) => {
                const isRight =
                  opt.key.toUpperCase() === (question.correct_answer || '').toUpperCase();
                return (
                  <div
                    key={opt.key}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs flex items-start gap-2 ${
                      isRight
                        ? 'border-emerald-400 bg-emerald-50/70 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-100 font-bold'
                        : 'border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    <span className="font-extrabold shrink-0">{opt.key})</span>
                    <span className="break-words">
                      <FormulaText text={opt.text} />
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          {question.type === 'matching' && (
            <div className="rounded-lg bg-slate-50 dark:bg-slate-800/60 p-2.5 text-xs space-y-1.5">
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(question.correct_pairs ?? {}).map(([k, v]) => (
                  <span
                    key={k}
                    className="rounded-md bg-emerald-100 dark:bg-emerald-900/60 text-emerald-800 dark:text-emerald-200 px-2 py-0.5 font-mono font-bold"
                  >
                    {k} → {v}
                  </span>
                ))}
              </div>
              {(question.prompts?.length ?? 0) > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-[11px] text-slate-600 dark:text-slate-300">
                  {(question.prompts ?? []).map((p) => (
                    <div key={p.key}>
                      <strong>{p.key}.</strong> <FormulaText text={p.text} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {question.type === 'open_dual' && question.parts && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 text-xs">
              <div className="rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50/40 dark:bg-emerald-950/30 p-2">
                <div className="font-bold text-slate-700 dark:text-slate-200 mb-0.5">
                  {question.parts.a.prompt || 'a)'}
                </div>
                <div className="font-mono text-emerald-700 dark:text-emerald-300 font-bold">
                  {(question.parts.a.accepted ?? []).join(' ; ') || '—'}
                </div>
              </div>
              <div className="rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50/40 dark:bg-emerald-950/30 p-2">
                <div className="font-bold text-slate-700 dark:text-slate-200 mb-0.5">
                  {question.parts.b.prompt || 'b)'}
                </div>
                <div className="font-mono text-emerald-700 dark:text-emerald-300 font-bold">
                  {(question.parts.b.accepted ?? []).join(' ; ') || '—'}
                </div>
              </div>
            </div>
          )}

          {(question.type === 'open_short' || question.type === 'open_multistep') && (
            <div className="rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50/40 dark:bg-emerald-950/30 px-2.5 py-1.5 text-xs">
              <span className="font-bold text-slate-600 dark:text-slate-300 mr-1.5">
                {t('sp_accepted_key_label')}:
              </span>
              <span className="font-mono font-bold text-emerald-700 dark:text-emerald-300">
                {(question.accepted_answers ?? []).join(' ; ') || '—'}
              </span>
            </div>
          )}

          {question.type === 'essay' && (
            <div className="rounded-lg bg-violet-50 dark:bg-violet-950/40 px-2.5 py-1.5 text-xs text-violet-800 dark:text-violet-200 font-semibold">
              {t('sp_essay_words_range')
                .replace('{min}', String(question.min_words ?? 150))
                .replace('{max}', String(question.max_words ?? 600))}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2.5 pt-1 text-xs">
          <label className="block space-y-1">
            <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_stem')}</span>
            <textarea
              rows={2}
              value={draft.text}
              onChange={(e) => setDraft({ ...draft, text: e.target.value })}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 text-xs"
            />
          </label>

          <div className="grid grid-cols-2 gap-2">
            <label className="block space-y-1">
              <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_points')}</span>
              <input
                type="number"
                min={1}
                max={100}
                value={draft.points}
                onChange={(e) => setDraft({ ...draft, points: Math.max(1, Number(e.target.value) || 1) })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1 text-xs tabular-nums"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_topic')}</span>
              <select
                value={draft.topic_slug || ''}
                onChange={(e) => setDraft({ ...draft, topic_slug: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 py-1 text-xs"
              >
                <option value="">{t('sp_topic_none')}</option>
                {topics.map((tp) => (
                  <option key={tp.slug} value={tp.slug}>
                    {tp.title} ({tp.slug})
                  </option>
                ))}
              </select>
            </label>
          </div>

          {draft.type === 'single_choice' && (
            <div className="space-y-1.5">
              <div className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_options')}</div>
              {(draft.options ?? []).map((opt, oi) => (
                <div key={opt.key} className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setDraft({ ...draft, correct_answer: opt.key })}
                    aria-label={`${t('sp_mark_correct')} ${opt.key}`}
                    className={`w-7 h-7 rounded-lg text-xs font-extrabold border cursor-pointer shrink-0 ${
                      (draft.correct_answer || '').toUpperCase() === opt.key.toUpperCase()
                        ? 'bg-emerald-600 text-white border-emerald-600'
                        : 'border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-300'
                    }`}
                  >
                    {opt.key}
                  </button>
                  <input
                    type="text"
                    value={opt.text}
                    onChange={(e) => {
                      const nextOpts = [...(draft.options ?? [])];
                      nextOpts[oi] = { ...opt, text: e.target.value };
                      setDraft({ ...draft, options: nextOpts });
                    }}
                    className="flex-1 rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs"
                  />
                </div>
              ))}
            </div>
          )}

          {draft.type === 'open_dual' && draft.parts && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <label className="block space-y-1">
                <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_part_a')}</span>
                <input
                  type="text"
                  value={(draft.parts.a.accepted ?? []).join('; ')}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      parts: {
                        ...draft.parts!,
                        a: {
                          ...draft.parts!.a,
                          accepted: e.target.value
                            .split(';')
                            .map((s) => s.trim())
                            .filter(Boolean),
                        },
                      },
                    })
                  }
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs font-mono"
                />
              </label>
              <label className="block space-y-1">
                <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_part_b')}</span>
                <input
                  type="text"
                  value={(draft.parts.b.accepted ?? []).join('; ')}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      parts: {
                        ...draft.parts!,
                        b: {
                          ...draft.parts!.b,
                          accepted: e.target.value
                            .split(';')
                            .map((s) => s.trim())
                            .filter(Boolean),
                        },
                      },
                    })
                  }
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs font-mono"
                />
              </label>
            </div>
          )}

          {(draft.type === 'open_short' || draft.type === 'open_multistep') && (
            <label className="block space-y-1">
              <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_accepted_key_label')}</span>
              <input
                type="text"
                value={(draft.accepted_answers ?? []).join('; ')}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    accepted_answers: e.target.value
                      .split(';')
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs font-mono"
              />
            </label>
          )}

          {draft.type === 'matching' && (
            <label className="block space-y-1">
              <span className="font-bold text-slate-600 dark:text-slate-300">{t('sp_field_matching_pairs')}</span>
              <input
                type="text"
                value={Object.entries(draft.correct_pairs ?? {})
                  .map(([k, v]) => `${k}-${v}`)
                  .join(', ')}
                onChange={(e) => {
                  const nextPairs: Record<string, string> = {};
                  for (const chunk of e.target.value.split(',')) {
                    const [k, v] = chunk.split(/[-:]/);
                    if (k?.trim() && v?.trim()) {
                      nextPairs[k.trim()] = v.trim().toUpperCase();
                    }
                  }
                  setDraft({ ...draft, correct_pairs: nextPairs });
                }}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs font-mono"
              />
            </label>
          )}
        </div>
      )}
    </article>
  );
}
