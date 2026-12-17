import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardPaste,
  Download,
  Eye,
  FileSpreadsheet,
  FlaskConical,
  KeyRound,
  Layers,
  Link2,
  Redo2,
  Save,
  Send,
  Share2,
  Sparkles,
  Undo2,
  Upload,
} from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { apiErrorBody } from '../lib/api';
import { buildDiagnosticJumpTarget } from '../lib/fastPaster';
import BlockCard from '../components/studio/BlockCard';
import AnswerMatrix from '../components/studio/AnswerMatrix';
import FastPasterWorkbench from '../components/studio/FastPasterWorkbench';
import LivePreviewModal from '../components/studio/LivePreviewModal';
import StudentPreview from '../components/studio/StudentPreview';
import AssignDialog from '../components/studio/AssignDialog';
import QuestionBank from '../components/studio/QuestionBank';
import ProfileCheck from '../components/studio/ProfileCheck';
import {
  ASSESSMENT_CATEGORIES,
  BLOCK_TYPES,
  STUDIO_AUDIENCES,
  STUDIO_SUBJECTS,
  SUBJECT_TEMPLATES,
  StudioApi,
  TOPICS_BY_SUBJECT,
  blankMcqBlock,
  blocksFromBank,
  blocksFromTemplate,
  emptyBlock,
  nextNumber,
  withKeys,
  type AssessmentCategory,
  type BlockType,
  type FileImportResult,
  type ParseResult,
  type SectionCode,
  type StudioAudience,
  type StudioBlock,
  type StudioDetail,
  type StudioDraftRevision,
  type StudioIssue,
  type StudioTemplateDefinition,
  type ValidationDiagnostics,
} from '../lib/studio';

type Tab = 'blocks' | 'paste' | 'import' | 'key';

interface Meta {
  title: string;
  subject: string;
  assessment_category: AssessmentCategory;
  time_limit_minutes: number;
  enable_rash: boolean;
  available_from?: string | null;
  available_until?: string | null;
  description?: string;
  audience: StudioAudience;
}

const errText = (e: unknown, t: (k: string, fallback?: string) => string) => {
  const fallback = e instanceof Error ? e.message : t('err_retry_js');
  const code = (e as { code?: string })?.code;
  return code ? t(`studio_err_${code}`, fallback) : fallback;
};

/**
 * Smart Builder 3.0:
 * All-5-subject template picker, Split-Screen Fast Paster, Ctrl+V clipboard images,
 * 1-click Shared Passage Linker, bulk edit, reorder, duplicate, Validation Inspector
 * with 1-click jump, and zero-leak Live Student Preview Modal.
 */
export default function TeacherStudioEditor() {
  const { id } = useParams<{ id: string }>();
  return <TeacherStudioEditorBody key={id ?? 'new'} id={id} />;
}

function TeacherStudioEditorBody({ id }: { id?: string }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useLang();
  const justPublished = Boolean(id && location.state?.studioPublished);

  const [wizardStep, setWizardStep] = useState<1 | 2 | 3>(justPublished ? 3 : id ? 2 : 1);
  const [meta, setMeta] = useState<Meta>({
    title: '',
    subject: 'uzbek',
    assessment_category: 'classroom_quiz',
    time_limit_minutes: 30,
    enable_rash: false,
    available_from: null,
    available_until: null,
    description: '',
    audience: 'GROUP_ONLY',
  });
  const [blocks, setBlocks] = useState<StudioBlock[]>([]);
  const [detail, setDetail] = useState<StudioDetail | null>(null);
  const [issues, setIssues] = useState<StudioIssue[]>([]);
  const [diagnostics, setDiagnostics] = useState<ValidationDiagnostics | null>(null);
  const [tab, setTab] = useState<Tab>(id ? 'blocks' : 'paste');
  const [bankOpen, setBankOpen] = useState(false);
  const [livePreviewModalOpen, setLivePreviewModalOpen] = useState(false);
  const [paste, setPaste] = useState('');
  const [answerKeyText, setAnswerKeyText] = useState('');
  const [pasteSection, setPasteSection] = useState<SectionCode>('GENERAL');
  const [parseInfo] = useState<ParseResult['warnings'] | null>(null);
  const [fileImportPreview, setFileImportPreview] = useState<FileImportResult | null>(null);
  const [fileImportError, setFileImportError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(id));
  const [busy, setBusy] = useState<'save' | 'publish' | 'parse' | 'import' | 'restore' | 'chem' | 'passage' | 'bulk' | null>(null);
  const [draftHistory, setDraftHistory] = useState<StudioDraftRevision[]>();
  const [historyLoading, setHistoryLoading] = useState(false);
  const [revisionToRestore, setRevisionToRestore] = useState<StudioDraftRevision>();
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(justPublished ? t('studio_published') : null);
  const [dirty, setDirty] = useState(false);
  const [assignOpen, setAssignOpen] = useState(justPublished);
  const [pane, setPane] = useState<'edit' | 'preview'>('edit');
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [highlightedCardId, setHighlightedCardId] = useState<string | null>(null);
  const highlightTimer = useRef<number | null>(null);
  const blockTarget = useRef<number | undefined>(undefined);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const jsonInputRef = useRef<HTMLInputElement>(null);
  const validateTimer = useRef<number | null>(null);
  const [undoStack, setUndoStack] = useState<StudioBlock[][]>([]);
  const [redoStack, setRedoStack] = useState<StudioBlock[][]>([]);

  // Phase 2B Subject Templates & Topic Registry
  const [serverTemplates, setServerTemplates] = useState<StudioTemplateDefinition[]>([]);
  const [serverTopics, setServerTopics] = useState<string[] | null>(null);

  // Phase 2B Shared Passage Linker State
  const [passageLinkerOpen, setPassageLinkerOpen] = useState(false);
  const [passageFrom, setPassageFrom] = useState(1);
  const [passageTo, setPassageTo] = useState(5);
  const [passageTitle, setPassageTitle] = useState('');
  const [passageBody, setPassageBody] = useState('');
  const [passageSection, setPassageSection] = useState<SectionCode>('READING');

  // Phase 2B Test-wide Bulk Edit Selection State
  const [selectedNumbers, setSelectedNumbers] = useState<Set<number>>(new Set());
  const [bulkPoints, setBulkPoints] = useState('');
  const [bulkTopic, setBulkTopic] = useState('');
  const [bulkSection, setBulkSection] = useState<SectionCode | ''>('');
  const [bulkExplanation, setBulkExplanation] = useState('');

  const draftKey = `studio_draft_${id ?? 'new'}`;
  const [recoverableDraft, setRecoverableDraft] = useState<{
    meta?: Meta;
    blocks?: StudioBlock[];
    wizardStep?: 1 | 2 | 3;
    tab?: Tab;
    paste?: string;
    timestamp: number;
  } | null>(() => {
    try {
      const raw = localStorage.getItem(draftKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (parsed && (parsed.blocks?.length > 0 || parsed.meta?.title?.trim() || parsed.paste?.trim())) {
        if (Date.now() - (parsed.timestamp || 0) < 7 * 86400 * 1000) {
          return parsed;
        }
      }
    } catch {
      /* ignore storage failure */
    }
    return null;
  });

  // Load Subject Templates & Topics from Phase 2B GET /api/v1/teacher/studio/templates/?subject=...
  useEffect(() => {
    let active = true;
    StudioApi.templates(meta.subject)
      .then((res) => {
        if (!active) return;
        setServerTemplates(res.templates ?? []);
        setServerTopics(res.topics ?? null);
      })
      .catch(() => {
        if (active) {
          setServerTemplates([]);
          setServerTopics(null);
        }
      });
    return () => {
      active = false;
    };
  }, [meta.subject]);

  // Auto-save local draft
  useEffect(() => {
    if (!dirty) return;
    const timer = window.setTimeout(() => {
      try {
        localStorage.setItem(
          draftKey,
          JSON.stringify({ meta, blocks, wizardStep, tab, paste, timestamp: Date.now() }),
        );
      } catch {
        /* storage full */
      }
    }, 800);
    return () => window.clearTimeout(timer);
  }, [dirty, meta, blocks, wizardStep, tab, paste, draftKey]);

  const restoreDraft = () => {
    if (!recoverableDraft) return;
    if (recoverableDraft.meta) setMeta(recoverableDraft.meta);
    if (recoverableDraft.blocks) setBlocks(withKeys(recoverableDraft.blocks));
    if (recoverableDraft.wizardStep) setWizardStep(recoverableDraft.wizardStep);
    if (recoverableDraft.tab) setTab(recoverableDraft.tab);
    if (recoverableDraft.paste) setPaste(recoverableDraft.paste);
    setDirty(true);
    setNotice(t('studio_draft_restored', 'Qoralama muvaffaqiyatli tiklandi!'));
    setRecoverableDraft(null);
  };

  const discardDraft = () => {
    try {
      localStorage.removeItem(draftKey);
    } catch {
      /* ignore */
    }
    setRecoverableDraft(null);
  };

  const applyDetail = useCallback((d: StudioDetail) => {
    setDetail(d);
    setMeta({
      title: d.test.title,
      subject: d.test.subject,
      assessment_category: d.test.assessment_category ?? 'classroom_quiz',
      time_limit_minutes: d.test.time_limit_minutes,
      enable_rash: Boolean(d.test.enable_rash),
      available_from: d.test.available_from ? d.test.available_from.slice(0, 16) : null,
      available_until: d.test.available_until ? d.test.available_until.slice(0, 16) : null,
      description: d.test.description || '',
      audience: d.test.audience ?? 'GROUP_ONLY',
    });
    setBlocks(withKeys(d.blocks));
    setIssues(d.issues);
    setDiagnostics(d.diagnostics ?? null);
    setDirty(false);
  }, []);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    StudioApi.detail(id)
      .then((d) => {
        if (!cancelled) applyDetail(d);
      })
      .catch((e) => {
        if (!cancelled) setErr(errText(e, t));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id, applyDetail, t]);

  // Live detailed validation via POST /api/v1/teacher/studio/validate/
  useEffect(() => {
    if (!dirty) return;
    if (validateTimer.current) window.clearTimeout(validateTimer.current);
    validateTimer.current = window.setTimeout(() => {
      StudioApi.validateDetailed(blocks, meta.subject)
        .then((r) => {
          setIssues(r.issues);
          setDiagnostics(r.diagnostics);
        })
        .catch(() => {
          /* offline: keep last known diagnostics */
        });
    }, 550);
    return () => {
      if (validateTimer.current) window.clearTimeout(validateTimer.current);
    };
  }, [blocks, dirty, meta.subject]);

  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  const recordId = id ?? detail?.test.id;
  const published = detail?.test.status === 'published';
  const locked = detail ? !detail.test.editable : false;

  const editBlocks = useCallback((next: StudioBlock[]) => {
    setUndoStack((prev) => [...prev.slice(-19), blocks]);
    setRedoStack([]);
    setBlocks(next);
    setDirty(true);
    setNotice(null);
  }, [blocks]);

  const handleUndo = () => {
    if (!undoStack.length || locked) return;
    const prev = undoStack[undoStack.length - 1];
    setRedoStack((r) => [...r, blocks]);
    setUndoStack((u) => u.slice(0, -1));
    setBlocks(prev);
    setDirty(true);
  };

  const handleRedo = () => {
    if (!redoStack.length || locked) return;
    const next = redoStack[redoStack.length - 1];
    setUndoStack((u) => [...u, blocks]);
    setRedoStack((r) => r.slice(0, -1));
    setBlocks(next);
    setDirty(true);
  };

  const handleJsonImport = async (file: File | undefined) => {
    if (!file) return;
    setBusy('import');
    setErr(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      const isTemplate = Boolean(parsed?.isTemplate);
      const imported = await StudioApi.importPackage(parsed, isTemplate);
      setNotice(t('studio_json_imported', 'Schema 1.0 JSON paketi muvaffaqiyatli import qilindi!'));
      navigate(`/teacher/studio/${imported.test.id}/edit`, { replace: true });
    } catch (e) {
      setErr(errText(e, t));
    } finally {
      setBusy(null);
    }
  };

  const handleJsonExport = async (asTemplate: boolean) => {
    if (!detail?.test.id) return;
    try {
      const pkg = await StudioApi.exportPackage(detail.test.id, asTemplate);
      const blob = new Blob([JSON.stringify(pkg, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `grandec_test_${detail.test.id}${asTemplate ? '_template' : ''}.schema1.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setErr(errText(e, t));
    }
  };

  const editMeta = (patch: Partial<Meta>) => {
    setMeta((m) => ({ ...m, ...patch }));
    setDirty(true);
  };

  const addBlock = useCallback(
    (type: BlockType) => {
      setBlocks((prev) => {
        const section = prev.at(-1)?.section ?? (meta.subject === 'english' ? 'READING' : 'GENERAL');
        return [...prev, emptyBlock(type, nextNumber(prev), section)];
      });
      setDirty(true);
      setTab('blocks');
      requestAnimationFrame(() => {
        const cards = document.querySelectorAll('.studio-block');
        cards[cards.length - 1]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    },
    [meta.subject],
  );

  const save = useCallback(
    async (navigateOnCreate = true): Promise<StudioDetail | null> => {
      if (!meta.title.trim()) {
        setErr(t('studio_err_title_required', 'Test nomini kiritish majburiy!'));
        setWizardStep(1);
        return null;
      }
      setBusy('save');
      setErr(null);
      try {
        const payload = {
          ...meta,
          title: meta.title.trim(),
          blocks,
          expected_updated_at: detail?.test.updated_at ?? undefined,
        };
        const d = recordId ? await StudioApi.update(recordId, payload) : await StudioApi.create(payload);
        try {
          localStorage.removeItem(draftKey);
          setRecoverableDraft(null);
        } catch {
          /* ignore */
        }
        applyDetail(d);
        setDraftHistory(undefined);
        setRevisionToRestore(undefined);
        setNotice(t('studio_saved', 'O‘zgarishlar saqlandi!'));
        if (!id && navigateOnCreate) navigate(`/teacher/studio/${d.test.id}/edit`, { replace: true });
        return d;
      } catch (e) {
        setErr(errText(e, t));
        return null;
      } finally {
        setBusy(null);
      }
    },
    [id, recordId, meta, blocks, applyDetail, navigate, t, draftKey, detail],
  );

  async function showDraftHistory() {
    if (!recordId || historyLoading) return;
    setHistoryLoading(true);
    setErr(null);
    try {
      const { revisions } = await StudioApi.draftHistory(recordId);
      setDraftHistory(revisions);
    } catch (e) {
      setErr(errText(e, t));
    } finally {
      setHistoryLoading(false);
    }
  }

  async function restoreSavedRevision() {
    if (!detail?.test.updated_at || !revisionToRestore || busy || dirty || recoverableDraft) return;
    setBusy('restore');
    setErr(null);
    try {
      const d = await StudioApi.restoreDraftRevision(detail.test.id, revisionToRestore.id, detail.test.updated_at);
      applyDetail(d);
      setDraftHistory(undefined);
      setRevisionToRestore(undefined);
      setNotice(t('studio_draft_revision_restored'));
    } catch (e) {
      setErr(errText(e, t));
    } finally {
      setBusy(null);
    }
  }

  const publish = async () => {
    const saved = dirty || !detail ? await save(false) : detail;
    if (!saved) return;
    setBusy('publish');
    setErr(null);
    try {
      const d = await StudioApi.publish(saved.test.id);
      if (!id) {
        navigate(`/teacher/studio/${d.test.id}/edit`, { replace: true, state: { studioPublished: true } });
        return;
      }
      applyDetail(d);
      setNotice(t('studio_published', 'Test muvaffaqiyatli nashr qilindi!'));
      setAssignOpen(true);
    } catch (e) {
      if ((e as { code?: string }).code === 'invalid') {
        const body = apiErrorBody(e);
        if (Array.isArray(body?.issues)) setIssues(body.issues as StudioIssue[]);
        setErr(t('studio_publish_blocked', 'Testda hal qilinmagan xatoliklar mavjud'));
        setWizardStep(3);
      } else {
        setErr(errText(e, t));
      }
    } finally {
      setBusy(null);
    }
  };

  // Phase 2B Format Chemistry across all blocks
  const formatBlocksChemistry = async () => {
    if (!blocks.length || locked || busy) return;
    setBusy('chem');
    setErr(null);
    try {
      const res = await StudioApi.formatChemistryBlocks(blocks);
      editBlocks(withKeys(res.blocks));
      setNotice(t('fp_chem_formatted', '{n} ta kimyoviy formula yangilandi').replace('{n}', String(res.replacements)));
    } catch (e) {
      setErr(errText(e, t));
    } finally {
      setBusy(null);
    }
  };

  // Phase 2B 1-Click Shared Passage Linker (server endpoint when saved & clean, local range split otherwise)
  const applySharedPassage = async () => {
    if (!passageBody.trim() || locked || busy) return;
    const fromN = Math.min(passageFrom, passageTo);
    const toN = Math.max(passageFrom, passageTo);
    setBusy('passage');
    setErr(null);
    try {
      if (recordId && !dirty) {
        const res = await StudioApi.linkPassage(recordId, {
          title: passageTitle.trim() || undefined,
          passage: passageBody.trim(),
          from_question: fromN,
          to_question: toN,
          section: passageSection,
        });
        const fresh = await StudioApi.detail(recordId);
        applyDetail(fresh);
        setNotice(
          t('sb_passage_linked', '{n} ta savolga umumiy matn biriktirildi ({ref})')
            .replace('{n}', String(res.linked_numbers.length))
            .replace('{ref}', res.stimulus_ref),
        );
      } else {
        const targetNums = new Set<number>();
        for (let n = fromN; n <= toN; n += 1) targetNums.add(n);
        const sref = `passage-${Date.now().toString(36)}`;
        const rebuilt: StudioBlock[] = [];
        for (const b of blocks) {
          if (!b.questions.length) {
            rebuilt.push(b);
            continue;
          }
          let run: StudioBlock['questions'] = [];
          let runTarget: boolean | null = null;
          const flush = (qs: StudioBlock['questions'], targeted: boolean) => {
            if (!qs.length) return;
            rebuilt.push({
              ...b,
              key: undefined,
              ...(targeted
                ? {
                    passage: passageBody.trim(),
                    title: passageTitle.trim() || b.title || t('sb_shared_passage_default', 'Umumiy matn'),
                    stimulus_ref: sref,
                    section: passageSection,
                  }
                : {}),
              questions: qs,
            });
          };
          for (const q of b.questions) {
            const isT = targetNums.has(q.number);
            if (runTarget === null || runTarget === isT) {
              run.push(q);
              runTarget = isT;
            } else {
              flush(run, runTarget);
              run = [q];
              runTarget = isT;
            }
          }
          if (runTarget !== null) flush(run, runTarget);
        }
        editBlocks(withKeys(rebuilt));
        setNotice(t('sb_passage_linked_local', 'Umumiy matn tanlangan savol oralig‘iga biriktirildi.'));
      }
      setPassageLinkerOpen(false);
    } catch (e) {
      setErr(errText(e, t));
    } finally {
      setBusy(null);
    }
  };

  // Phase 2B Server-backed Duplicate Question (or local when dirty/unsaved)
  const handleDuplicateQuestion = async (questionNumber: number) => {
    if (locked || busy) return;
    if (recordId && !dirty) {
      setBusy('bulk');
      setErr(null);
      try {
        await StudioApi.duplicateQuestion(recordId, questionNumber);
        const fresh = await StudioApi.detail(recordId);
        applyDetail(fresh);
        setNotice(t('sb_duplicated_ok', '#{n}-savol nusxalandi').replace('{n}', String(questionNumber)));
      } catch (e) {
        setErr(errText(e, t));
      } finally {
        setBusy(null);
      }
      return;
    }
    const nextBlocks = blocks.map((b) => {
      const idx = b.questions.findIndex((q) => q.number === questionNumber);
      if (idx === -1) return b;
      const orig = b.questions[idx];
      const dup = { ...orig, id: undefined, number: nextNumber(blocks), options: [...orig.options] };
      const qs = [...b.questions];
      qs.splice(idx + 1, 0, dup);
      return { ...b, questions: qs };
    });
    editBlocks(nextBlocks);
  };

  // Phase 2B Test-Wide Bulk Edit
  const applyBulkEdit = async (deleteFlag = false) => {
    if (!selectedNumbers.size || locked || busy) return;
    const nums = [...selectedNumbers].sort((a, b) => a - b);
    const updates: {
      points?: number;
      topic?: string;
      explanation?: string;
      section?: SectionCode;
      delete?: boolean;
    } = {};
    if (deleteFlag) {
      updates.delete = true;
    } else {
      if (bulkPoints.trim()) updates.points = Math.max(1, Math.min(100, Number(bulkPoints) || 1));
      if (bulkTopic) updates.topic = bulkTopic;
      if (bulkSection) updates.section = bulkSection;
      if (bulkExplanation.trim()) updates.explanation = bulkExplanation.trim();
    }
    if (!Object.keys(updates).length) return;

    if (recordId && !dirty) {
      setBusy('bulk');
      setErr(null);
      try {
        await StudioApi.bulkEditQuestions(recordId, { question_numbers: nums, updates });
        const fresh = await StudioApi.detail(recordId);
        applyDetail(fresh);
        setSelectedNumbers(new Set());
        setBulkPoints('');
        setBulkExplanation('');
        setNotice(t('sb_bulk_applied', '{n} ta savol ommaviy tahrirlandi').replace('{n}', String(nums.length)));
      } catch (e) {
        setErr(errText(e, t));
      } finally {
        setBusy(null);
      }
      return;
    }

    const numSet = new Set(nums);
    let seq = 1;
    const nextBlocks = blocks
      .map((b) => {
        const kept = b.questions.filter((q) => !(deleteFlag && numSet.has(q.number)));
        const updated = kept.map((q) => {
          if (!numSet.has(q.number)) return q;
          return {
            ...q,
            ...(updates.points !== undefined ? { points: updates.points } : {}),
            ...(updates.topic !== undefined ? { topic: updates.topic } : {}),
            ...(updates.explanation !== undefined ? { explanation: updates.explanation } : {}),
          };
        });
        const touched = b.questions.some((q) => numSet.has(q.number));
        return {
          ...b,
          section: touched && updates.section ? updates.section : b.section,
          questions: updated,
        };
      })
      .filter((b) => b.questions.length > 0);
    if (deleteFlag) {
      for (const b of nextBlocks) {
        for (const q of b.questions) {
          q.number = seq++;
        }
      }
    }
    editBlocks(nextBlocks);
    setSelectedNumbers(new Set());
    setBulkPoints('');
    setBulkExplanation('');
  };

  // Phase 2B 1-Click Jump from Validation Inspector Diagnostics
  const jumpToStudioDiagnostic = useCallback(
    (issue: {
      block_index: number;
      question_index: number | null;
      item_index: number | null;
      question_number: number | null;
      field: string;
      error_code: string;
      option_index: number | null;
    }) => {
      setWizardStep(2);
      setPane('edit');
      setTab('blocks');
      const target = buildDiagnosticJumpTarget(issue, 'studio');
      setHighlightedCardId(target.cardId);
      if (highlightTimer.current) window.clearTimeout(highlightTimer.current);
      highlightTimer.current = window.setTimeout(() => setHighlightedCardId(null), 2600);

      requestAnimationFrame(() => {
        const el = document.getElementById(target.cardId) ?? document.getElementById(target.blockId);
        el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        const fieldEl = target.fieldElementId ? document.getElementById(target.fieldElementId) : null;
        if (fieldEl && typeof (fieldEl as HTMLElement).focus === 'function') {
          (fieldEl as HTMLElement).focus({ preventScroll: true });
        }
      });
    },
    [],
  );

  // Keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        void save();
      } else if (e.altKey && /^[1-5]$/.test(e.key)) {
        e.preventDefault();
        addBlock(BLOCK_TYPES[Number(e.key) - 1]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [save, addBlock]);

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) return;
    setBusy('import');
    setFileImportError(null);
    try {
      const res = await StudioApi.importFile(file, meta.subject === 'english' ? 'READING' : 'GENERAL');
      setFileImportPreview(res);
      setNotice(t('studio_file_scanned', 'Fayl skanerlandi! Savollarni tekshirib kiritishni tasdiqlang'));
    } catch (e) {
      setFileImportError(errText(e, t));
    } finally {
      setBusy(null);
    }
  };

  const applyFileImport = (mode: 'replace' | 'append') => {
    if (!fileImportPreview || !fileImportPreview.blocks.length) return;
    const parsed = withKeys(fileImportPreview.blocks);
    editBlocks(mode === 'replace' ? parsed : [...blocks, ...parsed]);
    setFileImportPreview(null);
    setNotice(t('studio_file_imported', 'Fayldan savollar tahrirlagichga yuklandi!'));
    setTab('blocks');
  };

  const issuesByBlock = useMemo(() => {
    const map = new Map<number, StudioIssue[]>();
    for (const i of issues) map.set(i.block, [...(map.get(i.block) ?? []), i]);
    return map;
  }, [issues]);

  const questionCount = blocks.reduce(
    (a, b) => a + (b.type === 'gap' ? (b.gap_text.match(/\[\d+/g) ?? []).length : b.questions.length),
    0,
  );

  useEffect(() => {
    if (blockTarget.current === undefined || wizardStep !== 2 || tab !== 'blocks' || pane !== 'edit') return;
    document.getElementById(`studio-block-${blockTarget.current}`)?.focus();
    blockTarget.current = undefined;
  }, [wizardStep, tab, pane]);

  function jumpToBlock(index: number) {
    setPane('edit');
    setTab('blocks');
    setOutlineOpen(false);
    if (tab === 'blocks' && pane === 'edit') document.getElementById(`studio-block-${index}`)?.focus();
    else blockTarget.current = index;
  }

  const activeTopics = serverTopics ?? TOPICS_BY_SUBJECT[meta.subject] ?? [];
  const staticSubjectTemplates = SUBJECT_TEMPLATES[meta.subject] ?? [];

  if (loading) {
    return (
      <div className="studio-page" role="status">
        <div className="studio-skeleton" />
        <p className="muted">{t('loading')}</p>
      </div>
    );
  }

  return (
    <div className="studio-page">
      <header className="st-card studio-top" style={{ flexWrap: 'wrap', gap: 12 }}>
        <div className="studio-top__crumbs">
          <Link to="/teacher/studio" className="studio-back">
            <ArrowLeft size={16} aria-hidden="true" /> {t('studio_title', 'Test Banki')}
          </Link>
          <span className="st-pill st-pill--indigo">{t(`studio_subject_${meta.subject}`, meta.subject)}</span>
          {detail && (
            <span className={`studio-status is-${detail.test.status}`}>
              {t(`studio_status_${detail.test.status}`, detail.test.status)}
            </span>
          )}
          {dirty && <span className="studio-status is-dirty">{t('studio_unsaved', 'Saqlanmagan')}</span>}
        </div>

        <div className="studio-top__actions" style={{ marginLeft: 'auto', display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {!locked && (
            <>
              <button type="button" className="btn sm ghost" onClick={handleUndo} disabled={undoStack.length === 0} title="Undo">
                <Undo2 size={14} aria-hidden="true" />
              </button>
              <button type="button" className="btn sm ghost" onClick={handleRedo} disabled={redoStack.length === 0} title="Redo">
                <Redo2 size={14} aria-hidden="true" />
              </button>
              <input
                ref={jsonInputRef}
                type="file"
                accept=".json,application/json"
                hidden
                onChange={(e) => {
                  void handleJsonImport(e.target.files?.[0]);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                className="btn sm ghost"
                onClick={() => jsonInputRef.current?.click()}
                disabled={busy !== null}
                title="Import Schema 1.0 JSON"
              >
                <Upload size={14} aria-hidden="true" /> JSON
              </button>
            </>
          )}
          {detail?.test.id && (
            <>
              <button type="button" className="btn sm ghost" onClick={() => void handleJsonExport(false)} title="Export Schema 1.0 JSON">
                <Download size={14} aria-hidden="true" /> JSON
              </button>
              <button type="button" className="btn sm ghost" onClick={() => void handleJsonExport(true)} title="Export Keyless Template">
                <Download size={14} aria-hidden="true" /> Template
              </button>
            </>
          )}
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            disabled={blocks.length === 0}
            onClick={() => setLivePreviewModalOpen(true)}
          >
            <Eye size={14} aria-hidden="true" /> {t('sb_preview_modal_btn', 'O‘quvchi oynasi')}
          </button>
          {!locked && (
            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => void save()} disabled={busy !== null} title="Ctrl+S">
              <Save size={15} aria-hidden="true" /> {busy === 'save' ? t('studio_saving', 'Saqlanmoqda...') : t('studio_save_draft', 'Saqlash')}
            </button>
          )}
          {!locked && (
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              onClick={() => void publish()}
              disabled={busy !== null || issues.length > 0 || blocks.length === 0}
              aria-describedby="studio-issue-summary"
            >
              <Send size={15} aria-hidden="true" />{' '}
              {busy === 'publish' ? t('studio_publishing') : published ? t('studio_republish', 'Qayta nashr qilish') : t('studio_publish', 'Nashr qilish')}
            </button>
          )}
          {published && detail && (
            <button type="button" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm" onClick={() => setAssignOpen(true)}>
              <Share2 size={15} aria-hidden="true" /> {t('studio_assign', 'Biriktirish')}
            </button>
          )}
        </div>
      </header>

      {/* 3-Step Wizard Stepper Navigation */}
      <nav
        className="studio-stepper st-card"
        aria-label="Wizard Steps"
        style={{ display: 'flex', gap: 8, margin: '8px 0 12px', padding: '10px 14px', overflowX: 'auto', alignItems: 'center', justifyContent: 'space-between' }}
      >
        <div style={{ display: 'flex', gap: 8, overflowX: 'auto', alignItems: 'center' }}>
          {[
            { step: 1, label: t('studio_step_info', '1. Asosiy ma‘lumotlar'), icon: '📋' },
            { step: 2, label: t('studio_step_questions', '2. Savollar tuzish'), icon: '✍️' },
            { step: 3, label: t('studio_step_publish', '3. Tekshirish & Nashr'), icon: '🚀' },
          ].map((s) => (
            <button
              key={s.step}
              type="button"
              className={`st-chip${wizardStep === s.step ? ' is-active' : ''}`}
              onClick={() => setWizardStep(s.step as 1 | 2 | 3)}
            >
              <span>{s.icon}</span>
              <span>{s.label}</span>
              {s.step === 2 && questionCount > 0 && <span className="st-chip__count">{questionCount}</span>}
              {s.step === 3 && issues.length > 0 && <span className="st-pill st-pill--danger">{issues.length}</span>}
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {wizardStep > 1 && (
            <button type="button" className="btn sm ghost" onClick={() => setWizardStep((prev) => (prev - 1) as 1 | 2 | 3)}>
              <ChevronLeft size={14} aria-hidden="true" /> {t('back', 'Ortga')}
            </button>
          )}
          {wizardStep < 3 && (
            <button
              type="button"
              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              onClick={() => {
                if (wizardStep === 1 && !meta.title.trim()) {
                  setErr(t('studio_err_title_required', 'Test nomini kiritish majburiy!'));
                  return;
                }
                setWizardStep((prev) => (prev + 1) as 1 | 2 | 3);
              }}
            >
              {t('next', 'Oldinga')} <ChevronRight size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </nav>

      {locked && (
        <div className="studio-alert is-warn" role="status">
          <AlertTriangle size={18} aria-hidden="true" />{' '}
          {detail && !detail.test.is_studio ? t('studio_not_studio') : t('studio_locked')}
        </div>
      )}
      {err && (
        <div className="studio-alert is-bad" role="alert">
          <AlertTriangle size={18} aria-hidden="true" /> {err}
        </div>
      )}
      {parseInfo && parseInfo.length > 0 && (
        <details className="st-card" style={{ padding: 12, marginBottom: 12 }} open>
          <summary>{t('studio_import_warnings')} ({parseInfo.length})</summary>
          <ul className="studio-warnings">
            {parseInfo.map((w, i) => (
              <li key={i}>
                {t(`studio_warn_${w.code}`, w.code)}
                {w.number != null && ` (${w.number})`}
                {w.line != null && ` · ${t('studio_line')} ${w.line}`}
              </li>
            ))}
          </ul>
        </details>
      )}
      {notice && !err && (
        <div className="studio-alert is-ok" role="status">
          <CheckCircle2 size={18} aria-hidden="true" /> {notice}
        </div>
      )}

      {detail?.test.status === 'draft' && detail.test.is_studio && (
        <details
          className="st-card"
          style={{ padding: 12, marginBottom: 12 }}
          onToggle={(event) => {
            if (event.currentTarget.open && !draftHistory) void showDraftHistory();
          }}
        >
          <summary>{t('studio_draft_history')}</summary>
          {historyLoading && <p role="status">{t('loading')}</p>}
          {draftHistory?.length === 0 && <p>{t('studio_draft_history_empty')}</p>}
          {draftHistory && draftHistory.length > 0 && (
            <ul className="studio-warnings">
              {draftHistory.map((revision, index) => (
                <li key={revision.id}>
                  <time dateTime={revision.created_at}>{new Date(revision.created_at).toLocaleString()}</time> · {revision.title}
                  {index > 0 && (
                    <button
                      type="button"
                      className="btn sm secondary"
                      disabled={locked || Boolean(busy) || dirty || Boolean(recoverableDraft)}
                      onClick={() => setRevisionToRestore(revision)}
                    >
                      {t('studio_draft_restore_btn')}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {!draftHistory && !historyLoading && (
            <button type="button" className="btn sm secondary" onClick={() => void showDraftHistory()}>
              {t('retry')}
            </button>
          )}
          {revisionToRestore && (
            <div className="studio-alert is-warn">
              <p>
                {t('studio_draft_restore_confirm')} <strong>{revisionToRestore.title}</strong>
              </p>
              <button
                type="button"
                className="btn sm primary"
                disabled={Boolean(busy) || dirty || Boolean(recoverableDraft)}
                onClick={() => void restoreSavedRevision()}
              >
                {t('confirm')}
              </button>
              <button type="button" className="btn sm ghost" disabled={Boolean(busy)} onClick={() => setRevisionToRestore(undefined)}>
                {t('cancel')}
              </button>
            </div>
          )}
        </details>
      )}

      {recoverableDraft && (
        <aside
          className="studio-alert is-warn"
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}
          role="status"
        >
          <div>
            <strong>{t('studio_draft_found', 'Saqlanmagan qoralama topildi!')}</strong>
            <div className="muted small">
              {recoverableDraft.meta?.title ? `"${recoverableDraft.meta.title}" · ` : ''}
              {recoverableDraft.blocks?.length ? `${recoverableDraft.blocks.length} ta guruh · ` : ''}
              {new Date(recoverableDraft.timestamp).toLocaleTimeString()}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={restoreDraft}>
              {t('studio_draft_restore_btn', 'Qoralamani tiklash')}
            </button>
            <button type="button" className="btn sm ghost" onClick={discardDraft}>
              {t('studio_draft_discard_btn', 'Rad etish')}
            </button>
          </div>
        </aside>
      )}

      {/* STEP 1: METADATA & 5-SUBJECT WORKFLOW TEMPLATE PICKER */}
      {wizardStep === 1 && (
        <section className="st-card studio-step-card" style={{ maxWidth: 820, margin: '0 auto', padding: 24, display: 'grid', gap: 18 }}>
          <h2 style={{ fontSize: '1.25rem', margin: 0 }}>📋 {t('studio_step_info', 'Testning asosiy ma‘lumotlari')}</h2>

          {/* 5-Subject Pills */}
          <div>
            <span className="muted small" style={{ display: 'block', fontWeight: 700, marginBottom: 8 }}>
              {t('studio_subject', 'Fan yo‘nalishi')}
            </span>
            <div className="st-chip-row" role="group" aria-label={t('studio_subject', 'Fan')}>
              {STUDIO_SUBJECTS.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={locked}
                  className={`st-chip${meta.subject === s ? ' is-active' : ''}`}
                  onClick={() => editMeta({ subject: s })}
                >
                  {t(`studio_subject_${s}`, s)}
                </button>
              ))}
            </div>
            <p className="muted small" style={{ margin: '6px 0 0' }}>
              {t(`sb_subject_workflow_${meta.subject}`, 'Fanning o‘ziga xos topshiriq turlari va mavzu tahlili faollashtirildi.')}
            </p>
          </div>

          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
            <span style={{ fontWeight: 600 }}>{t('studio_test_title', 'Test nomi')} *</span>
            <input
              className="studio-top__title"
              placeholder={t('studio_test_title_ph', 'Masalan: 11-sinf Kimyo — Eritmalar va muvozanat')}
              value={meta.title}
              maxLength={255}
              disabled={locked}
              onChange={(e) => editMeta({ title: e.target.value })}
            />
          </label>

          {/* Subject Template Picker (GET /api/v1/teacher/studio/templates/?subject=...) */}
          {!locked && (serverTemplates.length > 0 || staticSubjectTemplates.length > 0) && (
            <div className="st-card" style={{ background: 'var(--st-bg-elevated)', padding: 16, display: 'grid', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <strong>
                  <Sparkles size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                  {t('sb_template_picker', 'Fan bo‘yicha tayyor shablonlar')} ({t(`studio_subject_${meta.subject}`, meta.subject)})
                </strong>
                <span className="st-pill st-pill--emerald">{t('sb_no_forced_essay', 'Fan tuzilmasiga mos')}</span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
                {serverTemplates.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    className="st-card st-card--interactive"
                    style={{ textAlign: 'left', padding: 12, cursor: 'pointer', display: 'grid', gap: 6 }}
                    onClick={() => {
                      editBlocks(withKeys(tpl.blocks));
                      editMeta({
                        title: meta.title.trim() ? meta.title : tpl.name,
                        time_limit_minutes: tpl.time_limit_minutes,
                      });
                      setWizardStep(2);
                      setTab('blocks');
                      setNotice(t('sb_template_loaded', 'Shablon yuklandi: {name}').replace('{name}', tpl.name));
                    }}
                  >
                    <strong style={{ fontSize: '0.9rem' }}>{tpl.name}</strong>
                    <span className="muted small">
                      {tpl.time_limit_minutes} {t('minutes_short', 'daq')} · {tpl.blocks.length} {t('studio_block', 'blok')}
                    </span>
                  </button>
                ))}
                {staticSubjectTemplates.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    className="st-card st-card--interactive"
                    style={{ textAlign: 'left', padding: 12, cursor: 'pointer', display: 'grid', gap: 6 }}
                    onClick={() => {
                      editBlocks([...blocks, ...blocksFromTemplate(tpl, nextNumber(blocks))]);
                      if (!meta.title.trim()) {
                        editMeta({ title: `${t(`studio_subject_${meta.subject}`, meta.subject)} — ${t(`studio_tpl_${tpl.id}`, tpl.id)}` });
                      }
                      setWizardStep(2);
                      setTab('blocks');
                    }}
                  >
                    <strong style={{ fontSize: '0.9rem' }}>{t(`studio_tpl_${tpl.id}`, tpl.id)}</strong>
                    <span className="muted small">
                      {tpl.parts.map((p) => `${p.count} × ${t(`studio_type_${p.type}`, p.type)}`).join(' + ')}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16 }}>
            <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
              <span style={{ fontWeight: 600 }}>{t('studio_category', 'Kategoriya')}</span>
              <select
                value={meta.assessment_category}
                disabled={locked}
                onChange={(e) => editMeta({ assessment_category: e.target.value as AssessmentCategory })}
              >
                {ASSESSMENT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {t(`studio_category_${cat}`, cat)}
                  </option>
                ))}
              </select>
            </label>

            <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
              <span style={{ fontWeight: 600 }}>{t('studio_audience', 'Kim topshira oladi')}</span>
              <select
                value={meta.audience}
                disabled={locked}
                onChange={(e) => editMeta({ audience: e.target.value as StudioAudience })}
              >
                {STUDIO_AUDIENCES.map((a) => (
                  <option key={a} value={a}>
                    {t(`studio_audience_${a}`, a)}
                  </option>
                ))}
              </select>
            </label>

            <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
              <span style={{ fontWeight: 600 }}>{t('studio_minutes', 'Vaqt limiti (daqiqa)')}</span>
              <input
                type="number"
                min={0}
                max={600}
                value={meta.time_limit_minutes}
                disabled={locked}
                onChange={(e) => editMeta({ time_limit_minutes: Math.max(0, Math.min(600, Number(e.target.value) || 0)) })}
              />
            </label>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="muted small">{t('studio_time_presets', 'Tezkor vaqt')}:</span>
            {[0, 15, 20, 30, 45, 60, 90].map((m) => (
              <button
                key={m}
                type="button"
                className={`btn sm ${meta.time_limit_minutes === m ? 'primary' : 'ghost'}`}
                onClick={() => editMeta({ time_limit_minutes: m })}
              >
                {m === 0 ? t('studio_time_untimed', 'Cheklovsiz') : `${m} ${t('minutes_short', 'daq')}`}
              </button>
            ))}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16 }}>
            <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
              <span style={{ fontWeight: 600 }}>{t('studio_available_from', 'Boshlanish sanasi (ixtiyoriy)')}</span>
              <input
                type="datetime-local"
                value={meta.available_from ?? ''}
                disabled={locked}
                onChange={(e) => editMeta({ available_from: e.target.value || null })}
              />
            </label>
            <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
              <span style={{ fontWeight: 600 }}>{t('studio_available_until', 'Tugash muddati (ixtiyoriy)')}</span>
              <input
                type="datetime-local"
                value={meta.available_until ?? ''}
                disabled={locked}
                onChange={(e) => editMeta({ available_until: e.target.value || null })}
              />
            </label>
          </div>

          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
            <span style={{ fontWeight: 600 }}>{t('studio_description', 'Tavsif yoki yo‘riqnoma (ixtiyoriy)')}</span>
            <textarea
              rows={3}
              placeholder={t('studio_description_ph', 'Ushbu test bo‘yicha qo‘shimcha yo‘riqnomalar...')}
              value={meta.description || ''}
              disabled={locked}
              onChange={(e) => editMeta({ description: e.target.value })}
            />
          </label>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald"
              disabled={!meta.title.trim()}
              onClick={() => setWizardStep(2)}
            >
              {t('studio_goto_questions', 'Keyingisi: Savollar qo‘shish')} →
            </button>
          </div>
        </section>
      )}

      {/* STEP 2: SMART BUILDER 3.0 + SPLIT-SCREEN FAST PASTER */}
      {wizardStep === 2 && (
        <>
          {/* Tab Bar */}
          <div className="studio-tabs" role="tablist" style={{ flexWrap: 'wrap' }}>
            <button type="button" role="tab" aria-selected={tab === 'blocks'} className={tab === 'blocks' ? 'is-on' : ''} onClick={() => setTab('blocks')}>
              <Layers size={15} aria-hidden="true" /> {t('studio_tab_blocks', 'Qo‘lda tuzish')}
            </button>
            <button type="button" role="tab" aria-selected={tab === 'paste'} className={tab === 'paste' ? 'is-on' : ''} onClick={() => setTab('paste')}>
              <ClipboardPaste size={15} aria-hidden="true" /> {t('fp_title', 'Tezkor test kiritish')}
            </button>
            <button type="button" role="tab" aria-selected={tab === 'import'} className={tab === 'import' ? 'is-on' : ''} onClick={() => setTab('import')}>
              <FileSpreadsheet size={15} aria-hidden="true" /> {t('studio_tab_file', 'Fayldan import')}
            </button>
            <button type="button" role="tab" aria-selected={tab === 'key'} className={tab === 'key' ? 'is-on' : ''} onClick={() => setTab('key')}>
              <KeyRound size={15} aria-hidden="true" /> {t('studio_tab_key', 'Javoblar jadvali')}
            </button>
          </div>

          {/* MODE 2: FULL SPLIT-SCREEN FAST PASTER */}
          {tab === 'paste' && (
            <FastPasterWorkbench
              subject={meta.subject}
              onSubjectChange={(s) => editMeta({ subject: s })}
              title={meta.title}
              timeLimitMinutes={meta.time_limit_minutes}
              assessmentCategory={meta.assessment_category}
              rawText={paste}
              onRawTextChange={setPaste}
              answerKeyText={answerKeyText}
              onAnswerKeyTextChange={setAnswerKeyText}
              section={pasteSection}
              onSectionChange={setPasteSection}
              disabled={locked || busy !== null}
              onConverterHandoff={(res) => navigate(`/teacher/studio/${res.test_id}/edit`)}
              renderActions={({ blocks: parsedBlocks, hasConflicts }) => (
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'flex-end', width: '100%' }}>
                  {blocks.length > 0 && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      disabled={locked || !parsedBlocks.length || hasConflicts}
                      onClick={() => {
                        editBlocks(withKeys(parsedBlocks));
                        setTab('blocks');
                        setNotice(t('sb_fast_paste_replaced', 'Savollar tahrirlagichda almashtirildi.'));
                      }}
                    >
                      {t('studio_parse_replace', 'Barchasini almashtirish')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                    disabled={locked || !parsedBlocks.length || hasConflicts}
                    onClick={() => {
                      const shifted = parsedBlocks.map((b) => ({ ...b }));
                      let n = nextNumber(blocks);
                      for (const b of shifted) {
                        b.questions = (b.questions || []).map((q) => ({ ...q, number: n++ }));
                      }
                      editBlocks(withKeys(blocks.length ? [...blocks, ...shifted] : parsedBlocks));
                      setTab('blocks');
                      setNotice(t('sb_fast_paste_applied', 'Savollar konstruktorga qo‘shildi!'));
                    }}
                  >
                    {blocks.length ? t('studio_parse_append', 'Konstruktorga qo‘shish') : t('studio_parse', 'Savollarni qabul qilish')}
                  </button>
                </div>
              )}
            />
          )}

          {/* MODE 1 / 3 / 4: MANUAL SMART BUILDER 3.0 + SPLIT PREVIEW */}
          {tab !== 'paste' && (
            <>
              <div className="studio-pane-switch" role="tablist" aria-label={t('studio_view')}>
                <button type="button" role="tab" aria-selected={pane === 'edit'} className={pane === 'edit' ? 'is-on' : ''} onClick={() => setPane('edit')}>
                  ✍️ {t('studio_edit', 'Tahrirlash')}
                </button>
                <button type="button" role="tab" aria-selected={pane === 'preview'} className={pane === 'preview' ? 'is-on' : ''} onClick={() => setPane('preview')}>
                  👁️ {t('studio_preview', 'O‘quvchi ko‘rinishi')}
                </button>
              </div>

              <div className={`studio-split studio-split--outline is-${pane}`}>
                {blocks.length > 0 && (
                  <nav className={`studio-outline${outlineOpen ? ' is-open' : ''}`} aria-label={t('next92_question_nav')}>
                    <button
                      className="btn studio-outline__toggle"
                      type="button"
                      aria-expanded={outlineOpen}
                      aria-controls="studio-outline-list"
                      onClick={() => setOutlineOpen(!outlineOpen)}
                    >
                      {t('next92_question_nav')}
                    </button>
                    <div id="studio-outline-list" className="studio-outline__list">
                      <h2>{t('next92_question_nav')}</h2>
                      <ol>
                        {blocks.map((block, index) => (
                          <li key={block.key}>
                            <button className="btn ghost" type="button" onClick={() => jumpToBlock(index)}>
                              <span>{index + 1}</span> {block.title || t(`studio_type_${block.type}`, block.type)}
                              {issuesByBlock.has(index) && <AlertTriangle size={14} aria-label={t('studio_checklist')} />}
                            </button>
                          </li>
                        ))}
                      </ol>
                    </div>
                  </nav>
                )}

                <div className="studio-split__edit">
                  {tab === 'blocks' && (
                    <>
                      {/* Validation Inspector Live Strip */}
                      {diagnostics && (
                        <div className="st-card" style={{ padding: '10px 14px', marginBottom: 12, display: 'grid', gap: 8 }}>
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', justifyContent: 'space-between' }}>
                            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                              <span className="st-pill st-pill--emerald">
                                {t('fp_pill_ready', 'Tayyor')}: {diagnostics.ready_count}
                              </span>
                              <span className={`st-pill ${diagnostics.issue_count > 0 ? 'st-pill--danger' : 'st-pill--neutral'}`}>
                                {t('fp_pill_issues', 'Xato / Kalitsiz')}: {diagnostics.issue_count}
                              </span>
                            </div>
                          </div>
                          {diagnostics.issues.length > 0 && (
                            <div className="st-fast-paster__diag-pills">
                              {diagnostics.issues.slice(0, 10).map((iss, idx) => (
                                <button
                                  key={`${iss.error_code}-${iss.question_number ?? idx}-${idx}`}
                                  type="button"
                                  className="st-diag-btn is-missing_key"
                                  onClick={() => jumpToStudioDiagnostic(iss)}
                                >
                                  {iss.question_number != null ? `#${iss.question_number}` : `B${Math.max(1, iss.block_index + 1)}`} ·{' '}
                                  {t(`fp_err_${iss.error_code}`, iss.message)}
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      {!locked && (
                        <div style={{ display: 'grid', gap: 8, marginBottom: 12 }}>
                          {/* Power Tools Bar */}
                          <div className="st-card" style={{ padding: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => setBankOpen(true)}>
                              {t('studio_bank_open')}
                            </button>
                            <button
                              type="button"
                              className={`st-btn-3d st-btn-3d--sm ${passageLinkerOpen ? 'st-btn-3d--amber' : 'st-btn-3d--indigo'}`}
                              disabled={blocks.length === 0}
                              onClick={() => setPassageLinkerOpen((v) => !v)}
                            >
                              <Link2 size={14} aria-hidden="true" /> {t('sb_link_passage_btn', 'Q–Q umumiy matn biriktirish')}
                            </button>
                            <button
                              type="button"
                              className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                              disabled={blocks.length === 0 || busy !== null}
                              onClick={() => void formatBlocksChemistry()}
                            >
                              <FlaskConical size={14} aria-hidden="true" /> {t('fp_chem_format_btn', 'Kimyo formulalarini formatlash')}
                            </button>
                          </div>

                          {/* 1-Click Shared Passage Linker Panel */}
                          {passageLinkerOpen && (
                            <section className="st-card" style={{ padding: 14, borderColor: 'var(--st-indigo-border)', display: 'grid', gap: 10 }}>
                              <strong style={{ fontSize: '0.95rem' }}>
                                <Link2 size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                                {t('sb_link_passage_title', 'Savol oralig‘iga yagona matn / kazus biriktirish')}
                              </strong>
                              <div className="studio-grid2">
                                <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
                                  <span>{t('sb_passage_from', 'Boshlanish savoli (№)')}</span>
                                  <input type="number" min={1} max={300} value={passageFrom} onChange={(e) => setPassageFrom(Math.max(1, Number(e.target.value) || 1))} />
                                </label>
                                <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
                                  <span>{t('sb_passage_to', 'Tugash savoli (№)')}</span>
                                  <input type="number" min={1} max={300} value={passageTo} onChange={(e) => setPassageTo(Math.max(1, Number(e.target.value) || 1))} />
                                </label>
                              </div>
                              <div className="studio-grid2">
                                <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
                                  <span>{t('studio_block_title', 'Matn sarlavhasi')}</span>
                                  <input value={passageTitle} onChange={(e) => setPassageTitle(e.target.value)} placeholder={t('sb_passage_title_ph', 'Masalan: 1-matn (Q15–Q20)')} />
                                </label>
                                <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
                                  <span>{t('studio_section', 'Bo‘lim')}</span>
                                  <select value={passageSection} onChange={(e) => setPassageSection(e.target.value as SectionCode)}>
                                    <option value="READING">{t('studio_section_reading', 'Reading / Matn')}</option>
                                    <option value="GENERAL">{t('studio_section_general', 'Asosiy')}</option>
                                  </select>
                                </label>
                              </div>
                              <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderRadius: 12,
              background: meta.enable_rash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
              border: `1px solid ${meta.enable_rash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
              cursor: locked ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={meta.enable_rash}
              disabled={locked}
              onChange={(e) => editMeta({ enable_rash: e.target.checked })}
            />
            <div>
              <strong style={{ display: 'block', fontSize: 13.5 }}>
                RASH baholashni yoqish (A+, A, B+, B, C+, C)
              </strong>
              <span className="muted small">
                Milliy sertifikat va Multilevel English testlari uchun savol qiyinligi bo‘yicha ball va daraja hisoblaydi.
              </span>
            </div>
          </label>

          <label className="studio-field">
                                <span>{t('studio_passage', 'Umumiy matn yoki kazus')}</span>
                                <textarea
                                  rows={4}
                                  value={passageBody}
                                  onChange={(e) => setPassageBody(e.target.value)}
                                  placeholder={t('sb_passage_body_ph', 'Ona tili matni, IELTS Reading matni yoki Huquq kazusini kiriting...')}
                                />
                              </label>
                              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                                <button type="button" className="btn sm ghost" onClick={() => setPassageLinkerOpen(false)}>
                                  {t('cancel')}
                                </button>
                                <button
                                  type="button"
                                  className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                                  disabled={!passageBody.trim() || busy !== null}
                                  onClick={() => void applySharedPassage()}
                                >
                                  {busy === 'passage' ? t('loading') : t('sb_link_passage_apply', 'Biriktirish')}
                                </button>
                              </div>
                            </section>
                          )}

                          {/* Test-Wide Bulk Edit Toolbar (Phase 2B /bulk-edit/) */}
                          {selectedNumbers.size > 0 && (
                            <section className="st-card" style={{ padding: 12, borderColor: 'var(--st-streak-border)', display: 'grid', gap: 8 }}>
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                                <strong>{t('studio_bulk_selected', '{n} ta savol tanlandi').replace('{n}', String(selectedNumbers.size))}</strong>
                                <button type="button" className="btn sm ghost" onClick={() => setSelectedNumbers(new Set())}>
                                  {t('cancel')}
                                </button>
                              </div>
                              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 8 }}>
                                <input
                                  type="number"
                                  min={1}
                                  max={100}
                                  placeholder={t('studio_q_points', 'Ball')}
                                  value={bulkPoints}
                                  onChange={(e) => setBulkPoints(e.target.value)}
                                />
                                {activeTopics.length > 0 && (
                                  <select value={bulkTopic} onChange={(e) => setBulkTopic(e.target.value)}>
                                    <option value="">{t('studio_topic', 'Mavzu')}</option>
                                    {activeTopics.map((tp) => (
                                      <option key={tp} value={tp}>
                                        {t(`topic_${tp}`, tp)}
                                      </option>
                                    ))}
                                  </select>
                                )}
                                <select value={bulkSection} onChange={(e) => setBulkSection(e.target.value as SectionCode | '')}>
                                  <option value="">{t('studio_section', 'Bo‘lim')}</option>
                                  <option value="GENERAL">{t('studio_section_general')}</option>
                                  <option value="READING">{t('studio_section_reading')}</option>
                                  <option value="LISTENING">{t('studio_section_listening')}</option>
                                </select>
                                <input
                                  type="text"
                                  placeholder={t('studio_q_explanation_ph', 'Izoh')}
                                  value={bulkExplanation}
                                  onChange={(e) => setBulkExplanation(e.target.value)}
                                />
                              </div>
                              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy !== null} onClick={() => void applyBulkEdit(false)}>
                                  {t('sb_bulk_apply_btn', 'Ommaviy qo‘llash')}
                                </button>
                                <button type="button" className="btn sm danger" disabled={busy !== null} onClick={() => void applyBulkEdit(true)}>
                                  {t('studio_bulk_delete', 'Tanlanganlarni o‘chirish')}
                                </button>
                              </div>
                            </section>
                          )}

                          {/* Quick Block Starters */}
                          <div className="studio-quickadd st-card" style={{ padding: 10, display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                            <span className="muted small">{t('studio_blank_test', 'Bo‘sh test')}:</span>
                            {[10, 20, 30, 40].map((n) => (
                              <button
                                key={`blank-${n}`}
                                type="button"
                                className="btn sm"
                                onClick={() => {
                                  const section = blocks.at(-1)?.section ?? (meta.subject === 'english' ? 'READING' : 'GENERAL');
                                  editBlocks([...blocks, blankMcqBlock(n, nextNumber(blocks), section)]);
                                }}
                              >
                                {t('studio_blank_n', '{n} ta savol').replace('{n}', String(n))}
                              </button>
                            ))}
                            <span className="muted small" style={{ marginLeft: 8 }}>{t('studio_add_type', '+ Savol turi')}:</span>
                            {BLOCK_TYPES.map((bt, i) => (
                              <button key={bt} type="button" className="btn sm" onClick={() => addBlock(bt)} title={`Alt+${i + 1}`}>
                                + {t(`studio_type_${bt}`, bt)}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}

                      {blocks.length === 0 ? (
                        <div className="studio-empty">
                          <p>{t('studio_no_blocks', 'Hozircha savollar qo‘shilmagan')}</p>
                          <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 12, flexWrap: 'wrap' }}>
                            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => addBlock('mcq')}>
                              + {t('studio_type_mcq', 'Variantli savol qo‘shish')}
                            </button>
                            <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => setTab('paste')}>
                              <ClipboardPaste size={14} aria-hidden="true" /> {t('fp_title', 'Tezkor test kiritish')}
                            </button>
                          </div>
                        </div>
                      ) : (
                        <fieldset className="studio-blocks" disabled={locked}>
                          {blocks.map((b, i) => (
                            <BlockCard
                              key={b.key}
                              block={b}
                              index={i}
                              count={blocks.length}
                              issues={issuesByBlock.get(i) ?? []}
                              nextNumber={nextNumber(blocks)}
                              subject={meta.subject}
                              topics={activeTopics}
                              testId={detail?.test.id}
                              selectedNumbers={selectedNumbers}
                              onToggleSelectNumber={(num) =>
                                setSelectedNumbers((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(num)) next.delete(num);
                                  else next.add(num);
                                  return next;
                                })
                              }
                              onDuplicateQuestion={(num) => void handleDuplicateQuestion(num)}
                              highlightedCardId={highlightedCardId}
                              onChange={(nb) => editBlocks(blocks.map((x, k) => (k === i ? nb : x)))}
                              onRemove={() => {
                                if (window.confirm(t('studio_confirm_remove', 'Ushbu savol guruhini o‘chirmoqchimisiz?'))) {
                                  editBlocks(blocks.filter((_, k) => k !== i));
                                }
                              }}
                              onMove={(dir) => {
                                const j = i + dir;
                                if (j < 0 || j >= blocks.length) return;
                                const next = [...blocks];
                                [next[i], next[j]] = [next[j], next[i]];
                                editBlocks(next);
                              }}
                            />
                          ))}
                        </fieldset>
                      )}
                    </>
                  )}

                  {tab === 'import' && (
                    <div className="st-card studio-file-import" style={{ padding: 20 }}>
                      <h3 style={{ fontSize: '1.1rem', marginBottom: 8 }}>
                        <FileSpreadsheet size={18} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                        {t('studio_smart_import_title', 'Fayldan import (Word, Excel, PDF, CSV)')}
                      </h3>
                      <p className="muted small" style={{ marginBottom: 16 }}>
                        {t(
                          'studio_smart_import_desc',
                          'Word yoki PDF: “1. Savol”, “A) … D)” va “Javob: B” ko‘rinishida. Excel/CSV: Savol, A, B, C, D, Javob ustunlari. Hech narsa avtomatik saqlanmaydi — avval tekshirasiz.',
                        )}
                      </p>

                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".docx,.pptx,.xlsx,.pdf,.csv,.txt"
                        aria-label={t('studio_smart_import_title', 'Fayldan import')}
                        hidden
                        onChange={(e) => {
                          void handleFileUpload(e.target.files?.[0]);
                          e.target.value = '';
                        }}
                      />

                      <div
                        style={{ border: '2px dashed var(--st-border-strong)', borderRadius: 12, padding: 28, textAlign: 'center', background: 'var(--st-bg-elevated)', cursor: 'pointer' }}
                        role="button"
                        tabIndex={0}
                        onClick={() => fileInputRef.current?.click()}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            fileInputRef.current?.click();
                          }
                        }}
                      >
                        <Upload size={28} style={{ margin: '0 auto 10px', color: 'var(--st-emerald)' }} />
                        <p style={{ fontWeight: 700, marginBottom: 4 }}>
                          {busy === 'import' ? t('loading', 'Yuklanmoqda...') : t('studio_upload_file_btn', 'Faylni tanlang')}
                        </p>
                        <span className="muted small">.docx · .pptx · .xlsx · .pdf · .csv · .txt</span>
                      </div>

                      {fileImportError && (
                        <div className="studio-alert is-bad" style={{ marginTop: 14 }} role="alert">
                          {fileImportError}
                        </div>
                      )}

                      {fileImportPreview && (
                        <div style={{ marginTop: 18, borderTop: '1px solid var(--st-border-subtle)', paddingTop: 14 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
                            <strong>
                              {t('studio_detected_qs', 'Aniqlangan savollar')}: {fileImportPreview.questions_count}
                            </strong>
                            <div style={{ display: 'flex', gap: 8 }}>
                              <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => applyFileImport(blocks.length ? 'append' : 'replace')}>
                                {blocks.length ? t('studio_parse_append', 'Oxiriga qo‘shish') : t('confirm', 'Tasdiqlash')}
                              </button>
                              {blocks.length > 0 && (
                                <button type="button" className="btn sm" onClick={() => applyFileImport('replace')}>
                                  {t('studio_parse_replace', 'Barchasini almashtirish')}
                                </button>
                              )}
                            </div>
                          </div>

                          <div className="table-wrap" style={{ maxHeight: 340, overflowY: 'auto' }}>
                            <table className="data" style={{ fontSize: '0.85rem' }}>
                              <thead>
                                <tr>
                                  <th>№</th>
                                  <th>{t('question', 'Savol')}</th>
                                  <th>{t('choices', 'Variantlar')}</th>
                                  <th>{t('answer', 'Kalit')}</th>
                                </tr>
                              </thead>
                              <tbody>
                                {fileImportPreview.blocks.flatMap((b, bi) =>
                                  b.questions.map((q) => (
                                    <tr key={`${bi}-${q.number}`} className={q.answer ? undefined : 'is-invalid'}>
                                      <td>{q.number}</td>
                                      <td>{q.text}</td>
                                      <td>{(q.options.length ? q.options : b.options).join(' | ')}</td>
                                      <td>
                                        <strong>{q.answer || t('studio_report_missing', 'Javob kaliti yo‘q')}</strong>
                                      </td>
                                    </tr>
                                  )),
                                )}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {tab === 'key' && <AnswerMatrix blocks={blocks} issues={issues} onChange={editBlocks} />}

                  <div className="studio-sticky-bar">
                    <button type="button" className="btn ghost" onClick={() => setWizardStep(1)}>
                      <ChevronLeft size={14} aria-hidden="true" /> {t('studio_step_info', '1. Asosiy ma‘lumotlar')}
                    </button>
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--emerald"
                      disabled={questionCount === 0}
                      onClick={() => setWizardStep(3)}
                    >
                      {t('studio_goto_step3', 'Keyingisi: Tekshirish & Nashr')} →
                    </button>
                  </div>
                </div>

                <aside className="studio-split__preview" aria-label={t('studio_preview')}>
                  <StudentPreview title={meta.title} blocks={blocks} />
                </aside>
              </div>
            </>
          )}
        </>
      )}

      {/* STEP 3: VALIDATION INSPECTOR, REVIEW, PUBLISH & ASSIGN */}
      {wizardStep === 3 && (
        <section className="st-card studio-step-card" style={{ maxWidth: 820, margin: '0 auto', padding: 24, display: 'grid', gap: 18 }}>
          <h2 style={{ fontSize: '1.25rem', margin: 0 }}>🚀 {t('studio_step_publish', 'Testni tekshirish va nashr qilish')}</h2>

          <div className="st-card" style={{ background: 'var(--st-bg-elevated)', padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
              <div>
                <h3 style={{ margin: '0 0 6px', fontSize: '1.15rem' }}>{meta.title}</h3>
                <div className="muted small" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <span>{t(`studio_subject_${meta.subject}`, meta.subject)}</span>
                  <span>·</span>
                  <span>{t(`studio_category_${meta.assessment_category}`, meta.assessment_category)}</span>
                  <span>·</span>
                  <span>{meta.time_limit_minutes > 0 ? `${meta.time_limit_minutes} ${t('minutes_short', 'daq')}` : t('studio_time_untimed', 'Vaqt cheklovisiz')}</span>
                  <span>·</span>
                  <span>{t('studio_n_questions', '{n} ta savol').replace('{n}', String(questionCount))}</span>
                </div>
              </div>
              <button type="button" className="btn sm ghost" onClick={() => setWizardStep(1)}>
                {t('edit', 'Tahrirlash')}
              </button>
            </div>
            {meta.description && <p style={{ margin: '12px 0 0', fontSize: '0.9rem' }}>{meta.description}</p>}
          </div>

          {detail?.test.id && !dirty && (
            <ProfileCheck testId={detail.test.id} category={meta.assessment_category} revision={String(detail.test.updated_at ?? '')} />
          )}

          {/* Validation Inspector with 1-click jump */}
          <div>
            <h4 style={{ fontSize: '1rem', marginBottom: 10 }}>{t('studio_checklist', 'Tekshiruv xulosasi')}:</h4>
            {issues.length === 0 ? (
              <div className="studio-alert is-ok">
                <CheckCircle2 size={20} aria-hidden="true" />
                <div>
                  <strong>{t('studio_ready_title', 'Barcha savollar to‘g‘ri shakllantirilgan!')}</strong>
                  <p style={{ margin: 0, fontSize: '0.85rem' }}>
                    {t('studio_ready', '{n} ta savol nashr qilishga tayyor').replace('{n}', String(questionCount))}
                  </p>
                </div>
              </div>
            ) : (
              <div className="studio-alert is-bad" style={{ flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <AlertTriangle size={18} aria-hidden="true" />
                  <strong>{t('studio_issues_count', '{n} ta muammoni to‘g‘rilash lozim').replace('{n}', String(issues.length))}</strong>
                </div>
                <div className="st-fast-paster__diag-pills">
                  {diagnostics?.issues?.length
                    ? diagnostics.issues.map((iss, idx) => (
                        <button
                          key={idx}
                          type="button"
                          className="st-diag-btn is-missing_key"
                          onClick={() => jumpToStudioDiagnostic(iss)}
                        >
                          {iss.question_number != null ? `#${iss.question_number}` : `B${Math.max(1, iss.block_index + 1)}`} ·{' '}
                          {t(`fp_err_${iss.error_code}`, iss.message)}
                        </button>
                      ))
                    : issues.map((i, k) => (
                        <button
                          key={k}
                          type="button"
                          className="st-diag-btn is-missing_key"
                          onClick={() =>
                            jumpToStudioDiagnostic({
                              block_index: i.block,
                              question_index: null,
                              item_index: null,
                              question_number: i.number,
                              field: 'answer',
                              error_code: i.code,
                              option_index: i.option,
                            })
                          }
                        >
                          {i.block >= 0 && `${t('studio_block', 'Guruh')} ${i.block + 1}`}
                          {i.number != null && ` · ${t('cd_question', 'Savol')} ${i.number}`}: {t(`studio_issue_${i.code}`, i.code)}
                        </button>
                      ))}
                </div>
              </div>
            )}
          </div>

          <div className="studio-sticky-bar">
            <button type="button" className="btn ghost" onClick={() => setWizardStep(2)}>
              <ChevronLeft size={14} aria-hidden="true" /> {t('studio_step_questions', '2. Savollar')}
            </button>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" disabled={busy !== null || locked} onClick={() => void save()}>
                <Save size={15} aria-hidden="true" /> {t('studio_save_draft', 'Qoralama sifatida saqlash')}
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={busy !== null || issues.length > 0 || blocks.length === 0 || locked}
                onClick={() => void publish()}
              >
                <Send size={15} aria-hidden="true" />{' '}
                {published ? t('studio_republish', 'Qayta nashr qilish') : t('studio_publish', 'Nashr qilish')}
              </button>
              {published && detail && (
                <button type="button" className="st-btn-3d st-btn-3d--indigo" onClick={() => setAssignOpen(true)}>
                  <Share2 size={15} aria-hidden="true" /> {t('studio_assign', 'Guruhga biriktirish')}
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      <LivePreviewModal
        open={livePreviewModalOpen}
        testId={detail?.test.id}
        dirty={dirty}
        title={meta.title}
        blocks={blocks}
        onClose={() => setLivePreviewModalOpen(false)}
      />

      {bankOpen && (
        <QuestionBank
          subject={meta.subject}
          excludeTest={detail?.test.id}
          onClose={() => setBankOpen(false)}
          onInsert={(items) => {
            editBlocks([...blocks, ...blocksFromBank(items, nextNumber(blocks))]);
            setBankOpen(false);
            setNotice(t('studio_bank_inserted').replace('{n}', String(items.length)));
          }}
        />
      )}
      {assignOpen && detail && (
        <AssignDialog
          testId={detail.test.id}
          testTitle={detail.test.title}
          links={detail.links}
          assignments={detail.assignments}
          onClose={() => {
            setAssignOpen(false);
            if (justPublished) void navigate(location.pathname, { replace: true, state: null });
          }}
          onAssigned={(a) =>
            setDetail((d) => (d ? { ...d, assignments: [...d.assignments.filter((x) => x.group_id !== a.group_id), a] } : d))
          }
        />
      )}
    </div>
  );
}
