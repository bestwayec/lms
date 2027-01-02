import { memo, useCallback, useEffect, useMemo, useRef, useState, lazy, Suspense } from 'react';
import { insertAtSelection } from '../lib/insertAtSelection';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  ChevronLeft,
  ChevronRight,
  Check,
  FileText,
  LayoutGrid,
  Keyboard,
  AlertTriangle,
  ShieldAlert,
} from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import FeedbackPrompt from '../components/FeedbackPrompt';
import FormulaText from '../components/FormulaText';
import { api, Tests as TestsApi } from '../lib/api';
import { EcosystemApi } from '../ecosystem/api';
import ChemistryReferenceModal from '../ecosystem/cbt/ChemistryReferenceModal';
import {
  clearCbtFullDraft,
  loadCbtFullDraft,
  saveCbtFullDraft,
  shouldUseSplitScreen,
} from '../ecosystem/cbt/cbtDraftStorage';

const PeriodicTableModal = lazy(() => import('../components/PeriodicTableModal'));
const SolubilityTableModal = lazy(() => import('../components/SolubilityTableModal'));
const CalculatorModal = lazy(() => import('../components/CalculatorModal'));
import { examToolPolicy } from '../lib/examTools';
const StreakCelebrationModal = lazy(() =>
  import('../components/StreakBadge').then((m) => ({ default: m.StreakCelebrationModal }))
);
import AudioPlayerBar from '../components/AudioPlayerBar';
import {
  GapFillInput,
  MatchingInput,
  PassageCard,
  SectionNav,
  WrittenInput,
} from '../components/ExamQuestions';
import {
  clearDraft,
  formatClock,
  loadDraft,
  num,
  storeDraft,
  type DraftMap,
} from '../lib/testing';
import { cleanChoiceText } from '../lib/testParser';
import { hapticNotify, hapticSelect } from '../lib/haptics';
import { ClockIcon } from '../components/icons';
import confetti from 'canvas-confetti';
import { AttemptIntegrityApi, AttemptSyncApi, getTokens } from '../lib/api';
import {
  cacheExamData,
  getCachedExamData,
  saveAnswerOffline,
  syncOfflineBatch,
} from '../utils/offlineExam';
import {
  buildOfflineSyncAnswers,
  clearOfflineCbtSnapshot,
  loadOfflineCbtSnapshot,
  mergeOfflineAndServerAnswers,
  persistOfflineCbtSnapshot,
  recordAnswerTelemetry,
} from '../lib/offlineCbtStore';
import {
  classifyReliabilityError,
  computeServerRemainingSeconds,
  createInitialSyncTracker,
  markQuestionPending,
  reconcileServerAck,
  resolveCbtSubjectMeta,
  summarizeSubmitState,
  type CbtSyncTracker,
  type ServerAckPayload,
} from '../lib/cbtReliability';

interface Choice {
  id: number;
  text: string;
}

interface GapDef {
  position: number;
}

interface MatchingPromptDef {
  id: number;
  text: string;
  position: number;
}

interface MatchingOptionDef {
  id: number;
  text: string;
}

interface PassageDef {
  id: number;
  title: string;
  content: string;
  source?: string;
  order: number;
  audio_url?: string;
  audio_play_limit?: number | null;
}

interface SectionDef {
  id: number;
  name: string;
  code: string;
  order: number;
  duration_minutes: number;
  weight: string;
  audio_url?: string;
}

interface SectionProgressDef {
  section_id: number;
  remaining_seconds: number | null;
  is_expired: boolean;
  completed: boolean;
}

type QuestionType =
  | 'single'
  | 'multiple'
  | 'text'
  | 'gap_fill'
  | 'matching'
  | 'written'
  | 'matching_matrix'
  | 'dual_open_calc'
  | 'legal_case_study';

interface Question {
  id: number;
  text: string;
  passage: PassageDef | null;
  question_type: QuestionType;
  points: number;
  position: number;
  section_id: number | null;
  choices: Choice[];
  selected_choice_ids: number[];
  /** REST AttemptDetailSerializer currently omits text answers — drafts fill the gap. */
  text_answer?: string;
  gaps?: GapDef[];
  prompts?: MatchingPromptDef[];
  matching_options?: MatchingOptionDef[];
  written?: { min_words: number; max_words: number };
  gap_answers?: Record<string, string>;
  matching?: Record<string, number | null>;
  written_text?: string;
  written_word_count?: number;
  /** Practice/study attempts only — the API omits it for graded (strict) attempts. */
  explanation?: string;
}

interface AttemptDetail {
  id: number;
  test: number;
  test_title: string;
  status: string;
  time_limit_minutes?: number;
  is_timed?: boolean;
  remaining_seconds: number | null;
  questions: Question[];
  answered_count: number;
  sections?: SectionDef[];
  passages?: PassageDef[];
  section_progress?: SectionProgressDef[];
  subject?: string;
  exam_type?: string;
  is_english?: boolean;
  audio_url?: string;
  audio_play_limit?: number | null;
  session_token?: string;
  attempt_last_revision?: number;
  confirmed_question_ids?: number[];
  deadline?: string | null;
  server_time?: string | null;
  is_strict_mode?: boolean;
  mode?: string;
  study_mode?: string;
  assessment_category?: string;
  instant_feedback_enabled?: boolean;
  max_tab_switches?: number | null;
  integrity_score?: number;
  tab_switch_count?: number;
  copy_attempt_count?: number;
  auto_submitted_for_integrity?: boolean;
  violation_count?: number;
  cheating_detected?: boolean;
  linked_essay_topic?: {
    id: number;
    title: string;
    subject: string;
    time_limit_minutes: number;
  } | null;
}

interface SubmitResult {
  result_id?: number | null;
  attempt_id: number;
  total_questions: number;
  correct_answers: number;
  wrong_answers: number;
  unanswered: number;
  score: string | number;
  max_score: string | number;
  percentage: string | number;
  is_passed: boolean;
  time_taken_seconds: number;
  grading_status?: string;
  certificate_status?: string;
  scoring_version?: string;
  objective_score?: string | number;
  writing_score?: string | number;
  pending_written_count?: number;
  rasch_score?: string | number;
  max_rasch_score?: string | number;
  rasch_grade?: string;
  rasch_explanation?: string;
  bmb_grade?: string;
}

interface AnswerEntry {
  choices: number[];
  text: string;
  gaps: Record<string, string>;
  matching: Record<string, number | null>;
  written: string;
}

type Answers = Record<number, AnswerEntry>;

const emptyEntry = (): AnswerEntry => ({
  choices: [],
  text: '',
  gaps: {},
  matching: {},
  written: '',
});

const TEXT_DEBOUNCE_MS = 400;

function isOpenTextQuestion(q: Question): boolean {
  const type = (q.question_type || '').toLowerCase();
  if (['text', 'short_answer', 'inline_gap_fill', 'open', 'fill_blank'].includes(type)) {
    return true;
  }
  // If it has NO choices and is not other complex interactive types
  if (
    (!q.choices || q.choices.length === 0) &&
    !['matching', 'matching_matrix', 'written', 'gap_fill', 'dual_open_calc', 'legal_case_study'].includes(type)
  ) {
    return true;
  }
  // IELTS / CEFR Listening & Reading gap/short answer patterns
  const textLower = (q.text || '').toLowerCase();
  const isListeningOrReadingGap =
    /write\s+(?:no\s+more\s+than\s+)?(?:one|two|three|\d+)\s+words?/i.test(textLower) ||
    /one\s+word\s+(?:and\/or\s+a\s+number|only)/i.test(textLower) ||
    /note\s+completion/i.test(textLower) ||
    /sentence\s+completion/i.test(textLower) ||
    /summary\s+completion/i.test(textLower) ||
    /table\s+completion/i.test(textLower) ||
    /form\s+completion/i.test(textLower) ||
    /short\s+answer/i.test(textLower) ||
    /qisqa\s+javob/i.test(textLower);

  if (isListeningOrReadingGap && (!q.choices || q.choices.length <= 1)) {
    return true;
  }
  return false;
}

function qtypeLabel(rawType: string, t: (k: string) => string): string {
  // Canonical types are stored upper-case (MULTIPLE_CHOICE, …); legacy ones lower-case.
  const CANONICAL: Record<string, string> = {
    multiple_choice: 'single',
    true_false_not_given: 'single',
    heading_matching: 'matching',
    map_labeling: 'matching',
    short_answer: 'short_answer',
    inline_gap_fill: 'inline_gap_fill',
  };
  const lower = (rawType || '').toLowerCase();
  const qtype = CANONICAL[lower] ?? (lower === 'matching' ? 'matching' : rawType);
  if (qtype === 'single') return t('take_single');
  if (qtype === 'multiple') return t('take_multiple');
  if (qtype === 'gap_fill') return t('take_gap_fill');
  if (qtype === 'matching') return t('take_matching');
  if (qtype === 'written') return t('take_written');
  if (qtype === 'matching_matrix') return 'Moslashtirish matritsasi (33–35: 1, 2, 3 -> A–F)';
  if (qtype === 'dual_open_calc') return 'Ikki qismli ochiq masala (36–45: a va b qism)';
  if (qtype === 'legal_case_study') return 'Huquqiy kazus / situatsion tahlil';
  if (['short_answer', 'inline_gap_fill', 'open', 'fill_blank'].includes((qtype || '').toLowerCase())) {
    return 'Qisqa javobli savol';
  }
  return t('take_text');
}

function entryHasContent(q: Question, a: AnswerEntry): boolean {
  if (q.question_type === 'gap_fill') return Object.keys(a.gaps).length > 0;
  if (q.question_type === 'matching') return Object.keys(a.matching).length > 0;
  if (q.question_type === 'written') return a.written.trim().length > 0;
  if (
    q.question_type === 'text' ||
    q.question_type === 'dual_open_calc' ||
    q.question_type === 'matching_matrix' ||
    isOpenTextQuestion(q) ||
    Boolean(a.text && a.text.trim().length > 0)
  ) {
    return Boolean(a.text && a.text.trim().length > 0);
  }
  return a.choices.length > 0;
}

function parseTwoPartAnswer(text: string): { a: string; b: string } {
  if (!text) return { a: '', b: '' };
  try {
    const obj = JSON.parse(text);
    if (obj && typeof obj === 'object') {
      return { a: String(obj.a || ''), b: String(obj.b || '') };
    }
  } catch {
    // plain string format
  }
  const match = text.match(/a\)\s*(.*?)(?:\s*;?\s*b\)\s*(.*)|$)/is);
  if (match) {
    const aVal = (match[1] || '').replace(/;\s*$/, '').trim();
    const bVal = (match[2] || '').trim();
    if (aVal || bVal || text.includes('a)')) {
      return { a: aVal, b: bVal };
    }
  }
  const parts = text.split(/[\n;]/);
  if (parts.length >= 2) {
    return {
      a: parts[0].trim(),
      b: parts.slice(1).join('; ').trim(),
    };
  }
  return { a: text.trim(), b: '' };
}

function formatTwoPartAnswer(valA: string, valB: string): string {
  const cleanA = valA.trim();
  const cleanB = valB.trim();
  if (!cleanA && !cleanB) return '';
  if (cleanA && cleanB) return `a) ${cleanA}; b) ${cleanB}`;
  if (cleanA) return `a) ${cleanA}`;
  return `b) ${cleanB}`;
}

interface PaletteBadgeProps {
  index: number;
  questionId: number;
  isActive: boolean;
  done: boolean;
  hasFailed: boolean;
  isFlagged: boolean;
  isPending: boolean;
  onSelect: (index: number, questionId: number) => void;
}

const PaletteBadge = memo(function PaletteBadge({
  index,
  questionId,
  isActive,
  done,
  hasFailed,
  isFlagged,
  isPending,
  onSelect,
}: PaletteBadgeProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(index, questionId)}
      className={`q-palette-badge${isActive ? ' active' : ''}${done ? ' done' : ''}${hasFailed ? ' rose' : ''}${isFlagged ? ' flagged' : ''}${isPending ? ' pending' : ''}`}
      title={`#${index + 1}${isFlagged ? ' 🚩' : ''}${isPending ? ' ⏳' : ''}`}
      aria-current={isActive ? 'true' : undefined}
      style={{
        position: 'relative',
        border: isFlagged ? '2px solid #f59e0b' : isPending ? '2px dashed #f59e0b' : undefined,
        boxShadow: isFlagged ? '0 0 8px rgba(245, 158, 11, 0.4)' : undefined,
      }}
    >
      {index + 1}
      {isFlagged && (
        <span
          style={{
            position: 'absolute',
            top: -6,
            right: -5,
            fontSize: '10px',
            lineHeight: 1,
          }}
        >
          🚩
        </span>
      )}
    </button>
  );
});

export default function TakeTest() {
  const { attemptId = '' } = useParams();
  const navigate = useNavigate();
  const { t } = useLang();
  const [attempt, setAttempt] = useState<AttemptDetail | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [saved, setSaved] = useState<Record<number, boolean>>({});
  const [failed, setFailed] = useState<Record<number, string>>({});
  const [remaining, setRemaining] = useState<number | null>(null);
  const [isPausedByProctor, setIsPausedByProctor] = useState(false);
  const [isUntimedExam, setIsUntimedExam] = useState(false);
  const [showChemRefModal, setShowChemRefModal] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [exitConfirmOpen, setExitConfirmOpen] = useState(false);
  const [paletteSheetOpen, setPaletteSheetOpen] = useState(false);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [savingAll, setSavingAll] = useState(false);
  const [singleMode, setSingleMode] = useState(true);
  const [showPeriodicModal, setShowPeriodicModal] = useState(false);
  const [showSolubilityModal, setShowSolubilityModal] = useState(false);
  const [showCalculatorModal, setShowCalculatorModal] = useState(false);
  const [currentQIndex, setCurrentQIndex] = useState<number>(() => {
    if (typeof window === 'undefined' || !attemptId) return 0;
    try {
      const savedIdx = Number(localStorage.getItem(`cbt_q_index_${attemptId}`));
      return Number.isInteger(savedIdx) && savedIdx >= 0 ? savedIdx : 0;
    } catch {
      return 0;
    }
  });
  const [eliminated, setEliminated] = useState<Record<number, number[]>>(() => {
    if (typeof window === 'undefined' || !attemptId) return {};
    try {
      const raw = localStorage.getItem(`cbt_eliminated_${attemptId}`);
      return raw ? (JSON.parse(raw) as Record<number, number[]>) : {};
    } catch {
      return {};
    }
  });
  const [flagged, setFlagged] = useState<Record<number, boolean>>({});
  const [visited, setVisited] = useState<Record<number, boolean>>({});
  const [instantCheckEnabled, setInstantCheckEnabled] = useState(true);
  const [instantResults, setInstantResults] = useState<
    Record<
      number,
      {
        is_correct: boolean;
        correct_choice_ids: number[];
        correct_text: string;
        explanation: string;
      }
    >
  >({});
  const [checkingQId, setCheckingQId] = useState<number | null>(null);
  const activePartRef = useRef<Record<number, 'a' | 'b'>>({});
  const dualInputRefs = useRef<Record<number, Partial<Record<'a' | 'b', HTMLInputElement | null>>>>({});
  const timers = useRef<Record<number, ReturnType<typeof setTimeout>>>({});
  const saveTail = useRef<Promise<void>>(Promise.resolve());
  const acknowledgedAnswers = useRef<Answers>({});
  // Wall-clock deadline for the countdown: every server-provided remaining value re-anchors it and
  // the tick recomputes from Date.now(), so throttled background tabs cannot slow the exam clock.
  const deadlineRef = useRef<number | null>(null);
  const confirmDialogRef = useRef<HTMLDivElement | null>(null);
  const applyRemaining = useCallback((seconds: number | null) => {
    deadlineRef.current = seconds === null ? null : Date.now() + Math.max(0, seconds) * 1000;
    setRemaining(seconds);
  }, []);

  const checkInstantAnswer = useCallback(
    async (q: Question, a: AnswerEntry | undefined) => {
      if (!attempt || !attempt.instant_feedback_enabled || !a) return;
      setCheckingQId(q.id);
      try {
        const res = await api<{
          question_id: number;
          is_correct: boolean;
          correct_choice_ids: number[];
          correct_text: string;
          explanation: string;
        }>(`/api/tests/attempts/${attempt.id}/check-answer/`, {
          method: 'POST',
          body: JSON.stringify({
            question_id: q.id,
            choice_ids: a.choices,
            text_answer: a.text,
            gap_answers: a.gaps,
            matching: a.matching,
          }),
        });
        setInstantResults((prev) => ({
          ...prev,
          [q.id]: {
            is_correct: Boolean(res.is_correct),
            correct_choice_ids: res.correct_choice_ids || [],
            correct_text: res.correct_text || '',
            explanation: res.explanation || '',
          },
        }));
      } catch {
        /* ignore if server rejects (e.g. strict exam) */
      } finally {
        setCheckingQId((curr) => (curr === q.id ? null : curr));
      }
    },
    [attempt],
  );

  // Track which questions the candidate has actually opened (for 4-state palette)
  // and persist exact question index for reload / Telegram Mini App resume.
  useEffect(() => {
    const q = attempt?.questions?.[currentQIndex];
    if (!q) return;
    setVisited((prev) => (prev[q.id] ? prev : { ...prev, [q.id]: true }));
    try {
      localStorage.setItem(`cbt_q_index_${attemptId}`, String(currentQIndex));
    } catch {
      /* ignore storage errors */
    }
  }, [attempt, currentQIndex, attemptId]);

  const toggleEliminate = useCallback(
    (questionId: number, choiceId: number) => {
      setEliminated((prev) => {
        const current = prev[questionId] ?? [];
        const exists = current.includes(choiceId);
        const nextList = exists ? current.filter((id) => id !== choiceId) : [...current, choiceId];
        const next = { ...prev, [questionId]: nextList };
        try {
          localStorage.setItem(`cbt_eliminated_${attemptId}`, JSON.stringify(next));
        } catch {
          /* ignore storage errors */
        }
        return next;
      });
    },
    [attemptId],
  );
  const submittedRef = useRef(false);
  const [isMobile, setIsMobile] = useState<boolean>(
    typeof window !== 'undefined' ? window.innerWidth < 768 : false
  );
  const [mobilePassageOpen, setMobilePassageOpen] = useState(false);

  // Phase 2C/4C Reliability: session_token lease, server ACK vs pending tracker, 408 expiry, 409 takeover
  const sessionTokenRef = useRef<string>(
    typeof window !== 'undefined' ? localStorage.getItem(`cbt_session_token_${attemptId}`) || '' : ''
  );
  const [syncTracker, setSyncTracker] = useState<CbtSyncTracker>(() => createInitialSyncTracker());
  const [takeoverModalOpen, setTakeoverModalOpen] = useState(false);
  const [takeoverBusy, setTakeoverBusy] = useState(false);
  const [expiredNotice, setExpiredNotice] = useState<string | null>(null);
  const expiryRedirectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Wave A: Offline-resilient CBT telemetry (per-question elapsed time, answer changes, dirty queue)
  const timeSpentMsRef = useRef<Record<number, number>>({});
  const answerChangesRef = useRef<Record<number, number>>({});
  const dirtyQidsRef = useRef<Set<number>>(new Set());
  const activeQuestionIdRef = useRef<number | null>(null);
  const activeQuestionEnteredAtRef = useRef<number>(Date.now());
  const [cbtSyncState, setCbtSyncState] = useState<'saved' | 'syncing' | 'offline'>(() =>
    typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'saved',
  );

  // Strict Exam Mode & Anti-Cheat Lite
  const [violationCount, setViolationCount] = useState<number>(0);
  const [warningModalOpen, setWarningModalOpen] = useState<boolean>(false);
  const [cheatedModalOpen, setCheatedModalOpen] = useState<boolean>(false);
  const [integrityWarning, setIntegrityWarning] = useState<string | null>(null);
  const lastViolationTimeRef = useRef<number>(0);
  const lastIntegrityEventRef = useRef<Record<string, number>>({});

  useEffect(() => {
    const handleResize = () => setIsMobile(window.innerWidth < 768);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  useEffect(() => {
    return () => {
      for (const id of Object.values(timers.current)) {
        clearTimeout(id);
      }
      timers.current = {};
    };
  }, []);

  const handleReliabilityFailure = useCallback(
    (errObj: unknown): boolean => {
      const info = classifyReliabilityError(errObj);
      if (info.kind === 'expired' || info.kind === 'closed') {
        submittedRef.current = true;
        setSyncTracker((prev) => ({ ...prev, state: 'expired' }));
        setExpiredNotice(t('cbt_expired_notice'));
        if (expiryRedirectTimerRef.current) clearTimeout(expiryRedirectTimerRef.current);
        expiryRedirectTimerRef.current = setTimeout(() => {
          navigate(info.redirectPath || '/results', { replace: true });
        }, 1200);
        return true;
      }
      if (info.kind === 'session_taken_over') {
        setSyncTracker((prev) => ({ ...prev, state: 'conflict' }));
        setTakeoverModalOpen(true);
        return true;
      }
      return false;
    },
    [navigate, t],
  );

  useEffect(() => {
    return () => {
      if (expiryRedirectTimerRef.current) clearTimeout(expiryRedirectTimerRef.current);
    };
  }, []);

  const load = useCallback(async () => {
    setLoadError(null);
    let lastErr: unknown = null;

    // Auto-retry up to 2 times (3 total attempts)
    for (let tryIdx = 0; tryIdx < 3; tryIdx++) {
      try {
        const a = (await TestsApi.attempt(attemptId)) as unknown as AttemptDetail;
        setAttempt(a);
        void cacheExamData(attemptId, a);
        if (a.session_token) {
          sessionTokenRef.current = a.session_token;
          try {
            localStorage.setItem(`cbt_session_token_${attemptId}`, a.session_token);
          } catch {
            /* ignore */
          }
        }
        const serverRem = computeServerRemainingSeconds(a);
        applyRemaining(serverRem !== null ? serverRem : a.remaining_seconds ?? null);
        if (typeof a.violation_count === 'number') {
          setViolationCount(a.violation_count);
        }
        if (a.cheating_detected) {
          setCheatedModalOpen(true);
        }
        const draft = loadDraft(attemptId);
        const serverConfirmed: number[] = Array.isArray(a.confirmed_question_ids)
          ? a.confirmed_question_ids
          : (a.questions ?? [])
              .filter(
                (q) =>
                  (q.selected_choice_ids ?? []).length > 0 ||
                  Boolean(q.text_answer) ||
                  Object.keys(q.gap_answers ?? {}).length > 0 ||
                  Object.keys(q.matching ?? {}).length > 0 ||
                  Boolean(q.written_text),
              )
              .map((q) => q.id);
        const draftPendingIds: number[] = [];
        for (const q of a.questions ?? []) {
          if (draft[q.id] && !serverConfirmed.includes(q.id)) {
            draftPendingIds.push(q.id);
          }
        }
        setSyncTracker(
          createInitialSyncTracker(
            serverConfirmed,
            draftPendingIds,
            a.attempt_last_revision ?? 0,
          ),
        );
        const fullDraft = loadCbtFullDraft(
          typeof localStorage !== 'undefined' ? localStorage : null,
          attemptId,
        );
        if (fullDraft && typeof fullDraft.currentQIndex === 'number' && fullDraft.currentQIndex > 0) {
          setCurrentQIndex(Math.min(fullDraft.currentQIndex, Math.max(0, (a.questions?.length ?? 1) - 1)));
        }
        if (fullDraft?.eliminated && Object.keys(fullDraft.eliminated).length > 0) {
          setEliminated((prev) => (Object.keys(prev).length > 0 ? prev : fullDraft.eliminated));
        }
        setAnswers((prev) => {
          if (Object.keys(prev).length > 0) return prev;
          const init: Answers = {};
          for (const q of a.questions ?? []) {
            const d: DraftMap[number] | undefined = draft[q.id];
            const fd = fullDraft?.answers?.[q.id];
            init[q.id] = {
              choices: d ? [...d.choices] : fd ? [...fd.choices] : [...(q.selected_choice_ids ?? [])],
              // Server does not return text answers on the attempt endpoint,
              // so a local draft is the only resume source for text questions.
              text: d ? d.text : fd ? fd.text : String(q.text_answer ?? ''),
              gaps: d?.gaps ?? fd?.gaps ?? { ...(q.gap_answers ?? {}) },
              matching: d?.matching ?? fd?.matching ?? { ...(q.matching ?? {}) },
              written: d?.written ?? fd?.written ?? String(q.written_text ?? ''),
            };
          }
          return init;
        });
        setSaved((prev) => {
          if (Object.keys(prev).length > 0) return prev;
          const s: Record<number, boolean> = {};
          for (const q of a.questions ?? []) {
            s[q.id] =
              (q.selected_choice_ids ?? []).length > 0 ||
              Boolean(q.text_answer) ||
              Object.keys(q.gap_answers ?? {}).length > 0 ||
              Object.keys(q.matching ?? {}).length > 0 ||
              Boolean(q.written_text);
          }
          return s;
        });
        setFlagged((prev) => {
          if (Object.keys(prev).length > 0) return prev;
          const f: Record<number, boolean> = {};
          for (const q of a.questions ?? []) {
            if (draft[q.id]?.flagged || fullDraft?.flags?.includes(q.id)) {
              f[q.id] = true;
            }
          }
          return f;
        });

        // Wave A: Restore IndexedDB crash-recovery snapshot & telemetry merged with server state
        void loadOfflineCbtSnapshot(attemptId).then((idbSnap) => {
          if (!idbSnap) return;
          if (idbSnap.timeSpentMs) {
            timeSpentMsRef.current = { ...idbSnap.timeSpentMs, ...timeSpentMsRef.current };
          }
          if (idbSnap.answerChanges) {
            answerChangesRef.current = { ...idbSnap.answerChanges, ...answerChangesRef.current };
          }
          if (idbSnap.eliminated && Object.keys(idbSnap.eliminated).length > 0) {
            setEliminated((prev) => (Object.keys(prev).length > 0 ? prev : idbSnap.eliminated));
          }
          if (Array.isArray(idbSnap.flags) && idbSnap.flags.length > 0) {
            setFlagged((prev) => {
              const next = { ...prev };
              for (const qid of idbSnap.flags) next[qid] = true;
              return next;
            });
          }
          const serverMap: Record<number, { choices: number[]; text: string; gaps?: Record<number, string>; matching?: Record<number, number | null>; written?: string }> = {};
          for (const q of a.questions ?? []) {
            serverMap[q.id] = {
              choices: [...(q.selected_choice_ids ?? [])],
              text: String(q.text_answer ?? ''),
              gaps: { ...(q.gap_answers ?? {}) },
              matching: { ...(q.matching ?? {}) },
              written: String(q.written_text ?? ''),
            };
          }
          const { merged, pendingQuestionIds } = mergeOfflineAndServerAnswers(serverMap, idbSnap);
          if (pendingQuestionIds.length > 0) {
            for (const qid of pendingQuestionIds) dirtyQidsRef.current.add(qid);
            setAnswers((prev) => {
              const next = { ...prev };
              for (const qid of pendingQuestionIds) {
                const m = merged[qid];
                if (m) {
                  next[qid] = {
                    choices: [...(m.choices ?? [])],
                    text: m.text ?? '',
                    gaps: { ...(m.gaps ?? {}) },
                    matching: { ...(m.matching ?? {}) },
                    written: m.written ?? '',
                  };
                }
              }
              return next;
            });
          }
        });
        setLoadError(null);
        return; // Success!
      } catch (e) {
        lastErr = e;
        if (tryIdx < 2) {
          await new Promise((resolve) => setTimeout(resolve, (tryIdx + 1) * 700));
        }
      }
    }

    const cached = await getCachedExamData<AttemptDetail>(attemptId);
    if (cached) {
      setAttempt(cached);
      applyRemaining(cached.remaining_seconds ?? null);
      setLoadError(null);
      return;
    }
    setLoadError(lastErr instanceof Error ? lastErr.message : t('err_retry_js'));
  }, [attemptId, t, applyRemaining]);

  useEffect(() => {
    load();
    return () => {
      for (const id of Object.values(timers.current)) clearTimeout(id);
      timers.current = {};
    };
  }, [load]);

  const persist = useCallback(
    (next: Answers, currentFlags?: Record<number, boolean>) => {
      const flags = currentFlags ?? flagged;
      const draft: DraftMap = {};
      for (const [qid, a] of Object.entries(next)) {
        draft[Number(qid)] = {
          choices: a.choices,
          text: a.text,
          gaps: a.gaps,
          matching: a.matching,
          written: a.written,
          flagged: Boolean(flags[Number(qid)]),
          updatedAt: Date.now(),
        };
      }
      storeDraft(attemptId, draft);
    },
    [attemptId, flagged],
  );

  const toggleFlag = useCallback(
    (qId: number) => {
      setFlagged((prev) => {
        const next = { ...prev, [qId]: !prev[qId] };
        persist(answers, next);
        return next;
      });
    },
    [answers, persist],
  );

  // Countdown — backend auto-timeouts on expiry (AttemptDetailView +
  // SaveAnswerService), so at zero we auto-submit once. Recomputing from the
  // absolute deadline keeps the clock accurate even when the tab is throttled.
  const hasCountdown = remaining !== null && !isPausedByProctor && !isUntimedExam;
  useEffect(() => {
    if (!hasCountdown) return;
    const tick = () => {
      const deadline = deadlineRef.current;
      if (deadline === null) return;
      const next = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setRemaining((prev) => (prev === next ? prev : next));
    };
    const id = setInterval(tick, 500);
    const onVisible = () => {
      if (!document.hidden) tick();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', tick);
    return () => {
      clearInterval(id);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', tick);
    };
  }, [hasCountdown]);

  // The finish-confirmation card renders inline below the exam; bring it into view when opened
  // from the bottom bar so "Finish" never looks like a no-op on mobile.
  useEffect(() => {
    if (!confirmOpen) return;
    const raf = requestAnimationFrame(() => {
      confirmDialogRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    return () => cancelAnimationFrame(raf);
  }, [confirmOpen]);

  const doSubmit = useCallback(
    async (auto = false) => {
      if (submittedRef.current || submitting) return;
      submittedRef.current = true;
      setSubmitting(true);
      setErr(null);
      try {
        for (const timer of Object.values(timers.current)) clearTimeout(timer);
        timers.current = {};
        await saveTail.current;
        // Flush unsaved answers first (best effort, incl. retries).
        for (const q of attempt?.questions ?? []) {
          const a = answers[q.id];
          const acknowledged = acknowledgedAnswers.current[q.id];
          if (!a || acknowledged === a) continue;
          const dirty = Boolean(acknowledged) || !saved[q.id] || failed[q.id];
          if (dirty && entryHasContent(q, a)) {
            await TestsApi.saveAnswer(attemptId, {
              question_id: q.id,
              choice_ids: a.choices,
              text_answer: a.text,
              gap_answers: a.gaps,
              matching: a.matching,
              written_text: a.written || undefined,
              time_spent_ms: timeSpentMsRef.current[q.id] || 0,
              answer_changes: answerChangesRef.current[q.id] || 0,
            }).then(() => {
              acknowledgedAnswers.current[q.id] = a;
              setSaved((previous) => ({ ...previous, [q.id]: true }));
            }).catch((error: unknown) => {
              // A manual submission must not discard an answer that failed to save.
              // At timeout the server may already have closed the attempt, so still
              // retrieve the result of the automatic submission.
              if (!auto) throw error;
            });
          }
        }
        const out = (await TestsApi.submit(
          attemptId,
          undefined,
          sessionTokenRef.current || undefined,
        )) as unknown as {
          result?: SubmitResult;
        } & SubmitResult;
        const r: SubmitResult = (out.result ?? out) as SubmitResult;
        hapticNotify('success');
        setResult(r);
        clearDraft(attemptId);
        void clearOfflineCbtSnapshot(attemptId);
        dirtyQidsRef.current.clear();
        setCbtSyncState('saved');
        try {
          clearCbtFullDraft(localStorage, attemptId);
          localStorage.removeItem(`cbt_q_index_${attemptId}`);
          localStorage.removeItem(`cbt_eliminated_${attemptId}`);
          localStorage.removeItem(`cbt_session_token_${attemptId}`);
        } catch {
          /* ignore storage errors */
        }
        const streakInfo = (r as any)?.streak_info;
        if (streakInfo?.streak_incremented || streakInfo?.current_streak) {
          const sc = Number(streakInfo.current_streak || streakInfo.streak || 0);
          if (sc > 0) {
            setStreakCelebration(sc);
            try {
              confetti({
                particleCount: 110,
                spread: 85,
                origin: { y: 0.5 },
                colors: ['#F97316', '#EA580C', '#FBBF24', '#10B981'],
              });
            } catch {
              /* ignore */
            }
          }
        }
        if (r.is_passed) {
          try {
            confetti({
              particleCount: 80,
              spread: 70,
              origin: { y: 0.6 },
              colors: ['#10B981', '#34D399', '#F59E0B', '#FBBF24'],
            });
          } catch {
            /* ignore */
          }
        }
      } catch (e) {
        if (handleReliabilityFailure(e)) {
          setSubmitting(false);
          return;
        }
        submittedRef.current = false;
        setErr(
          (e instanceof Error ? e.message : t('err_retry_js')) +
            (auto ? ` (${t('take_auto_submit')})` : ''),
        );
        setSubmitting(false);
      }
    },
    [attempt, answers, saved, failed, attemptId, submitting, t, handleReliabilityFailure],
  );

  // Authoritative server timer poll (handles live pause, resume, +N min, untimed)
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress' || result || submitting) return;
    let alive = true;
    const poll = () => {
      EcosystemApi.getAttemptTimer(Number(attemptId))
        .then((timer) => {
          if (!alive) return;
          setIsPausedByProctor(Boolean(timer.is_paused));
          setIsUntimedExam(Boolean(timer.is_untimed));
          if (timer.is_untimed) {
            applyRemaining(null);
          } else if (typeof timer.remaining_seconds === 'number') {
            applyRemaining(timer.remaining_seconds);
          }
        })
        .catch(() => undefined);
    };
    poll();
    const id = setInterval(poll, isPausedByProctor ? 5000 : 15000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [attempt, attemptId, result, submitting, isPausedByProctor, applyRemaining]);

  // Wave A: Track per-question elapsed time when navigating between questions
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress' || result || submitting) return;
    const q = attempt.questions?.[currentQIndex];
    const now = Date.now();
    const prevQid = activeQuestionIdRef.current;
    if (prevQid !== null && prevQid !== q?.id) {
      const delta = Math.max(0, now - activeQuestionEnteredAtRef.current);
      const updated = recordAnswerTelemetry({
        prevTimeMs: timeSpentMsRef.current[prevQid] || 0,
        prevChanges: answerChangesRef.current[prevQid] || 0,
        hadPriorAnswer: false,
        deltaMs: delta,
        answerChanged: false,
      });
      timeSpentMsRef.current[prevQid] = updated.timeSpentMs;
    }
    activeQuestionIdRef.current = q?.id ?? null;
    activeQuestionEnteredAtRef.current = now;
  }, [attempt, currentQIndex, result, submitting]);

  // Resilient full-answer snapshot (`cbt_attempt_draft_<attemptId>` + IndexedDB `offlineCbtStore`)
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress' || result || submitting) return;
    const flagsList = Object.keys(flagged)
      .filter((k) => flagged[Number(k)])
      .map(Number);
    const now = Date.now();
    saveCbtFullDraft(typeof localStorage !== 'undefined' ? localStorage : null, attemptId, {
      answers,
      flags: flagsList,
      eliminated,
      currentQIndex,
      updatedAt: now,
    });
    void persistOfflineCbtSnapshot({
      attemptId,
      answers,
      flags: flagsList,
      eliminated,
      timeSpentMs: { ...timeSpentMsRef.current },
      answerChanges: { ...answerChangesRef.current },
      dirtyQuestionIds: Array.from(dirtyQidsRef.current),
      updatedAt: now,
    });
  }, [attempt, attemptId, answers, flagged, eliminated, currentQIndex, result, submitting]);

  // Wave A: 5-second automatic batch flush + online reconnect + visibilitychange/pagehide keepalive
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress' || result || submitting) return;

    const flushBatchNow = async (useKeepalive = false) => {
      const activeQid = activeQuestionIdRef.current;
      if (activeQid !== null) {
        const now = Date.now();
        const delta = Math.max(0, now - activeQuestionEnteredAtRef.current);
        if (delta > 0) {
          timeSpentMsRef.current[activeQid] = Math.min(
            7_200_000,
            (timeSpentMsRef.current[activeQid] || 0) + delta,
          );
          activeQuestionEnteredAtRef.current = now;
        }
      }

      const targetIds = Array.from(dirtyQidsRef.current);
      if (targetIds.length === 0) return;

      const batchItems = buildOfflineSyncAnswers(
        targetIds,
        answers,
        timeSpentMsRef.current,
        answerChangesRef.current,
      );
      if (batchItems.length === 0) return;

      if (typeof navigator !== 'undefined' && !navigator.onLine) {
        setCbtSyncState('offline');
        return;
      }

      if (useKeepalive) {
        try {
          const payload = JSON.stringify({
            ...(sessionTokenRef.current ? { session_token: sessionTokenRef.current } : {}),
            answers: batchItems,
          });
          const { access } = getTokens();
          if (access && typeof fetch === 'function') {
            void fetch(`/api/v1/attempts/${attemptId}/sync-answers/`, {
              method: 'POST',
              keepalive: true,
              headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${access}`,
              },
              body: payload,
            }).catch(() => undefined);
          } else if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
            navigator.sendBeacon(
              `/api/v1/attempts/${attemptId}/sync-answers/`,
              new Blob([payload], { type: 'application/json' }),
            );
          }
        } catch {
          /* best-effort keepalive flush */
        }
        return;
      }

      setCbtSyncState('syncing');
      try {
        const res = await AttemptSyncApi.syncAnswers(attemptId, {
          ...(sessionTokenRef.current ? { session_token: sessionTokenRef.current } : {}),
          answers: batchItems,
        });
        for (const qid of res.synced_question_ids || []) {
          dirtyQidsRef.current.delete(qid);
          setSaved((s) => ({ ...s, [qid]: true }));
        }
        setSyncTracker((prev) =>
          reconcileServerAck(prev, res as unknown as ServerAckPayload, res.synced_question_ids || []),
        );
        const serverRem = computeServerRemainingSeconds(res as unknown as ServerAckPayload);
        if (serverRem !== null) applyRemaining(serverRem);
        setCbtSyncState(dirtyQidsRef.current.size > 0 ? 'syncing' : 'saved');
      } catch (e) {
        const info = classifyReliabilityError(e);
        if (info.kind === 'expired' || info.kind === 'closed' || info.kind === 'session_taken_over') {
          handleReliabilityFailure(e);
          return;
        }
        setCbtSyncState(typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'syncing');
      }
    };

    const onOnline = () => {
      void flushBatchNow(false);
    };
    const onOffline = () => {
      setCbtSyncState('offline');
    };
    const onHidden = () => {
      if (document.hidden) void flushBatchNow(true);
    };
    const onPageHide = () => {
      void flushBatchNow(true);
    };

    const intervalId = window.setInterval(() => {
      if (dirtyQidsRef.current.size > 0) {
        void flushBatchNow(false);
      }
    }, 5000);

    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    document.addEventListener('visibilitychange', onHidden);
    window.addEventListener('pagehide', onPageHide);
    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
      document.removeEventListener('visibilitychange', onHidden);
      window.removeEventListener('pagehide', onPageHide);
    };
  }, [attempt, attemptId, answers, result, submitting, applyRemaining, handleReliabilityFailure]);

  // Record visibility changes in strict mode for review without changing the exam state.
  useEffect(() => {
    if (!attempt?.is_strict_mode || attempt.status !== 'in_progress' || submitting || result) return;

    const handleVisibility = async () => {
      if (!document.hidden) return;
      const now = Date.now();
      if (now - lastViolationTimeRef.current < 2500) return;
      lastViolationTimeRef.current = now;
      try {
        const report = await TestsApi.reportViolation(attemptId, 'tab_switch');
        setViolationCount(report.violation_count ?? 0);
        if (report.status === 'in_progress') setWarningModalOpen(true);
      } catch {
        // Failure to record an advisory event must never affect the attempt.
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [attempt, submitting, result, attemptId]);

  // Anti-Cheat Lite telemetry: record bounded tab switches & copy/paste events,
  // show progressive warnings when max_tab_switches is configured, and handle auto-submit.
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress' || attempt.mode === 'practice' || submitting || result) {
      return;
    }

    const sendIntegrity = async (
      eventType: 'tab_hidden' | 'window_blur' | 'copy_attempt' | 'paste_attempt' | 'fullscreen_exit',
    ) => {
      const now = Date.now();
      const prev = lastIntegrityEventRef.current[eventType] ?? 0;
      if (now - prev < 2500) return;
      lastIntegrityEventRef.current[eventType] = now;
      try {
        const res = await AttemptIntegrityApi.recordEvent(attemptId, eventType);
        setViolationCount(res.tab_switch_count ?? 0);
        if (res.auto_submitted) {
          const maxTabs = res.max_tab_switches ?? attempt.max_tab_switches ?? 0;
          setIntegrityWarning(
            t('integrity_warning_auto_submitted').replace('{max}', String(maxTabs)),
          );
          if (res.result_id) {
            navigate(`/results/${res.result_id}`, { replace: true });
          } else {
            navigate('/results', { replace: true });
          }
          return;
        }
        const maxTabs = res.max_tab_switches ?? attempt.max_tab_switches;
        if (eventType === 'tab_hidden' && maxTabs && maxTabs > 0) {
          setIntegrityWarning(
            t('integrity_warning_progress')
              .replace('{n}', String(res.tab_switch_count))
              .replace('{max}', String(maxTabs)),
          );
        }
      } catch {
        /* Advisory telemetry failure must never interrupt exam-taking */
      }
    };

    const onVisibility = () => {
      if (document.hidden) void sendIntegrity('tab_hidden');
    };
    const onCopy = () => {
      void sendIntegrity('copy_attempt');
    };
    const onPaste = (ev: ClipboardEvent) => {
      const target = ev.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || target?.isContentEditable) return;
      void sendIntegrity('paste_attempt');
    };

    document.addEventListener('visibilitychange', onVisibility);
    document.addEventListener('copy', onCopy);
    document.addEventListener('paste', onPaste);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      document.removeEventListener('copy', onCopy);
      document.removeEventListener('paste', onPaste);
    };
  }, [attempt, attemptId, submitting, result, navigate, t]);

  useEffect(() => {
    const isTimedExam =
      attempt &&
      attempt.is_timed !== false &&
      (attempt.time_limit_minutes === undefined || attempt.time_limit_minutes > 0);

    if (isTimedExam && !isPausedByProctor && !isUntimedExam && remaining !== null && remaining <= 0 && !result && !submittedRef.current) {
      doSubmit(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [remaining, attempt]);

  const save = useCallback(
    async (q: Question, a?: AnswerEntry) => {
      if (submittedRef.current) return;
      const cur = a ?? answers[q.id] ?? emptyEntry();
      // Empty answers cannot be saved for choice questions (backend requires
      // ≥1 choice); other types skip the round-trip when untouched.
      if (!entryHasContent(q, cur)) {
        setSaved((s) => ({ ...s, [q.id]: false }));
        return;
      }

      // Record per-question elapsed time & monotonic answer change count
      const nowTs = Date.now();
      const deltaMs =
        activeQuestionIdRef.current === q.id
          ? Math.max(0, nowTs - activeQuestionEnteredAtRef.current)
          : 0;
      if (activeQuestionIdRef.current === q.id) {
        activeQuestionEnteredAtRef.current = nowTs;
      }
      const prevAck = acknowledgedAnswers.current[q.id];
      const hadPrior = Boolean(prevAck && entryHasContent(q, prevAck));
      const changed =
        hadPrior &&
        (JSON.stringify(prevAck?.choices ?? []) !== JSON.stringify(cur.choices ?? []) ||
          (prevAck?.text ?? '') !== (cur.text ?? '') ||
          JSON.stringify(prevAck?.matching ?? {}) !== JSON.stringify(cur.matching ?? {}));
      const telemetry = recordAnswerTelemetry({
        prevTimeMs: timeSpentMsRef.current[q.id] || 0,
        prevChanges: answerChangesRef.current[q.id] || 0,
        hadPriorAnswer: hadPrior,
        deltaMs,
        answerChanged: changed,
      });
      timeSpentMsRef.current[q.id] = telemetry.timeSpentMs;
      answerChangesRef.current[q.id] = telemetry.answerChanges;
      dirtyQidsRef.current.add(q.id);
      setCbtSyncState(typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'syncing');

      // Mark locally pending before server ACK and persist offline to IndexedDB immediately
      setSyncTracker((prev) => markQuestionPending(prev, q.id));
      void saveAnswerOffline(attemptId, q.id, {
        choice_ids: cur.choices,
        text_answer: cur.text,
        gap_answers: cur.gaps,
        matching: cur.matching,
        written_text: cur.written,
      });

      const request = saveTail.current.then(async () => {
        if (acknowledgedAnswers.current[q.id] === cur) return;
        let lastErr: unknown = null;
        // 3 martagacha avtomatik qayta urinish (retry)
        for (let attemptNum = 1; attemptNum <= 3; attemptNum++) {
          try {
            const payload = {
              test_id: attempt?.test,
              question_id: q.id,
              choice_ids: cur.choices,
              selected_option_id: cur.choices.length === 1 ? cur.choices[0] : undefined,
              selected_choice_id: cur.choices.length === 1 ? cur.choices[0] : undefined,
              text_answer: cur.text,
              gap_answers: cur.gaps,
              matching: cur.matching,
              written_text: q.question_type === 'written' ? cur.written : undefined,
              time_spent_ms: timeSpentMsRef.current[q.id] || 0,
              answer_changes: answerChangesRef.current[q.id] || 0,
              ...(sessionTokenRef.current ? { session_token: sessionTokenRef.current } : {}),
            };
            const res = (await TestsApi.saveAnswer(attemptId, payload)) as unknown as ServerAckPayload;
            acknowledgedAnswers.current[q.id] = cur;
            dirtyQidsRef.current.delete(q.id);
            setSaved((s) => ({ ...s, [q.id]: true }));
            setCbtSyncState(dirtyQidsRef.current.size > 0 ? 'syncing' : 'saved');
            setSyncTracker((prev) => reconcileServerAck(prev, res, [q.id]));
            setFailed((f) => {
              if (!(q.id in f)) return f;
              const next = { ...f };
              delete next[q.id];
              return next;
            });
            const serverRem = computeServerRemainingSeconds(res || {});
            if (serverRem !== null) {
              applyRemaining(serverRem);
            }
            return; // Success!
          } catch (e) {
            lastErr = e;
            const info = classifyReliabilityError(e);
            if (info.kind === 'expired' || info.kind === 'closed' || info.kind === 'session_taken_over') {
              handleReliabilityFailure(e);
              return;
            }
            if (attemptNum < 3) {
              await new Promise((resolve) => setTimeout(resolve, attemptNum * 350));
            }
          }
        }

        setSaved((s) => ({ ...s, [q.id]: false }));
        setCbtSyncState(typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'syncing');
        setFailed((f) => ({
          ...f,
          [q.id]: lastErr instanceof Error ? lastErr.message : t('take_save_failed'),
        }));
      });
      saveTail.current = request;
      await request;
    },
    [answers, attempt, attemptId, t, handleReliabilityFailure, applyRemaining],
  );

  const saveDebounced = useCallback(
    (q: Question, next: AnswerEntry) => {
      if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
      timers.current[q.id] = setTimeout(() => {
        save(q, next);
      }, TEXT_DEBOUNCE_MS);
    },
    [save],
  );

  const pick = useCallback(
    (q: Question, choiceId: number) => {
      hapticSelect();
      const cur = answers[q.id] ?? emptyEntry();
      const has = cur.choices.includes(choiceId);
      const chosen =
        q.question_type === 'multiple'
          ? has
            ? cur.choices.filter((c) => c !== choiceId)
            : [...cur.choices, choiceId]
          : [choiceId];
      const nextEntry: AnswerEntry = { ...cur, choices: chosen };
      setAnswers((prev) => {
        const next = { ...prev, [q.id]: nextEntry };
        persist(next);
        return next;
      });
      setSaved((s) => ({ ...s, [q.id]: false }));
      save(q, nextEntry);
    },
    [answers, persist, save],
  );

  // Fast CBT hotkeys: Arrow keys to navigate, A/B/C/D or 1/2/3/4 to pick choices
  useEffect(() => {
    const anyModalOpen =
      confirmOpen ||
      exitConfirmOpen ||
      takeoverModalOpen ||
      paletteSheetOpen ||
      showPeriodicModal ||
      showSolubilityModal ||
      showCalculatorModal;
    if (!singleMode || !attempt?.questions?.length || submitting || anyModalOpen || result) {
      return;
    }

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) {
        return;
      }
      const activeEl = document.activeElement as HTMLElement | null;
      const tag = activeEl?.tagName?.toLowerCase();
      if (
        tag === 'input' ||
        tag === 'textarea' ||
        tag === 'select' ||
        activeEl?.isContentEditable ||
        activeEl?.getAttribute('role') === 'textbox'
      ) {
        return;
      }

      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        setCurrentQIndex((idx) => Math.max(0, idx - 1));
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        setCurrentQIndex((idx) => Math.min(attempt.questions.length - 1, idx + 1));
      } else if (e.key === 'f' || e.key === 'F') {
        const q = attempt.questions[currentQIndex];
        if (q) {
          e.preventDefault();
          toggleFlag(q.id);
        }
      } else if (['1', '2', '3', '4', '5', 'a', 'b', 'c', 'd', 'e', 'A', 'B', 'C', 'D', 'E'].includes(e.key)) {
        const q = attempt.questions[currentQIndex];
        if (q && (q.question_type === 'single' || q.question_type === 'multiple')) {
          let cIdx = -1;
          const k = e.key.toLowerCase();
          if (k === '1' || k === 'a') cIdx = 0;
          else if (k === '2' || k === 'b') cIdx = 1;
          else if (k === '3' || k === 'c') cIdx = 2;
          else if (k === '4' || k === 'd') cIdx = 3;
          else if (k === '5' || k === 'e') cIdx = 4;

          if (cIdx >= 0 && cIdx < q.choices.length) {
            e.preventDefault();
            pick(q, q.choices[cIdx].id);
          }
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [
    singleMode,
    attempt,
    currentQIndex,
    submitting,
    confirmOpen,
    exitConfirmOpen,
    takeoverModalOpen,
    paletteSheetOpen,
    showPeriodicModal,
    showSolubilityModal,
    showCalculatorModal,
    result,
    pick,
    toggleFlag,
  ]);

  const pendingIdSet = useMemo(
    () => new Set<number>(syncTracker.pendingIds),
    [syncTracker.pendingIds],
  );

  const handlePaletteSelect = useCallback(
    (index: number, questionId: number) => {
      setCurrentQIndex(index);
      if (!singleMode) {
        const el = document.getElementById(`question-${questionId}`);
        el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    },
    [singleMode],
  );

  const editText = (q: Question, text: string) => {
    const cur = answers[q.id] ?? emptyEntry();
    const nextEntry: AnswerEntry = { ...cur, choices: [], text };
    setAnswers((prev) => {
      const next = { ...prev, [q.id]: nextEntry };
      persist(next);
      return next;
    });
    setSaved((s) => ({ ...s, [q.id]: false }));
    // Debounced autosave for text (400ms)
    saveDebounced(q, nextEntry);
  };

  const editGap = (q: Question, position: number, value: string) => {
    const cur = answers[q.id] ?? emptyEntry();
    const gaps = { ...cur.gaps, [String(position)]: value };
    const nextEntry: AnswerEntry = { ...cur, gaps };
    setAnswers((prev) => {
      const next = { ...prev, [q.id]: nextEntry };
      persist(next);
      return next;
    });
    setSaved((s) => ({ ...s, [q.id]: false }));
    saveDebounced(q, nextEntry);
  };

  const editMatching = (q: Question, promptId: number, optionId: number | null) => {
    const cur = answers[q.id] ?? emptyEntry();
    const matching = { ...cur.matching, [String(promptId)]: optionId };
    const nextEntry: AnswerEntry = { ...cur, matching };
    setAnswers((prev) => {
      const next = { ...prev, [q.id]: nextEntry };
      persist(next);
      return next;
    });
    setSaved((s) => ({ ...s, [q.id]: false }));
    save(q, nextEntry);
  };

  const editWritten = (q: Question, written: string) => {
    const cur = answers[q.id] ?? emptyEntry();
    const nextEntry: AnswerEntry = { ...cur, written };
    setAnswers((prev) => {
      const next = { ...prev, [q.id]: nextEntry };
      persist(next);
      return next;
    });
    setSaved((s) => ({ ...s, [q.id]: false }));
    saveDebounced(q, nextEntry);
  };

  const retryFailed = async () => {
    setSavingAll(true);
    try {
      for (const q of attempt?.questions ?? []) {
        if (failed[q.id]) {
          const a = answers[q.id];
          if (a) await save(q, a);
        }
      }
    } finally {
      setSavingAll(false);
    }
  };

  // Connection loss: say so, keep the answers, and resend the failed ones when it returns.
  const retryRef = useRef(retryFailed);
  retryRef.current = retryFailed;
  const [offline, setOffline] = useState(typeof navigator !== 'undefined' && !navigator.onLine);
  const [justSynced, setJustSynced] = useState(false);
  const [streakCelebration, setStreakCelebration] = useState<number | null>(null);

  useEffect(() => {
    const goOnline = () => {
      setOffline(false);
      const token = getTokens().access || undefined;
      setSyncTracker((prev) => ({ ...prev, state: prev.pendingIds.length ? 'syncing' : prev.state }));
      syncOfflineBatch(attemptId, token, sessionTokenRef.current || undefined).then((res) => {
        if (res.status === 408 || res.status === 409) {
          handleReliabilityFailure({ status: res.status, code: res.errorCode, ...(res.ack || {}) });
          return;
        }
        if (res.success && res.syncedCount > 0) {
          setSyncTracker((prev) =>
            reconcileServerAck(prev, (res.ack || { confirmed: true }) as ServerAckPayload, res.syncedQuestionIds),
          );
          for (const qid of res.syncedQuestionIds) {
            setSaved((s) => ({ ...s, [qid]: true }));
          }
          setJustSynced(true);
          setTimeout(() => setJustSynced(false), 5000);
        }
      });
      void retryRef.current();
    };
    const goOffline = () => {
      setOffline(true);
      setSyncTracker((prev) => ({ ...prev, state: 'offline' }));
    };
    window.addEventListener('online', goOnline);
    window.addEventListener('offline', goOffline);
    return () => {
      window.removeEventListener('online', goOnline);
      window.removeEventListener('offline', goOffline);
    };
  }, [attemptId, handleReliabilityFailure]);

  // A reload or an accidental back/close asks first; answers are already saved on the server.
  const inProgress =
    !!attempt &&
    !result &&
    !['completed', 'timeout', 'cancelled', 'pending_grading'].includes(attempt.status);

  // Server-authoritative Heartbeat (25s interval + tab focus) for clock sync & session lease validation
  useEffect(() => {
    if (!inProgress || takeoverModalOpen || expiredNotice) return;
    let active = true;
    const ping = async () => {
      if (typeof navigator !== 'undefined' && !navigator.onLine) return;
      try {
        const hb = await TestsApi.heartbeat(attemptId, {
          session_token: sessionTokenRef.current || undefined,
          channel: 'web',
        });
        if (!active) return;
        const serverRem = computeServerRemainingSeconds(hb);
        if (serverRem !== null) {
          applyRemaining(serverRem);
        }
        if (Array.isArray(hb.confirmed_question_ids) || typeof hb.attempt_last_revision === 'number') {
          setSyncTracker((prev) =>
            reconcileServerAck(
              prev,
              {
                confirmed: true,
                confirmed_question_ids: hb.confirmed_question_ids,
                attempt_last_revision: hb.attempt_last_revision,
                server_time: hb.server_time,
              },
              hb.confirmed_question_ids || [],
            ),
          );
        }
      } catch (e) {
        if (!active) return;
        handleReliabilityFailure(e);
      }
    };
    const timerId = setInterval(() => {
      void ping();
    }, 25000);
    const onFocus = () => {
      if (!document.hidden) void ping();
    };
    document.addEventListener('visibilitychange', onFocus);
    return () => {
      active = false;
      clearInterval(timerId);
      document.removeEventListener('visibilitychange', onFocus);
    };
  }, [inProgress, takeoverModalOpen, expiredNotice, attemptId, handleReliabilityFailure, applyRemaining]);

  const handleTakeoverSession = async () => {
    setTakeoverBusy(true);
    try {
      const res = await TestsApi.takeoverSession(attemptId, 'web');
      sessionTokenRef.current = res.session_token;
      try {
        localStorage.setItem(`cbt_session_token_${attemptId}`, res.session_token);
      } catch {
        /* ignore */
      }
      const serverRem = computeServerRemainingSeconds(res);
      if (serverRem !== null) applyRemaining(serverRem);
      setSyncTracker((prev) =>
        reconcileServerAck(
          { ...prev, state: prev.pendingIds.length ? 'pending' : 'confirmed' },
          {
            confirmed: true,
            confirmed_question_ids: res.confirmed_question_ids,
            attempt_last_revision: res.attempt_last_revision ?? res.last_revision,
            server_time: res.server_time,
          },
          res.confirmed_question_ids || [],
        ),
      );
      setTakeoverModalOpen(false);
      // Replay any locally queued offline answers under the new session_token
      const token = getTokens().access || undefined;
      const batchRes = await syncOfflineBatch(attemptId, token, res.session_token);
      if (batchRes.success && batchRes.syncedCount > 0) {
        setSyncTracker((prev) =>
          reconcileServerAck(prev, (batchRes.ack || { confirmed: true }) as ServerAckPayload, batchRes.syncedQuestionIds),
        );
      }
    } catch (e) {
      handleReliabilityFailure(e);
    } finally {
      setTakeoverBusy(false);
    }
  };
  useEffect(() => {
    if (!inProgress) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [inProgress]);

  useEffect(() => {
    if (!inProgress) return;
    try {
      window.history.pushState({ inTakeTest: true }, '');
    } catch {
      /* ignore */
    }
    const handlePop = (e: PopStateEvent) => {
      e.preventDefault();
      setExitConfirmOpen(true);
      try {
        window.history.pushState({ inTakeTest: true }, '');
      } catch {
        /* ignore */
      }
    };
    window.addEventListener('popstate', handlePop);
    return () => window.removeEventListener('popstate', handlePop);
  }, [inProgress]);

  if (loadError && !attempt) {
    const isNetworkOr502 =
      loadError.includes('502') ||
      loadError.includes('Bad Gateway') ||
      loadError.includes('Failed to fetch') ||
      loadError.includes('NetworkError');

    return (
      <div className="exam-state exam-state--padded" role={isNetworkOr502 ? 'status' : 'alert'}>
        {isNetworkOr502 && <div className="exam-state__spinner" aria-hidden="true" />}
        <h2>{isNetworkOr502 ? t('exam_loading') : t('take_title')}</h2>
        <p>{isNetworkOr502 ? t('take_reconnecting') : loadError}</p>
        <div className="exam-state__actions">
          <button className="btn primary" onClick={load}>
            {t('essay_error_retry')}
          </button>
          <Link className="btn ghost" to="/tests">
            {t('back')}
          </Link>
        </div>
      </div>
    );
  }

  if (!attempt) {
    return (
      <div className="exam-state exam-state--padded" role="status">
        <div className="exam-state__spinner" aria-hidden="true" />
        <h2>{t('exam_loading')}</h2>
      </div>
    );
  }

  const finished =
    attempt.status === 'completed' ||
    attempt.status === 'timeout' ||
    attempt.status === 'cancelled' ||
    attempt.status === 'pending_grading';

  const tools = examToolPolicy(attempt.subject, attempt.exam_type);
  const subjectMeta = resolveCbtSubjectMeta(attempt);
  const answeredSet = new Set<number>(
    attempt.questions.filter((q) => {
      const a = answers[q.id];
      return Boolean(a && entryHasContent(q, a));
    }).map((q) => q.id),
  );
  const flaggedSet = new Set<number>(
    Object.entries(flagged)
      .filter(([, v]) => Boolean(v))
      .map(([k]) => Number(k)),
  );
  const submitSummary = summarizeSubmitState(
    attempt.questions.map((q) => q.id),
    answeredSet,
    flaggedSet,
    syncTracker,
  );
  const answeredCount = submitSummary.answered;
  const unanswered = submitSummary.unanswered;
  const flaggedCount = submitSummary.flaggedCount;
  const failedCount = Object.keys(failed).length;
  const isTimeCritical = remaining !== null && remaining <= 300;
  const timerClass =
    remaining === null ? '' : remaining <= 60 ? ' low' : isTimeCritical ? ' warn-pulse' : '';

  const sections = attempt.sections ?? [];
  const sectionCounts: Record<number, { answered: number; total: number }> = {};
  for (const q of attempt.questions) {
    if (q.section_id == null) continue;
    const c = sectionCounts[q.section_id] ?? { answered: 0, total: 0 };
    c.total += 1;
    const a = answers[q.id];
    if (a && entryHasContent(q, a)) c.answered += 1;
    sectionCounts[q.section_id] = c;
  }

  // Group consecutive questions sharing one passage: the passage renders once.
  interface Block {
    passage: PassageDef | null;
    sectionId: number | null;
    questions: { q: Question; index: number }[];
  }
  const blocks: Block[] = [];
  attempt.questions.forEach((q, i) => {
    const passage = q.passage ?? null;
    const last = blocks[blocks.length - 1];
    if (last && last.passage && passage && last.passage.id === passage.id) {
      last.questions.push({ q, index: i });
    } else {
      blocks.push({ passage, sectionId: q.section_id, questions: [{ q, index: i }] });
    }
  });

  const safeQIndex = Math.min(
    Math.max(0, currentQIndex),
    Math.max(0, attempt.questions.length - 1),
  );
  const currentQuestion = attempt.questions[safeQIndex];
  const activeSection = attempt.sections?.find((s) => s.id === currentQuestion?.section_id);
  const activeAudioUrl =
    currentQuestion?.passage?.audio_url ||
    activeSection?.audio_url ||
    attempt.audio_url ||
    '';

  const renderQuestionCard = (q: Question, i: number, isSingleView: boolean) => {
    const a = answers[q.id] ?? emptyEntry();
    const hasAnswer = entryHasContent(q, a);
    return (
      <div key={q.id} style={{ borderRadius: 'var(--radius)', marginBottom: isSingleView ? 0 : 12 }}>
        <div
          id={`question-${q.id}`}
          className={`card take-test-card${isSingleView ? ' single-view' : ''}`}
          style={{
            height: '100%',
            margin: 0,
          }}
        >
          {q.section_id != null && (
            <span id={`section-${q.section_id}`} style={{ scrollMarginTop: 80 }} />
          )}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: 10,
              flexWrap: 'wrap',
              gap: 8,
            }}
          >
            <p className="muted small" style={{ margin: 0 }}>
              {t('th_questions')} {i + 1}/{attempt.questions.length} · {q.points}{' '}
              {t('points')} · {qtypeLabel(q.question_type, t)}
            </p>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <button
                type="button"
                onClick={() => toggleFlag(q.id)}
                className={`btn sm ${flagged[q.id] ? 'btn-flagged' : 'ghost'}`}
                style={{
                  fontSize: '0.78rem',
                  padding: '3px 8px',
                  borderColor: flagged[q.id] ? '#f59e0b' : 'var(--border)',
                  background: flagged[q.id] ? 'rgba(245, 158, 11, 0.18)' : 'transparent',
                  color: flagged[q.id] ? '#f59e0b' : 'var(--muted)',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  borderRadius: 6,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
                title={t('cbt_flag_title', 'Qayta tekshirish uchun shubhali deb belgilash (CBT Flag)')}
              >
                <span>🚩</span>
                <span>{flagged[q.id] ? (t('flagged_active') || 'Shubhali') : (t('flag_question') || 'Belgilash')}</span>
              </button>
              {saved[q.id] && !failed[q.id] && hasAnswer && (
                <span className="badge green" style={{ fontSize: '0.72rem' }}>
                  ✓ {t('essay_js_saved')}
                </span>
              )}
              {failed[q.id] && (
                <span className="badge rose" style={{ fontSize: '0.72rem' }}>
                  {t('essay_error') || 'Xatolik'}
                </span>
              )}
            </div>
          </div>

          {(() => {
            const isCase = q.question_type === 'legal_case_study';
            const raw = q.text || '';
            const splitIdx = isCase ? raw.search(/\n\s*\n|\n\s*(?:Savol|Topshiriq)\s*:/i) : -1;
            const contextText = splitIdx > 40 ? raw.slice(0, splitIdx).trim() : isCase && !q.passage && raw.length > 180 ? raw : '';
            const promptText = splitIdx > 40 ? raw.slice(splitIdx).trim() : raw;
            return (
              <>
                {isCase && (
                  <div
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '4px 10px',
                      borderRadius: 6,
                      background: 'rgba(234, 179, 8, 0.15)',
                      border: '1px solid rgba(234, 179, 8, 0.4)',
                      color: '#facc15',
                      fontSize: 12,
                      fontWeight: 800,
                      marginBottom: 8,
                    }}
                  >
                    <span>⚖️</span>
                    <span>{t('cbt_case_heading', 'HUQUQIY KAZUS VA MATN TAHLILI')}</span>
                  </div>
                )}
                {contextText && (
                  <aside
                    aria-label={t('cbt_case_aria', 'Kazus matni')}
                    style={{
                      padding: '12px 14px',
                      marginBottom: 12,
                      borderRadius: 12,
                      background: 'rgba(139, 92, 246, 0.08)',
                      border: '1px solid rgba(139, 92, 246, 0.32)',
                      borderLeft: '4px solid #8b5cf6',
                      fontSize: '0.94rem',
                      lineHeight: 1.65,
                      whiteSpace: 'pre-line',
                    }}
                  >
                    <div style={{ fontSize: 11, fontWeight: 800, color: '#a78bfa', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: 4 }}>
                      📜 Kontekst / Kazus matni
                    </div>
                    <FormulaText text={contextText} />
                  </aside>
                )}
                <p style={{ fontWeight: 700, fontSize: isSingleView ? '1.12rem' : '1rem', lineHeight: 1.55, whiteSpace: 'pre-line' }}>
                  <FormulaText text={promptText} />
                </p>
              </>
            );
          })()}

          {q.question_type === 'text' || isOpenTextQuestion(q) ? (
            (() => {
              const isTwoPart =
                (q.text.includes('a)') && q.text.includes('b)')) ||
                (q.position >= 40 && q.position <= 44);
              if (isTwoPart) {
                const twoPart = parseTwoPartAnswer(a.text);
                return (
                  <div style={{ display: 'grid', gap: 12, marginTop: 12 }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                      <label style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--warning-text)' }}>
                        {t('two_part_label_a')}
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        pattern="[0-9]*[.,]?[0-9]*"
                        disabled={finished || submitting}
                        value={twoPart.a}
                        onChange={(e) => {
                          const clean = e.target.value.replace(',', '.');
                          const next = formatTwoPartAnswer(clean, twoPart.b);
                          editText(q, next);
                        }}
                        onBlur={() => {
                          if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                          const cur = answers[q.id] ?? emptyEntry();
                          if (cur.text.trim()) save(q, cur);
                        }}
                        placeholder={t('two_part_placeholder_a')}
                        style={{
                          padding: '10px 14px',
                          borderRadius: 10,
                          border: '1px solid var(--border)',
                          background: 'var(--card)',
                          color: 'var(--ink)',
                          fontSize: '0.98rem',
                          minHeight: 46,
                        }}
                      />
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                      <label style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--warning-text)' }}>
                        {t('two_part_label_b')}
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        pattern="[0-9]*[.,]?[0-9]*"
                        disabled={finished || submitting}
                        value={twoPart.b}
                        onChange={(e) => {
                          const clean = e.target.value.replace(',', '.');
                          const next = formatTwoPartAnswer(twoPart.a, clean);
                          editText(q, next);
                        }}
                        onBlur={() => {
                          if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                          const cur = answers[q.id] ?? emptyEntry();
                          if (cur.text.trim()) save(q, cur);
                        }}
                        placeholder={t('two_part_placeholder_b')}
                        style={{
                          padding: '10px 14px',
                          borderRadius: 10,
                          border: '1px solid var(--border)',
                          background: 'var(--card)',
                          color: 'var(--ink)',
                          fontSize: '0.98rem',
                          minHeight: 46,
                        }}
                      />
                    </div>
                  </div>
                );
              }
              return (
                <div style={{ marginTop: 14 }}>
                  <div
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 8,
                      background: 'rgba(255, 255, 255, 0.02)',
                      padding: '16px',
                      borderRadius: 14,
                      border: '1.5px solid rgba(255, 255, 255, 0.1)',
                    }}
                  >
                    <label style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--warning-text)', display: 'flex', alignItems: 'center', gap: 6 }}>
                      <span>✍️</span>
                      <span>{t('cbt_enter_answer_label', 'Javobingizni kiriting:')}</span>
                    </label>
                    <input
                      type="text"
                      className="w-full px-4 py-3 rounded-xl border border-slate-700 bg-slate-900/80 text-white placeholder-slate-500 focus:border-amber-500 focus:ring-1 focus:ring-amber-500 outline-none text-base font-medium"
                      value={a.text || ''}
                      disabled={finished || submitting}
                      onChange={(e) => editText(q, e.target.value)}
                      onBlur={() => {
                        if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                        const cur = answers[q.id] ?? emptyEntry();
                        if (cur.text.trim()) save(q, cur);
                      }}
                      placeholder={t('take_text_ph', 'Javobingizni kiriting...')}
                      style={{
                        width: '100%',
                        padding: '13px 16px',
                        borderRadius: 12,
                        border: '1.5px solid rgba(245, 158, 11, 0.35)',
                        background: 'rgba(15, 23, 42, 0.85)',
                        color: 'var(--ink, #FFFFFF)',
                        fontSize: '1.02rem',
                        fontWeight: 600,
                        outline: 'none',
                        minHeight: 48,
                      }}
                    />
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 2, flexWrap: 'wrap', gap: 6 }}>
                      <span style={{ fontSize: '0.8rem', color: 'rgba(255, 255, 255, 0.5)' }}>
                        IELTS/CEFR: harflar va raqamlarni aniq kiriting (masalan: 15, Monday, apple)
                      </span>
                      {a.text && a.text.trim().length > 0 && (
                        <span style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--success-text)' }}>
                          ✓ Kiritildi
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              );
            })()
          ) : q.question_type === 'matching_matrix' ? (
            <div
              style={{
                marginTop: 14,
                padding: '16px',
                background: 'var(--card)',
                borderRadius: 14,
                border: '1px solid var(--border)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
                <p style={{ margin: 0, fontSize: 13.5, fontWeight: 800, color: 'var(--ink)' }}>
                  🧪 {t('exam_matching_matrix')}
                </p>
                <span className="pill-badge" style={{ background: 'rgba(16, 185, 129, 0.15)', color: 'var(--ink)', fontSize: 11, fontWeight: 800 }}>
                  {q.points} {t('exam_points')}
                </span>
              </div>

              {(() => {
                const parseMap: Record<string, string> = {};
                const parts = (a.text || '').replace(/\|/g, ',').split(',');
                for (const pt of parts) {
                  if (pt.includes('-')) {
                    const [r, col] = pt.split('-');
                    if (r && col) parseMap[r.trim()] = col.trim().toUpperCase();
                  } else if (pt.includes(':')) {
                    const [r, col] = pt.split(':');
                    if (r && col) parseMap[r.trim()] = col.trim().toUpperCase();
                  }
                }

                const parsedRows: { id: string; label: string }[] = [];
                if (q.prompts && q.prompts.length > 0) {
                  q.prompts.forEach((pr, idx) => {
                    const id = String(idx + 1);
                    parsedRows.push({ id, label: `${id}. ${pr.text}` });
                  });
                } else {
                  const rx = /(?:^|\n)\s*([1-4])[.)]\s*([^\n;]+)/g;
                  let m: RegExpExecArray | null;
                  while ((m = rx.exec(q.text || '')) !== null) {
                    const id = m[1];
                    if (!parsedRows.some((r) => r.id === id)) {
                      parsedRows.push({ id, label: `${id}. ${m[2].trim().slice(0, 48)}` });
                    }
                  }
                }
                const rows =
                  parsedRows.length >= 2
                    ? parsedRows
                    : [
                        { id: '1', label: '1-band' },
                        { id: '2', label: '2-band' },
                        { id: '3', label: '3-band' },
                        { id: '4', label: '4-band' },
                      ];
                const hasF = /(?:^|\n|\s)F[.)]\s/m.test(q.text || '') || (q.matching_options?.length ?? 0) >= 6;
                const cols = hasF ? ['A', 'B', 'C', 'D', 'E', 'F'] : ['A', 'B', 'C', 'D', 'E'];

                const onPickCol = (rowId: string, colLetter: string) => {
                  const nextMap = { ...parseMap };
                  if (nextMap[rowId] === colLetter) {
                    delete nextMap[rowId];
                  } else {
                    nextMap[rowId] = colLetter;
                  }
                  const serialized = Object.entries(nextMap)
                    .sort(([k1], [k2]) => k1.localeCompare(k2))
                    .map(([r, c]) => `${r}-${c}`)
                    .join(', ');
                  editText(q, serialized);
                  if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                  timers.current[q.id] = setTimeout(() => {
                    const updated = { ...(answers[q.id] ?? emptyEntry()), text: serialized };
                    save(q, updated);
                  }, 350);
                };

                return (
                  <div>
                    <div style={{ marginBottom: 12 }}>
                      <table style={{ width: '100%', tableLayout: 'fixed', borderCollapse: 'separate', borderSpacing: '2px', textAlign: 'center' }}>
                        <thead>
                          <tr>
                            <th style={{ width: '25%', padding: '8px 2px', fontSize: 12, fontWeight: 800, color: 'var(--text-secondary)', textAlign: 'left', overflowWrap: 'anywhere' }}>
                              {t('exam_matrix_row')}
                            </th>
                            {cols.map((col) => (
                              <th key={col} style={{ padding: '8px 0', fontSize: 14, fontWeight: 900, color: 'var(--ink)' }}>
                                {col}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((row) => (
                            <tr key={row.id} style={{ background: 'rgba(255, 255, 255, 0.02)', borderRadius: 10 }}>
                              <td style={{ padding: '8px 2px', fontSize: 13, fontWeight: 800, color: 'var(--ink)', textAlign: 'left', overflowWrap: 'anywhere' }}>
                                <FormulaText text={row.label} />
                              </td>
                              {cols.map((col) => {
                                const isSel = parseMap[row.id] === col;
                                return (
                                  <td key={col} style={{ padding: 0 }}>
                                    <button
                                      type="button"
                                      disabled={finished || submitting}
                                      onClick={() => onPickCol(row.id, col)}
                                      style={{
                                        width: '100%',
                                        maxWidth: 40,
                                        aspectRatio: '1',
                                        borderRadius: '50%',
                                        border: isSel ? '2px solid #10B981' : '1.5px solid var(--border)',
                                        background: isSel ? '#10B981' : 'var(--card)',
                                        color: isSel ? '#04130D' : 'var(--ink)',
                                        fontWeight: 800,
                                        fontSize: 13,
                                        cursor: 'pointer',
                                        display: 'inline-flex',
                                        alignItems: 'center',
                                        justifyContent: 'center',
                                        boxShadow: isSel ? '0 0 12px rgba(16, 185, 129, 0.6)' : 'none',
                                        transition: 'all 0.15s ease',
                                      }}
                                      aria-label={`${row.label}: ${col}`}
                                      aria-pressed={isSel}
                                    >
                                      {isSel ? '✓' : col}
                                    </button>
                                  </td>
                                );
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    {/* Tanlangan chiplari */}
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', paddingTop: 10, borderTop: '1px dashed rgba(255, 255, 255, 0.1)' }}>
                      <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--text-secondary, #94a3b8)' }}>
                        {t('exam_selected')}
                      </span>
                      {rows.map((row) => {
                        const val = parseMap[row.id];
                        return (
                          <span
                            key={row.id}
                            style={{
                              padding: '4px 10px',
                              borderRadius: 8,
                              fontSize: 12,
                              fontWeight: 800,
                              fontFamily: 'JetBrains Mono, monospace',
                              background: val ? 'rgba(16, 185, 129, 0.15)' : 'rgba(255, 255, 255, 0.05)',
                              border: val ? '1px solid rgba(16, 185, 129, 0.4)' : '1px solid rgba(255, 255, 255, 0.1)',
                              color: val ? '#10B981' : 'var(--text-secondary, #94a3b8)',
                            }}
                          >
                            [{row.id}-{val || '?'}]
                          </span>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}
            </div>
          ) : q.question_type === 'dual_open_calc' ? (
            (() => {
              const parts = (a.text || '').split('|');
              const partA = parts[0] || '';
              const partB = parts[1] || '';

              const handleDualChange = (newA: string, newB: string) => {
                const combined = `${newA}|${newB}`;
                editText(q, combined);
                if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                timers.current[q.id] = setTimeout(() => {
                  const updated = { ...(answers[q.id] ?? emptyEntry()), text: combined };
                  save(q, updated);
                }, 400);
              };

              const addSymbol = (sym: string) => {
                const target = activePartRef.current[q.id] || 'a';
                const input = dualInputRefs.current[q.id]?.[target];
                const inserted = insertAtSelection(target === 'a' ? partA : partB, sym, input?.selectionStart ?? null, input?.selectionEnd ?? null);
                if (target === 'b') handleDualChange(partA, inserted.value);
                else handleDualChange(inserted.value, partB);
                requestAnimationFrame(() => {
                  input?.focus();
                  input?.setSelectionRange(inserted.caret, inserted.caret);
                });
              };

              return (
                <div
                  style={{
                    display: 'grid',
                    gap: 14,
                    marginTop: 14,
                    maxWidth: 580,
                    background: 'rgba(255, 255, 255, 0.02)',
                    padding: '16px',
                    borderRadius: 14,
                    border: '1px solid rgba(255, 255, 255, 0.08)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                    <p style={{ margin: 0, fontSize: 13, fontWeight: 700, color: 'var(--ink)' }}>
                      {t('exam_dual_description')}
                    </p>
                    <span className="pill-badge" style={{ background: 'rgba(245, 158, 11, 0.15)', color: 'var(--warning-text)', fontSize: 11, fontWeight: 800 }}>
                      {t('exam_dual_parts')}
                    </span>
                  </div>

                  {/* Kimyoviy indeks / belgilar mini-paneli */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', padding: '6px 8px', borderRadius: 10, background: 'rgba(0, 0, 0, 0.25)', border: '1px solid rgba(255, 255, 255, 0.06)' }}>
                    <span style={{ fontSize: 11.5, color: 'var(--text-secondary, #94a3b8)', fontWeight: 700 }}>{t('exam_symbols')}</span>
                    {['₂', '₃', '₄', '⁺', '⁻', '→', '⇌', 'Δ', '°C', '%'].map((sym) => (
                      <button
                        key={sym}
                        type="button"
                        disabled={finished || submitting}
                        onMouseDown={(event) => event.preventDefault()}
                        onClick={() => addSymbol(sym)}
                        aria-label={`${t('exam_insert_symbol')} ${sym}`}
                        style={{
                          height: 28,
                          minWidth: 28,
                          padding: '0 6px',
                          borderRadius: 6,
                          background: 'var(--bg-elevated)',
                          border: '1px solid rgba(255, 255, 255, 0.12)',
                          color: 'var(--warning-text)',
                          fontWeight: 800,
                          fontSize: 12,
                          cursor: 'pointer',
                        }}
                      >
                        {sym}
                      </button>
                    ))}
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <label style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--ink)' }}>
                      {t('exam_answer_a')}
                    </label>
                    <input
                      type="text"
                      ref={(element) => { (dualInputRefs.current[q.id] ??= {}).a = element; }}
                      aria-label={t('exam_answer_a')}
                      disabled={finished || submitting}
                      value={partA}
                      onFocus={() => { activePartRef.current[q.id] = 'a'; }}
                      onChange={(e) => {
                        handleDualChange(e.target.value, partB);
                      }}
                      onBlur={() => {
                        if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                        const cur = answers[q.id] ?? emptyEntry();
                        if (cur.text.trim()) save(q, cur);
                      }}
                      placeholder={t('exam_dual_placeholder')}
                      style={{
                        padding: '12px 14px',
                        borderRadius: 10,
                        border: '1px solid var(--border, rgba(255,255,255,0.15))',
                        background: 'var(--card, rgba(0,0,0,0.25))',
                        color: 'var(--ink, #fff)',
                        fontSize: '1.05rem',
                        fontWeight: 700,
                        fontFamily: 'JetBrains Mono, monospace',
                        minHeight: 48,
                      }}
                    />
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <label style={{ fontSize: '0.88rem', fontWeight: 700, color: 'var(--ink)' }}>
                      {t('exam_answer_b')}
                    </label>
                    <input
                      type="text"
                      ref={(element) => { (dualInputRefs.current[q.id] ??= {}).b = element; }}
                      aria-label={t('exam_answer_b')}
                      disabled={finished || submitting}
                      value={partB}
                      onFocus={() => { activePartRef.current[q.id] = 'b'; }}
                      onChange={(e) => {
                        handleDualChange(partA, e.target.value);
                      }}
                      onBlur={() => {
                        if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                        const cur = answers[q.id] ?? emptyEntry();
                        if (cur.text.trim()) save(q, cur);
                      }}
                      placeholder={t('exam_dual_placeholder')}
                      style={{
                        padding: '12px 14px',
                        borderRadius: 10,
                        border: '1px solid var(--border, rgba(255,255,255,0.15))',
                        background: 'var(--card, rgba(0,0,0,0.25))',
                        color: 'var(--ink, #fff)',
                        fontSize: '1.05rem',
                        fontWeight: 700,
                        fontFamily: 'JetBrains Mono, monospace',
                        minHeight: 48,
                      }}
                    />
                  </div>
                </div>
              );
            })()
          ) : q.question_type === 'gap_fill' ? (
            <GapFillInput
              text={q.text}
              gaps={q.gaps ?? []}
              values={a.gaps}
              disabled={finished || submitting}
              onChange={(pos, value) => editGap(q, pos, value)}
            />
          ) : q.question_type === 'matching' ? (
            <MatchingInput
              prompts={q.prompts ?? []}
              options={q.matching_options ?? []}
              values={a.matching}
              disabled={finished || submitting}
              onChange={(pid, oid) => editMatching(q, pid, oid)}
            />
          ) : q.question_type === 'written' ? (
            <WrittenInput
              value={a.written}
              minWords={q.written?.min_words ?? 0}
              maxWords={q.written?.max_words ?? 0}
              disabled={finished || submitting}
              placeholder={t('take_written_ph')}
              onChange={(value) => editWritten(q, value)}
              onBlur={() => {
                if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                const cur = answers[q.id] ?? emptyEntry();
                if (cur.written.trim()) save(q, cur);
              }}
            />
          ) : q.choices.length === 0 ? (
            <div style={{ marginTop: 12 }}>
              <input
                type="text"
                disabled={finished || submitting}
                value={a.text || ''}
                onChange={(e) => editText(q, e.target.value)}
                onBlur={() => {
                  if (timers.current[q.id]) clearTimeout(timers.current[q.id]);
                  const cur = answers[q.id] ?? emptyEntry();
                  if (cur.text.trim()) save(q, cur);
                }}
                placeholder={t('cbt_enter_answer_placeholder', 'Javobingizni kiriting...')}
                style={{
                  width: '100%',
                  minHeight: 48,
                  padding: '12px 16px',
                  borderRadius: 12,
                  border: '1.5px solid var(--border, rgba(255,255,255,0.15))',
                  background: 'var(--card, rgba(0,0,0,0.25))',
                  color: 'var(--ink, #fff)',
                  fontSize: '1.05rem',
                  fontWeight: 600,
                }}
              />
            </div>
          ) : (
            <div style={{ marginTop: 10 }}>
              {/* Quick selector pill bar for matching-matrix items only (Q33-Q35);
                  ordinary MCQs already have full-width options — no second input. */}
              {q.choices.length >= 4 && ['matching', 'matching_matrix', 'heading_matching'].includes((q.question_type || '').toLowerCase()) && (
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    marginBottom: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <span className="small muted" style={{ marginRight: 4, fontWeight: 600 }}>
                    {t('matching_pick_option')}:
                  </span>
                  {q.choices.map((c, ci) => {
                    const on = a.choices.includes(c.id);
                    const letter = String.fromCharCode(65 + ci);
                    return (
                      <button
                        key={`pill-${c.id}`}
                        type="button"
                        disabled={finished || submitting}
                        onClick={() => pick(q, c.id)}
                        className={`btn sm ${on ? 'primary' : 'ghost'}`}
                        style={{
                          minWidth: 36,
                          height: 32,
                          padding: 0,
                          fontWeight: 800,
                          borderRadius: 8,
                          borderColor: on ? 'var(--brand-primary)' : 'var(--border)',
                          background: on ? 'var(--brand-primary)' : 'var(--bg-surface)',
                          color: on ? 'var(--brand-primary-text)' : 'var(--ink)',
                          boxShadow: on ? '0 0 10px rgba(245, 158, 11, 0.3)' : undefined,
                        }}
                      >
                        {letter}
                      </button>
                    );
                  })}
                </div>
              )}

              <div
                className="take-test-choices"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 10,
                }}
              >
                {q.choices.map((c, ci) => {
                  const on = a.choices.includes(c.id);
                  const isEliminated = !on && (eliminated[q.id] ?? []).includes(c.id);
                  const letter = String.fromCharCode(65 + ci);
                  return (
                    <div
                      key={c.id}
                      style={{ display: 'flex', alignItems: 'stretch', gap: 6 }}
                    >
                      <button
                        type="button"
                        disabled={finished || submitting}
                        className={`quiz-opt exam-opt${on ? ' picked' : ''}`}
                        aria-pressed={on}
                        onContextMenu={(e) => {
                          if (finished || submitting) return;
                          e.preventDefault();
                          toggleEliminate(q.id, c.id);
                        }}
                        onClick={() => {
                          if (isEliminated) toggleEliminate(q.id, c.id);
                          pick(q, c.id);
                        }}
                        style={{
                          flex: 1,
                          minWidth: 0,
                          opacity: isEliminated ? 0.45 : 1,
                          textDecoration: isEliminated ? 'line-through' : 'none',
                        }}
                      >
                        <span className="quiz-key exam-opt-key" aria-hidden="true">
                          {letter}
                        </span>
                        <span className="exam-opt-text">
                          <FormulaText text={cleanChoiceText(c.text, letter)} />
                        </span>
                      </button>
                      <button
                        type="button"
                        disabled={finished || submitting}
                        onClick={() => toggleEliminate(q.id, c.id)}
                        aria-label={t('cbt_strike_aria').replace('{letter}', letter)}
                        aria-pressed={isEliminated}
                        title={isEliminated ? t('cbt_strike_restore') : t('cbt_strike_eliminate')}
                        style={{
                          flexShrink: 0,
                          minWidth: 44,
                          minHeight: 44,
                          borderRadius: 10,
                          border: `1px solid ${isEliminated ? 'var(--danger-border, #fca5a5)' : 'var(--border-subtle, var(--border))'}`,
                          background: isEliminated ? 'var(--danger-bg, rgba(239,68,68,0.1))' : 'var(--bg-surface, var(--card))',
                          color: isEliminated ? 'var(--danger-text, #dc2626)' : 'var(--text-muted, var(--muted))',
                          cursor: 'pointer',
                          fontSize: 15,
                          fontWeight: 700,
                        }}
                      >
                        ⊘
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {failed[q.id] && (
            <div style={{ marginTop: 8 }}>
              <span className="error small">
                {failed[q.id]}{' '}
                <button className="btn sm ghost" onClick={() => a && save(q, a)}>
                  {t('essay_error_retry')}
                </button>
              </span>
            </div>
          )}

          {!isSingleView && entryHasContent(q, a) && (
            <div style={{ marginTop: 8 }} className="toolbar">
              <button
                className="btn sm ghost"
                disabled={finished || submitting}
                onClick={() => save(q, a)}
              >
                {saved[q.id] && !failed[q.id]
                  ? `✓ ${t('essay_js_saved')}`
                  : t('save')}
              </button>
            </div>
          )}

          {/* Instant Practice Mode (topic_practice & adaptive drills ONLY — never on timed exams) */}
          {attempt.instant_feedback_enabled && !finished && !result && (
            <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <label
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 6,
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: 'pointer',
                    color: 'var(--text-secondary)',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={instantCheckEnabled}
                    onChange={(e) => setInstantCheckEnabled(e.target.checked)}
                  />
                  <span>{t('take_instant_check_toggle')}</span>
                </label>

                {instantCheckEnabled && entryHasContent(q, a) && (
                  <button
                    type="button"
                    className="btn primary sm"
                    style={{ minHeight: 40 }}
                    disabled={checkingQId === q.id || submitting}
                    onClick={() => void checkInstantAnswer(q, a)}
                  >
                    {checkingQId === q.id ? t('loading') : t('take_instant_check_btn')}
                  </button>
                )}
              </div>

              {instantCheckEnabled && instantResults[q.id] && (() => {
                const chk = instantResults[q.id];
                const correctTexts = q.choices
                  .filter((c) => chk.correct_choice_ids.includes(c.id))
                  .map((c) => c.text);
                const correctDisplay = correctTexts.length > 0 ? correctTexts.join(', ') : chk.correct_text;
                const explText = chk.explanation || q.explanation || '';
                return (
                  <div
                    role="status"
                    style={{
                      padding: '12px 14px',
                      borderRadius: 12,
                      border: `1px solid ${chk.is_correct ? 'var(--success-border, rgba(16,185,129,0.45))' : 'var(--danger-border, rgba(239,68,68,0.45))'}`,
                      background: chk.is_correct ? 'var(--success-bg, rgba(16,185,129,0.1))' : 'var(--danger-bg, rgba(239,68,68,0.08))',
                      display: 'grid',
                      gap: 6,
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                      <strong
                        style={{
                          fontSize: 13,
                          color: chk.is_correct ? 'var(--success-text, #059669)' : 'var(--danger-text, #dc2626)',
                        }}
                      >
                        {chk.is_correct ? `✓ ${t('take_instant_correct')}` : `✕ ${t('take_instant_wrong')}`}
                      </strong>
                      {!chk.is_correct && (
                        <Link
                          to="/tests?tab=errors"
                          target="_blank"
                          rel="noreferrer"
                          style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--info-text)', textDecoration: 'none' }}
                        >
                          📓 {t('dsh_mistakes_cta', 'Xatolar daftari')} →
                        </Link>
                      )}
                    </div>
                    {!chk.is_correct && correctDisplay && (
                      <div style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--text-primary)' }}>
                        {t('take_instant_correct_answer')}: {correctDisplay}
                      </div>
                    )}
                    {explText && (
                      <p style={{ margin: 0, fontSize: 13, lineHeight: 1.55, color: 'var(--text-primary)', whiteSpace: 'pre-wrap' }}>
                        💡 {explText}
                      </p>
                    )}
                  </div>
                );
              })()}
            </div>
          )}

          {/* Legacy practice/study explanation fallback when instant check hasn't been triggered */}
          {q.explanation && !finished && !result && entryHasContent(q, a) && !instantResults[q.id] && !attempt.instant_feedback_enabled && (
            <div
              style={{
                marginTop: 10,
                padding: '10px 12px',
                borderRadius: 10,
                border: '1px solid var(--success-border)',
                background: 'var(--success-bg)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 6,
                  marginBottom: 4,
                }}
              >
                <span
                  style={{
                    fontWeight: 700,
                    fontSize: 12,
                    color: 'var(--success-text)',
                  }}
                >
                  💡 {t('take_practice_explanation')}
                </span>
                <Link
                  to={`/learning?subject=${encodeURIComponent(attempt.subject || 'all')}#mistakes`}
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    fontSize: 11.5,
                    fontWeight: 700,
                    color: 'var(--info-text)',
                    textDecoration: 'none',
                  }}
                >
                  📓 {t('dsh_mistakes_cta', 'Xatolar daftari')} →
                </Link>
              </div>
              <p
                style={{
                  margin: 0,
                  fontSize: 13.5,
                  lineHeight: 1.6,
                  color: 'var(--text-primary)',
                  whiteSpace: 'pre-wrap',
                }}
              >
                {q.explanation}
              </p>
            </div>
          )}

          {/* Navigation lives in the single fixed bottom bar (prev · palette · flag · next/finish). */}
        </div>
      </div>
    );
  };

  return (
    <div className="take-test-page-container">
      {isPausedByProctor && !result && (
        <div
          role="alert"
          aria-live="assertive"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 backdrop-blur-xs p-4"
        >
          <div className="max-w-sm w-full rounded-2xl border border-amber-500/40 bg-white dark:bg-slate-900 p-6 text-center shadow-2xl space-y-2">
            <h2 className="text-lg font-extrabold text-amber-700 dark:text-amber-300 m-0">
              {t('eco_attempt_paused_title', 'Imtihon vaqtincha to‘xtatildi')}
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-300 m-0">
              {t('eco_attempt_paused_desc', 'Ustoz yoki administrator vaqtni davom ettirguncha kuting. Javoblaringiz saqlangan.')}
            </p>
          </div>
        </div>
      )}
      {/* Sticky Top Bar for Exam Runner */}
      <header className="take-test-sticky-top">
        <div className="gx-exam-toolbar">
          {/* Back button with safe exit confirmation + Zen Question Info */}
          <div className="gx-exam-toolbar__back">
            <button
              type="button"
              aria-label={t('exit', 'Chiqish')}
              onClick={() => {
                if (inProgress) {
                  setExitConfirmOpen(true);
                } else {
                  navigate('/tests');
                }
              }}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '6px 10px',
                borderRadius: 10,
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                flexShrink: 0,
              }}
              title={t('cbt_exit_title', 'Imtihondan chiqish (xavfsiz tasdiqlash bilan)')}
            >
              <ChevronLeft size={16} />
              <span className="hide-on-phone">{t('exit', 'Chiqish')}</span>
            </button>

            <span
              className="hide-on-phone"
              style={{
                fontSize: 12,
                fontWeight: 800,
                color: 'var(--info-text)',
                background: 'rgba(56, 189, 248, 0.12)',
                padding: '4px 8px',
                borderRadius: 8,
                border: '1px solid rgba(56, 189, 248, 0.25)',
                whiteSpace: 'nowrap',
              }}
            >
              {safeQIndex + 1} / {attempt.questions.length}-savol •{' '}
              {currentQuestion?.question_type === 'matching_matrix'
                ? 'Moslashtirish'
                : currentQuestion?.question_type === 'dual_open_calc'
                ? 'Ochiq masala'
                : 'Test'}{' '}
              • {currentQuestion?.points || (safeQIndex >= 32 && safeQIndex <= 34 ? 2.2 : 2)} ball
            </span>
          </div>

          {/* Center: Timer & Network Badges */}
          <div className="gx-exam-toolbar__time">
            {remaining !== null && (
              <span
                className={`timer${timerClass ? ` ${timerClass}` : ''}`}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '4px 10px',
                  borderRadius: 999,
                  fontWeight: 800,
                  fontSize: 14,
                  fontFamily: 'JetBrains Mono, monospace',
                  fontVariantNumeric: 'tabular-nums',
                  background: isTimeCritical
                    ? 'rgba(239, 68, 68, 0.2)'
                    : 'var(--bg-elevated)',
                  border: isTimeCritical
                    ? '1.5px solid #ef4444'
                    : '1px solid rgba(255, 255, 255, 0.15)',
                  color: isTimeCritical ? 'var(--danger-text)' : 'var(--warning-text)',
                }}
              >
                <ClockIcon size={14} className="ico" />
                <span>{formatClock(remaining)}</span>
              </span>
            )}

            {/* Live Offline-Resilient CBT Sync Indicator */}
            {inProgress && (
              <span
                role="status"
                aria-live="polite"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 9px',
                  borderRadius: 999,
                  fontSize: 11.5,
                  fontWeight: 800,
                  background:
                    offline || cbtSyncState === 'offline'
                      ? 'rgba(245, 158, 11, 0.2)'
                      : cbtSyncState === 'syncing'
                        ? 'rgba(56, 189, 248, 0.16)'
                        : 'var(--success-bg)',
                  border: `1px solid ${
                    offline || cbtSyncState === 'offline'
                      ? '#f59e0b'
                      : cbtSyncState === 'syncing'
                        ? 'var(--info-border)'
                        : 'var(--success-border)'
                  }`,
                  color:
                    offline || cbtSyncState === 'offline'
                      ? 'var(--warning-text)'
                      : cbtSyncState === 'syncing'
                        ? 'var(--info-text)'
                        : 'var(--success-text)',
                  whiteSpace: 'nowrap',
                }}
              >
                <span aria-hidden="true">
                  {offline || cbtSyncState === 'offline' ? '⚡' : cbtSyncState === 'syncing' ? '↻' : '✓'}
                </span>
                <span>
                  {offline || cbtSyncState === 'offline'
                    ? t('cbt_sync_offline')
                    : cbtSyncState === 'syncing'
                      ? t('cbt_sync_syncing')
                      : t('cbt_sync_saved')}
                </span>
              </span>
            )}

            {attempt.linked_essay_topic && (
              <Link
                to={`/essays/write/${attempt.linked_essay_topic.id}`}
                className="hide-on-phone"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 9px',
                  borderRadius: 999,
                  fontSize: 11.5,
                  fontWeight: 800,
                  background: 'var(--brand-tint)',
                  border: '1px solid var(--info-border)',
                  color: 'var(--brand-primary)',
                  textDecoration: 'none',
                  whiteSpace: 'nowrap',
                }}
              >
                <span>{t('bmb_linked_essay_pill')}</span>
              </Link>
            )}

            {justSynced && (
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                  padding: '3px 8px',
                  borderRadius: 999,
                  background: 'rgba(16, 185, 129, 0.2)',
                  border: '1px solid #10b981',
                  color: 'var(--success-text)',
                  fontSize: 11.5,
                  fontWeight: 800,
                }}
              >
                <span aria-hidden="true">✓</span>
                <span>{t('exam_online', 'Onlayn')}</span>
              </span>
            )}

            {attempt.is_strict_mode && (
              <span
                className="badge hide-on-phone"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  fontWeight: 700,
                  fontSize: 11.5,
                  padding: '3px 8px',
                  background: violationCount > 0 ? 'rgba(239, 68, 68, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                  color: violationCount > 0 ? 'var(--danger-text)' : 'var(--warning-text)',
                  borderColor: violationCount > 0 ? 'rgba(239, 68, 68, 0.4)' : 'rgba(245, 158, 11, 0.4)',
                }}
              >
                <ShieldAlert size={12} /> {violationCount}
              </span>
            )}
          </div>

          {/* Right: subject-permitted tools (examToolPolicy) & question counter */}
          <div className="gx-exam-toolbar__tools">
            {tools.periodicTable && (
            <button
              type="button"
              onClick={() => setShowChemRefModal(true)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                background: 'rgba(245, 158, 11, 0.18)',
                border: '1.5px solid #f59e0b',
                color: 'var(--warning-text)',
                fontWeight: 800,
                borderRadius: 10,
                padding: '5px 9px',
                cursor: 'pointer',
                fontSize: 12,
                boxShadow: '0 0 10px rgba(245, 158, 11, 0.3)',
              }}
              title={t('chem_modal_title', 'Davriy va eruvchanlik jadvali')}
              aria-label={t('chem_modal_title', 'Davriy va eruvchanlik jadvali')}
            >
              <span aria-hidden="true">🧪</span>
              <span className="hide-on-phone">{t('exam_tool_periodic_short', 'Davriy va eruvchanlik')}</span>
            </button>
            )}

            {tools.solubilityTable && (
            <button
              type="button"
              onClick={() => setShowSolubilityModal(true)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                background: 'rgba(6, 182, 212, 0.18)',
                border: '1.5px solid #06b6d4',
                color: 'var(--info-text)',
                fontWeight: 800,
                borderRadius: 10,
                padding: '5px 9px',
                cursor: 'pointer',
                fontSize: 12,
              }}
              title={t('exam_tool_solubility', 'Eruvchanlik jadvali')}
              aria-label={t('exam_tool_solubility', 'Eruvchanlik jadvali')}
            >
              <span aria-hidden="true">💧</span>
              <span className="hide-on-phone">{t('exam_tool_solubility_short', 'Eruvchanlik')}</span>
            </button>
            )}

            {tools.calculator && (
            <button
              type="button"
              onClick={() => setShowCalculatorModal(true)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                background: 'rgba(99, 102, 241, 0.18)',
                border: '1.5px solid #6366f1',
                color: 'var(--info-text)',
                fontWeight: 800,
                borderRadius: 10,
                padding: '5px 9px',
                cursor: 'pointer',
                fontSize: 12,
              }}
              title={t('exam_tool_calculator', 'Kalkulyator')}
              aria-label={t('exam_tool_calculator', 'Kalkulyator')}
            >
              <span aria-hidden="true">🧮</span>
              <span className="hide-on-phone">{t('exam_tool_calculator', 'Kalkulyator')}</span>
            </button>
            )}

            <span
              className={`st-pill st-pill--${subjectMeta.pillTone}`}
              data-subject={subjectMeta.subject}
              data-rasch-badges={subjectMeta.showRaschBadges ? 'true' : 'false'}
            >
              {t(subjectMeta.labelKey)}
            </span>

            <span
              className={`st-pill ${
                syncTracker.state === 'conflict' || syncTracker.state === 'expired'
                  ? 'st-pill--danger'
                  : offline || syncTracker.state === 'offline' || syncTracker.pendingIds.length > 0
                    ? 'st-pill--amber'
                    : 'st-pill--emerald'
              }`}
              role="status"
              aria-live="polite"
              title={`Confirmed: ${syncTracker.confirmedIds.length} · Pending: ${syncTracker.pendingIds.length}`}
            >
              {syncTracker.state === 'syncing'
                ? t('cbt_sync_syncing')
                : offline || syncTracker.state === 'offline'
                  ? `${t('cbt_sync_offline')} (${syncTracker.pendingIds.length})`
                  : syncTracker.pendingIds.length > 0
                    ? `${t('cbt_sync_pending')}: ${syncTracker.pendingIds.length}`
                    : `${t('cbt_sync_confirmed')}: ${syncTracker.confirmedIds.length}`}
            </span>

            <span
              style={{
                fontSize: 13,
                fontWeight: 800,
                color: 'var(--text-primary)',
                padding: '4px 8px',
                borderRadius: 8,
                background: 'rgba(255, 255, 255, 0.06)',
                border: '1px solid rgba(255, 255, 255, 0.1)',
                whiteSpace: 'nowrap',
              }}
            >
              {answeredCount}/{attempt.questions.length} ✓
            </span>
          </div>
        </div>

        <progress className="gx-exam-progress" aria-label={t('take_answered_stat')}
          max={Math.max(attempt.questions.length, 1)} value={answeredCount} />
      </header>

      <h1 className="take-test-title" style={{ fontSize: isMobile ? '1.1rem' : '1.35rem', marginBottom: 12 }}>
        {attempt.test_title}
      </h1>

      {offline && (
        <div className="exam-offline-badge" role="status" aria-live="assertive">
          <span className="exam-offline-badge__dot" aria-hidden="true" />
          ⚡ Oflayn — javoblar saqlanmoqda
        </div>
      )}
      {offline && (
        <div
          role="alert"
          style={{
            padding: '10px 16px',
            marginBottom: '16px',
            background: 'rgba(245, 158, 11, 0.12)',
            border: '1px solid #F59E0B',
            borderRadius: '10px',
            color: 'var(--warning-text)',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            fontWeight: 600,
            fontSize: '14px',
          }}
        >
          <span style={{ fontSize: '18px' }}>⚡</span>
          <span>{t('cbt_offline_banner', 'Oflayn rejim: Javoblaringiz IndexedDB xotirasida xavfsiz saqlanmoqda.')}</span>
        </div>
      )}
      {justSynced && (
        <div
          role="status"
          style={{
            padding: '10px 16px',
            marginBottom: '16px',
            background: 'rgba(16, 185, 129, 0.12)',
            border: '1px solid #10B981',
            borderRadius: '10px',
            color: '#047857',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            fontWeight: 600,
            fontSize: '14px',
          }}
        >
          <span style={{ fontSize: '18px' }}>✅</span>
          <span>{t('cbt_synced_banner', 'Sinxronlandi: Barcha oflayn javoblar serverga muvaffaqiyatli yuklandi!')}</span>
        </div>
      )}
      {expiredNotice && (
        <div
          role="alert"
          style={{
            padding: '12px 16px',
            marginBottom: '16px',
            background: 'rgba(239, 68, 68, 0.14)',
            border: '1px solid rgba(239, 68, 68, 0.45)',
            borderRadius: '12px',
            color: 'var(--danger-text)',
            fontWeight: 700,
            fontSize: '14px',
          }}
        >
          ⏳ {expiredNotice}
        </div>
      )}
      {err && <p className="error">{err}</p>}

      {finished && !result && (
        <div className="card">
          <p className="muted">{t('take_already_finished')}</p>
          <Link className="btn primary" to="/results">
            {t('my_results')}
          </Link>
        </div>
      )}

      {/* The exam itself disappears once the result is in: no questions under the score. */}
      {!result && (
      <>
      {failedCount > 0 && (
        <p className="error">
          {t('take_save_failed')} ({failedCount}){' '}
          <button className="btn sm" onClick={retryFailed} disabled={savingAll}>
            {savingAll ? t('loading') : t('essay_error_retry')}
          </button>
        </p>
      )}

      {/* Audio player for IELTS Listening or multimedia passages */}
      {activeAudioUrl && (
        <AudioPlayerBar
          src={activeAudioUrl}
          title={attempt.test_title}
          sectionName={activeSection?.name}
          playLimit={currentQuestion?.passage?.audio_play_limit ?? attempt.audio_play_limit ?? null}
          storageKey={`cbt_audio_plays_${attemptId}_${currentQuestion?.passage?.id ?? activeSection?.id ?? 'main'}`}
        />
      )}

      {/* Unified Chemistry 118-element Periodic & Solubility Table Modal */}
      {showChemRefModal && (
        <ChemistryReferenceModal
          open={showChemRefModal}
          onClose={() => setShowChemRefModal(false)}
        />
      )}

      {/* Chemistry Periodic Table Modal */}
      {showPeriodicModal && (
        <Suspense fallback={null}>
          <PeriodicTableModal
            isOpen={showPeriodicModal}
            onClose={() => setShowPeriodicModal(false)}
          />
        </Suspense>
      )}

      {/* Solubility Table Modal */}
      {showSolubilityModal && (
        <Suspense fallback={null}>
          <SolubilityTableModal
            isOpen={showSolubilityModal}
            onClose={() => setShowSolubilityModal(false)}
          />
        </Suspense>
      )}

      {/* Calculator Modal */}
      {showCalculatorModal && (
        <Suspense fallback={null}>
          <CalculatorModal
            isOpen={showCalculatorModal}
            onClose={() => setShowCalculatorModal(false)}
          />
        </Suspense>
      )}

      {/* Mode switch, hotkey hints, quick finish button */}
      <div className="test-top-bar">
        <div className="test-mode-switch" role="tablist">
          <button
            type="button"
            className={`test-mode-btn${singleMode ? ' active' : ''}`}
            onClick={() => setSingleMode(true)}
          >
            <FileText size={14} /> {t('take_single_mode') || '1 tadan ishlash'}
          </button>
          <button
            type="button"
            className={`test-mode-btn${!singleMode ? ' active' : ''}`}
            onClick={() => setSingleMode(false)}
          >
            <LayoutGrid size={14} /> {t('take_all_mode') || 'Barcha savollar'}
          </button>
        </div>

        {singleMode && (
          <div className="hotkey-hint-pill hide-on-phone" title={t('cbt_hotkey_hint_bar')}>
            <Keyboard size={13} style={{ color: 'var(--warning-text)' }} />
            <span>
              <kbd className="hotkey-kbd">←</kbd> <kbd className="hotkey-kbd">→</kbd> {t('hotkey_questions')} ·{' '}
              <kbd className="hotkey-kbd">1–4</kbd> / <kbd className="hotkey-kbd">A–D</kbd> {t('hotkey_select')} ·{' '}
              <kbd className="hotkey-kbd">F</kbd> {t('cbt_hotkey_flag')}
            </span>
          </div>
        )}

        {!finished && !result && (
          <div className="hide-on-phone" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button
              type="button"
              className="btn sm"
              style={{ borderColor: 'rgba(239, 68, 68, 0.4)', color: 'var(--danger-text)' }}
              disabled={submitting}
              onClick={() => setConfirmOpen(true)}
            >
              {submitting ? t('loading') : t('take_finish')}
            </button>
          </div>
        )}
      </div>

      {integrityWarning && (
        <div
          role="alert"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 10,
            padding: '10px 14px',
            borderRadius: 12,
            marginBottom: 12,
            background: 'rgba(239, 68, 68, 0.12)',
            border: '1px solid rgba(239, 68, 68, 0.38)',
            color: 'var(--danger-text)',
            fontSize: '0.88rem',
            fontWeight: 700,
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <AlertTriangle size={16} aria-hidden="true" />
            <span>{integrityWarning}</span>
          </span>
          <button
            type="button"
            className="btn sm ghost"
            onClick={() => setIntegrityWarning(null)}
            aria-label={t('close')}
            style={{ minWidth: 36, minHeight: 36 }}
          >
            ✕
          </button>
        </div>
      )}

      {/* Interactive Question Palette (Desktop) */}
      <div className="q-palette-container hide-on-phone">
        <div className="q-palette-header">
          <span style={{ fontWeight: 700, color: 'var(--ink)' }}>
            {t('questions')}: {safeQIndex + 1} / {attempt.questions.length}
          </span>
          <span>
            <span style={{ color: 'var(--success-text)', fontWeight: 700 }}>✓ {answeredCount}</span>{' '}
            {t('take_answered_stat') || 'ta belgilandi'} ·{' '}
            <span style={{ color: 'var(--danger-text)', fontWeight: 700 }}>{unanswered}</span>{' '}
            {t('take_left_stat') || 'ta qoldi'}
            {flaggedCount > 0 && (
              <>
                {' '}·{' '}
                <span style={{ color: 'var(--warning-text)', fontWeight: 700 }}>🚩 {flaggedCount}</span>{' '}
                {t('take_flagged_stat') || 'ta shubhali'}
              </>
            )}
          </span>
        </div>
        {submitSummary.pendingCount > 0 && (
          <div
            role="status"
            style={{
              padding: '10px 14px',
              borderRadius: 10,
              background: 'rgba(245, 158, 11, 0.12)',
              border: '1px solid rgba(245, 158, 11, 0.35)',
              color: 'var(--warning-text)',
              marginBottom: 10,
              fontSize: '0.88rem',
            }}
          >
            ⏳ {t('cbt_pending_submit_warn')} ({submitSummary.pendingCount})
          </div>
        )}
        <div className="q-palette-grid">
          {attempt.questions.map((q, i) => {
            const a = answers[q.id];
            const done = Boolean(a && entryHasContent(q, a));
            return (
              <PaletteBadge
                key={q.id}
                index={i}
                questionId={q.id}
                isActive={singleMode && safeQIndex === i}
                done={done}
                hasFailed={Boolean(failed[q.id])}
                isFlagged={Boolean(flagged[q.id])}
                isPending={pendingIdSet.has(q.id)}
                onSelect={handlePaletteSelect}
              />
            );
          })}
        </div>
      </div>

      <SectionNav
        sections={sections}
        progress={attempt.section_progress ?? []}
        counts={sectionCounts}
        activeSectionId={singleMode ? currentQuestion?.section_id : null}
        onSelectSection={(sectionId) => {
          const idx = attempt.questions.findIndex((q) => q.section_id === sectionId);
          if (idx !== -1) {
            setCurrentQIndex(idx);
            if (!singleMode) {
              const el = document.getElementById(`section-${sectionId}`);
              el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
          }
        }}
      />

      {/* Questions Render: Single Question or All Blocks */}
      {singleMode && currentQuestion ? (
        <AnimatePresence mode="wait">
          <motion.div
            key={currentQuestion.id}
            initial={{ opacity: 0, x: 12 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -12 }}
            transition={{ duration: 0.15 }}
          >
            {currentQuestion.passage ||
            shouldUseSplitScreen(
              attempt?.subject,
              '',
              currentQuestion.text,
            ) ? (
              isMobile ? (
                <div>
                  <div style={{ marginBottom: 10 }}>
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      aria-expanded={mobilePassageOpen}
                      onClick={() => setMobilePassageOpen((v) => !v)}
                      style={{ width: '100%', justifyContent: 'space-between' }}
                    >
                      <span>📖 {currentQuestion.passage?.title || t('cbt_passage_open')}</span>
                      <span>{mobilePassageOpen ? t('cbt_passage_close') : t('cbt_passage_open')}</span>
                    </button>
                    {mobilePassageOpen && (
                      <div style={{ marginTop: 8 }}>
                        {currentQuestion.passage ? (
                          <PassageCard passage={currentQuestion.passage} />
                        ) : (
                          <div className="st-card p-3 text-sm leading-relaxed whitespace-pre-wrap">
                            {currentQuestion.text}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                  <div>{renderQuestionCard(currentQuestion, safeQIndex, true)}</div>
                </div>
              ) : (
                <div className="single-q-split has-passage">
                  {currentQuestion.passage ? (
                    <PassageCard passage={currentQuestion.passage} />
                  ) : (
                    <div className="st-card p-4 text-sm leading-relaxed whitespace-pre-wrap overflow-y-auto max-h-[70vh]">
                      {currentQuestion.text}
                    </div>
                  )}
                  <div>{renderQuestionCard(currentQuestion, safeQIndex, true)}</div>
                </div>
              )
            ) : (
              <div>{renderQuestionCard(currentQuestion, safeQIndex, true)}</div>
            )}
          </motion.div>
        </AnimatePresence>
      ) : (
        <>
          {blocks.map((block, bi) => (
            <div key={bi}>
              {block.passage && <PassageCard passage={block.passage} />}
              {block.questions.map(({ q, index: i }) => renderQuestionCard(q, i, false))}
            </div>
          ))}
          {!finished && !result && (
            <button
              className="btn primary"
              disabled={submitting}
              onClick={() => setConfirmOpen(true)}
              style={{ marginTop: 16 }}
            >
              {submitting ? t('loading') : t('take_finish')}
            </button>
          )}
        </>
      )}

      {confirmOpen && !result && (
        <div
          ref={confirmDialogRef}
          className="card"
          role="dialog"
          aria-modal="true"
          style={{
            marginTop: 16,
            background: 'var(--card-bg, #18181b)',
            border: '1px solid rgba(255, 255, 255, 0.15)',
            boxShadow: '0 20px 40px rgba(0,0,0,0.5)',
            borderRadius: 16,
            padding: 24,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <h3 style={{ margin: 0, fontSize: '1.2rem', fontWeight: 800 }}>
              🏁 {t('take_confirm_title') || "Testni yakunlashni tasdiqlaysizmi?"}
            </h3>
            <button
              type="button"
              className="btn sm ghost"
              onClick={() => setConfirmOpen(false)}
              style={{ padding: '4px 10px' }}
            >
              ✕
            </button>
          </div>

          {/* 3-Column Summary Cards */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
              gap: 12,
              marginBottom: 16,
            }}
          >
            <div
              style={{
                padding: '12px 14px',
                borderRadius: 12,
                background: 'rgba(16, 185, 129, 0.1)',
                border: '1px solid rgba(16, 185, 129, 0.3)',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '1.4rem', fontWeight: 800, color: 'var(--success-text)' }}>{answeredCount}</div>
              <div style={{ fontSize: '0.8rem', color: 'var(--success-text)', fontWeight: 600 }}>{t('cbt_answered_label', 'Javob berilgan')}</div>
            </div>

            <div
              style={{
                padding: '12px 14px',
                borderRadius: 12,
                background: unanswered === 0 ? 'rgba(255, 255, 255, 0.04)' : 'rgba(239, 68, 68, 0.1)',
                border: unanswered === 0 ? '1px solid rgba(255, 255, 255, 0.1)' : '1px solid rgba(239, 68, 68, 0.3)',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '1.4rem', fontWeight: 800, color: unanswered === 0 ? 'var(--muted)' : '#ef4444' }}>
                {unanswered}
              </div>
              <div style={{ fontSize: '0.8rem', color: unanswered === 0 ? 'var(--muted)' : '#ef4444', fontWeight: 600 }}>
                Javobsiz qolgan
              </div>
            </div>

            <div
              style={{
                padding: '12px 14px',
                borderRadius: 12,
                background: flaggedCount > 0 ? 'rgba(245, 158, 11, 0.12)' : 'rgba(255, 255, 255, 0.04)',
                border: flaggedCount > 0 ? '1px solid rgba(245, 158, 11, 0.4)' : '1px solid rgba(255, 255, 255, 0.1)',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '1.4rem', fontWeight: 800, color: flaggedCount > 0 ? '#f59e0b' : 'var(--muted)' }}>
                {flaggedCount}
              </div>
              <div style={{ fontSize: '0.8rem', color: flaggedCount > 0 ? '#f59e0b' : 'var(--muted)', fontWeight: 600 }}>
                Shubhali (Flagged)
              </div>
            </div>
          </div>

          {submitSummary.pendingCount > 0 && (
            <div
              style={{
                padding: '10px 14px',
                borderRadius: 10,
                background: 'rgba(245, 158, 11, 0.12)',
                border: '1px solid rgba(245, 158, 11, 0.35)',
                color: 'var(--warning-text)',
                marginBottom: 14,
                fontSize: '0.88rem',
              }}
            >
              ⏳ {t('cbt_pending_submit_warn')} ({submitSummary.pendingCount})
            </div>
          )}

          {flaggedCount > 0 && (
            <div
              style={{
                padding: '10px 14px',
                borderRadius: 10,
                background: 'rgba(245, 158, 11, 0.1)',
                border: '1px solid rgba(245, 158, 11, 0.3)',
                color: 'var(--warning-text)',
                marginBottom: 14,
                fontSize: '0.88rem',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <span>🚩</span>
              <span>
                Sizda <strong>{flaggedCount} ta</strong> qayta tekshirish uchun belgilangan savol bor. Istasangiz, pastdagi raqamni bosib tekshirib olishingiz mumkin.
              </span>
            </div>
          )}

          {attempt.questions.some(
            (q) => q.question_type === 'written' && (!answers[q.id]?.written || !answers[q.id].written.trim())
          ) && (
            <div
              style={{
                padding: '12px 16px',
                borderRadius: 10,
                background: 'rgba(239, 68, 68, 0.12)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                color: 'var(--danger-text)',
                marginBottom: 14,
              }}
            >
              <strong style={{ display: 'block', fontSize: '0.95rem', marginBottom: 4 }}>
                ⚠️ {t('essay_empty_warning_title')}
              </strong>
              <span style={{ fontSize: '0.86rem', lineHeight: 1.5, display: 'block' }}>
                {t('essay_empty_warning_body')}
              </span>
            </div>
          )}

          <p className="muted small" style={{ marginBottom: 10 }}>
            {t('take_map_hint', 'Savollar xaritasi: raqamni bosib savolga qaytishingiz mumkin')}
          </p>

          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 8,
              maxHeight: '220px',
              overflowY: 'auto',
              padding: '4px 0',
            }}
          >
            {attempt.questions.map((q, i) => {
              const a = answers[q.id];
              const done = Boolean(a && entryHasContent(q, a));
              const isFlag = Boolean(flagged[q.id]);
              return (
                <button
                  type="button"
                  key={q.id}
                  onClick={() => {
                    setCurrentQIndex(i);
                    setConfirmOpen(false);
                    if (!singleMode) {
                      const el = document.getElementById(`question-${q.id}`);
                      el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }
                  }}
                  className={`badge${done ? ' green' : ' rose'}`}
                  style={{
                    position: 'relative',
                    cursor: 'pointer',
                    padding: '6px 12px',
                    fontSize: '0.85rem',
                    border: isFlag ? '2px solid #f59e0b' : undefined,
                  }}
                  title={`Savol ${i + 1} ga o'tish${isFlag ? ' (Shubhali)' : ''}`}
                >
                  {i + 1}
                  {isFlag && <span style={{ marginLeft: 3, fontSize: '0.75rem' }}>🚩</span>}
                </button>
              );
            })}
          </div>

          <div className="toolbar" style={{ marginTop: 20, display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button className="btn ghost" onClick={() => setConfirmOpen(false)}>
              {t('cancel')}
            </button>
            <button
              className="btn primary"
              disabled={submitting}
              onClick={() => {
                setConfirmOpen(false);
                doSubmit(false);
              }}
              style={{ minHeight: 42, fontWeight: 700 }}
            >
              <Check size={18} />
              {submitting ? t('loading') : t('confirm')}
            </button>
          </div>
        </div>
      )}

      {/* Safe Exit Confirmation Modal */}
      {exitConfirmOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.85)',
            backdropFilter: 'blur(10px)',
            zIndex: 10000,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 16,
          }}
          role="alertdialog"
          aria-modal="true"
          onClick={() => setExitConfirmOpen(false)}
        >
          <div
            style={{
              maxWidth: 440,
              width: '100%',
              background: 'var(--modal-bg)',
              border: '1.5px solid rgba(245, 158, 11, 0.45)',
              borderRadius: 20,
              padding: '24px 20px',
              textAlign: 'center',
              boxShadow: '0 25px 50px rgba(0, 0, 0, 0.7), 0 0 30px rgba(245, 158, 11, 0.2)',
              color: 'var(--text-primary)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                width: 56,
                height: 56,
                borderRadius: '50%',
                background: 'rgba(245, 158, 11, 0.15)',
                border: '1.5px solid rgba(245, 158, 11, 0.4)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 16px',
                color: 'var(--warning-text)',
                fontSize: 26,
              }}
            >
              🚪
            </div>
            <h3 style={{ fontSize: '1.25rem', fontWeight: 800, marginBottom: 8, color: '#fef08a' }}>
              Imtihondan chiqmoqchimisiz?
            </h3>
            <p style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', lineHeight: 1.55, marginBottom: 20 }}>
              Barcha belgilangan javoblaringiz saqlangan. Ammo imtihon vaqti to&apos;xtamaydi va vaqt tugasa test avtomatik topshiriladi.
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <button
                type="button"
                onClick={() => setExitConfirmOpen(false)}
                className="btn primary"
                style={{ minHeight: 46, fontWeight: 700, fontSize: '0.95rem' }}
              >
                Davom etish
              </button>
              <button
                type="button"
                onClick={() => {
                  setExitConfirmOpen(false);
                  navigate('/tests');
                }}
                className="btn ghost"
                style={{ minHeight: 46, borderColor: 'rgba(239, 68, 68, 0.4)', color: 'var(--danger-text)', fontWeight: 700, fontSize: '0.95rem' }}
              >
                Chiqish
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Tactile Bottom Sheet Modal: Question Palette */}
      {paletteSheetOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.78)',
            backdropFilter: 'blur(8px)',
            zIndex: 9000,
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'center',
          }}
          onClick={() => setPaletteSheetOpen(false)}
        >
          <div
            style={{
              width: '100%',
              maxWidth: 640,
              maxHeight: '84vh',
              background: 'var(--card-bg, #0f172a)',
              borderTop: '2px solid rgba(245, 158, 11, 0.4)',
              borderRadius: '24px 24px 0 0',
              padding: '16px 16px max(18px, env(safe-area-inset-bottom))',
              boxShadow: '0 -20px 45px rgba(0, 0, 0, 0.75)',
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
              overflow: 'hidden',
              animation: 'slideUp 0.2s ease-out',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Grab handle */}
            <div
              style={{
                width: 44,
                height: 5,
                borderRadius: 999,
                background: 'rgba(255, 255, 255, 0.25)',
                margin: '0 auto 2px',
              }}
            />

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 16.5, fontWeight: 800, color: 'var(--text-primary)' }}>
                  {t('take_palette_title', 'Savollar palitrasi')} ({attempt.questions.length})
                </h3>
                <p style={{ margin: '2px 0 0', fontSize: 12, opacity: 0.7 }}>
                  {t('take_palette_hint', 'Istalgan savolga bitta teginishda o‘ting')}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPaletteSheetOpen(false)}
                style={{
                  background: 'rgba(255, 255, 255, 0.08)',
                  border: 'none',
                  borderRadius: 8,
                  color: 'inherit',
                  padding: '6px 12px',
                  fontSize: 13,
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                ✕ Yopish
              </button>
            </div>

            {/* Quick Status Legend */}
            <div
              style={{
                display: 'flex',
                gap: 12,
                flexWrap: 'wrap',
                background: 'rgba(255, 255, 255, 0.04)',
                padding: '8px 12px',
                borderRadius: 12,
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: 5, color: '#4ade80' }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', background: '#10b981' }} />
                Yechilgan ({answeredCount})
              </span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 5, color: 'var(--warning-text)' }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', background: '#f59e0b' }} />
                ⭐ Shubhali ({flaggedCount})
              </span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 5, color: 'var(--text-muted)' }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', background: '#334155' }} />
                Javobsiz ({unanswered})
              </span>
            </div>

            {/* Questions Grid */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(46px, 1fr))',
                gap: 8,
                overflowY: 'auto',
                padding: '4px 2px 14px',
                maxHeight: '46vh',
                WebkitOverflowScrolling: 'touch',
              }}
            >
              {attempt.questions.map((q, i) => {
                const a = answers[q.id];
                const isDone = Boolean(a && entryHasContent(q, a));
                const isFlag = Boolean(flagged[q.id]);
                const isVis = Boolean(visited[q.id]);
                const isCur = safeQIndex === i;

                let badgeBg = '#f8fafc';
                let badgeColor = '#0f172a';
                let borderStyle = '1.5px solid #cbd5e1';
                if (isVis && !isDone) {
                  badgeBg = '#334155';
                  badgeColor = '#e2e8f0';
                  borderStyle = '1.5px solid #475569';
                }
                if (isDone) {
                  badgeBg = '#10b981';
                  badgeColor = '#ffffff';
                  borderStyle = '1.5px solid #059669';
                }
                if (isFlag) {
                  badgeBg = '#f59e0b';
                  badgeColor = '#0f172a';
                  borderStyle = '2px solid #fbbf24';
                }

                return (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => {
                      setCurrentQIndex(i);
                      setPaletteSheetOpen(false);
                      if (!singleMode) {
                        const el = document.getElementById(`question-${q.id}`);
                        el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                      }
                    }}
                    style={{
                      height: 46,
                      borderRadius: 12,
                      background: badgeBg,
                      color: badgeColor,
                      border: borderStyle,
                      fontWeight: 800,
                      fontSize: 14,
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      position: 'relative',
                      boxShadow: isCur
                        ? '0 0 0 2.5px #38bdf8, 0 0 12px rgba(56, 189, 248, 0.6)'
                        : isFlag
                        ? '0 0 10px rgba(245, 158, 11, 0.4)'
                        : 'none',
                      transform: isCur ? 'scale(1.05)' : 'none',
                      transition: 'all 0.12s ease',
                    }}
                  >
                    {i + 1}
                    {isFlag && (
                      <span
                        style={{
                          position: 'absolute',
                          top: -4,
                          right: -3,
                          fontSize: 10,
                          lineHeight: 1,
                        }}
                      >
                        ⭐
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Bottom Sheet Action */}
            <div style={{ display: 'flex', gap: 10, paddingTop: 6, borderTop: '1px solid rgba(255, 255, 255, 0.08)' }}>
              <button
                type="button"
                onClick={() => {
                  setPaletteSheetOpen(false);
                  setConfirmOpen(true);
                }}
                className="btn primary"
                style={{
                  width: '100%',
                  minHeight: 46,
                  background: '#10b981',
                  borderColor: '#10b981',
                  fontWeight: 800,
                  fontSize: 15,
                  borderRadius: 12,
                }}
              >
                🏁 Testni yakunlash ({answeredCount}/{attempt.questions.length})
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sticky Bottom Bar for Mobile & Compact CBT Experience */}
      {!finished && !result && (
        <div
          className="mobile-exam-bottom-bar"
          style={{
            position: 'fixed',
            bottom: 0,
            left: 0,
            right: 0,
            zIndex: 35,
            background: 'var(--topbar-bg)',
            backdropFilter: 'blur(16px)',
            borderTop: '1px solid var(--border-subtle)',
            padding: '8px 12px max(8px, env(safe-area-inset-bottom))',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            boxShadow: '0 -6px 24px -12px rgba(18, 43, 32, 0.3)',
          }}
        >
          <button
            type="button"
            disabled={safeQIndex === 0 || finished || submitting}
            onClick={() => {
              setCurrentQIndex((prev) => Math.max(0, prev - 1));
              window.scrollTo({ top: 0, behavior: 'smooth' });
            }}
            className="btn ghost"
            style={{
              minWidth: 44,
              height: 44,
              borderRadius: 12,
              padding: '0 8px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontWeight: 700,
            }}
            title={t('take_prev_full', 'Oldingi savol')}
              aria-label={t('take_prev_full', 'Oldingi savol')}
          >
            <ChevronLeft size={20} />
          </button>

          <button
            type="button"
            onClick={() => setPaletteSheetOpen(true)}
            style={{
              flex: 1,
              minHeight: 44,
              borderRadius: 12,
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              fontSize: 13.5,
              fontWeight: 800,
              cursor: 'pointer',
              transition: 'background 0.15s ease',
            }}
            title={t('cbt_open_palette_aria', 'Savollar palitrasini ochish')}
          >
            <span>
              {t('question', 'Savol')} {safeQIndex + 1}/{attempt.questions.length}
            </span>
            <span style={{ opacity: 0.4 }}>|</span>
            <span style={{ color: 'var(--warning-text)', display: 'flex', alignItems: 'center', gap: 4 }}>
              {t('take_palette_title', 'Savollar palitrasi')} ☰
            </span>
            {flaggedCount > 0 && (
              <span
                style={{
                  background: 'rgba(245, 158, 11, 0.25)',
                  color: 'var(--warning-text)',
                  borderRadius: 999,
                  padding: '1px 6px',
                  fontSize: 11,
                  fontWeight: 800,
                }}
              >
                ⭐ {flaggedCount}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => currentQuestion && toggleFlag(currentQuestion.id)}
            style={{
              minWidth: 44,
              height: 44,
              borderRadius: 12,
              border: (currentQuestion && flagged[currentQuestion.id])
                ? '2px solid #f59e0b'
                : '1px solid var(--border-subtle)',
              background: (currentQuestion && flagged[currentQuestion.id])
                ? 'rgba(245, 158, 11, 0.25)'
                : 'var(--bg-elevated)',
              color: (currentQuestion && flagged[currentQuestion.id]) ? 'var(--warning-text)' : 'var(--text-muted)',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 18,
            }}
            title={currentQuestion && flagged[currentQuestion.id] ? t('take_unflag', 'Belgini olib tashlash') : t('take_flag_full', 'Keyin qaytish uchun belgilash')}
            aria-label={currentQuestion && flagged[currentQuestion.id] ? t('take_unflag', 'Belgini olib tashlash') : t('take_flag_full', 'Keyin qaytish uchun belgilash')}
            aria-pressed={!!(currentQuestion && flagged[currentQuestion.id])}
          >
            {currentQuestion && flagged[currentQuestion.id] ? '⭐' : '☆'}
          </button>

          {safeQIndex < attempt.questions.length - 1 ? (
            <button
              type="button"
              disabled={finished || submitting}
              onClick={() => {
                setCurrentQIndex((prev) => Math.min(attempt.questions.length - 1, prev + 1));
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
              className="btn primary"
              style={{
                minWidth: 44,
                height: 44,
                borderRadius: 12,
                padding: '0 8px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontWeight: 700,
              }}
              title={t('take_next_full', 'Keyingi savol')}
              aria-label={t('take_next_full', 'Keyingi savol')}
            >
              <ChevronRight size={20} />
            </button>
          ) : (
            <button
              type="button"
              disabled={finished || submitting}
              onClick={() => setConfirmOpen(true)}
              className="btn primary"
              style={{
                minHeight: 44,
                borderRadius: 12,
                padding: '0 12px',
                background: 'var(--brand-primary)',
                borderColor: 'var(--brand-primary)',
                color: 'var(--brand-primary-text)',
                display: 'flex',
                alignItems: 'center',
                gap: 4,
                fontWeight: 800,
              }}
              title={t('take_finish_full', 'Testni yakunlash')}
              aria-label={t('take_finish_full', 'Testni yakunlash')}
            >
              <Check size={18} />
            </button>
          )}
        </div>
      )}

      </>
      )}

      {result && (
        <div style={{ marginTop: 24 }}>
          <FeedbackPrompt />
          {result.grading_status === 'pending_grading' ? (
            <div className="card" style={{ padding: 24, textAlign: 'center' }}>
              <h2>{t('take_pending_title')}</h2>
              <p className="muted">{t('take_pending_msg')}</p>
              <p className="stat-value">{num(result.objective_score, 0)}</p>
              <p className="muted small">
                {t('take_objective_done')} · {t('take_writing_pending')}
              </p>
              <div className="toolbar" style={{ marginTop: 16, justifyContent: 'center' }}>
                <button
                  className="btn primary"
                  disabled={submitting}
                  onClick={async () => {
                    setSubmitting(true);
                    setErr(null);
                    try {
                      const out = (await TestsApi.finalize(attemptId)) as unknown as {
                        result?: SubmitResult;
                        status?: string;
                        detail?: string;
                      } & SubmitResult;
                      if (out && typeof out === 'object' && 'result' in out && out.result) {
                        setResult(out.result as SubmitResult);
                      } else {
                        setErr((out as { detail?: string }).detail ?? t('take_pending_msg'));
                      }
                    } catch (e) {
                      setErr(e instanceof Error ? e.message : t('take_pending_msg'));
                    } finally {
                      setSubmitting(false);
                    }
                  }}
                >
                  {t('take_finalize')}
                </button>
                <button className="btn ghost" onClick={() => navigate('/results')}>
                  {t('take_view_results')}
                </button>
              </div>
            </div>
          ) : (
            result.result_id ? (
              // The full analysis (every question, why it was wrong, explanations) lives on the results page.
              <Navigate to={`/results/${result.result_id}`} replace />
            ) : (
              <div className="card" style={{ padding: 24, textAlign: 'center' }}>
                <h2>{t('take_submitted_title')}</h2>
                <div className="toolbar" style={{ marginTop: 16, justifyContent: 'center' }}>
                  <button className="btn primary" onClick={() => navigate('/results')}>
                    {t('take_view_results')}
                  </button>
                </div>
              </div>
            )
          )}
        </div>
      )}

      {/* 409 SESSION_TAKEN_OVER Recovery Modal */}
      {takeoverModalOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.85)',
            backdropFilter: 'blur(10px)',
            zIndex: 10020,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 16,
          }}
          role="alertdialog"
          aria-modal="true"
        >
          <div className="st-card" style={{ maxWidth: 460, width: '100%' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
              <ShieldAlert size={24} style={{ color: 'var(--st-streak)' }} />
              <h3 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800 }}>
                {t('cbt_takeover_title')}
              </h3>
            </div>
            <p className="muted" style={{ fontSize: '0.92rem', lineHeight: 1.55, marginBottom: 18 }}>
              {t('cbt_takeover_body')}
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, justifyContent: 'flex-end' }}>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                disabled={takeoverBusy}
                onClick={() => navigate('/tests')}
              >
                {t('cbt_takeover_back')}
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                disabled={takeoverBusy}
                onClick={handleTakeoverSession}
              >
                {takeoverBusy ? t('loading') : t('cbt_takeover_btn')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Strict Exam Mode — Warning Modal (Violations 1 and 2) */}
      {warningModalOpen && !cheatedModalOpen && !finished && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.85)',
            backdropFilter: 'blur(8px)',
            zIndex: 9999,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 16,
          }}
          role="alertdialog"
          aria-modal="true"
        >
          <div
            style={{
              maxWidth: 480,
              width: '100%',
              background: 'var(--modal-bg)',
              border: '2px solid #f59e0b',
              borderRadius: 16,
              padding: '24px 20px',
              textAlign: 'center',
              boxShadow: '0 20px 40px rgba(0, 0, 0, 0.6), 0 0 30px rgba(245, 158, 11, 0.25)',
              color: 'var(--text-primary)',
            }}
          >
            <div
              style={{
                width: 56,
                height: 56,
                borderRadius: '50%',
                background: 'rgba(245, 158, 11, 0.15)',
                border: '2px solid rgba(245, 158, 11, 0.5)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 16px',
                color: 'var(--warning-text)',
              }}
            >
              <AlertTriangle size={32} />
            </div>
            <h2 style={{ fontSize: '1.25rem', fontWeight: 800, marginBottom: 8, color: '#fef08a' }}>
              {t('exam_focus_event_title')}
            </h2>
            <p style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', lineHeight: 1.55, marginBottom: 16 }}>
              {t('exam_focus_event_body')}
            </p>
            <div
              style={{
                display: 'inline-block',
                background: 'rgba(239, 68, 68, 0.15)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                borderRadius: 8,
                padding: '6px 14px',
                color: 'var(--danger-text)',
                fontWeight: 700,
                fontSize: '0.9rem',
                marginBottom: 20,
              }}
            >
              {t('exam_focus_event_count').replace('{count}', String(violationCount))}
            </div>
            <button
              type="button"
              className="btn primary"
              onClick={() => setWarningModalOpen(false)}
              style={{ width: '100%', minHeight: 44, fontWeight: 700, fontSize: '0.95rem' }}
            >
              {t('exam_focus_event_continue')}
            </button>
          </div>
        </div>
      )}

      {/* Strict Exam Mode — Cheating Auto-Submitted Modal (3rd Violation) */}
      {cheatedModalOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.92)',
            backdropFilter: 'blur(10px)',
            zIndex: 10000,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 16,
          }}
          role="alertdialog"
          aria-modal="true"
        >
          <div
            style={{
              maxWidth: 480,
              width: '100%',
              background: 'var(--modal-bg)',
              border: '2px solid #ef4444',
              borderRadius: 16,
              padding: '28px 20px',
              textAlign: 'center',
              boxShadow: '0 20px 40px rgba(0, 0, 0, 0.8), 0 0 35px rgba(239, 68, 68, 0.4)',
              color: 'var(--text-primary)',
            }}
          >
            <div
              style={{
                width: 64,
                height: 64,
                borderRadius: '50%',
                background: 'rgba(239, 68, 68, 0.2)',
                border: '2px solid rgba(239, 68, 68, 0.6)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 16px',
                color: 'var(--danger-text)',
              }}
            >
              <ShieldAlert size={36} />
            </div>
            <h2 style={{ fontSize: '1.3rem', fontWeight: 800, marginBottom: 8, color: 'var(--danger-text)' }}>
              {t('exam_historical_review_flag')}
            </h2>
            <p style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', lineHeight: 1.55, marginBottom: 16 }}>
              {t('exam_historical_review_body')}
            </p>
            <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)' }}>
              Natijalar sahifasiga yo'naltirilmoqda…
            </div>
          </div>
        </div>
      )}
      {streakCelebration !== null && (
        <Suspense fallback={null}>
          <StreakCelebrationModal
            streakCount={streakCelebration}
            onClose={() => setStreakCelebration(null)}
          />
        </Suspense>
      )}
    </div>
  );
}
