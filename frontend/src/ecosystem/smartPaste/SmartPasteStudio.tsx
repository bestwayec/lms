import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  FileJson,
  Radio,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
} from 'lucide-react';
import ExamDurationPicker from '../ExamDurationPicker';
import { useLang } from '../../i18n/LangContext';
import { SmartPasteApi } from './api';
import { repairAndParseJson } from './jsonRepair';
import QuestionPreviewCard from './QuestionPreviewCard';
import type {
  SmartPasteExam,
  SmartPasteGroupOption,
  SmartPastePublishResponse,
  SmartPasteQuestion,
  SmartPasteTemplateItem,
  SmartPasteValidationResult,
} from './types';

export interface SmartPasteStudioProps {
  /** Superadmin panel mode vs Teacher studio mode. */
  adminMode?: boolean;
  /** Optional existing Test ID to load via round-trip GET /export/<id>/. */
  initialEditTestId?: number | null;
  /** Callback invoked after successful publish/save. */
  onPublished?: (res: SmartPastePublishResponse) => void;
  /** Callback invoked when teacher/admin clicks "Save & Launch PIN Live". */
  onLaunchedPinLive?: (pinCode: string, res: SmartPastePublishResponse) => void;
  /** Optional callback to clear round-trip edit target. */
  onCancelEdit?: () => void;
}

const EXAM_TYPE_OPTIONS = [
  'milliy_sertifikat',
  'topic_practice',
  'dtm',
  'attestatsiya',
  'bmb',
  'ielts',
  'multilevel',
] as const;

function makeIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `sp2-${crypto.randomUUID()}`;
  }
  return `sp2-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function SmartPasteStudio({
  adminMode = false,
  initialEditTestId = null,
  onPublished,
  onLaunchedPinLive,
  onCancelEdit,
}: SmartPasteStudioProps) {
  const { t, lang } = useLang();

  const [templates, setTemplates] = useState<SmartPasteTemplateItem[]>([]);
  const [groups, setGroups] = useState<SmartPasteGroupOption[]>([]);

  const [editExamId, setEditExamId] = useState<number | null>(initialEditTestId);
  const [subject, setSubject] = useState<string>('ona_tili');
  const [examType, setExamType] = useState<string>('milliy_sertifikat');
  const [topicSlug, setTopicSlug] = useState<string>('');
  const [isFree, setIsFree] = useState<boolean>(false);
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium');
  const [enableRasch, setEnableRasch] = useState<boolean>(true);
  const [durationMinutes, setDurationMinutes] = useState<number | null>(120);
  const [isUntimed, setIsUntimed] = useState<boolean>(false);
  const [publishStatus, setPublishStatus] = useState<'draft' | 'published'>('published');
  const [groupId, setGroupId] = useState<number | ''>('');

  const [rawJson, setRawJson] = useState<string>('');
  const [validation, setValidation] = useState<SmartPasteValidationResult | null>(null);
  const [validating, setValidating] = useState<boolean>(false);
  const [publishingMode, setPublishingMode] = useState<'save' | 'live' | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);
  const [copiedPrompt, setCopiedPrompt] = useState<boolean>(false);
  const [highlightedQ, setHighlightedQ] = useState<number | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => makeIdempotencyKey());

  const fileInputRef = useRef<HTMLInputElement>(null);

  const clientRepair = useMemo(() => repairAndParseJson(rawJson), [rawJson]);

  const activeTemplate = useMemo(
    () => templates.find((item) => item.subject_code === subject) ?? templates[0] ?? null,
    [templates, subject],
  );

  // Load 9 subject templates + groups on mount
  useEffect(() => {
    let alive = true;
    SmartPasteApi.templates()
      .then((res) => {
        if (alive) setTemplates(res.templates || []);
      })
      .catch(() => undefined);
    SmartPasteApi.listGroups(adminMode)
      .then((list) => {
        if (alive) setGroups(list);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [adminMode]);

  const runValidate = useCallback(
    async (
      sourceText: string,
      opts?: {
        subject?: string;
        examType?: string;
        topicSlug?: string;
        isFree?: boolean;
        difficulty?: string;
        enableRasch?: boolean;
        durationMinutes?: number | null;
        isUntimed?: boolean;
      },
    ) => {
      if (!sourceText.trim()) {
        setValidation(null);
        setErrorMsg(null);
        return;
      }
      setValidating(true);
      setErrorMsg(null);
      try {
        const effTopic = opts?.topicSlug !== undefined ? opts.topicSlug : topicSlug;
        const effIsFree = opts?.isFree !== undefined ? opts.isFree : isFree;
        const effDifficulty = opts?.difficulty ?? difficulty;
        const res = await SmartPasteApi.validate({
          raw_text: sourceText,
          subject: opts?.subject ?? subject,
          exam_type: opts?.examType ?? examType,
          topic_slug: effTopic || undefined,
          is_free: adminMode ? effIsFree : undefined,
          difficulty: effDifficulty,
          enable_rasch: opts?.enableRasch ?? enableRasch,
          duration_minutes: (opts?.isUntimed ?? isUntimed) ? null : (opts?.durationMinutes ?? durationMinutes),
          is_untimed: opts?.isUntimed ?? isUntimed,
        });
        setValidation(res);
      } catch (e) {
        setValidation(null);
        setErrorMsg(e instanceof Error ? e.message : t('error'));
      } finally {
        setValidating(false);
      }
    },
    [subject, examType, topicSlug, isFree, difficulty, adminMode, enableRasch, durationMinutes, isUntimed, t],
  );

  // Load existing exam for Round-Trip Edit when initialEditTestId changes
  useEffect(() => {
    setEditExamId(initialEditTestId);
    if (!initialEditTestId) return;
    let alive = true;
    setErrorMsg(null);
    setNoticeMsg(null);
    SmartPasteApi.exportTest(initialEditTestId)
      .then((exported) => {
        if (!alive) return;
        const formatted = JSON.stringify(exported, null, 2);
        setSubject(exported.subject || 'ona_tili');
        setExamType(exported.exam_type || 'milliy_sertifikat');
        setTopicSlug(exported.topic_slug || '');
        setIsFree(Boolean(exported.is_free));
        if (exported.difficulty === 'easy' || exported.difficulty === 'medium' || exported.difficulty === 'hard') {
          setDifficulty(exported.difficulty);
        }
        setEnableRasch(Boolean(exported.enable_rasch));
        setIsUntimed(Boolean(exported.is_untimed));
        setDurationMinutes(exported.is_untimed ? null : (exported.duration_minutes ?? 120));
        setPublishStatus(exported.status === 'draft' ? 'draft' : 'published');
        setGroupId(exported.group_id ?? '');
        setRawJson(formatted);
        setIdempotencyKey(makeIdempotencyKey());
        setNoticeMsg(t('sp_loaded_for_edit').replace('{title}', exported.title));
        void runValidate(formatted, {
          subject: exported.subject,
          examType: exported.exam_type,
          topicSlug: exported.topic_slug || '',
          isFree: Boolean(exported.is_free),
          difficulty: exported.difficulty || 'medium',
          enableRasch: exported.enable_rasch,
          durationMinutes: exported.duration_minutes,
          isUntimed: exported.is_untimed,
        });
      })
      .catch((e) => {
        if (alive) setErrorMsg(e instanceof Error ? e.message : t('error'));
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialEditTestId]);

  // Debounced server dry-run validation when rawJson or exam settings change
  useEffect(() => {
    if (!rawJson.trim()) {
      setValidation(null);
      return;
    }
    const timer = setTimeout(() => {
      void runValidate(rawJson);
    }, 550);
    return () => clearTimeout(timer);
  }, [rawJson, subject, examType, topicSlug, isFree, difficulty, enableRasch, durationMinutes, isUntimed, runValidate]);

  const BMB_FALLBACK_SAMPLE = useMemo(
    () => ({
      title: 'BMB Milliy Sertifikat — Namuna (MCQ + Open + Matching)',
      subject,
      exam_type: examType,
      duration_minutes: 60,
      enable_rasch: true,
      passages: [
        {
          id: 'P1',
          title: 'Matn 1',
          content: "O'zbek adabiyoti tarixida Alisher Navoiy ijodi alohida o'rin tutadi.",
        },
      ],
      questions: [
        {
          number: 1,
          type: 'single_choice',
          passage_ref: 'P1',
          text: 'Alisher Navoiy qaysi asarida besh dostonni jamlagan?',
          options: { A: 'Xamsa', B: 'Boburnoma', C: 'Qutadg‘u bilig', D: 'Devoni lug‘otit turk' },
          correct_answer: 'A',
          points: 1,
        },
        {
          number: 2,
          type: 'open_short',
          text: '“O‘tkan kunlar” romanining bosh qahramoni kim?',
          accepted_answers: ['Otabek', "Otabek Yusupov"],
          points: 2,
        },
        {
          number: 3,
          type: 'matching',
          text: 'Asarlar va mualliflarni moslashtiring:',
          prompts: [
            { key: '1', text: 'O‘tkan kunlar' },
            { key: '2', text: 'Kecha va kunduz' },
          ],
          matching_options: [
            { key: 'A', text: 'Abdulla Qodiriy' },
            { key: 'B', text: 'Cho‘lpon' },
            { key: 'C', text: 'Oybek' },
          ],
          correct_pairs: { '1': 'A', '2': 'B' },
          points: 2,
        },
      ],
    }),
    [subject, examType],
  );

  const BMB_FALLBACK_AI_PROMPT: Record<string, string> = {
    uz: 'Quyidagi testlarni GRANDEC BMB JSON formatiga o‘tkaz: {"title":"...","subject":"uzbek","duration_minutes":60,"enable_rash":true,"questions":[{"type":"mcq","text":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct":"A"},{"type":"open","text":"...","accepted_answers":["javob1","javob2"]},{"type":"matching","text":"...","pairs":[{"prompt":"1","answer":"A"},{"prompt":"2","answer":"B"}]}]}. Faqat toza JSON qaytar.',
    ru: 'Преобразуй тест в формат GRANDEC BMB JSON: {"title":"...","subject":"uzbek","duration_minutes":60,"enable_rash":true,"questions":[{"type":"mcq","text":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct":"A"},{"type":"open","text":"...","accepted_answers":["ответ1","ответ2"]},{"type":"matching","text":"...","pairs":[{"prompt":"1","answer":"A"},{"prompt":"2","answer":"B"}]}]}. Верни только валидный JSON.',
    en: 'Convert the test into GRANDEC BMB JSON format: {"title":"...","subject":"uzbek","duration_minutes":60,"enable_rash":true,"questions":[{"type":"mcq","text":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct":"A"},{"type":"open","text":"...","accepted_answers":["ans1","ans2"]},{"type":"matching","text":"...","pairs":[{"prompt":"1","answer":"A"},{"prompt":"2","answer":"B"}]}]}. Return valid JSON only.',
  };

  const handleLoadTemplate = () => {
    const tpl = activeTemplate?.template ?? BMB_FALLBACK_SAMPLE;
    const formatted = JSON.stringify(tpl, null, 2);
    setExamType('milliy_sertifikat');
    setEnableRasch(true);
    setIsUntimed(false);
    setDurationMinutes(activeTemplate?.default_duration_minutes ?? 120);
    setRawJson(formatted);
    setIdempotencyKey(makeIdempotencyKey());
    setNoticeMsg(
      t('sp_template_loaded').replace('{subject}', activeTemplate?.title || 'BMB (MCQ + Open + Matching)'),
    );
    setErrorMsg(null);
  };

  const handleLoadTopicTemplate = () => {
    const chosenSlug = topicSlug || activeTemplate?.topics?.[0]?.slug || 'fonetika';
    const chosenTopic = activeTemplate?.topics?.find((tp) => tp.slug === chosenSlug);
    const chosenTitle = chosenTopic?.title || chosenSlug;
    const baseTpl = activeTemplate?.topic_practice_template ?? {
      schema: 'grandec.exam.v2',
      title: `${chosenTitle} — Mavzuli mashq #1`,
      description: `${chosenTitle} mavzusi bo'yicha darhol tekshirishli mashq to'plami.`,
      subject,
      exam_type: 'topic_practice',
      topic_slug: chosenSlug,
      is_free: true,
      difficulty: 'medium',
      enable_rasch: false,
      is_untimed: true,
      passages: [],
      questions: [
        {
          number: 1,
          type: 'single_choice' as const,
          difficulty: 'easy',
          text: `${chosenTitle} bo'yicha 1-savol matni`,
          options: [
            { key: 'A', text: "To'g'ri javob" },
            { key: 'B', text: 'Variant B' },
            { key: 'C', text: 'Variant C' },
            { key: 'D', text: 'Variant D' },
          ],
          correct_option: 'A',
          points: 1,
          explanation: "Qisqa tushuntirish — darhol tekshirish rejimida ko'rinadi.",
        },
      ],
    };
    const nextTpl: SmartPasteExam = {
      ...baseTpl,
      subject,
      exam_type: 'topic_practice',
      topic_slug: chosenSlug,
      is_free: adminMode ? true : Boolean(baseTpl.is_free),
      difficulty,
      enable_rasch: false,
      is_untimed: true,
      duration_minutes: null,
    };
    setExamType('topic_practice');
    setTopicSlug(chosenSlug);
    if (adminMode) setIsFree(true);
    setEnableRasch(false);
    setIsUntimed(true);
    setDurationMinutes(null);
    setRawJson(JSON.stringify(nextTpl, null, 2));
    setIdempotencyKey(makeIdempotencyKey());
    setNoticeMsg(t('sp_topic_template_loaded').replace('{topic}', chosenTitle));
    setErrorMsg(null);
  };

  const handleCopyAiPrompt = async () => {
    const promptText =
      activeTemplate?.ai_prompts?.[lang as 'uz' | 'ru' | 'en'] ??
      activeTemplate?.ai_prompts?.uz ??
      BMB_FALLBACK_AI_PROMPT[lang] ??
      BMB_FALLBACK_AI_PROMPT.uz;
    try {
      await navigator.clipboard.writeText(promptText);
      setCopiedPrompt(true);
      setNoticeMsg(t('sp_ai_prompt_copied'));
      setTimeout(() => setCopiedPrompt(false), 2200);
    } catch {
      setErrorMsg(t('sp_copy_failed'));
    }
  };

  const handleAutoFormat = () => {
    if (!rawJson.trim()) return;
    if (clientRepair.ok) {
      setRawJson(clientRepair.formattedText);
      setNoticeMsg(t('sp_repaired_ok'));
      setErrorMsg(null);
    } else if (clientRepair.errorMessage) {
      setErrorMsg(clientRepair.errorMessage);
    }
  };

  const handleUploadFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      const content = await file.text();
      setRawJson(content);
      setIdempotencyKey(makeIdempotencyKey());
      setNoticeMsg(t('sp_file_loaded').replace('{name}', file.name));
      setErrorMsg(null);
    } catch {
      setErrorMsg(t('error'));
    }
  };

  const handleClear = () => {
    setRawJson('');
    setValidation(null);
    setErrorMsg(null);
    setNoticeMsg(null);
    setEditExamId(null);
    setIdempotencyKey(makeIdempotencyKey());
    onCancelEdit?.();
  };

  const handleInlineQuestionFix = (qIndex: number, updatedQuestion: SmartPasteQuestion) => {
    if (!validation?.normalized_exam) return;
    const nextExam: SmartPasteExam = {
      ...validation.normalized_exam,
      questions: validation.normalized_exam.questions.map((q, idx) =>
        idx === qIndex ? updatedQuestion : q,
      ),
    };
    const nextText = JSON.stringify(nextExam, null, 2);
    setRawJson(nextText);
    setIdempotencyKey(makeIdempotencyKey());
    setNoticeMsg(t('sp_quick_fix_applied').replace('{n}', String(updatedQuestion.number)));
  };

  const jumpToQuestion = (qNum: number | null) => {
    if (qNum === null) return;
    setHighlightedQ(qNum);
    const el = document.getElementById(`sp-q-card-${qNum}`);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    setTimeout(() => setHighlightedQ(null), 2400);
  };

  const handlePublish = async (launchPinLive: boolean) => {
    if (!rawJson.trim() || publishingMode !== null) return;
    setPublishingMode(launchPinLive ? 'live' : 'save');
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const payload = {
        raw_text: validation?.normalized_exam ? undefined : rawJson,
        normalized_exam: validation?.normalized_exam,
        subject,
        exam_type: examType,
        topic_slug: topicSlug || undefined,
        is_free: adminMode ? isFree : undefined,
        difficulty,
        enable_rasch: enableRasch,
        duration_minutes: isUntimed ? null : durationMinutes,
        is_untimed: isUntimed,
        publish_status: publishStatus,
        group_id: groupId ? Number(groupId) : null,
        launch_pin_live: launchPinLive,
        exam_id: editExamId,
        idempotency_key: idempotencyKey,
      };
      const res = await SmartPasteApi.publish(payload);
      setNoticeMsg(
        res.live_session
          ? t('sp_published_live_ok')
              .replace('{title}', res.title)
              .replace('{pin}', res.live_session.pin_code)
          : t('sp_published_ok').replace('{title}', res.title),
      );
      onPublished?.(res);
      if (launchPinLive && res.live_session?.pin_code) {
        onLaunchedPinLive?.(res.live_session.pin_code, res);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : t('error'));
    } finally {
      setPublishingMode(null);
    }
  };

  const errorsByQ = useMemo(() => {
    const map = new Map<number, typeof validation extends null ? never : SmartPasteValidationResult['errors']>();
    for (const err of validation?.errors ?? []) {
      if (err.question_number !== null) {
        const list = map.get(err.question_number) ?? [];
        list.push(err);
        map.set(err.question_number, list);
      }
    }
    return map;
  }, [validation]);

  const warningsByQ = useMemo(() => {
    const map = new Map<number, SmartPasteValidationResult['warnings']>();
    for (const w of validation?.warnings ?? []) {
      if (w.question_number !== null) {
        const list = map.get(w.question_number) ?? [];
        list.push(w);
        map.set(w.question_number, list);
      }
    }
    return map;
  }, [validation]);

  const summary = validation?.rasch_summary ?? null;
  const canPublish = Boolean(validation?.valid && !validating && publishingMode === null);

  return (
    <div className="space-y-4">
      {/* Top Action Bar */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 px-2.5 py-0.5 text-[11px] font-extrabold mb-1">
              <Sparkles size={12} aria-hidden />
              <span>{t('sp_badge_v2')}</span>
            </div>
            <h2 className="text-base font-extrabold text-slate-900 dark:text-slate-100 m-0">
              {editExamId
                ? t('sp_editing_title').replace('{id}', String(editExamId))
                : t('sp_studio_title')}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 m-0 mt-0.5">
              {t('sp_studio_subtitle')}
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* 1-Toggle Rasch Mode */}
            <label className="inline-flex items-center gap-2 rounded-xl border border-emerald-200 dark:border-emerald-800 bg-emerald-50/60 dark:bg-emerald-950/40 px-3 py-2 text-xs font-extrabold text-emerald-800 dark:text-emerald-200 cursor-pointer">
              <input
                type="checkbox"
                checked={enableRasch}
                onChange={(e) => {
                  setEnableRasch(e.target.checked);
                  setIdempotencyKey(makeIdempotencyKey());
                }}
              />
              <span>{t('sp_rasch_toggle_label')}</span>
            </label>

            {adminMode && (
              <label className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-indigo-50/60 dark:bg-indigo-950/40 px-3 py-2 text-xs font-extrabold text-indigo-800 dark:text-indigo-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isFree}
                  onChange={(e) => {
                    setIsFree(e.target.checked);
                    setIdempotencyKey(makeIdempotencyKey());
                  }}
                />
                <span>{t('sp_is_free_toggle', 'Bepul (starter)')}</span>
              </label>
            )}

            {/* Publish status switch */}
            <div
              role="group"
              aria-label={t('sp_publish_status_label')}
              className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 p-0.5 bg-slate-50 dark:bg-slate-800/70"
            >
              <button
                type="button"
                onClick={() => setPublishStatus('draft')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition-colors ${
                  publishStatus === 'draft'
                    ? 'bg-amber-500 text-white'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {t('sp_status_draft')}
              </button>
              <button
                type="button"
                onClick={() => setPublishStatus('published')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer transition-colors ${
                  publishStatus === 'published'
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {t('sp_status_published')}
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
          <div className="lg:col-span-3 space-y-1">
            <label className="block text-xs font-bold text-slate-600 dark:text-slate-300">
              {t('sp_subject_label')}
            </label>
            <select
              value={subject}
              onChange={(e) => {
                setSubject(e.target.value);
                setTopicSlug('');
                setIdempotencyKey(makeIdempotencyKey());
              }}
              className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-bold"
            >
              {templates.length > 0 ? (
                templates.map((item) => (
                  <option key={item.subject_code} value={item.subject_code}>
                    {item.title}
                  </option>
                ))
              ) : (
                <option value="ona_tili">Ona tili va adabiyot</option>
              )}
            </select>
          </div>

          <div className="lg:col-span-3 space-y-1">
            <label className="block text-xs font-bold text-slate-600 dark:text-slate-300">
              {t('sp_exam_type_label')}
            </label>
            <select
              value={examType}
              onChange={(e) => {
                const nextType = e.target.value;
                setExamType(nextType);
                if (nextType === 'topic_practice') {
                  setEnableRasch(false);
                  setIsUntimed(true);
                  setDurationMinutes(null);
                  if (!topicSlug && activeTemplate?.topics?.[0]?.slug) {
                    setTopicSlug(activeTemplate.topics[0].slug);
                  }
                }
                setIdempotencyKey(makeIdempotencyKey());
              }}
              className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-bold"
            >
              {EXAM_TYPE_OPTIONS.map((et) => (
                <option key={et} value={et}>
                  {t(`sp_exam_type_${et}`)}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-3 space-y-1">
            <label className="block text-xs font-bold text-slate-600 dark:text-slate-300">
              {t('sp_topic_selector_label', 'Mavzu (ixtiyoriy / mavzuli test)')}
            </label>
            <select
              value={topicSlug}
              onChange={(e) => {
                setTopicSlug(e.target.value);
                setIdempotencyKey(makeIdempotencyKey());
              }}
              className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-bold"
            >
              <option value="">{t('sp_topic_auto_option', 'Avtomatik (savol teglaridan)')}</option>
              {(activeTemplate?.topics ?? []).map((tp) => (
                <option key={tp.slug} value={tp.slug}>
                  {tp.title} ({tp.slug})
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-3 space-y-1">
            <label className="block text-xs font-bold text-slate-600 dark:text-slate-300">
              {t('eco_diff_label', 'Qiyinlik')}
            </label>
            <select
              value={difficulty}
              onChange={(e) => {
                setDifficulty(e.target.value as 'easy' | 'medium' | 'hard');
                setIdempotencyKey(makeIdempotencyKey());
              }}
              className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-bold"
            >
              <option value="easy">{t('eco_diff_easy', 'Oson')}</option>
              <option value="medium">{t('eco_diff_medium', "O'rta")}</option>
              <option value="hard">{t('eco_diff_hard', 'Qiyin')}</option>
            </select>
          </div>

          <div className="lg:col-span-12">
            <ExamDurationPicker
              valueMinutes={durationMinutes}
              isUntimed={isUntimed}
              onChange={(next) => {
                setDurationMinutes(next.durationMinutes);
                setIsUntimed(next.isUntimed);
                setIdempotencyKey(makeIdempotencyKey());
              }}
            />
          </div>
        </div>
      </section>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/50 px-3.5 py-2.5 text-xs font-semibold text-rose-800 dark:text-rose-200 flex items-center gap-2"
        >
          <AlertTriangle size={15} aria-hidden />
          <span>{errorMsg}</span>
        </div>
      )}

      {noticeMsg && (
        <div
          role="status"
          className="rounded-xl border border-emerald-300 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/50 px-3.5 py-2.5 text-xs font-semibold text-emerald-800 dark:text-emerald-200 flex items-center gap-2"
        >
          <CheckCircle2 size={15} aria-hidden />
          <span>{noticeMsg}</span>
        </div>
      )}

      {/* Split-Screen Studio (Left: JSON Input, Right: Live CBT Preview) */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        {/* Left Column: Smart Input */}
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-extrabold text-slate-800 dark:text-slate-100">
              <FileJson size={15} className="text-emerald-600" aria-hidden />
              <span>{t('sp_left_title')}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={handleLoadTemplate}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-200 px-3 min-h-[44px] text-xs font-bold hover:bg-indigo-100 cursor-pointer"
              >
                <Sparkles size={13} aria-hidden />
                <span>{t('sp_load_template_btn')}</span>
              </button>
              <button
                type="button"
                onClick={handleLoadTopicTemplate}
                className="inline-flex items-center gap-1 rounded-lg bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-200 px-3 min-h-[44px] text-xs font-bold hover:bg-teal-100 cursor-pointer"
              >
                <BookOpen size={13} aria-hidden />
                <span>{t('sp_load_topic_template_btn', 'Mavzuli test shabloni (JSON)')}</span>
              </button>
              <button
                type="button"
                onClick={() => void handleCopyAiPrompt()}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-200 px-3 min-h-[44px] text-xs font-bold hover:bg-emerald-100 cursor-pointer"
              >
                {copiedPrompt ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}
                <span>{copiedPrompt ? t('sp_copied_short') : t('sp_copy_ai_prompt_btn')}</span>
              </button>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-3 min-h-[44px] text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <Upload size={13} aria-hidden />
                <span>{t('sp_upload_json_btn')}</span>
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".json,application/json,text/plain"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.currentTarget.value = '';
                  void handleUploadFile(f);
                }}
              />
              <button
                type="button"
                onClick={handleAutoFormat}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-3 min-h-[44px] text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <Wand2 size={13} aria-hidden />
                <span>{t('sp_format_repair_btn')}</span>
              </button>
              <button
                type="button"
                onClick={handleClear}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-3 min-h-[44px] text-xs font-bold text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
              >
                <Trash2 size={13} aria-hidden />
                <span>{t('sp_clear_btn')}</span>
              </button>
            </div>
          </div>

          <textarea
            rows={20}
            value={rawJson}
            onChange={(e) => {
              setRawJson(e.target.value);
              setIdempotencyKey(makeIdempotencyKey());
            }}
            placeholder={t('sp_editor_placeholder')}
            spellCheck={false}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950/70 p-3 font-mono text-xs leading-relaxed text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 flex-wrap text-[11px]">
              {clientRepair.repairs.length > 0 && (
                <span className="rounded-md bg-amber-100 dark:bg-amber-900/50 text-amber-800 dark:text-amber-200 px-2 py-0.5 font-bold">
                  {t('sp_client_repairs_badge').replace('{n}', String(clientRepair.repairs.length))}
                </span>
              )}
              {rawJson.trim() && !clientRepair.ok && clientRepair.errorMessage && (
                <span className="text-rose-600 dark:text-rose-400 font-semibold">
                  {clientRepair.errorMessage}
                </span>
              )}
            </div>

            <button
              type="button"
              disabled={validating || !rawJson.trim()}
              onClick={() => void runValidate(rawJson)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 dark:bg-emerald-600 text-white px-4 min-h-[44px] text-xs font-extrabold cursor-pointer disabled:opacity-50"
            >
              <RefreshCw size={13} className={validating ? 'animate-spin' : ''} aria-hidden />
              <span>{validating ? t('sp_validating_btn') : t('sp_preview_check_btn')}</span>
            </button>
          </div>
        </section>

        {/* Right Column: Rasch Readiness & Live CBT Preview */}
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h3 className="text-xs font-extrabold uppercase tracking-wide text-slate-700 dark:text-slate-200 m-0">
              {t('sp_right_title')}
            </h3>
            {summary && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-extrabold ${
                  validation?.valid
                    ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-200'
                    : 'bg-rose-100 dark:bg-rose-950 text-rose-800 dark:text-rose-200'
                }`}
              >
                {validation?.valid ? t('sp_status_ready') : t('sp_status_has_errors')}
              </span>
            )}
          </div>

          {validation?.normalized_exam?.questions && (
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
              {(() => {
                const qs = validation.normalized_exam.questions;
                const mcqN = qs.filter((q) => q.type === 'single_choice').length;
                const openN = qs.filter((q) => q.type === 'open_short' || q.type === 'open_dual' || q.type === 'open_multistep').length;
                const matchN = qs.filter((q) => q.type === 'matching').length;
                return (
                  <>
                    <span className="rounded-md bg-slate-100 dark:bg-slate-800 px-2 py-1 tabular-nums">
                      {t('sp_count_mcq').replace('{n}', String(mcqN))}
                    </span>
                    <span className="rounded-md bg-slate-100 dark:bg-slate-800 px-2 py-1 tabular-nums">
                      {t('sp_count_open').replace('{n}', String(openN))}
                    </span>
                    <span className="rounded-md bg-slate-100 dark:bg-slate-800 px-2 py-1 tabular-nums">
                      {t('sp_count_matching').replace('{n}', String(matchN))}
                    </span>
                  </>
                );
              })()}
            </div>
          )}

          {summary && (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_total_q')}</div>
                <div className="text-base font-extrabold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.total_questions}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_mix')}</div>
                <div className="text-xs font-extrabold tabular-nums text-slate-900 dark:text-slate-100 mt-1">
                  Y-1: {summary.binary_count} · PCM: {summary.polytomous_count}
                  {summary.essay_count > 0 ? ` · ${t('sp_type_essay')}: ${summary.essay_count}` : ''}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_points')}</div>
                <div className="text-base font-extrabold tabular-nums text-emerald-700 dark:text-emerald-300">
                  {summary.total_raw_points}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_passages')}</div>
                <div className="text-base font-extrabold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.passage_count}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_topics')}</div>
                <div className="text-base font-extrabold tabular-nums text-slate-900 dark:text-slate-100">
                  {summary.topic_coverage_pct}%
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5">
                <div className="text-[11px] text-slate-500">{t('sp_stat_pcm_ready')}</div>
                <div className="text-xs font-extrabold text-emerald-700 dark:text-emerald-300 mt-1">
                  {summary.pcm_ready ? t('sp_pcm_ready_yes') : t('sp_pcm_ready_no')}
                </div>
              </div>
            </div>
          )}

          {/* Error & Warning Jump Pills */}
          {validation && validation.errors.length > 0 && (
            <div className="rounded-xl border border-rose-200 dark:border-rose-800 bg-rose-50/70 dark:bg-rose-950/40 p-2.5 space-y-1.5">
              <div className="text-xs font-extrabold text-rose-800 dark:text-rose-200">
                {t('sp_errors_count').replace('{n}', String(validation.errors.length))}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {validation.errors.map((err, idx) => (
                  <button
                    key={`${err.code}-${idx}`}
                    type="button"
                    onClick={() => jumpToQuestion(err.question_number)}
                    className="rounded-lg bg-rose-600 text-white px-2 py-1 text-[11px] font-bold cursor-pointer hover:bg-rose-700"
                  >
                    {err.question_number !== null ? `#${err.question_number} · ` : ''}
                    {err.message}
                  </button>
                ))}
              </div>
            </div>
          )}

          {validation && validation.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50/70 dark:bg-amber-950/30 p-2.5 space-y-1">
              <div className="text-xs font-bold text-amber-800 dark:text-amber-200">
                {t('sp_warnings_count').replace('{n}', String(validation.warnings.length))}
              </div>
              <div className="flex flex-wrap gap-1">
                {validation.warnings.slice(0, 8).map((w, idx) => (
                  <button
                    key={`${w.code}-${idx}`}
                    type="button"
                    onClick={() => jumpToQuestion(w.question_number)}
                    className="rounded-md bg-amber-100 dark:bg-amber-900/50 text-amber-900 dark:text-amber-100 px-2 py-0.5 text-[11px] font-semibold cursor-pointer"
                  >
                    {w.question_number !== null ? `#${w.question_number}` : 'Meta'}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Question Cards */}
          {!validation ? (
            <div className="rounded-xl border border-dashed border-slate-300 dark:border-slate-700 p-8 text-center text-xs text-slate-500">
              {t('sp_preview_empty')}
            </div>
          ) : (
            <div className="space-y-2.5 max-h-[560px] overflow-y-auto pr-1">
              {validation.normalized_exam.questions.map((q, idx) => (
                <QuestionPreviewCard
                  key={`${q.number}-${idx}`}
                  question={q}
                  index={idx}
                  errors={errorsByQ.get(q.number) ?? []}
                  warnings={warningsByQ.get(q.number) ?? []}
                  topics={activeTemplate?.topics ?? []}
                  highlighted={highlightedQ === q.number}
                  onUpdate={handleInlineQuestionFix}
                />
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Publish Footer */}
      <footer className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-wrap">
          <label className="text-xs font-bold text-slate-600 dark:text-slate-300">
            {t('sp_assign_group_label')}:
          </label>
          <select
            value={groupId}
            onChange={(e) => {
              setGroupId(e.target.value ? Number(e.target.value) : '');
              setIdempotencyKey(makeIdempotencyKey());
            }}
            className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-semibold min-w-[200px]"
          >
            <option value="">{t('sp_group_none')}</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={!canPublish}
            onClick={() => void handlePublish(false)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2.5 text-xs font-extrabold cursor-pointer disabled:opacity-50"
          >
            <Save size={14} aria-hidden />
            <span>
              {publishingMode === 'save'
                ? t('sp_publishing_btn')
                : editExamId
                  ? t('sp_update_exam_btn')
                  : t('sp_publish_btn')}
            </span>
          </button>

          <button
            type="button"
            disabled={!canPublish}
            onClick={() => void handlePublish(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2.5 text-xs font-extrabold cursor-pointer disabled:opacity-50"
          >
            <Radio size={14} aria-hidden />
            <span>
              {publishingMode === 'live' ? t('sp_launching_live_btn') : t('sp_publish_live_btn')}
            </span>
          </button>
        </div>
      </footer>
    </div>
  );
}
