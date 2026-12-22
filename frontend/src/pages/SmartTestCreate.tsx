import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Award,
  Check,
  Copy,
  ExternalLink,
  FileJson,
  Layers,
  Lock,
  PenLine,
  Plus,
  QrCode,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  Upload,
  Zap,
} from 'lucide-react';
import ClassroomQrModal from '../components/ClassroomQrModal';
import FastPasterWorkbench from '../components/studio/FastPasterWorkbench';
import AssignDialog from '../components/studio/AssignDialog';
import { useLang } from '../i18n/LangContext';
import { api, type ApiError } from '../lib/api';
import {
  parseAndValidateSimpleJson,
  SIMPLE_JSON_TEMPLATE_STRING,
  STARTER_ENGLISH_RASH_TEMPLATE_STRING,
  STARTER_UZBEK_RASH_TEMPLATE_STRING,
} from '../lib/simpleJsonImport';
import {
  newKey,
  STUDIO_SUBJECTS,
  StudioApi,
  type FastPastePreviewResult,
  type RashLibraryEntry,
  type SectionCode,
  type StudioBlock,
} from '../lib/studio';

const DRAFT_STORAGE_KEY = 'grandec_smart_test_draft_v3';

type CreateMode = 'fast_paste' | 'json' | 'manual';

interface ManualQuestionDraft {
  id: string;
  text: string;
  options: { A: string; B: string; C: string; D: string };
  correct: 'A' | 'B' | 'C' | 'D';
  explanation: string;
  points: number;
}

const SUBJECT_LABELS: Record<string, string> = {
  uzbek: 'Ona tili va adabiyot',
  chemistry: 'Kimyo',
  biology: 'Biologiya',
  law: 'Huquqshunoslik',
  english: 'Ingliz tili (Multilevel)',
};

function nextWeekDueIso(): string {
  return new Date(Date.now() + 7 * 86400 * 1000).toISOString();
}

function makeManualQuestion(seed: number): ManualQuestionDraft {
  return {
    id: `mq_${Date.now().toString(36)}_${seed}_${Math.random().toString(36).slice(2, 6)}`,
    text: '',
    options: { A: '', B: '', C: '', D: '' },
    correct: 'A',
    explanation: '',
    points: 1,
  };
}

const SAMPLE_DEFAULT = `1. Alisher Navoiy qachon va qayerda tavallud topgan?
A) 1483-yil Andijonda
B) 1441-yil 9-fevralda Hirotda
C) 1336-yil Keshda
D) 1530-yil Kobulda

2. "O'tkan kunlar" romanining muallifi kim?
A) Cho'lpon
B) Fitrat
C) Abdulla Qodiriy
D) Oybek`;

interface SmartTestDraft {
  mode?: CreateMode;
  subject?: string;
  title?: string;
  timeLimit?: number;
  enableRash?: boolean;
  strictAntiCheat?: boolean;
  accessType?: 'PUBLIC' | 'PRO_ONLY' | 'STUDENTS_ONLY';
  assignedGroupId?: string;
  autoArchive?: boolean;
  accessPin?: string;
  customCode?: string;
  rawText?: string;
  answerKeyText?: string;
  jsonText?: string;
  manualQuestions?: ManualQuestionDraft[];
  savedAt?: number;
}

function loadDraft(): SmartTestDraft | null {
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SmartTestDraft;
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

export default function SmartTestCreate() {
  const { t } = useLang();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const paramGroupId = searchParams.get('groupId');

  const [initialDraft] = useState<SmartTestDraft | null>(() => loadDraft());
  const [draftNotice, setDraftNotice] = useState<boolean>(() =>
    Boolean(initialDraft?.rawText || initialDraft?.jsonText || initialDraft?.manualQuestions?.length),
  );

  const [mode, setMode] = useState<CreateMode>(
    initialDraft?.mode && ['fast_paste', 'json', 'manual'].includes(initialDraft.mode)
      ? initialDraft.mode
      : 'fast_paste',
  );
  const [subject, setSubject] = useState<string>(
    initialDraft?.subject && STUDIO_SUBJECTS.includes(initialDraft.subject as (typeof STUDIO_SUBJECTS)[number])
      ? initialDraft.subject
      : 'uzbek',
  );
  const [title, setTitle] = useState(initialDraft?.title ?? '');
  const [timeLimit, setTimeLimit] = useState<number>(
    typeof initialDraft?.timeLimit === 'number' ? initialDraft.timeLimit : 30,
  );
  const [enableRash, setEnableRash] = useState<boolean>(Boolean(initialDraft?.enableRash));
  const [strictAntiCheat, setStrictAntiCheat] = useState(Boolean(initialDraft?.strictAntiCheat));
  const [accessType, setAccessType] = useState<'PUBLIC' | 'PRO_ONLY' | 'STUDENTS_ONLY'>(
    initialDraft?.accessType ?? 'PUBLIC',
  );
  const [assignedGroupId, setAssignedGroupId] = useState<string>(initialDraft?.assignedGroupId ?? '');
  const [groups, setGroups] = useState<{ id: number; name: string; student_count: number }[]>([]);
  const [autoArchive, setAutoArchive] = useState(Boolean(initialDraft?.autoArchive));
  const [accessPin, setAccessPin] = useState(initialDraft?.accessPin ?? '');
  const [customCode, setCustomCode] = useState(initialDraft?.customCode ?? '');
  const [section, setSection] = useState<SectionCode>('GENERAL');

  // Fast Paste state
  const [rawText, setRawText] = useState(initialDraft?.rawText ?? SAMPLE_DEFAULT);
  const [answerKeyText, setAnswerKeyText] = useState(initialDraft?.answerKeyText ?? '1-B, 2-C');
  const [preview, setPreview] = useState<FastPastePreviewResult | null>(null);

  // JSON Import state
  const [jsonText, setJsonText] = useState(initialDraft?.jsonText ?? '');
  const [copiedTemplate, setCopiedTemplate] = useState(false);
  const [jsonFileUploading, setJsonFileUploading] = useState(false);
  const [jsonServerError, setJsonServerError] = useState<string | null>(null);

  // Manual Editor state
  const [manualQuestions, setManualQuestions] = useState<ManualQuestionDraft[]>(() =>
    initialDraft?.manualQuestions?.length ? initialDraft.manualQuestions : [makeManualQuestion(1), makeManualQuestion(2)],
  );

  const [busy, setBusy] = useState<'publish' | 'draft' | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [createdResult, setCreatedResult] = useState<{
    test_id: number;
    mock_code: string;
    share_url: string;
    title: string;
    questions_count: number;
    enable_rash: boolean;
  } | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [assignFor, setAssignFor] = useState<RashLibraryEntry | null>(null);
  const [assignLoading, setAssignLoading] = useState(false);

  const jsonValidation = useMemo(() => parseAndValidateSimpleJson(jsonText), [jsonText]);

  const manualBuild = useMemo(() => {
    const errors: string[] = [];
    const validItems: {
      number: number;
      text: string;
      options: string[];
      answer: 'A' | 'B' | 'C' | 'D';
      explanation: string;
      points: number;
    }[] = [];

    manualQuestions.forEach((mq, idx) => {
      const qNum = idx + 1;
      const stem = mq.text.trim();
      const opts = (['A', 'B', 'C', 'D'] as const).map((k) => mq.options[k].trim());
      const nonEmptyCount = opts.filter(Boolean).length;
      if (!stem) {
        errors.push(`${qNum}-savolda savol matnini kiriting`);
        return;
      }
      if (nonEmptyCount < 2) {
        errors.push(`${qNum}-savolda kamida 2 ta variant kiriting`);
        return;
      }
      const correctIdx = ['A', 'B', 'C', 'D'].indexOf(mq.correct);
      if (correctIdx < 0 || !opts[correctIdx]) {
        errors.push(`${qNum}-savolda belgilangan to‘g‘ri javob (${mq.correct}) bo‘sh bo‘lmasligi kerak`);
        return;
      }
      // Keep contiguous populated options in A..D order mapped properly
      const filledLetters: string[] = [];
      const filledOpts: string[] = [];
      (['A', 'B', 'C', 'D'] as const).forEach((letter) => {
        const val = mq.options[letter].trim();
        if (val) {
          filledLetters.push(letter);
          filledOpts.push(val);
        }
      });
      const remappedIdx = filledLetters.indexOf(mq.correct);
      const remappedLetter = String.fromCharCode(65 + (remappedIdx >= 0 ? remappedIdx : 0)) as 'A' | 'B' | 'C' | 'D';
      validItems.push({
        number: qNum,
        text: stem,
        options: filledOpts,
        answer: remappedLetter,
        explanation: mq.explanation.trim(),
        points: Math.max(1, Number(mq.points) || 1),
      });
    });

    const blocks: StudioBlock[] = validItems.length
      ? [
          {
            key: newKey(),
            type: 'mcq',
            title: '',
            section: subject === 'english' ? 'READING' : 'GENERAL',
            passage: '',
            instructions: '',
            gap_text: '',
            options: [],
            questions: validItems.map((it) => ({
              ...it,
              multiple_answers: false,
            })),
          },
        ]
      : [];

    return {
      valid: errors.length === 0 && validItems.length > 0,
      errors,
      validCount: validItems.length,
      totalCount: manualQuestions.length,
      blocks,
    };
  }, [manualQuestions, subject]);

  useEffect(() => {
    api
      .get<{ id: number; name: string; student_count?: number }[]>('/api/v1/school/groups/')
      .then((res) => {
        if (Array.isArray(res)) {
          setGroups(res.map((g) => ({ id: g.id, name: g.name, student_count: g.student_count || 0 })));
          if (paramGroupId) {
            setAssignedGroupId(paramGroupId);
            setAccessType('STUDENTS_ONLY');
          } else if (res.length > 0) {
            setAssignedGroupId((prev) => (prev ? prev : String(res[0].id)));
          }
        }
      })
      .catch(() => {});
  }, [paramGroupId]);

  useEffect(() => {
    if (createdResult) return undefined;
    const timer = window.setTimeout(() => {
      try {
        window.localStorage.setItem(
          DRAFT_STORAGE_KEY,
          JSON.stringify({
            mode,
            subject,
            title,
            timeLimit,
            enableRash,
            strictAntiCheat,
            accessType,
            assignedGroupId,
            autoArchive,
            accessPin,
            customCode,
            rawText,
            answerKeyText,
            jsonText,
            manualQuestions,
            savedAt: Date.now(),
          } satisfies SmartTestDraft),
        );
      } catch {
        /* ignore quota errors */
      }
    }, 600);
    return () => window.clearTimeout(timer);
  }, [
    mode,
    subject,
    title,
    timeLimit,
    enableRash,
    strictAntiCheat,
    accessType,
    assignedGroupId,
    autoArchive,
    accessPin,
    customCode,
    rawText,
    answerKeyText,
    jsonText,
    manualQuestions,
    createdResult,
  ]);

  const clearDraft = () => {
    setDraftNotice(false);
    setCreatedResult(null);
    setTitle('');
    setRawText('');
    setAnswerKeyText('');
    setJsonText('');
    setJsonServerError(null);
    setManualQuestions([makeManualQuestion(1), makeManualQuestion(2)]);
    setCustomCode('');
    setAccessPin('');
    setErrorMsg(null);
    try {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch {
      /* ignore */
    }
  };

  const copyToClipboard = (text: string, type: 'link' | 'code' | 'template') => {
    void navigator.clipboard?.writeText(text).catch(() => {});
    if (type === 'link') {
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2200);
    } else if (type === 'code') {
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2200);
    } else {
      setCopiedTemplate(true);
      window.setTimeout(() => setCopiedTemplate(false), 2200);
    }
  };

  const syncMetaFromJson = (meta: {
    title?: string;
    subject?: string;
    duration_minutes?: number;
    enable_rash?: boolean;
  }) => {
    if (meta.title && !title.trim()) setTitle(meta.title);
    if (meta.subject && STUDIO_SUBJECTS.includes(meta.subject as (typeof STUDIO_SUBJECTS)[number])) {
      setSubject(meta.subject);
    }
    if (typeof meta.duration_minutes === 'number') {
      setTimeLimit(meta.duration_minutes);
    }
    if (typeof meta.enable_rash === 'boolean') {
      setEnableRash(meta.enable_rash);
    }
  };

  const handleLoadJsonSample = (templateStr: string = SIMPLE_JSON_TEMPLATE_STRING) => {
    setJsonText(templateStr);
    setJsonServerError(null);
    const parsed = parseAndValidateSimpleJson(templateStr);
    syncMetaFromJson(parsed.meta);
  };

  const handleJsonFileUpload = async (file: File | undefined) => {
    if (!file) return;
    setJsonFileUploading(true);
    setJsonServerError(null);
    setErrorMsg(null);
    try {
      const content = (await file.text()).replace(/^\uFEFF/, '');
      setJsonText(content);
      const localCheck = parseAndValidateSimpleJson(content);
      syncMetaFromJson(localCheck.meta);
      if (localCheck.valid) {
        const effSubject = localCheck.meta.subject || subject;
        const res = await StudioApi.importFile(file, effSubject === 'english' ? 'READING' : 'GENERAL');
        if (res.title && !title.trim()) setTitle(res.title);
        if (res.subject && STUDIO_SUBJECTS.includes(res.subject as (typeof STUDIO_SUBJECTS)[number])) {
          setSubject(res.subject);
        }
        if (typeof res.duration_minutes === 'number') setTimeLimit(res.duration_minutes);
        if (typeof res.enable_rash === 'boolean') setEnableRash(res.enable_rash);
      }
    } catch (e) {
      const apiErr = e as ApiError;
      setJsonServerError(apiErr?.message || 'JSON faylni tekshirishda xatolik yuz berdi');
    } finally {
      setJsonFileUploading(false);
    }
  };

  const resolveAudience = () =>
    accessType === 'STUDENTS_ONLY'
      ? ('GROUP_ONLY' as const)
      : accessType === 'PRO_ONLY'
      ? ('GROUP_AND_SUBSCRIBERS' as const)
      : ('PUBLIC_FREE' as const);

  const openInStudioBuilder = async (
    blocks: StudioBlock[],
    metaOverride?: { title?: string; subject?: string; duration_minutes?: number; enable_rash?: boolean },
  ) => {
    if (!blocks.length || busy) return;
    setBusy('draft');
    setErrorMsg(null);
    const effectiveSubject = metaOverride?.subject ?? subject;
    const effectiveTime =
      typeof metaOverride?.duration_minutes === 'number'
        ? metaOverride.duration_minutes
        : Number.isFinite(Number(timeLimit))
        ? Math.max(0, Number(timeLimit))
        : 30;
    const effectiveRash =
      typeof metaOverride?.enable_rash === 'boolean' ? metaOverride.enable_rash : enableRash;
    try {
      const resolvedTitle =
        title.trim() ||
        metaOverride?.title ||
        `${SUBJECT_LABELS[effectiveSubject] || effectiveSubject} — ${preview?.stats.total_questions ?? blocks.reduce((a, b) => a + (b.questions?.length || 0), 0)}`;
      const detail = await StudioApi.create({
        title: resolvedTitle,
        subject: effectiveSubject,
        time_limit_minutes: effectiveTime,
        enable_rash: effectiveRash,
        audience: resolveAudience(),
        blocks,
      });
      try {
        window.localStorage.removeItem(DRAFT_STORAGE_KEY);
      } catch {
        /* ignore */
      }
      navigate(`/teacher/studio/${detail.test.id}/edit`);
    } catch (e) {
      const apiErr = e as ApiError;
      setErrorMsg(apiErr?.message || t('err_retry_js'));
    } finally {
      setBusy(null);
    }
  };

  const handlePublish = async (
    blocks: StudioBlock[],
    hasIssues: boolean,
    hasConflicts: boolean,
    metaOverride?: { title?: string; subject?: string; duration_minutes?: number; enable_rash?: boolean },
  ) => {
    if (!blocks.length || busy) return;
    if (hasConflicts) {
      setErrorMsg(t('fp_block_conflicts', 'Ziddiyatli javob kalitlari bor! Avval o‘ng oynadagi qizil belgilangan savollarni hal qiling.'));
      return;
    }
    if (hasIssues) {
      setErrorMsg(t('fp_block_issues', 'Barcha savollarda matn va javob kaliti to‘liq bo‘lishi shart (taxminiy kalit qo‘yilmaydi).'));
      return;
    }

    setBusy('publish');
    setErrorMsg(null);
    const totalCount = blocks.reduce((acc, b) => acc + (b.questions?.length || 0), 0);
    const effectiveSubject = metaOverride?.subject ?? subject;
    const effectiveTime =
      typeof metaOverride?.duration_minutes === 'number' ? metaOverride.duration_minutes : Number(timeLimit) || 0;
    const effectiveRash =
      typeof metaOverride?.enable_rash === 'boolean' ? metaOverride.enable_rash : enableRash;
    const resolvedTitle =
      title.trim() ||
      metaOverride?.title ||
      `${SUBJECT_LABELS[effectiveSubject] || effectiveSubject} — ${totalCount}`;

    const isPureSingleMcq =
      blocks.every((b) => b.type === 'mcq') &&
      blocks.every((b) => (b.questions || []).every((q) => !q.multiple_answers && !q.answer.includes(',')));

    try {
      if (isPureSingleMcq) {
        const flatQuestions = blocks.flatMap((b) =>
          (b.questions || []).map((q) => ({
            order: q.number,
            text: q.text,
            choices: q.options.map((text, idx) => ({ code: String.fromCharCode(65 + idx), text })),
            correct_answer: q.answer,
            explanation: q.explanation || '',
            points: q.points ?? 1,
          })),
        );
        const passageText = blocks.map((b) => b.passage.trim()).filter(Boolean).join('\n\n');
        const res = await api.post<{
          success: boolean;
          test_id: number;
          mock_code: string;
          title: string;
          questions_count: number;
          enable_rash?: boolean;
        }>('/api/tests/smart-create/', {
          test_title: resolvedTitle,
          subject: effectiveSubject,
          time_limit_minutes: effectiveTime,
          enable_rash: effectiveRash,
          is_strict_mode: strictAntiCheat,
          strict_anti_cheat: strictAntiCheat,
          access_type: accessType,
          assigned_group_id: assignedGroupId ? Number(assignedGroupId) : undefined,
          auto_archive_on_completion: autoArchive,
          access_pin: accessPin.trim() || undefined,
          custom_code: customCode.trim() || undefined,
          reading_passage: passageText,
          questions: flatQuestions,
        });
        if (assignedGroupId) {
          await StudioApi.assign(res.test_id, { group_id: Number(assignedGroupId), due_at: nextWeekDueIso() }).catch(() => {});
        }
        setCreatedResult({
          test_id: res.test_id,
          mock_code: res.mock_code,
          share_url: `${window.location.origin}/tests/${res.test_id}`,
          title: res.title,
          questions_count: res.questions_count,
          enable_rash: Boolean(res.enable_rash ?? effectiveRash),
        });
        setQrOpen(true);
      } else {
        const created = await StudioApi.create({
          title: resolvedTitle,
          subject: effectiveSubject,
          time_limit_minutes: effectiveTime,
          enable_rash: effectiveRash,
          audience: resolveAudience(),
          blocks,
        });
        const published = await StudioApi.publish(created.test.id);
        if (assignedGroupId) {
          await StudioApi.assign(published.test.id, { group_id: Number(assignedGroupId), due_at: nextWeekDueIso() }).catch(() => {});
        }
        setCreatedResult({
          test_id: published.test.id,
          mock_code: published.test.mock_code || published.links.join_code,
          share_url: `${window.location.origin}/tests/${published.test.id}`,
          title: published.test.title,
          questions_count: totalCount,
          enable_rash: Boolean(published.test.enable_rash ?? effectiveRash),
        });
        setQrOpen(true);
      }
      setDraftNotice(false);
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch (e) {
      const apiErr = e as ApiError;
      setErrorMsg(apiErr?.message || t('err_retry_js'));
    } finally {
      setBusy(null);
    }
  };

  const updateManualQuestion = (idx: number, patch: Partial<ManualQuestionDraft>) => {
    setManualQuestions((prev) => prev.map((q, i) => (i === idx ? { ...q, ...patch } : q)));
  };

  const updateManualOption = (idx: number, letter: 'A' | 'B' | 'C' | 'D', value: string) => {
    setManualQuestions((prev) =>
      prev.map((q, i) => (i === idx ? { ...q, options: { ...q.options, [letter]: value } } : q)),
    );
  };

  return (
    <div className="st-smart-create">
      <div style={{ maxWidth: 1320, margin: '0 auto', display: 'grid', gap: 18 }}>
        <header className="gx-page-header">
          <div>
            <Link to="/tests" className="muted small">
              <ArrowLeft size={14} aria-hidden="true" /> {t('tests')}
            </Link>
            <h1 className="st-font-display" style={{ fontSize: 'clamp(1.65rem, 3vw, 2.25rem)', margin: '4px 0 0' }}>
              {t('x_smart_title')}
            </h1>
          </div>
          <div className="gx-page-actions">
            <Link to="/teacher/studio" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              {t('studio_title')}
            </Link>
            <Link to="/teacher/ai-converter" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
              {t('nav_converter')}
            </Link>
          </div>
        </header>

        {draftNotice && !createdResult && (
          <div className="studio-alert is-warn" role="status" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
            <span>💾 {t('fp_draft_restored', 'Avvalgi kiritilgan test qoralamasi avtomatik tiklandi.')}</span>
            <button type="button" className="btn sm ghost" onClick={clearDraft}>
              {t('studio_draft_discard_btn', 'Tozalash')}
            </button>
          </div>
        )}

        {createdResult && (
          <section className="st-card" style={{ borderColor: 'var(--st-emerald-border)', textAlign: 'center', display: 'grid', gap: 16 }}>
            <div style={{ display: 'inline-flex', margin: '0 auto', width: 56, height: 56, borderRadius: '50%', background: 'var(--st-emerald-soft)', color: 'var(--st-emerald)', alignItems: 'center', justifyContent: 'center' }}>
              <Check size={28} />
            </div>
            <h2 style={{ margin: 0 }}>{t('x_smart_published')}</h2>
            <p className="muted" style={{ margin: 0, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span>
                {createdResult.title} · {createdResult.questions_count} {t('converter_questions', 'ta savol')}
              </span>
              {createdResult.enable_rash && (
                <span className="st-pill st-pill--emerald">RASH (A+..C) yoqilgan ✓</span>
              )}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))', gap: 12 }}>
              <div className="st-card" style={{ background: 'var(--st-bg-elevated)' }}>
                <div className="muted small">{t('fp_mock_pin', 'Tezkor ulanish kodi')}</div>
                <div className="st-font-mono" style={{ fontSize: 24, fontWeight: 900, color: 'var(--st-emerald)', margin: '6px 0 10px' }}>
                  {createdResult.mock_code}
                </div>
                <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => copyToClipboard(createdResult.mock_code, 'code')}>
                  {copiedCode ? <Check size={14} /> : <Copy size={14} />}{' '}
                  {copiedCode ? t('copied', 'Nusxalandi!') : t('copy_code', 'Kodni nusxalash')}
                </button>
              </div>
              <div className="st-card" style={{ background: 'var(--st-bg-elevated)' }}>
                <div className="muted small">{t('fp_direct_link', 'To‘g‘ridan-to‘g‘ri havola')}</div>
                <div className="st-font-mono small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', margin: '8px 0 12px' }}>
                  {createdResult.share_url}
                </div>
                <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => copyToClipboard(createdResult.share_url, 'link')}>
                  {copiedLink ? <Check size={14} /> : <Copy size={14} />}{' '}
                  {copiedLink ? t('copied', 'Nusxalandi!') : t('copy_link', 'Havolani nusxalash')}
                </button>
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'center', gap: 10, flexWrap: 'wrap' }}>
              <a
                href={`https://t.me/share/url?url=${encodeURIComponent(createdResult.share_url)}&text=${encodeURIComponent(`${createdResult.title} · ${createdResult.mock_code}`)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="st-btn-3d st-btn-3d--indigo"
              >
                <Send size={15} /> {t('x_share_group')}
              </a>
              <button type="button" className="st-btn-3d st-btn-3d--amber" onClick={() => navigate(`/tests/${createdResult.test_id}`)}>
                {t('x_view_test')} <ExternalLink size={15} />
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => navigate(`/tests/${createdResult.test_id}/gradebook`)}>
                {t('x_view_gradebook')}
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={assignLoading}
                onClick={() => {
                  setAssignLoading(true);
                  void StudioApi.detail(createdResult.test_id)
                    .then((d) => setAssignFor({ id: d.test.id, title: d.test.title, links: d.links, assignments: d.assignments }))
                    .catch((e) => setErrorMsg(e instanceof Error ? e.message : t('err_retry_js')))
                    .finally(() => setAssignLoading(false));
                }}
              >
                <Send size={15} /> {assignLoading ? t('loading') : t('studio_assign')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={() => setQrOpen(true)}>
                <QrCode size={15} /> {t('x_class_qr')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={clearDraft}>
                + {t('studio_new_test', 'Yangi test')}
              </button>
            </div>
          </section>
        )}

        {createdResult && qrOpen && (
          <ClassroomQrModal
            isOpen={qrOpen}
            onClose={() => setQrOpen(false)}
            title={createdResult.title}
            code={createdResult.mock_code}
            webUrl={createdResult.share_url}
            tmaUrl={`https://t.me/uz_essaygrader_bot/app?startapp=test_${createdResult.test_id}`}
            subtitle={t('x_class_qr_hint')}
          />
        )}

        {assignFor && (
          <AssignDialog
            testId={assignFor.id}
            testTitle={assignFor.title}
            links={assignFor.links}
            assignments={assignFor.assignments}
            onClose={() => setAssignFor(null)}
          />
        )}

        {/* Settings & 1-Toggle RASH Card */}
        <section className="st-card" style={{ display: 'grid', gap: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 800 }}>
              <Sparkles size={16} color="var(--st-gold)" />
              <span>{t('x_test_settings')}</span>
            </div>
            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                minHeight: 44,
                padding: '8px 14px',
                borderRadius: 'var(--radius-md)',
                background: enableRash ? 'var(--st-emerald-soft)' : 'var(--st-bg-elevated)',
                border: `1px solid ${enableRash ? 'var(--st-emerald-border)' : 'var(--st-border-subtle)'}`,
                color: enableRash ? 'var(--st-emerald-text)' : 'var(--st-text-primary)',
                cursor: 'pointer',
                fontWeight: 700,
                fontSize: 13,
                transition: 'background-color var(--dur-fast) var(--ease-ui), border-color var(--dur-fast) var(--ease-ui)',
              }}
            >
              <input
                type="checkbox"
                checked={enableRash}
                onChange={(e) => setEnableRash(e.target.checked)}
              />
              <Award size={15} color={enableRash ? 'var(--st-emerald-text)' : 'var(--st-text-muted)'} />
              <span>RASH baholashni yoqish (A+, A, B+, B, C+, C)</span>
            </label>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(210px, 100%), 1fr))', gap: 12 }}>
            <label className="studio-field">
              <span>{t('studio_test_title', 'Test nomi')} *</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={t('studio_test_title_ph', 'Masalan: Kimyo — 15 talik oraliq nazorat')}
              />
            </label>
            <label className="studio-field">
              <span>Fan / yo‘nalish</span>
              <select value={subject} onChange={(e) => setSubject(e.target.value)}>
                {STUDIO_SUBJECTS.map((s) => (
                  <option key={s} value={s}>
                    {SUBJECT_LABELS[s] || s}
                  </option>
                ))}
              </select>
            </label>
            <label className="studio-field">
              <span>{t('studio_minutes', 'Vaqt limiti (daqiqa)')}</span>
              <input
                type="number"
                min={0}
                max={600}
                value={timeLimit}
                onChange={(e) => setTimeLimit(Math.max(0, Math.min(600, Number(e.target.value) || 0)))}
              />
            </label>
            <label className="studio-field">
              <span>{t('fp_custom_code', 'Maxsus kod (ixtiyoriy)')}</span>
              <input
                type="text"
                value={customCode}
                onChange={(e) => setCustomCode(e.target.value.toUpperCase())}
                placeholder="#MOCK-15"
              />
            </label>
            <label className="studio-field">
              <span>{t('fp_access_pin', 'Kirish PIN (ixtiyoriy)')}</span>
              <div style={{ position: 'relative' }}>
                <input
                  type="text"
                  maxLength={4}
                  value={accessPin}
                  onChange={(e) => setAccessPin(e.target.value.replace(/\D/g, ''))}
                  placeholder="1234"
                  style={{ paddingLeft: 32 }}
                />
                <Lock size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--st-text-muted)' }} />
              </div>
            </label>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
            <div className="st-chip-row" role="group" aria-label={t('studio_audience', 'Kirish huquqi')}>
              {(
                [
                  { type: 'PUBLIC', label: t('fp_access_public', 'Ommaviy') },
                  { type: 'PRO_ONLY', label: t('fp_access_pro', 'Faqat PRO') },
                  { type: 'STUDENTS_ONLY', label: t('fp_access_group', 'Faqat guruhim') },
                ] as const
              ).map((item) => (
                <button
                  key={item.type}
                  type="button"
                  className={`st-chip${accessType === item.type ? ' is-active' : ''}`}
                  onClick={() => setAccessType(item.type)}
                >
                  {item.label}
                </button>
              ))}
            </div>

            {groups.length > 0 && (
              <select
                value={assignedGroupId}
                onChange={(e) => setAssignedGroupId(e.target.value)}
                aria-label={t('groups')}
                style={{ maxWidth: 280 }}
              >
                <option value="">{t('fp_no_group_assign', 'Guruhga biriktirish (ixtiyoriy)')}</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.student_count})
                  </option>
                ))}
              </select>
            )}

            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <label className="st-fast-paster__check">
                <input type="checkbox" checked={strictAntiCheat} onChange={(e) => setStrictAntiCheat(e.target.checked)} />
                <ShieldAlert size={14} /> <span>{t('fp_strict_mode', 'Strict Anti-Cheat')}</span>
              </label>
              <label className="st-fast-paster__check">
                <input type="checkbox" checked={autoArchive} onChange={(e) => setAutoArchive(e.target.checked)} />
                <span>{t('fp_auto_archive', 'Avto-arxivlash')}</span>
              </label>
            </div>
          </div>
        </section>

        {/* Clean 3-Mode Segmented Builder Switcher */}
        <div
          role="tablist"
          aria-label="Test yaratish usuli"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 6,
            padding: 6,
            borderRadius: 'var(--radius-lg)',
            background: 'var(--st-bg-elevated)',
            border: '1px solid var(--st-border-subtle)',
          }}
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'fast_paste'}
            className={`st-chip${mode === 'fast_paste' ? ' is-active' : ''}`}
            style={{ flex: '1 1 180px', justifyContent: 'center', minHeight: 44 }}
            onClick={() => { setMode('fast_paste'); setErrorMsg(null); }}
          >
            <Zap size={14} /> Matn / Fayl (Fast Paste)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'json'}
            className={`st-chip${mode === 'json' ? ' is-active' : ''}`}
            style={{ flex: '1 1 180px', justifyContent: 'center', minHeight: 44 }}
            onClick={() => { setMode('json'); setErrorMsg(null); }}
          >
            <FileJson size={14} /> JSON orqali kiritish
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'manual'}
            className={`st-chip${mode === 'manual' ? ' is-active' : ''}`}
            style={{ flex: '1 1 180px', justifyContent: 'center', minHeight: 44 }}
            onClick={() => { setMode('manual'); setErrorMsg(null); }}
          >
            <PenLine size={14} /> Qo‘lda tez yaratish (<span className="tabular-nums">{manualBuild.validCount}/{manualBuild.totalCount}</span>)
          </button>
        </div>

        {errorMsg && (
          <div className="studio-alert is-bad" role="alert">
            {errorMsg}
          </div>
        )}

        {mode === 'fast_paste' && (
          <FastPasterWorkbench
            subject={subject}
            onSubjectChange={setSubject}
            title={title}
            timeLimitMinutes={timeLimit}
            rawText={rawText}
            onRawTextChange={setRawText}
            answerKeyText={answerKeyText}
            onAnswerKeyTextChange={setAnswerKeyText}
            section={section}
            onSectionChange={setSection}
            disabled={busy !== null}
            onPreviewChange={setPreview}
            onConverterHandoff={(res) => navigate(`/teacher/studio/${res.test_id}/edit`)}
            renderActions={({ blocks, hasIssues, hasConflicts }) => (
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'flex-end', width: '100%', paddingBottom: 'calc(4px + env(safe-area-inset-bottom, 0px))' }}>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral"
                  disabled={busy !== null || !blocks.length}
                  onClick={() => void openInStudioBuilder(blocks)}
                >
                  <Layers size={15} /> {t('fp_open_smart_builder', 'Smart Builder 3.0 da tahrirlash')}
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--emerald"
                  disabled={busy !== null || !blocks.length}
                  onClick={() => void handlePublish(blocks, hasIssues, hasConflicts)}
                >
                  <Zap size={15} /> {busy === 'publish' ? t('x_saving') : t('x_save_test_code')}
                </button>
              </div>
            )}
          />
        )}

        {mode === 'json' && (
          <section className="st-card" style={{ display: 'grid', gap: 14 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: '1.05rem', display: 'flex', alignItems: 'center', gap: 8 }}>
                  <FileJson size={18} color="var(--st-emerald)" /> JSON orqali tezkor import
                </h2>
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  Shablonni nusxalang, savollarni to‘ldiring yoki <code>.json</code> fayl yuklang — xatolar jonli ko‘rsatiladi.
                </p>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => copyToClipboard(SIMPLE_JSON_TEMPLATE_STRING, 'template')}
                >
                  {copiedTemplate ? <Check size={14} /> : <Copy size={14} />}{' '}
                  {copiedTemplate ? 'Nusxalandi ✓' : 'JSON shablonni nusxalash'}
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                  onClick={() => handleLoadJsonSample(SIMPLE_JSON_TEMPLATE_STRING)}
                >
                  <Sparkles size={14} /> Namuna yuklash
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => handleLoadJsonSample(STARTER_UZBEK_RASH_TEMPLATE_STRING)}
                >
                  <Sparkles size={14} /> {t('s3b_starter_uzbek')}
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => handleLoadJsonSample(STARTER_ENGLISH_RASH_TEMPLATE_STRING)}
                >
                  <Sparkles size={14} /> {t('s3b_starter_english')}
                </button>
                <label className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" style={{ cursor: 'pointer' }}>
                  <Upload size={14} /> {jsonFileUploading ? 'Yuklanmoqda...' : '.json fayl yuklash'}
                  <input
                    type="file"
                    accept=".json,application/json"
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.currentTarget.value = '';
                      void handleJsonFileUpload(f);
                    }}
                  />
                </label>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(340px, 100%), 1fr))', gap: 14 }}>
              <div style={{ display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontWeight: 700, fontSize: 13 }}>JSON matni</span>
                  {jsonText.trim() && (
                    <span
                      className={`st-pill tabular-nums ${jsonValidation.valid ? 'st-pill--emerald' : 'st-pill--amber'}`}
                      style={jsonValidation.valid ? { color: 'var(--st-emerald-text)' } : undefined}
                    >
                      {jsonValidation.valid
                        ? `${jsonValidation.validCount} ta savol tayyor ✓`
                        : `${jsonValidation.validCount}/${jsonValidation.totalCount} tayyor`}
                    </span>
                  )}
                </div>
                <textarea
                  rows={16}
                  value={jsonText}
                  onChange={(e) => {
                    setJsonText(e.target.value);
                    setJsonServerError(null);
                  }}
                  placeholder={SIMPLE_JSON_TEMPLATE_STRING}
                  className="st-font-mono"
                  style={{ fontSize: 12.5, lineHeight: 1.5, width: '100%' }}
                />
              </div>

              <div style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
                <span style={{ fontWeight: 700, fontSize: 13 }}>Tekshiruv va jonli ko‘rinish</span>

                {jsonServerError && (
                  <div className="studio-alert is-bad" role="alert">
                    {jsonServerError}
                  </div>
                )}

                {jsonValidation.errors.length > 0 && (
                  <div className="studio-alert is-bad" role="alert" style={{ display: 'grid', gap: 4 }}>
                    <strong>Topilgan xatolar ({jsonValidation.errors.length}):</strong>
                    <ul style={{ margin: 0, paddingLeft: 18 }}>
                      {jsonValidation.errors.map((err, i) => (
                        <li key={i}>{err}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {!jsonText.trim() ? (
                  <div className="st-card" style={{ background: 'var(--st-bg-elevated)', textAlign: 'center', padding: 24 }}>
                    <p className="muted small" style={{ margin: 0 }}>
                      Chap tomonga JSON joylang yoki yuqoridagi <strong>“Namuna yuklash”</strong> tugmasini bosing.
                    </p>
                  </div>
                ) : jsonValidation.questions.length > 0 ? (
                  <div style={{ display: 'grid', gap: 8, maxHeight: 390, overflowY: 'auto', paddingRight: 4 }}>
                    {jsonValidation.questions.map((q) => (
                      <div
                        key={q.number}
                        style={{
                          padding: 12,
                          borderRadius: 12,
                          background: 'var(--st-bg-elevated)',
                          border: '1px solid var(--st-border-subtle)',
                          display: 'grid',
                          gap: 6,
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                          <strong style={{ fontSize: 13 }}>{q.number}. {q.text}</strong>
                          <span className="st-pill st-pill--emerald">{q.correct}</span>
                        </div>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 4, fontSize: 12 }}>
                          {Object.entries(q.optionsMap).map(([letter, val]) => (
                            <div
                              key={letter}
                              style={{
                                padding: '4px 8px',
                                borderRadius: 8,
                                background: letter === q.correct ? 'var(--st-emerald-soft)' : 'transparent',
                                fontWeight: letter === q.correct ? 700 : 400,
                              }}
                            >
                              <strong>{letter})</strong> {val}
                            </div>
                          ))}
                        </div>
                        {q.explanation && (
                          <p className="muted small" style={{ margin: 0, fontSize: 11.5 }}>
                            Izoh: {q.explanation}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>

            <div
              style={{
                display: 'flex',
                gap: 10,
                flexWrap: 'wrap',
                justifyContent: 'flex-end',
                borderTop: '1px solid var(--st-border-subtle)',
                paddingTop: 14,
                paddingBottom: 'calc(6px + env(safe-area-inset-bottom, 0px))',
              }}
            >
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral"
                disabled={busy !== null || !jsonValidation.valid}
                onClick={() => void openInStudioBuilder(jsonValidation.blocks, jsonValidation.meta)}
              >
                <Layers size={15} /> Smart Builder 3.0 da tahrirlash
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={busy !== null || !jsonValidation.valid}
                onClick={() =>
                  void handlePublish(
                    jsonValidation.blocks,
                    !jsonValidation.valid,
                    false,
                    jsonValidation.meta,
                  )
                }
              >
                <Zap size={15} /> {busy === 'publish' ? t('x_saving') : `Saqlash va nashr qilish (${jsonValidation.validCount})`}
              </button>
            </div>
          </section>
        )}

        {mode === 'manual' && (
          <section className="st-card" style={{ display: 'grid', gap: 14 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: '1.05rem', display: 'flex', alignItems: 'center', gap: 8 }}>
                  <PenLine size={18} color="var(--st-emerald)" /> Qo‘lda tez test tuzish
                </h2>
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  Savol matni, A–D variantlar va to‘g‘ri javobni belgilang — bir bosishda nashr qiling.
                </p>
              </div>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                onClick={() => setManualQuestions((prev) => [...prev, makeManualQuestion(prev.length + 1)])}
              >
                <Plus size={14} /> Savol qo‘shish
              </button>
            </div>

            <div style={{ display: 'grid', gap: 12 }}>
              {manualQuestions.map((mq, idx) => (
                <div
                  key={mq.id}
                  style={{
                    padding: 14,
                    borderRadius: 14,
                    background: 'var(--st-bg-elevated)',
                    border: '1px solid var(--st-border-subtle)',
                    display: 'grid',
                    gap: 10,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <strong>{idx + 1}-savol</strong>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                        <span className="muted">Ball:</span>
                        <input
                          type="number"
                          min={1}
                          max={20}
                          value={mq.points}
                          onChange={(e) => updateManualQuestion(idx, { points: Math.max(1, Number(e.target.value) || 1) })}
                          style={{ width: 64 }}
                        />
                      </label>
                      {manualQuestions.length > 1 && (
                        <button
                          type="button"
                          className="btn sm ghost"
                          aria-label="Savolni o‘chirish"
                          onClick={() => setManualQuestions((prev) => prev.filter((_, i) => i !== idx))}
                        >
                          <Trash2 size={14} />
                        </button>
                      )}
                    </div>
                  </div>

                  <textarea
                    rows={2}
                    placeholder={`${idx + 1}-savol matnini yozing...`}
                    value={mq.text}
                    onChange={(e) => updateManualQuestion(idx, { text: e.target.value })}
                  />

                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(220px, 100%), 1fr))', gap: 8 }}>
                    {(['A', 'B', 'C', 'D'] as const).map((letter) => {
                      const isCorrect = mq.correct === letter;
                      return (
                        <div key={letter} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <button
                            type="button"
                            className={`st-chip${isCorrect ? ' is-active' : ''}`}
                            style={{ minWidth: 36, justifyContent: 'center', paddingInline: 10 }}
                            title={`${letter} ni to‘g‘ri javob deb belgilash`}
                            onClick={() => updateManualQuestion(idx, { correct: letter })}
                          >
                            {letter}
                          </button>
                          <input
                            type="text"
                            placeholder={`${letter} varianti`}
                            value={mq.options[letter]}
                            onChange={(e) => updateManualOption(idx, letter, e.target.value)}
                          />
                        </div>
                      );
                    })}
                  </div>

                  <input
                    type="text"
                    placeholder="Izoh (ixtiyoriy — natijada o‘quvchiga ko‘rsatiladi)"
                    value={mq.explanation}
                    onChange={(e) => updateManualQuestion(idx, { explanation: e.target.value })}
                  />
                </div>
              ))}
            </div>

            {manualBuild.errors.length > 0 && (
              <div className="studio-alert is-warn">
                <span>{manualBuild.errors[0]}</span>
              </div>
            )}

            <div
              style={{
                display: 'flex',
                gap: 10,
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                borderTop: '1px solid var(--st-border-subtle)',
                paddingTop: 14,
                paddingBottom: 'calc(6px + env(safe-area-inset-bottom, 0px))',
              }}
            >
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                onClick={() => setManualQuestions((prev) => [...prev, makeManualQuestion(prev.length + 1)])}
              >
                <Plus size={14} /> Yana savol qo‘shish
              </button>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral"
                  disabled={busy !== null || !manualBuild.valid}
                  onClick={() => void openInStudioBuilder(manualBuild.blocks)}
                >
                  <Layers size={15} /> Smart Builder 3.0 da tahrirlash
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--emerald"
                  disabled={busy !== null || !manualBuild.valid}
                  onClick={() => void handlePublish(manualBuild.blocks, !manualBuild.valid, false)}
                >
                  <Zap size={15} /> {busy === 'publish' ? t('x_saving') : `Saqlash va nashr qilish (${manualBuild.validCount})`}
                </button>
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
