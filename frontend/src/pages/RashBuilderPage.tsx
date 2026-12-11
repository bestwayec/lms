import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ChevronDown,
  ChevronRight,
  ClipboardPaste,
  Eye,
  Plus,
  Redo2,
  Save,
  Send,
  Share2,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Undo2,
  Upload,
  X,
} from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type QuestionBankItem,
  type RashImportRecord,
  type RashManifest,
  type RashMode,
  type RashQuestionRow,
  type RashRevisionRow,
  type RashValidationReport,
  type ValidationInspectorReport,
} from '../lib/rash';
import {
  StudioApi,
  TOPICS_BY_SUBJECT,
  type RashLibraryEntry,
  type StudioBlock,
  type StudioTemplateDefinition,
} from '../lib/studio';
import FastPasterWorkbench from '../components/studio/FastPasterWorkbench';
import LivePreviewModal from '../components/studio/LivePreviewModal';
import AssignDialog from '../components/studio/AssignDialog';
import {
  RASH_BUILDER_SUBJECTS,
  applyFastPasterToRashDraft,
  applyStudioTemplateToBuilder,
  classifyRashQuestionStatus,
  computeRashReadiness,
  findNextIncompleteQuestionNumber,
  getRashTemplatesForSubject,
  isValidRashBuilderSubject,
  parseRashManifestJson,
  rashQuestionsToStudioBlocks,
  shouldShowEssaySection,
  shouldShowPassagesSection,
  studioBlocksToRashQuestions,
  type RashBuilderSubject,
  type RashBuilderTemplatePreset,
} from '../lib/phase4rHelpers';

const DRAFT_KEY_PREFIX = 'grandec_rash_builder_draft_v2:';

type BuilderStep = 1 | 2 | 3;
type Step2InputMode = 'fast_paste' | 'file_import' | 'manual';

export default function RashBuilderPage() {
  const { t } = useLang();
  const navigate = useNavigate();
  const { testId: rawTestId } = useParams();
  const [testId, setTestId] = useState<number | undefined>(rawTestId ? Number(rawTestId) : undefined);

  // 3-Step Flow & Input Modes
  const [step, setStep] = useState<BuilderStep>(rawTestId ? 2 : 1);
  const [inputMode, setInputMode] = useState<Step2InputMode>(rawTestId ? 'manual' : 'fast_paste');
  const [subject, setSubject] = useState<RashBuilderSubject>('uzbek');
  const [engine, setEngine] = useState<'rash44' | 'studio'>('rash44');
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>('uzbek-rash-practice');
  const [templateHasPassages, setTemplateHasPassages] = useState<boolean>(true);
  const [templateHasEssay, setTemplateHasEssay] = useState<boolean>(false);
  const [studioUpdatedAt, setStudioUpdatedAt] = useState<string | undefined>(undefined);
  const [studioTemplates, setStudioTemplates] = useState<StudioTemplateDefinition[]>([]);

  // Collapsed drawers / accordions
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [passagesOpen, setPassagesOpen] = useState(false);

  // Core manifest & validation state
  const [manifest, setManifest] = useState<RashManifest | null>(null);
  const [validation, setValidation] = useState<RashValidationReport | null>(null);
  const [inspector, setInspector] = useState<ValidationInspectorReport | null>(null);

  // Modals & drawers
  const [showPreviewModal, setShowPreviewModal] = useState(false);
  const [showBankDrawer, setShowBankDrawer] = useState(false);
  const [assignFor, setAssignFor] = useState<(RashLibraryEntry & { rash?: boolean }) | null>(null);
  const [bankQuery, setBankQuery] = useState('');
  const [bankTopic, setBankTopic] = useState('');
  const [bankItems, setBankItems] = useState<QuestionBankItem[]>([]);
  const [dragQNum, setDragQNum] = useState<number | null>(null);
  const [selectedQ, setSelectedQ] = useState<number>(1);
  const [highlightedQ, setHighlightedQ] = useState<number | null>(null);
  const activeQuestionRef = useRef<HTMLDivElement | null>(null);
  const [revisions, setRevisions] = useState<RashRevisionRow[]>([]);
  const [imports, setImports] = useState<RashImportRecord[]>([]);

  // Fast Paster embedded state
  const [fpRawText, setFpRawText] = useState('');
  const [fpKeyText, setFpKeyText] = useState('');

  // Status toast & errors
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [publishedOk, setPublishedOk] = useState(false);

  const storageKey = `${DRAFT_KEY_PREFIX}${testId ?? 'new'}`;
  const [autosaveAt, setAutosaveAt] = useState<string | null>(null);
  const [recoverableDraft, setRecoverableDraft] = useState<RashManifest | null>(() => {
    try {
      const savedLocal = localStorage.getItem(storageKey);
      if (savedLocal) {
        const parsed = JSON.parse(savedLocal) as RashManifest;
        if (parsed?.questions?.length) return parsed;
      }
    } catch {
      // ignore corrupt local draft
    }
    return null;
  });

  // Undo / Redo stacks
  const [past, setPast] = useState<RashManifest[]>([]);
  const [future, setFuture] = useState<RashManifest[]>([]);

  // Universal import state
  const [importFile, setImportFile] = useState<File | null>(null);
  const [keyFile, setKeyFile] = useState<File | null>(null);
  const [importText, setImportText] = useState('');
  const [importMode, setImportMode] = useState<RashMode>('practice');
  const [importPreview, setImportPreview] = useState<{
    import_record_id: number;
    source_format: string;
    ocr_required: boolean;
    ocr_status?: 'not_needed' | 'ocr_extracted' | 'ocr_unavailable';
    ocr_provider?: string;
    key_reconciliation?: {
      total_keys_supplied: number;
      matched: number;
      unmatched_keys: string[];
      missing_keys: string[];
    };
    inspector?: ValidationInspectorReport;
    pages_preview: { page: number; chars: number; excerpt: string }[];
    manifest: RashManifest;
    validation: RashValidationReport;
  } | null>(null);

  const isInitialMount = useRef(true);

  const showToast = useCallback((msg: string) => {
    setStatusMsg(msg);
  }, []);

  useEffect(() => {
    if (!statusMsg) return;
    const timer = window.setTimeout(() => setStatusMsg(''), 4500);
    return () => window.clearTimeout(timer);
  }, [statusMsg]);

  const pushManifest = useCallback((updater: (prev: RashManifest) => RashManifest) => {
    setManifest((prev) => {
      if (!prev) return prev;
      const next = updater(prev);
      setPast((p) => [...p.slice(-24), prev]);
      setFuture([]);
      return next;
    });
  }, []);

  const undo = useCallback(() => {
    setPast((p) => {
      if (!p.length || !manifest) return p;
      const previous = p[p.length - 1];
      setFuture((f) => [manifest, ...f.slice(0, 24)]);
      setManifest(previous);
      return p.slice(0, -1);
    });
  }, [manifest]);

  const redo = useCallback(() => {
    setFuture((f) => {
      if (!f.length || !manifest) return f;
      const next = f[0];
      setPast((p) => [...p.slice(-24), manifest]);
      setManifest(next);
      return f.slice(1);
    });
  }, [manifest]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        if (e.shiftKey) {
          e.preventDefault();
          redo();
        } else {
          e.preventDefault();
          undo();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undo, redo]);

  // Load Studio subject templates (excluding English)
  useEffect(() => {
    let active = true;
    StudioApi.templates(subject)
      .then((res) => {
        if (active) setStudioTemplates(res.templates || []);
      })
      .catch(() => {
        if (active) setStudioTemplates([]);
      });
    return () => {
      active = false;
    };
  }, [subject]);

  // Initial load: existing test or default 44Q scaffold
  useEffect(() => {
    let active = true;
    if (testId) {
      Promise.all([
        StudioApi.detail(testId).catch(() => null),
        RashApi.builderExport(testId).catch(() => null),
      ])
        .then(([detail, exported]) => {
          if (!active) return;
          if (detail?.test && !isValidRashBuilderSubject(detail.test.subject)) {
            setError(t('r4_english_excluded_note', 'Ingliz tili (IELTS/CEFR) RASH konstruktorida qatnashmaydi'));
            return;
          }
          if (detail?.test && detail.test.subject !== 'uzbek' && isValidRashBuilderSubject(detail.test.subject)) {
            const subj = detail.test.subject;
            const conv = studioBlocksToRashQuestions(detail.blocks);
            setSubject(subj);
            setEngine('studio');
            setStudioUpdatedAt(detail.test.updated_at ?? undefined);
            setPublishedOk(detail.test.status === 'published');
            setTemplateHasPassages(conv.passages.length > 0);
            setTemplateHasEssay(conv.hasEssay);
            setManifest({
              schema_version: 'rash-manifest-1.0',
              identifier: `studio-${detail.test.id}`,
              mode: detail.test.assessment_category === 'full_mock' ? 'full' : 'practice',
              revision: 'v1',
              attribution: 'GRANDEC Teacher Authoring',
              title: detail.test.title,
              time_limit_minutes: detail.test.time_limit_minutes || 90,
              essay_title: conv.essayTitle || `${detail.test.title} — Esse`,
              essay_prompt: conv.essayPrompt,
              passages: conv.passages,
              questions: conv.questions.length
                ? conv.questions
                : [
                    {
                      number: 1,
                      page: 1,
                      text: '',
                      topic: TOPICS_BY_SUBJECT[subj]?.[0] || 'aralash',
                      options: ['A variant', 'B variant', 'C variant', 'D variant'],
                      answers: [[]],
                      explanation: '',
                    },
                  ],
            });
            return;
          }
          if (exported) {
            setSubject('uzbek');
            setEngine('rash44');
            setPublishedOk(detail?.test?.status === 'published');
            setTemplateHasPassages(exported.passages.length > 0);
            setTemplateHasEssay(exported.mode === 'full');
            setManifest(exported);
          } else {
            setError(t('error', 'Xatolik yuz berdi'));
          }
        })
        .catch((e) => {
          if (active) setError(e instanceof Error ? e.message : t('error'));
        });
      RashApi.listRevisions(testId).then((r) => { if (active) setRevisions(r.revisions); }).catch(() => {});
    } else {
      RashApi.builderScaffold('practice', 'Yangi RASH imtihoni')
        .then((m) => {
          if (active) setManifest(m);
        })
        .catch((e) => {
          if (active) setError(e instanceof Error ? e.message : t('error'));
        });
    }
    RashApi.importHistory().then((r) => { if (active) setImports(r.results); }).catch(() => {});
    return () => { active = false; };
  }, [testId, storageKey, t]);

  // Debounced local autosave
  useEffect(() => {
    if (!manifest) return;
    if (isInitialMount.current) {
      isInitialMount.current = false;
      return;
    }
    const handle = window.setTimeout(() => {
      try {
        localStorage.setItem(storageKey, JSON.stringify(manifest));
        setAutosaveAt(new Date().toLocaleTimeString());
      } catch {
        // storage full
      }
    }, 600);
    return () => window.clearTimeout(handle);
  }, [manifest, storageKey]);

  const subjectTopics = useMemo(() => TOPICS_BY_SUBJECT[subject] ?? TOPICS_BY_SUBJECT.uzbek, [subject]);
  const templatePresets = useMemo(() => getRashTemplatesForSubject(subject), [subject]);

  const applyTemplatePreset = async (preset: RashBuilderTemplatePreset) => {
    setBusy(true);
    setError('');
    try {
      setSubject(preset.subject);
      setSelectedTemplateId(preset.id);
      setTemplateHasPassages(preset.hasPassages);
      setTemplateHasEssay(preset.hasEssay);

      if (preset.engine === 'rash44') {
        const scaf = await RashApi.builderScaffold(preset.mode, manifest?.title || 'Yangi RASH imtihoni');
        setPast((p) => (manifest ? [...p.slice(-24), manifest] : p));
        setFuture([]);
        setEngine('rash44');
        setManifest({ ...scaf, time_limit_minutes: preset.durationMinutes });
        setSelectedQ(1);
        showToast(t(preset.titleKey));
        return;
      }

      // Studio-backed subject template (chemistry / biology / law)
      setEngine('studio');
      const matchedTpl =
        studioTemplates.find((tpl) => tpl.id === preset.studioTemplateId) ??
        (await StudioApi.templates(preset.subject).then((r) => r.templates[0]).catch(() => undefined));

      const defaultTopic = (TOPICS_BY_SUBJECT[preset.subject] ?? ['aralash'])[0] || 'aralash';
      let questions: RashQuestionRow[] = [];
      let passages = manifest?.passages ?? [];
      let essayTitle = '';
      let essayPrompt = '';
      let hasEssay = preset.hasEssay;

      if (matchedTpl) {
        const conv = applyStudioTemplateToBuilder(matchedTpl, preset.mode);
        questions = conv.questions;
        passages = conv.passages;
        essayTitle = conv.essayTitle;
        essayPrompt = conv.essayPrompt;
        hasEssay = conv.hasEssay;
      }

      const targetCount = Math.max(questions.length, Math.min(preset.questionCountHint ?? 10, 15));
      for (let num = questions.length + 1; num <= targetCount; num += 1) {
        questions.push({
          number: num,
          page: 1,
          text: '',
          topic: defaultTopic,
          options: ['A variant', 'B variant', 'C variant', 'D variant'],
          answers: [[]],
          explanation: '',
        });
      }

      setPast((p) => (manifest ? [...p.slice(-24), manifest] : p));
      setFuture([]);
      setTemplateHasEssay(hasEssay);
      setTemplateHasPassages(preset.hasPassages || passages.length > 0);
      setManifest((prev) => ({
        schema_version: prev?.schema_version || 'rash-manifest-1.0',
        identifier: prev?.identifier || `${preset.subject}-rash-draft`,
        mode: preset.mode,
        revision: prev?.revision || 'builder-v1',
        attribution: prev?.attribution || 'GRANDEC Teacher Authoring',
        title: prev?.title && prev.title !== 'Yangi RASH imtihoni' ? prev.title : t(preset.titleKey),
        time_limit_minutes: preset.durationMinutes,
        essay_title: essayTitle || `${t(preset.titleKey)} — Esse`,
        essay_prompt: essayPrompt,
        passages: preset.hasPassages ? passages : [],
        questions,
      }));
      setSelectedQ(1);
      showToast(t(preset.titleKey));
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleSubjectChange = (nextSubj: RashBuilderSubject) => {
    if (!isValidRashBuilderSubject(nextSubj)) return;
    setSubject(nextSubj);
    const firstPreset = getRashTemplatesForSubject(nextSubj)[0];
    if (firstPreset) {
      void applyTemplatePreset(firstPreset);
    }
  };

  const showPassages = useMemo(
    () =>
      shouldShowPassagesSection({
        subject,
        passagesCount: manifest?.passages.length ?? 0,
        templateHasPassages,
      }),
    [subject, manifest?.passages.length, templateHasPassages],
  );

  const showEssay = useMemo(
    () =>
      shouldShowEssaySection({
        subject,
        mode: manifest?.mode ?? 'practice',
        templateHasEssay,
        hasExistingEssayContent: Boolean(manifest?.essay_prompt?.trim()),
      }),
    [subject, manifest?.mode, templateHasEssay, manifest?.essay_prompt],
  );

  const saveCurrent = async (createRevision = false): Promise<number | null> => {
    if (!manifest) return null;
    setBusy(true);
    setError('');
    try {
      if (engine === 'rash44' && subject === 'uzbek') {
        const res = await RashApi.builderSave(
          {
            ...manifest,
            create_revision: createRevision,
            revision_reason: createRevision ? 'Updated published RASH exam' : undefined,
          },
          testId,
        );
        setTestId(res.test_id);
        setManifest(res.manifest);
        setValidation(res.validation);
        localStorage.removeItem(storageKey);
        setRecoverableDraft(null);
        showToast(t('rash_builder_saved', 'RASH qoralamasi saqlandi'));
        if (res.test_id !== testId) {
          navigate(`/teacher/rash-builder/${res.test_id}`, { replace: true });
        }
        RashApi.listRevisions(res.test_id).then((r) => setRevisions(r.revisions)).catch(() => {});
        return res.test_id;
      }

      // Studio-backed save for chemistry / biology / law
      const blocks = rashQuestionsToStudioBlocks(manifest.questions, manifest.passages, {
        essayTitle: manifest.essay_title,
        essayPrompt: manifest.essay_prompt,
        includeEssay: showEssay,
      });
      const payload = {
        title: manifest.title.trim() || 'Yangi RASH test',
        subject,
        assessment_category: manifest.mode === 'full' ? ('full_mock' as const) : ('topic_test' as const),
        time_limit_minutes: manifest.time_limit_minutes || 60,
        blocks,
        ...(testId && studioUpdatedAt ? { expected_updated_at: studioUpdatedAt } : {}),
      };
      const detail = testId
        ? await StudioApi.update(testId, payload)
        : await StudioApi.create(payload);
      setTestId(detail.test.id);
      setStudioUpdatedAt(detail.test.updated_at ?? undefined);
      localStorage.removeItem(storageKey);
      setRecoverableDraft(null);
      showToast(t('rash_builder_saved', 'RASH qoralamasi saqlandi'));
      if (detail.test.id !== testId) {
        navigate(`/teacher/rash-builder/${detail.test.id}`, { replace: true });
      }
      return detail.test.id;
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const handlePublish = async () => {
    setError('');
    const activeId = testId ?? (await saveCurrent(false));
    if (!activeId) return;
    setBusy(true);
    try {
      if (engine === 'rash44' && subject === 'uzbek') {
        const res = await RashApi.builderPublish(activeId);
        setPublishedOk(true);
        showToast(`${t('rash_published_ok', 'Nashr qilindi')}: ${res.revision}`);
        RashApi.listRevisions(activeId).then((r) => setRevisions(r.revisions)).catch(() => {});
      } else {
        const res = await StudioApi.publish(activeId);
        setStudioUpdatedAt(res.test.updated_at ?? undefined);
        setPublishedOk(true);
        showToast(t('rash_published_ok', 'Nashr qilindi'));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const openAssignDialog = async () => {
    setError('');
    const activeId = testId ?? (await saveCurrent(false));
    if (!activeId) return;
    setBusy(true);
    try {
      const detail = await StudioApi.detail(activeId);
      setAssignFor({
        id: detail.test.id,
        title: detail.test.title,
        links: detail.links,
        assignments: detail.assignments,
        rash: subject === 'uzbek',
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleExportJson = () => {
    if (!manifest) return;
    const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${manifest.identifier || 'rash-exam'}-${manifest.revision || 'v1'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const updateQuestion = (num: number, patch: Partial<RashQuestionRow>) => {
    pushManifest((prev) => ({
      ...prev,
      questions: prev.questions.map((q) => (q.number === num ? { ...q, ...patch } : q)),
    }));
  };

  const addQuestionSlot = () => {
    if (!manifest) return;
    const nextNum = manifest.questions.reduce((m, q) => Math.max(m, q.number), 0) + 1;
    pushManifest((prev) => ({
      ...prev,
      questions: [
        ...prev.questions,
        {
          number: nextNum,
          page: 1,
          text: '',
          topic: subjectTopics[0] || 'aralash',
          options: ['A variant', 'B variant', 'C variant', 'D variant'],
          answers: [[]],
          explanation: '',
        },
      ],
    }));
    setSelectedQ(nextNum);
  };

  const removeQuestionSlot = (num: number) => {
    if (!manifest || manifest.questions.length <= 1) return;
    pushManifest((prev) => {
      const remaining = prev.questions
        .filter((q) => q.number !== num)
        .map((q, idx) => ({ ...q, number: idx + 1 }));
      return { ...prev, questions: remaining };
    });
    setSelectedQ((prev) => Math.max(1, prev > 1 ? prev - 1 : 1));
  };

  const handleInspect = async () => {
    if (!manifest) return;
    setBusy(true);
    setError('');
    try {
      if (engine === 'rash44' && subject === 'uzbek') {
        const report = await RashApi.builderInspect(manifest, manifest.mode);
        setInspector(report);
        showToast(
          report.valid
            ? t('rash_inspector_ok', 'Validatsiya tekshiruvi: barcha bloklovchi talablar bajarilgan.')
            : `${t('rash_inspector_found', 'Tekshiruv topilmalari')}: ${report.blocking_count} · ${report.warning_count}`,
        );
      } else {
        const blocks = rashQuestionsToStudioBlocks(manifest.questions, manifest.passages, {
          essayTitle: manifest.essay_title,
          essayPrompt: manifest.essay_prompt,
          includeEssay: showEssay,
        });
        const res = await StudioApi.validateDetailed(blocks, subject);
        showToast(
          res.ready_to_publish
            ? t('rash_inspector_ok', 'Validatsiya tekshiruvi: barcha talablar bajarilgan.')
            : `${t('r4_readiness_ratio', 'Tayyor: {ready} / {total}').replace('{ready}', String(res.ready_count)).replace('{total}', String(res.ready_count + res.issue_count))}`,
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const loadQuestionBank = async () => {
    setBusy(true);
    setError('');
    try {
      const res = await RashApi.builderQuestionBank({
        q: bankQuery.trim() || undefined,
        topic: bankTopic || undefined,
        limit: 30,
      });
      setBankItems(res.results || []);
      setShowBankDrawer(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const insertFromBank = (item: QuestionBankItem) => {
    if (!currentQuestion) return;
    const isMultipart = currentQuestion.number >= 40;
    const isShort = currentQuestion.options.length === 0;
    const nextPatch: Partial<RashQuestionRow> = {
      text: item.text,
      topic: item.topic || currentQuestion.topic,
      explanation: item.explanation || currentQuestion.explanation,
      fragment: item.fragment || currentQuestion.fragment,
    };
    if (!isShort && item.choices.length >= currentQuestion.options.length) {
      nextPatch.options = item.choices.slice(0, currentQuestion.options.length).map((c) => c.text);
      if (item.correct_choice) nextPatch.answers = [[item.correct_choice]];
    } else if (isShort && !isMultipart && item.correct_answers.length > 0) {
      nextPatch.answers = [item.correct_answers];
    }
    updateQuestion(currentQuestion.number, nextPatch);
    showToast(`${t('rash_bank_inserted', 'Savollar bankidan qo‘shildi')} → #${currentQuestion.number}`);
    setShowBankDrawer(false);
  };

  const swapQuestions = (numA: number, numB: number) => {
    if (numA === numB) return;
    pushManifest((prev) => {
      const qa = prev.questions.find((q) => q.number === numA);
      const qb = prev.questions.find((q) => q.number === numB);
      if (!qa || !qb) return prev;
      if (engine === 'rash44' && (qa.options.length !== qb.options.length || (qa.number >= 40) !== (qb.number >= 40))) {
        setError(t('rash_swap_incompatible', 'Faqat bir xil turdagi savollarni o‘rin almashtirish mumkin (masalan, A–D bilan A–D).'));
        return prev;
      }
      setError('');
      return {
        ...prev,
        questions: prev.questions.map((q) => {
          if (q.number === numA) return { ...qb, number: numA };
          if (q.number === numB) return { ...qa, number: numB };
          return q;
        }),
      };
    });
    setSelectedQ(numB);
  };

  const duplicateCurrentQuestion = () => {
    if (!manifest || !currentQuestion) return;
    const target = manifest.questions.find(
      (q) =>
        q.number > currentQuestion.number &&
        q.options.length === currentQuestion.options.length &&
        (q.number >= 40) === (currentQuestion.number >= 40),
    );
    if (!target) {
      setError(t('rash_duplicate_no_slot', 'Nusxalash uchun keyingi mos savol uyasi topilmadi.'));
      return;
    }
    updateQuestion(target.number, {
      text: currentQuestion.text,
      topic: currentQuestion.topic,
      options: [...currentQuestion.options],
      subparts: currentQuestion.subparts ? [...currentQuestion.subparts] : undefined,
      answers: currentQuestion.answers.map((grp) => [...grp]),
      passage: currentQuestion.passage,
      fragment: currentQuestion.fragment,
      explanation: currentQuestion.explanation,
    });
    setSelectedQ(target.number);
    showToast(`#${currentQuestion.number} → #${target.number} ${t('rash_duplicated', 'nusxalandi')}`);
  };

  const appendSnippetToQuestion = (snippet: string) => {
    if (!currentQuestion) return;
    updateQuestion(currentQuestion.number, {
      text: `${currentQuestion.text}${currentQuestion.text ? '\n' : ''}${snippet}`,
    });
  };

  const jsonManifestInputRef = useRef<HTMLInputElement | null>(null);
  const [importParsing, setImportParsing] = useState(false);

  const applyImportedRashManifest = useCallback(
    (imported: RashManifest) => {
      setPast((p) => (manifest ? [...p.slice(-24), manifest] : p));
      setFuture([]);
      setEngine('rash44');
      setSubject('uzbek');
      setTemplateHasPassages(imported.passages.length > 0);
      setTemplateHasEssay(imported.mode === 'full' || Boolean(imported.essay_prompt?.trim()));
      setManifest(imported);
      setSelectedQ(imported.questions[0]?.number ?? 1);
      setInputMode('manual');
      setError('');
      showToast(
        t('r4_applied_count', '{n} ta savol muvaffaqiyatli qo‘llandi').replace(
          '{n}',
          String(imported.questions.length),
        ),
      );
    },
    [manifest, showToast, t],
  );

  const handleQuickJsonManifestUpload = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const text = await file.text();
      const parsed = parseRashManifestJson(text);
      applyImportedRashManifest(parsed);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error', 'Xatolik yuz berdi'));
    } finally {
      setBusy(false);
    }
  };

  const handleApplyFastPaste = (blocks: StudioBlock[]) => {
    if (!manifest || !blocks.length) return;
    if (engine === 'rash44' && subject === 'uzbek') {
      const { nextManifest, updatedCount } = applyFastPasterToRashDraft(manifest, blocks);
      setPast((p) => [...p.slice(-24), manifest]);
      setFuture([]);
      setManifest(nextManifest);
      if (nextManifest.passages.length > 0) setTemplateHasPassages(true);
      if (nextManifest.essay_prompt?.trim() && nextManifest.essay_prompt !== manifest.essay_prompt) {
        setTemplateHasEssay(true);
      }
      setSelectedQ(1);
      setInputMode('manual');
      showToast(
        t('r4_applied_count', '{n} ta savol muvaffaqiyatli qo‘llandi').replace('{n}', String(updatedCount)),
      );
      return;
    }
    const conv = studioBlocksToRashQuestions(blocks);
    if (conv.questions.length) {
      setPast((p) => [...p.slice(-24), manifest]);
      setFuture([]);
      setTemplateHasPassages(conv.passages.length > 0);
      setTemplateHasEssay(conv.hasEssay || showEssay);
      setManifest((prev) =>
        prev
          ? {
              ...prev,
              passages: conv.passages.length ? conv.passages : prev.passages,
              questions: conv.questions,
              essay_title: conv.essayTitle || prev.essay_title,
              essay_prompt: conv.essayPrompt || prev.essay_prompt,
            }
          : prev,
      );
      setSelectedQ(conv.questions[0].number);
      setInputMode('manual');
      showToast(
        t('r4_applied_count', '{n} ta savol muvaffaqiyatli qo‘llandi').replace('{n}', String(conv.questions.length)),
      );
    }
  };

  const handleImportPreview = async () => {
    setBusy(true);
    setImportParsing(true);
    setError('');
    try {
      const fd = new FormData();
      if (importFile) fd.append('file', importFile);
      if (keyFile) fd.append('answer_key', keyFile);
      if (importText.trim()) fd.append('text', importText);
      fd.append('mode', importMode);
      const prev = await RashApi.importPreview(fd);
      setImportPreview(prev);
      showToast(t('rash_import_preview_ready', 'Import ko‘rib chiqish tayyor'));
      RashApi.importHistory().then((r) => setImports(r.results)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
      setImportParsing(false);
    }
  };

  const handleImportCommit = async (dryRun: boolean) => {
    if (!importPreview) return;
    setBusy(true);
    setError('');
    try {
      const res = await RashApi.importCommit({
        manifest: importPreview.manifest,
        mode: importMode,
        dry_run: dryRun,
        filename: importFile?.name || 'pasted.txt',
        source_format: importPreview.source_format,
      });
      setValidation(res.validation);
      showToast(
        dryRun
          ? t('rash_import_dry_ok', 'Dry-run tekshiruv muvaffaqiyatli yakunlandi')
          : `${t('rash_import_committed', 'Import qoralama sifatida saqlandi')} (#${res.test_id})`,
      );
      if (!dryRun && res.test_id) {
        setTestId(res.test_id);
        setManifest(importPreview.manifest);
        setTemplateHasPassages(importPreview.manifest.passages.length > 0);
        setTemplateHasEssay(
          importPreview.manifest.mode === 'full' || Boolean(importPreview.manifest.essay_prompt?.trim()),
        );
        setEngine('rash44');
        setSubject('uzbek');
        setSelectedQ(1);
        setInputMode('manual');
      }
      RashApi.importHistory().then((r) => setImports(r.results)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async (recordId: number) => {
    setBusy(true);
    setError('');
    try {
      await RashApi.importRollback(recordId, 'Teacher rolled back unreleased draft');
      showToast(t('rash_import_rolled_back', 'Import xavfsiz bekor qilindi'));
      const h = await RashApi.importHistory();
      setImports(h.results);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const jumpToQuestionInStep2 = (qNum: number) => {
    setStep(2);
    setInputMode('manual');
    setSelectedQ(qNum);
    setHighlightedQ(qNum);
    window.setTimeout(() => {
      activeQuestionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 80);
  };

  const handleJumpNextIncomplete = () => {
    if (!manifest) return;
    const nextNum = findNextIncompleteQuestionNumber(manifest.questions, selectedQ);
    if (nextNum === null) {
      showToast(t('r4_all_questions_ready', 'Barcha savollar tayyor!'));
      return;
    }
    setSelectedQ(nextNum);
    setHighlightedQ(nextNum);
    window.setTimeout(() => {
      activeQuestionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
  };

  const currentQuestion = manifest?.questions.find((q) => q.number === selectedQ) ?? manifest?.questions[0];
  const readiness = useMemo(
    () => (manifest ? computeRashReadiness(manifest.questions) : null),
    [manifest],
  );
  const previewBlocks = useMemo(
    () =>
      manifest
        ? rashQuestionsToStudioBlocks(manifest.questions, manifest.passages, {
            essayTitle: manifest.essay_title,
            essayPrompt: manifest.essay_prompt,
            includeEssay: showEssay,
          })
        : [],
    [manifest, showEssay],
  );

  return (
    <div className="studio-page" style={{ maxWidth: 1200, margin: '0 auto', padding: '16px' }}>
      <header className="st-card studio-hub__head" style={{ padding: '16px 20px', marginBottom: 14 }}>
        <div style={{ minWidth: 0, flex: '1 1 320px' }}>
          <p className="muted small" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', margin: 0 }}>
            <Link to="/teacher/studio">← {t('studio_title', 'Ustoz Studiyasi')}</Link>
            <span>·</span>
            <Link to="/teacher/rash">{t('rash_workspace_title', 'RASH Kabineti')}</Link>
          </p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 6 }}>
            <span className="st-pill st-pill--indigo">{t(`studio_subject_${subject}`, subject)}</span>
            <span className="st-pill st-pill--amber">{t('r4_practice_disclaimer', 'Ichki RASH mashq va sinov')}</span>
            {autosaveAt && (
              <span className="muted small" role="status">
                {t('rash_autosaved_at', 'Lokal avtosaqlash')}: {autosaveAt}
              </span>
            )}
          </div>
          <h1 className="studio-h1" style={{ margin: '6px 0 4px' }}>{t('rash_builder_title', 'Smart RASH Builder 2.0')}</h1>
          <p className="muted small" style={{ margin: 0 }}>
            {t('rash_builder_subtitle', '3 bosqichli RASH mashq va sinov konstruktori.')}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {statusMsg && (
            <span className="r4-toast-pill" role="status">
              <span>{statusMsg}</span>
              <button
                type="button"
                className="r4-toast-pill__close"
                aria-label={t('close', 'Yopish')}
                onClick={() => setStatusMsg('')}
              >
                ×
              </button>
            </span>
          )}
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={!past.length} onClick={undo} title={t('rash_undo', 'Ortga')}>
            <Undo2 size={14} aria-hidden="true" /> {t('rash_undo', 'Ortga')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={!future.length} onClick={redo} title={t('rash_redo', 'Oldinga')}>
            <Redo2 size={14} aria-hidden="true" /> {t('rash_redo', 'Oldinga')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy || !manifest} onClick={() => void saveCurrent(false)}>
            <Save size={14} aria-hidden="true" /> {t('save_changes', 'Saqlash')}
          </button>
        </div>
      </header>

      {recoverableDraft && (
        <div className="st-card" style={{ padding: 12, marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span>{t('rash_draft_found', 'Saqlanmagan lokal RASH qoralamasi topildi.')}</span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => { setManifest(recoverableDraft); setRecoverableDraft(null); }}>
              {t('rash_draft_restore', 'Tiklash')}
            </button>
            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => { localStorage.removeItem(storageKey); setRecoverableDraft(null); }}>
              {t('cancel', 'Bekor qilish')}
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="studio-alert is-bad" role="alert" style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span>{error}</span>
          <button type="button" className="btn sm ghost" onClick={() => setError('')} aria-label={t('close', 'Yopish')}>
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Compact 3-Step Stepper */}
      <div className="r4-stepper" role="tablist" aria-label="RASH Builder Steps">
        <button
          type="button"
          role="tab"
          aria-selected={step === 1}
          className={`r4-step-btn${step === 1 ? ' is-active' : ''}`}
          onClick={() => setStep(1)}
        >
          <span>{t('r4_step1_title', '1. Fan va sozlamalar')}</span>
          <span className="st-pill">{t(`studio_subject_${subject}`, subject)}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={step === 2}
          className={`r4-step-btn${step === 2 ? ' is-active' : ''}`}
          onClick={() => setStep(2)}
        >
          <span>{t('r4_step2_title', '2. Savollar')}</span>
          {readiness && (
            <span className={`st-pill ${readiness.readyToPublish ? 'st-pill--emerald' : 'st-pill--amber'}`}>
              {readiness.readyCount}/{readiness.total}
            </span>
          )}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={step === 3}
          className={`r4-step-btn${step === 3 ? ' is-active' : ''}`}
          onClick={() => setStep(3)}
        >
          <span>{t('r4_step3_title', '3. Tekshirish va tayinlash')}</span>
          <span className={`st-pill ${publishedOk ? 'st-pill--emerald' : 'st-pill--neutral'}`}>
            {publishedOk ? t('studio_status_published', 'Nashr qilingan') : t('studio_status_draft', 'Qoralama')}
          </span>
        </button>
      </div>

      {/* STEP 1 — Subject & Setup */}
      {step === 1 && manifest && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="st-card" style={{ padding: 18, display: 'grid', gap: 14 }}>
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                <strong style={{ fontSize: '0.95rem' }}>{t('r4_subject_label', 'Fan (RASH profili)')}</strong>
                <span className="muted small">{t('r4_english_excluded_note', 'Ingliz tili RASH konstruktorida qatnashmaydi')}</span>
              </div>
              <div className="st-chip-row" role="group" aria-label={t('r4_subject_label', 'Fan')}>
                {RASH_BUILDER_SUBJECTS.map((subj) => (
                  <button
                    key={subj}
                    type="button"
                    disabled={busy}
                    className={`st-chip${subject === subj ? ' is-active' : ''}`}
                    onClick={() => handleSubjectChange(subj)}
                  >
                    {t(`studio_subject_${subj}`, subj)}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
              <label className="studio-field">
                <span>{t('title', 'Sarlavha')}</span>
                <input
                  value={manifest.title}
                  onChange={(e) => pushManifest((m) => ({ ...m, title: e.target.value }))}
                  style={{ width: '100%' }}
                />
              </label>
              <label className="studio-field">
                <span>{t('rash_mode_label', 'Rejim')}</span>
                <select
                  value={manifest.mode}
                  onChange={(e) => {
                    const nextMode = e.target.value as RashMode;
                    pushManifest((m) => ({ ...m, mode: nextMode }));
                    setTemplateHasEssay(subject === 'uzbek' && nextMode === 'full');
                  }}
                  style={{ width: '100%' }}
                >
                  <option value="practice">{t('rash_mode_practice', 'RASH Mashq')}</option>
                  <option value="full">{t('rash_mode_full', 'To‘liq RASH Sinov')}</option>
                </select>
              </label>
              <label className="studio-field">
                <span>{t('rash_duration_min', 'Davomiyligi (daqiqa)')}</span>
                <input
                  type="number"
                  min={10}
                  max={360}
                  value={manifest.time_limit_minutes}
                  onChange={(e) => pushManifest((m) => ({ ...m, time_limit_minutes: Number(e.target.value) || 150 }))}
                  style={{ width: '100%' }}
                />
              </label>
            </div>

            <div>
              <strong style={{ display: 'block', marginBottom: 8, fontSize: '0.95rem' }}>
                {t('r4_templates_heading', 'Tayyor shablonlar (1 bosishda yuklash)')}
              </strong>
              <div className="r4-template-grid">
                {templatePresets.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    disabled={busy}
                    className={`r4-template-card${selectedTemplateId === tpl.id ? ' is-selected' : ''}`}
                    onClick={() => void applyTemplatePreset(tpl)}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                      <strong>{t(tpl.titleKey)}</strong>
                      <span className="st-pill st-pill--indigo">{tpl.badgeText}</span>
                    </div>
                    <span className="muted small">{t(tpl.descKey)}</span>
                  </button>
                ))}
              </div>
            </div>
          </section>

          {/* Collapsed Technical Controls Drawer */}
          <section className="st-card" style={{ padding: 14 }}>
            <button
              type="button"
              className="r4-accordion-btn"
              aria-expanded={advancedOpen}
              onClick={() => setAdvancedOpen((v) => !v)}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 700 }}>
                <SlidersHorizontal size={16} aria-hidden="true" />
                {t('r4_advanced_toggle', 'Qo‘shimcha sozlamalar (Versiya, JSON, Tarix)')}
              </span>
              {advancedOpen ? <ChevronDown size={18} aria-hidden="true" /> : <ChevronRight size={18} aria-hidden="true" />}
            </button>

            {advancedOpen && (
              <div style={{ marginTop: 14, display: 'grid', gap: 14 }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 12 }}>
                  <label className="studio-field">
                    <span>{t('rash_revision_label', 'Versiya')}</span>
                    <input
                      value={manifest.revision}
                      onChange={(e) => pushManifest((m) => ({ ...m, revision: e.target.value }))}
                      style={{ width: '100%' }}
                    />
                  </label>
                  <label className="studio-field">
                    <span>Identifikator</span>
                    <input
                      value={manifest.identifier}
                      onChange={(e) => pushManifest((m) => ({ ...m, identifier: e.target.value }))}
                      style={{ width: '100%' }}
                    />
                  </label>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={handleExportJson} disabled={!manifest}>
                    ⬇ JSON
                  </button>
                  {testId && engine === 'rash44' && (
                    <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={busy} onClick={() => void saveCurrent(true)}>
                      {t('rash_branch_revision', 'Yangi versiya sifatida saqlash')}
                    </button>
                  )}
                </div>

                <div>
                  <h3 style={{ margin: '0 0 8px', fontSize: '0.95rem' }}>
                    {t('rash_revisions_title', 'Imtihon versiyalari tarixi')} ({revisions.length})
                  </h3>
                  {revisions.length === 0 ? (
                    <p className="muted small" style={{ margin: 0 }}>
                      {t('rash_revisions_empty', 'Versiya tarixi imtihon saqlangandan keyin ko‘rinadi.')}
                    </p>
                  ) : (
                    <div className="table-wrap">
                      <table className="data">
                        <thead>
                          <tr>
                            <th>{t('rash_revision_label', 'Versiya')}</th>
                            <th>{t('status', 'Holat')}</th>
                            <th>{t('attempts', 'Urinishlar')}</th>
                            <th>{t('actions', 'Amal')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {revisions.map((rev) => (
                            <tr key={rev.package_id}>
                              <td><strong>{rev.revision}</strong> {rev.is_current && '★'}</td>
                              <td>{rev.status}</td>
                              <td>{rev.attempts_count}</td>
                              <td>
                                <Link className="btn sm secondary" to={`/teacher/rash-builder/${rev.test_id}`}>
                                  {t('open', 'Ochish')}
                                </Link>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {imports.length > 0 && (
                  <div>
                    <h3 style={{ margin: '0 0 8px', fontSize: '0.95rem' }}>
                      {t('rash_import_history_title', 'Import tarixi va xavfsiz bekor qilish')}
                    </h3>
                    <div className="table-wrap">
                      <table className="data">
                        <thead>
                          <tr>
                            <th>#</th>
                            <th>{t('file', 'Fayl')}</th>
                            <th>{t('rash_mode_label', 'Rejim')}</th>
                            <th>{t('status', 'Holat')}</th>
                            <th>{t('actions', 'Amallar')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {imports.slice(0, 10).map((rec) => (
                            <tr key={rec.id}>
                              <td>{rec.id}</td>
                              <td>{rec.filename} ({rec.source_format})</td>
                              <td>{rec.mode}</td>
                              <td>{rec.status}</td>
                              <td>
                                {rec.status === 'imported' && (
                                  <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRollback(rec.id)}>
                                    {t('rash_rollback_btn', 'Bekor qilish')}
                                  </button>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => setStep(2)}>
              {t('r4_next_step', 'Keyingi qadam')}: {t('r4_step2_title', '2. Savollar')} →
            </button>
          </div>
        </div>
      )}

      {/* STEP 2 — Questions (Fast Paster + File Import + Manual Constructor) */}
      {step === 2 && manifest && (
        <div style={{ display: 'grid', gap: 16 }}>
          {/* Primary Input Mode Bar */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <div className="st-chip-row" role="tablist" aria-label={t('r4_step2_title', 'Savollar kiritish rejimi')}>
              <button
                type="button"
                role="tab"
                aria-selected={inputMode === 'fast_paste'}
                className={`st-chip${inputMode === 'fast_paste' ? ' is-active' : ''}`}
                onClick={() => setInputMode('fast_paste')}
              >
                <ClipboardPaste size={15} aria-hidden="true" /> {t('r4_input_mode_fast_paste', 'Tezkor joylash')}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={inputMode === 'file_import'}
                className={`st-chip${inputMode === 'file_import' ? ' is-active' : ''}`}
                onClick={() => setInputMode('file_import')}
              >
                <Upload size={15} aria-hidden="true" /> {t('r4_input_mode_import', 'Fayl Import (PDF/DOCX/Rasm)')}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={inputMode === 'manual'}
                className={`st-chip${inputMode === 'manual' ? ' is-active' : ''}`}
                onClick={() => setInputMode('manual')}
              >
                <Sparkles size={15} aria-hidden="true" /> {t('r4_input_mode_manual', 'Qo‘lda tahrirlash')} ({manifest.questions.length})
              </button>
            </div>
            <div>
              <input
                ref={jsonManifestInputRef}
                type="file"
                accept=".json,application/json"
                hidden
                onChange={(e) => {
                  void handleQuickJsonManifestUpload(e.target.files?.[0] ?? null);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                disabled={busy}
                onClick={() => jsonManifestInputRef.current?.click()}
              >
                <Upload size={14} aria-hidden="true" /> {t('r4_import_json_btn', 'JSON manifest yuklash (.json)')}
              </button>
            </div>
          </div>

          {inputMode === 'fast_paste' && (
            <FastPasterWorkbench
              subject={subject}
              title={manifest.title}
              timeLimitMinutes={manifest.time_limit_minutes}
              assessmentCategory={manifest.mode === 'full' ? 'full_mock' : 'topic_test'}
              rashMode={engine === 'rash44' && subject === 'uzbek'}
              rawText={fpRawText}
              onRawTextChange={setFpRawText}
              answerKeyText={fpKeyText}
              onAnswerKeyTextChange={setFpKeyText}
              onRashManifestImport={applyImportedRashManifest}
              onConverterHandoff={(res) => {
                navigate(`/teacher/rash-builder/${res.test_id}`);
              }}
              renderActions={({ blocks, hasConflicts }) => (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                    disabled={busy || blocks.length === 0 || hasConflicts}
                    onClick={() => handleApplyFastPaste(blocks)}
                  >
                    <Sparkles size={14} aria-hidden="true" /> {t('r4_apply_to_builder', 'Savollarga qo‘llash')}
                  </button>
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                    onClick={() => setInputMode('manual')}
                  >
                    {t('r4_input_mode_manual', 'Qo‘lda tahrirlash')} →
                  </button>
                </div>
              )}
            />
          )}

          {inputMode === 'file_import' && (
            <div style={{ display: 'grid', gap: 16 }}>
              <section className="st-card" style={{ padding: 16 }}>
                <h2 style={{ marginTop: 0 }}>{t('rash_universal_import_title', 'Universal RASH Import (PDF, DOCX, JSON, TXT + Alohida kalit)')}</h2>
                <p className="muted small" style={{ marginBottom: 12 }}>
                  {t('rash_universal_import_hint', 'Yuklangan fayl avval qoralama ko‘rinishida tahlil qilinadi, tahrirlanadi va dry-run orqali tekshiriladi.')}
                </p>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
                  <label className="studio-field">
                    <span>{t('rash_import_source_file', 'Asosiy fayl (.json, .pdf, .docx, .txt, .png, .jpg)')}</span>
                    <input type="file" accept=".json,.pdf,.docx,.txt,.png,.jpg,.jpeg,.webp" onChange={(e) => setImportFile(e.target.files?.[0] ?? null)} />
                  </label>
                  <label className="studio-field">
                    <span>{t('rash_import_key_file', 'Alohida javob kaliti (ixtiyoriy: .txt, .csv, .json)')}</span>
                    <input type="file" accept=".txt,.csv,.tsv,.json" onChange={(e) => setKeyFile(e.target.files?.[0] ?? null)} />
                  </label>
                  <label className="studio-field">
                    <span>{t('rash_mode_label', 'Rejim')}</span>
                    <select value={importMode} onChange={(e) => setImportMode(e.target.value as RashMode)}>
                      <option value="practice">{t('rash_mode_practice', 'RASH Mashq')}</option>
                      <option value="full">{t('rash_mode_full', 'To‘liq RASH Sinov')}</option>
                    </select>
                  </label>
                </div>
                <label className="studio-field" style={{ display: 'block', marginTop: 12 }}>
                  <span>{t('rash_import_paste_text', 'Yoki savollar matnini kiriting')}</span>
                  <textarea rows={4} value={importText} onChange={(e) => setImportText(e.target.value)} style={{ width: '100%' }} />
                </label>
                <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                  {importParsing && (
                    <p className="studio-alert" role="status" aria-live="polite">
                      {t('rash_import_parsing', 'PDF / OCR tahlil qilinmoqda...')}
                    </p>
                  )}
                  {importFile?.name.toLowerCase().endsWith('.json') && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                      disabled={busy}
                      onClick={() => void handleQuickJsonManifestUpload(importFile)}
                    >
                      <Sparkles size={14} aria-hidden="true" /> {t('r4_apply_to_builder', 'Savollarga qo‘llash')} (JSON)
                    </button>
                  )}
                  <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy} onClick={() => void handleImportPreview()}>
                    {t('rash_import_preview_btn', 'Tahlil va ko‘rib chiqish')}
                  </button>
                  {importPreview && (
                    <>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                        disabled={busy}
                        onClick={() => applyImportedRashManifest(importPreview.manifest)}
                      >
                        <Sparkles size={14} aria-hidden="true" /> {t('r4_apply_to_builder', 'Savollarga qo‘llash')}
                      </button>
                      <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={busy} onClick={() => void handleImportCommit(true)}>
                        {t('rash_import_dry_run', 'Dry-run tekshiruv')}
                      </button>
                      <button type="button" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm" disabled={busy} onClick={() => void handleImportCommit(false)}>
                        {t('rash_import_apply_draft', 'Qoralama sifatida import qilish')}
                      </button>
                    </>
                  )}
                </div>
              </section>

              {importPreview && (
                <section className="st-card" style={{ padding: 16 }}>
                  <h3 style={{ marginTop: 0 }}>
                    {t('rash_import_preview_heading', 'Import tahlili')}: {importPreview.source_format} ·{' '}
                      {importPreview.validation.summary.questions} / 44 · {t('rash_key_slots', 'Kalit maydonlari')}: {(importPreview.validation.summary.objective_fields ?? 0)} / 49
                  </h3>
                  {importPreview.ocr_status === 'ocr_extracted' && (
                    <p className="studio-alert" role="status">
                      {t('rash_ocr_extracted_notice', 'OCR tahlili bajarildi')} ({importPreview.ocr_provider || 'OCR'}).{' '}
                      {t('rash_ocr_proofread', 'Nashrdan oldin matn va javob kalitlarini qo‘lda tekshiring.')}
                    </p>
                  )}
                  {importPreview.ocr_required && (
                    <p className="studio-alert is-bad">{t('rash_ocr_notice', 'Skanerlangan PDF aniqlandi: OCR yoki tasdiqlangan JSON manifest kerak.')}</p>
                  )}
                  {importPreview.key_reconciliation && importPreview.key_reconciliation.total_keys_supplied > 0 && (
                    <p className="small" style={{ marginTop: 6 }}>
                      <strong>{t('rash_key_reconciliation', 'Kalit mosligi')}:</strong>{' '}
                      {importPreview.key_reconciliation.matched}/{importPreview.key_reconciliation.total_keys_supplied} ({importPreview.validation.summary.objective_fields} / 49)
                      {importPreview.key_reconciliation.unmatched_keys.length > 0 &&
                        ` · ${t('rash_unmatched_keys', 'Mos kelmagan')}: ${importPreview.key_reconciliation.unmatched_keys.join(', ')}`}
                      {importPreview.key_reconciliation.missing_keys.length > 0 &&
                        ` · ${t('rash_missing_keys', 'Yetishmayotgan')}: ${importPreview.key_reconciliation.missing_keys.slice(0, 10).join(', ')}`}
                    </p>
                  )}
                </section>
              )}
            </div>
          )}

          {inputMode === 'manual' && (
            <div style={{ display: 'grid', gap: 16 }}>
              {/* Collapsible Shared Passages Accordion (collapsed by default, shown only when subject/template uses passages) */}
              {showPassages && manifest.passages.length > 0 && (
                <section className="st-card" style={{ padding: 14 }}>
                  <button
                    type="button"
                    className="r4-accordion-btn"
                    aria-expanded={passagesOpen}
                    onClick={() => setPassagesOpen((v) => !v)}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 700 }}>
                      {passagesOpen ? <ChevronDown size={18} aria-hidden="true" /> : <ChevronRight size={18} aria-hidden="true" />}
                      <span>{t('rash_passages_title', 'Umumiy matnlar (Ilmiy, Badiiy, G‘azal)')}</span>
                      <span className="st-pill">{manifest.passages.length}</span>
                    </span>
                    <span className="muted small">{t('r4_passages_toggle_hint', 'Umumiy matnlarni ochish / yopish')}</span>
                  </button>

                  {passagesOpen && (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12, marginTop: 12 }}>
                      {manifest.passages.map((p, idx) => (
                        <div key={p.identifier} className="st-card" style={{ padding: 12 }}>
                          <input
                            value={p.title}
                            onChange={(e) => pushManifest((m) => ({
                              ...m,
                              passages: m.passages.map((row, i) => (i === idx ? { ...row, title: e.target.value } : row)),
                            }))}
                            style={{ width: '100%', marginBottom: 6, fontWeight: 600 }}
                          />
                          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                            <button
                              type="button"
                              className="btn sm ghost"
                              onClick={() => pushManifest((m) => ({
                                ...m,
                                passages: m.passages.map((row, i) => (i === idx ? { ...row, text: `${row.text}\n[1] ` } : row)),
                              }))}
                            >
                              + [N]
                            </button>
                            <button
                              type="button"
                              className="btn sm ghost"
                              onClick={() => pushManifest((m) => ({
                                ...m,
                                passages: m.passages.map((row, i) => (i === idx ? { ...row, text: `${row.text}\n| Ustun 1 | Ustun 2 |\n| --- | --- |\n| ... | ... |` } : row)),
                              }))}
                            >
                              + {t('rash_insert_table', 'Jadval')}
                            </button>
                          </div>
                          <textarea
                            rows={4}
                            value={p.text}
                            placeholder="[1] Birinchi parcha..."
                            onChange={(e) => pushManifest((m) => ({
                              ...m,
                              passages: m.passages.map((row, i) => (i === idx ? { ...row, text: e.target.value } : row)),
                            }))}
                            style={{ width: '100%' }}
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              )}

              {/* Question Bank Drawer */}
              {showBankDrawer && (
                <section className="st-card" style={{ padding: 14, borderLeft: '4px solid var(--st-indigo)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                    <strong>{t('rash_question_bank_title', 'Savollar Banki')} → #{selectedQ}</strong>
                    <button type="button" className="btn sm ghost" onClick={() => setShowBankDrawer(false)}>
                      × {t('close', 'Yopish')}
                    </button>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                    <input
                      value={bankQuery}
                      onChange={(e) => setBankQuery(e.target.value)}
                      placeholder={t('rash_bank_search_ph', 'Savol matni bo‘yicha qidirish...')}
                      style={{ flex: 1, minWidth: 200 }}
                    />
                    <select value={bankTopic} onChange={(e) => setBankTopic(e.target.value)}>
                      <option value="">{t('rash_all_topics', 'Barcha mavzular')}</option>
                      {subjectTopics.map((tp) => <option key={tp} value={tp}>{tp}</option>)}
                    </select>
                    <button type="button" className="btn sm primary" disabled={busy} onClick={() => void loadQuestionBank()}>
                      {t('search', 'Qidirish')}
                    </button>
                  </div>
                  {bankItems.length === 0 ? (
                    <p className="muted small">{t('rash_bank_empty', 'Mos savollar topilmadi.')}</p>
                  ) : (
                    <ul style={{ display: 'grid', gap: 8, listStyle: 'none', padding: 0, maxHeight: 240, overflowY: 'auto' }}>
                      {bankItems.map((bi) => (
                        <li
                          key={bi.id}
                          style={{
                            border: '1px solid var(--st-border-subtle)',
                            borderRadius: 8,
                            padding: 8,
                            display: 'flex',
                            justifyContent: 'space-between',
                            gap: 8,
                            alignItems: 'center',
                          }}
                        >
                          <div className="small">
                            <strong>#{bi.rash_label}</strong> ({bi.kind} · {bi.topic || '—'}) — {bi.text.slice(0, 120)}
                            <div className="muted">{bi.test_title}</div>
                          </div>
                          <button type="button" className="btn sm secondary" onClick={() => insertFromBank(bi)}>
                            + #{selectedQ}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              )}

              {/* Upgraded Question Palette + Active Question Editor */}
              <section className="st-card" style={{ padding: 16 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                    <h2 style={{ margin: 0 }}>{t('rash_questions_palette', 'Savollar palitrasi')}</h2>
                    <span className="st-pill st-pill--emerald"><span className="r4-dot r4-dot--ready" /> {t('r4_palette_ready', 'Tayyor')}</span>
                    <span className="st-pill st-pill--amber"><span className="r4-dot r4-dot--issue" /> {t('r4_palette_issue', 'Kalit/matn yetishmaydi')}</span>
                    <span className="st-pill"><span className="r4-dot r4-dot--empty" /> {t('r4_palette_empty', 'Bo‘sh')}</span>
                  </div>

                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                      onClick={handleJumpNextIncomplete}
                    >
                      {t('r4_jump_next_incomplete', 'Keyingi tugallanmagan savolga o‘tish')} →
                    </button>
                    {engine === 'rash44' && (
                      <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={busy} onClick={() => void loadQuestionBank()}>
                        📚 {t('rash_question_bank_btn', 'Savollar banki')}
                      </button>
                    )}
                    {engine === 'studio' && (
                      <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={addQuestionSlot}>
                        <Plus size={14} aria-hidden="true" /> {t('r4_add_question', '+ Savol qo‘shish')}
                      </button>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginBottom: 16 }}>
                  {manifest.questions.map((q) => {
                    const qStatus = classifyRashQuestionStatus(q);
                    return (
                      <button
                        key={q.number}
                        type="button"
                        draggable
                        onDragStart={() => setDragQNum(q.number)}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={() => {
                          if (dragQNum !== null) {
                            swapQuestions(dragQNum, q.number);
                            setDragQNum(null);
                          }
                        }}
                        className={`r4-palette-btn${selectedQ === q.number ? ' is-selected' : ''}`}
                        onClick={() => setSelectedQ(q.number)}
                      >
                        <span className={`r4-dot r4-dot--${qStatus}`} aria-hidden="true" />
                        <span>{q.number}{q.number >= 40 && q.subparts?.length ? 'ab' : ''}</span>
                      </button>
                    );
                  })}
                </div>

                {currentQuestion && (
                  <div
                    ref={activeQuestionRef}
                    className={highlightedQ === currentQuestion.number ? 'st-card is-highlighted' : 'st-card'}
                    style={{ padding: 16, display: 'grid', gap: 12 }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                      <strong className="st-font-mono">#{currentQuestion.number}</strong>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn sm secondary"
                          disabled={currentQuestion.number <= 1}
                          onClick={() => swapQuestions(currentQuestion.number, currentQuestion.number - 1)}
                        >
                          ↑ {t('rash_move_up', 'Oldinga')}
                        </button>
                        <button
                          type="button"
                          className="btn sm secondary"
                          disabled={currentQuestion.number >= manifest.questions.length}
                          onClick={() => swapQuestions(currentQuestion.number, currentQuestion.number + 1)}
                        >
                          ↓ {t('rash_move_down', 'Keyinga')}
                        </button>
                        <button type="button" className="btn sm secondary" onClick={duplicateCurrentQuestion}>
                          ⧉ {t('rash_duplicate_q', 'Nusxalash')}
                        </button>
                        {engine === 'studio' && manifest.questions.length > 1 && (
                          <button
                            type="button"
                            className="btn sm is-danger"
                            onClick={() => removeQuestionSlot(currentQuestion.number)}
                            title={t('r4_delete_question', 'Savolni o‘chirish')}
                          >
                            <Trash2 size={14} aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
                      <label className="studio-field">
                        <span>{t('rash_topic_label', 'Mavzu')}</span>
                        <select
                          value={currentQuestion.topic}
                          onChange={(e) => updateQuestion(currentQuestion.number, { topic: e.target.value })}
                          style={{ width: '100%' }}
                        >
                          {subjectTopics.map((tp) => <option key={tp} value={tp}>{tp}</option>)}
                        </select>
                      </label>
                      {showPassages && manifest.passages.length > 0 && (
                        <>
                          <label className="studio-field">
                            <span>{t('rash_passage_link', 'Bog‘langan matn')}</span>
                            <select
                              value={currentQuestion.passage || ''}
                              onChange={(e) => updateQuestion(currentQuestion.number, { passage: e.target.value || undefined })}
                              style={{ width: '100%' }}
                            >
                              <option value="">—</option>
                              {manifest.passages.map((p) => <option key={p.identifier} value={p.identifier}>{p.title}</option>)}
                            </select>
                          </label>
                          <label className="studio-field">
                            <span>{t('rash_fragment_ref', 'Parcha raqami [N]')}</span>
                            <input
                              value={currentQuestion.fragment || ''}
                              placeholder="1"
                              onChange={(e) => updateQuestion(currentQuestion.number, { fragment: e.target.value.trim() || undefined })}
                              style={{ width: '100%' }}
                            />
                          </label>
                        </>
                      )}
                    </div>

                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('**muhim so‘z**')}>B</button>
                      <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('_kursiv_')}>I</button>
                      {subject === 'uzbek' && (
                        <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('> Sheʼriy bayt misrasi\n> Ikkinchi misra')}>
                          {t('rash_insert_poetry', 'Bayt / Sheʼr')}
                        </button>
                      )}
                      <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('| Ustun A | Ustun B |\n| --- | --- |\n| 1 | ... |')}>
                        {t('rash_insert_table', 'Jadval')}
                      </button>
                    </div>

                    <label className="studio-field">
                      <span>#{currentQuestion.number} {t('question_text', 'Savol matni')}</span>
                      <textarea
                        rows={3}
                        value={currentQuestion.text}
                        onChange={(e) => updateQuestion(currentQuestion.number, { text: e.target.value })}
                        style={{ width: '100%' }}
                      />
                    </label>

                    {currentQuestion.options.length > 0 && (
                      <div style={{ display: 'grid', gap: 6 }}>
                        <strong>{t('rash_options_and_key', 'Variantlar va to‘g‘ri kalit')}</strong>
                        {currentQuestion.options.map((opt, idx) => {
                          const letter = 'ABCDEF'[idx];
                          const isKey = currentQuestion.answers[0]?.[0]?.toUpperCase() === letter;
                          return (
                            <div key={letter} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                              <button
                                type="button"
                                className={`btn sm ${isKey ? 'primary' : 'secondary'}`}
                                onClick={() => updateQuestion(currentQuestion.number, { answers: [[letter]] })}
                              >
                                {letter}
                              </button>
                              <input
                                value={opt}
                                onChange={(e) => {
                                  const nextOpts = currentQuestion.options.map((o, i) => (i === idx ? e.target.value : o));
                                  updateQuestion(currentQuestion.number, { options: nextOpts });
                                }}
                                style={{ flex: 1 }}
                              />
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {currentQuestion.options.length === 0 && !currentQuestion.subparts?.length && currentQuestion.number < 40 && (
                      <label className="studio-field">
                        <span>{t('rash_short_key_alts', 'Qisqa javob kalitlari (muqobillarni | bilan ajrating)')}</span>
                        <input
                          value={(currentQuestion.answers[0] || []).join(' | ')}
                          onChange={(e) => updateQuestion(currentQuestion.number, {
                            answers: [e.target.value.split('|').map((s) => s.trim()).filter(Boolean)],
                          })}
                          style={{ width: '100%' }}
                        />
                      </label>
                    )}

                    {(currentQuestion.number >= 40 || Boolean(currentQuestion.subparts?.length)) && (
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 }}>
                        {[0, 1].map((subIdx) => {
                          const letter = subIdx === 0 ? 'a' : 'b';
                          return (
                            <div key={letter} className="st-card" style={{ padding: 12 }}>
                              <label className="studio-field">
                                <span>{currentQuestion.number}{letter}) {t('rash_subpart_prompt', 'Kichik topshiriq')}</span>
                                <input
                                  value={currentQuestion.subparts?.[subIdx] || ''}
                                  onChange={(e) => {
                                    const subs = [...(currentQuestion.subparts || ['', ''])];
                                    subs[subIdx] = e.target.value;
                                    updateQuestion(currentQuestion.number, { subparts: subs });
                                  }}
                                  style={{ width: '100%', marginBottom: 8 }}
                                />
                              </label>
                              <label className="studio-field">
                                <span>{currentQuestion.number}{letter} {t('rash_short_key_alts', 'Javob kalitlari (| bilan)')}</span>
                                <input
                                  value={(currentQuestion.answers[subIdx] || []).join(' | ')}
                                  onChange={(e) => {
                                    const ans = [...currentQuestion.answers];
                                    while (ans.length < 2) ans.push([]);
                                    ans[subIdx] = e.target.value.split('|').map((s) => s.trim()).filter(Boolean);
                                    updateQuestion(currentQuestion.number, { answers: ans });
                                  }}
                                  style={{ width: '100%' }}
                                />
                              </label>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    <label className="studio-field">
                      <span>{t('explanation', 'Izoh / tushuntirish')}</span>
                      <textarea
                        rows={2}
                        value={currentQuestion.explanation || ''}
                        onChange={(e) => updateQuestion(currentQuestion.number, { explanation: e.target.value })}
                        style={{ width: '100%' }}
                      />
                    </label>
                  </div>
                )}
              </section>

              {/* Essay Topic — shown ONLY when subject/template includes an essay */}
              {showEssay && (
                <section className="st-card" style={{ padding: 16 }}>
                  <h2 style={{ marginBottom: 8 }}>{t('rash_essay_topic_section', 'Esse mavzusi (24 ballik mezon)')}</h2>
                  <label className="studio-field" style={{ display: 'block', marginBottom: 8 }}>
                    <span>{t('rash_builder_essay_title', 'Esse sarlavhasi')}</span>
                    <input
                      value={manifest.essay_title}
                      onChange={(e) => pushManifest((m) => ({ ...m, essay_title: e.target.value }))}
                      style={{ width: '100%' }}
                    />
                  </label>
                  <label className="studio-field" style={{ display: 'block' }}>
                    <span>{t('rash_essay_prompt', 'Esse topshiriq matni')}</span>
                    <textarea
                      rows={4}
                      value={manifest.essay_prompt}
                      onChange={(e) => pushManifest((m) => ({ ...m, essay_prompt: e.target.value }))}
                      style={{ width: '100%' }}
                    />
                  </label>
                </section>
              )}
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={() => setStep(1)}>
              ← {t('r4_prev_step', 'Oldingi qadam')}
            </button>
            <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => setStep(3)}>
              {t('r4_next_step', 'Keyingi qadam')}: {t('r4_step3_title', '3. Tekshirish va tayinlash')} →
            </button>
          </div>
        </div>
      )}

      {/* STEP 3 — Validate, Save & Assign */}
      {step === 3 && manifest && readiness && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="st-card" style={{ padding: 18, display: 'grid', gap: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <div>
                <h2 style={{ margin: 0 }}>{t('r4_readiness_title', 'Tayyorlik tekshiruvi')}</h2>
                <p className="muted small" style={{ margin: '4px 0 0' }}>
                  {manifest.title} · {t(`studio_subject_${subject}`, subject)} · {manifest.time_limit_minutes} min
                </p>
              </div>
              <span className={`st-pill ${readiness.readyToPublish ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                {t('r4_readiness_ratio', 'Tayyor: {ready} / {total}')
                  .replace('{ready}', String(readiness.readyCount))
                  .replace('{total}', String(readiness.total))}
              </span>
            </div>

            {readiness.missingItems.length === 0 ? (
              <div className="studio-alert is-ok" role="status">
                {t('r4_all_questions_ready', 'Barcha savollar tayyor!')}
              </div>
            ) : (
              <div>
                <strong className="small" style={{ display: 'block', marginBottom: 8 }}>
                  {t('r4_missing_list_title', 'To‘ldirilishi kerak bo‘lgan savollar')} ({readiness.missingItems.length})
                </strong>
                <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 6, maxHeight: 260, overflowY: 'auto' }}>
                  {readiness.missingItems.slice(0, 20).map((item) => (
                    <li
                      key={item.number}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 8,
                        padding: '8px 12px',
                        borderRadius: 10,
                        border: '1px solid var(--st-border-subtle)',
                        background: 'var(--st-bg-elevated)',
                      }}
                    >
                      <span className="small">
                        <strong className="st-font-mono">#{item.number}</strong> — {t(`r4_reason_${item.reason}`)}
                      </span>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                        onClick={() => jumpToQuestionInStep2(item.number)}
                      >
                        {t('r4_jump_to_fix', 'Tuzatish')} →
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {inspector && inspector.items.length > 0 && (
              <div className="studio-alert is-warn" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
                <strong>
                  {t('rash_inspector_title', 'Imtihon Validatsiya Inspektori')}: {inspector.blocking_count} · {inspector.warning_count}
                </strong>
                <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  {inspector.items.slice(0, 10).map((it, i) => (
                    <li key={i}>
                      <span>{it.message}</span>
                      {it.question_number && (
                        <>
                          {' '}
                          <button type="button" className="btn sm ghost" onClick={() => jumpToQuestionInStep2(it.question_number!)}>
                            → #{it.question_number}
                          </button>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {validation && (validation.blocking_errors.length > 0 || validation.editorial_issues.length > 0) && (
              <div className="studio-alert is-bad" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 4 }}>
                <strong>{t('rash_validation_issues', 'Nashrdan oldingi tekshiruv natijalari')}</strong>
                <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  {validation.blocking_errors.map((b, i) => <li key={`b-${i}`}>{b}</li>)}
                  {validation.editorial_issues.slice(0, 8).map((ed, i) => <li key={`e-${i}`}>{ed}</li>)}
                </ul>
              </div>
            )}

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', paddingTop: 6 }}>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" disabled={busy} onClick={() => void handleInspect()}>
                ✓ {t('rash_inspect_btn', 'Tekshirish')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--indigo" onClick={() => setShowPreviewModal(true)}>
                <Eye size={16} aria-hidden="true" /> {t('rash_preview_btn', 'Ko‘rib chiqish')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" disabled={busy} onClick={() => void saveCurrent(false)}>
                <Save size={16} aria-hidden="true" /> {t('save_changes', 'Saqlash')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--emerald" disabled={busy} onClick={() => void handlePublish()}>
                <Send size={16} aria-hidden="true" /> {t('publish', 'Nashr qilish')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--amber" disabled={busy} onClick={() => void openAssignDialog()}>
                <Share2 size={16} aria-hidden="true" /> {t('r4_assign_to_group', 'Guruhga tayinlash')}
              </button>
            </div>
          </section>

          <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
            <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={() => setStep(2)}>
              ← {t('r4_prev_step', 'Oldingi qadam')}: {t('r4_step2_title', '2. Savollar')}
            </button>
          </div>
        </div>
      )}

      {/* Live Student Preview Modal (uses server LivePreviewModal when saved & clean, or zero-leak local blocks preview) */}
      <LivePreviewModal
        open={showPreviewModal}
        testId={testId}
        dirty={!testId || past.length > 0}
        title={manifest?.title || ''}
        blocks={previewBlocks}
        onClose={() => setShowPreviewModal(false)}
      />

      {assignFor && (
        <AssignDialog
          testId={assignFor.id}
          testTitle={assignFor.title}
          links={assignFor.links}
          assignments={assignFor.assignments}
          rash={assignFor.rash}
          onClose={() => setAssignFor(null)}
        />
      )}
    </div>
  );
}
