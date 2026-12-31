/**
 * Teacher Studio client: types + calls for /api/v1/teacher/studio/*
 * (apps/tests/views_studio.py). Block shapes mirror apps/tests/studio_service.py.
 */
import { api } from './api';
import {
  STUDIO_SUBJECTS,
  TOPICS_BY_SUBJECT,
  type BankItem,
  type StudioSubject,
} from './studioBuilder';

export { STUDIO_SUBJECTS, TOPICS_BY_SUBJECT, type StudioSubject };

export type BlockType = 'mcq' | 'tfng' | 'matching' | 'gap' | 'short' | 'multipart' | 'written';
export type SectionCode = 'GENERAL' | 'READING' | 'LISTENING';

export const BLOCK_TYPES: BlockType[] = ['mcq', 'tfng', 'matching', 'gap', 'short', 'multipart', 'written'];
export const SECTION_CODES: SectionCode[] = ['GENERAL', 'READING', 'LISTENING'];
export const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
export const TF_LABELS = ['TRUE', 'FALSE', 'NOT GIVEN'];
export const YN_LABELS = ['YES', 'NO', 'NOT GIVEN'];
export function toggleCorrectChoice(answer: string, choice: string): string {
  const selected = new Set(answer.split(',').filter(Boolean));
  if (selected.has(choice)) selected.delete(choice);
  else selected.add(choice);
  return [...selected].sort().join(',');
}

export interface StudioQuestionTable {
  headers: string[];
  rows: string[][];
}

export interface StudioQuestion {
  id?: number;
  source_number?: number;
  source_page?: number;
  source_document?: number;
  number: number;
  text: string;
  options: string[];
  answer: string;
  multiple_answers?: boolean;
  points?: number;
  explanation?: string;
  topic?: string;
  image_path?: string;
  image_url?: string;
  option_images?: string[];
  option_image_urls?: string[];
  table?: StudioQuestionTable;
  subparts?: string[];
  answers?: string[];
  /** Written block only: word-count guidance shown to the student (0 = none). */
  min_words?: number;
  max_words?: number;
  /** Import preview only (PPTX): the slide the question starts on. */
  slide?: number;
}

export interface StudioBlock {
  /** Client-only key for React lists; ignored by the API. */
  key?: string;
  type: BlockType;
  section: SectionCode;
  title: string;
  /** Subject topic code; '' when untagged. */
  topic?: string;
  instructions: string;
  passage: string;
  stimulus_ref?: string;
  gap_text: string;
  options: string[];
  questions: StudioQuestion[];
  audio_path?: string;
  audio_url?: string;
  audio_play_limit?: number;
  transcript?: string;
  image_path?: string;
  image_url?: string;
}

export interface StudioIssue {
  block: number;
  number: number | null;
  option: number | null;
  code: string;
}

export interface ProfileCheckResult {
  profile: string | null;
  version?: string;
  status?: 'official' | 'practice_approximation';
  matches: boolean | null;
  total_tasks?: number;
  present_tasks?: number;
  issues: { code: string; block?: string; expected?: number; present?: number; count?: number }[];
}
export type AssessmentCategory = 'topic_test' | 'attestation' | 'full_mock' | 'national_cert' | 'classroom_quiz';
export const ASSESSMENT_CATEGORIES: AssessmentCategory[] = [
  'classroom_quiz',
  'topic_test',
  'attestation',
  'full_mock',
  'national_cert',
];

export interface StudioTestSummary {
  id: number;
  title: string;
  subject: string;
  assessment_category?: AssessmentCategory;
  status: 'draft' | 'published' | 'archived';
  time_limit_minutes: number;
  enable_rash?: boolean;
  shuffle_questions?: boolean;
  shuffle_options?: boolean;
  max_tab_switches?: number | null;
  is_timed?: boolean;
  available_from?: string | null;
  available_until?: string | null;
  mock_code: string;
  access_pin: string;
  description: string;
  /** Who may take it: own groups (default), groups + PRO/Premium, or everyone. */
  audience?: StudioAudience;
  editable: boolean;
  is_studio: boolean;
  updated_at: string | null;
}

export interface StudioAssignment {
  id: number;
  test_id?: number | null;
  group_id: number | null;
  group_name: string;
  student_id?: number | null;
  student_name?: string;
  student_count: number;
  start_date?: string | null;
  due_at: string;
  time_limit?: number;
  max_attempts?: number;
  telegram_linked?: boolean;
  telegram_chat_title?: string;
  show_results_immediately?: boolean;
}

export interface StudioLinks {
  join_code: string;
  access_pin: string;
  tma_link: string;
  web_path: string;
}

export interface ValidationDiagnosticIssue {
  error_code: string;
  code: string;
  severity: 'error' | 'warning' | string;
  field: string;
  message: string;
  block_index: number;
  question_index: number | null;
  item_index: number | null;
  question_number: number | null;
  question_id: number | null;
  option_index: number | null;
}

export interface ValidationDiagnostics {
  total_questions: number;
  ready_count: number;
  issue_count: number;
  blocking_issue_count: number;
  warning_count: number;
  ready_to_publish: boolean;
  issues: ValidationDiagnosticIssue[];
}

export interface FastPasteKeyReconciliation {
  provided: boolean;
  supplied_count: number;
  matched_count: number;
  missing_questions: number[];
  conflicting_questions: number[];
  unmatched_keys: number[];
  invalid_key_options: number[];
  invalid_entries: string[];
  russian_order: boolean;
}

export interface FastPastePreviewResult {
  blocks: StudioBlock[];
  subject: string;
  warnings: { code: string; number?: number; line?: number }[];
  diagnostics: ValidationDiagnostics;
  ready_count: number;
  issue_count: number;
  key_reconciliation: FastPasteKeyReconciliation;
  chemistry_formatting: { applied: boolean; replacements: number };
  stats: {
    total_questions: number;
    ready_count: number;
    issue_count: number;
    detected_answers: number;
    elapsed_ms: number;
    ai_used: boolean;
  };
}

export interface StudioTemplateDefinition {
  id: string;
  name: string;
  subject: string;
  time_limit_minutes: number;
  blocks: StudioBlock[];
}

export interface StudioTemplatesResponse {
  subject?: string;
  subjects?: string[];
  topics?: string[];
  topics_by_subject?: Record<string, string[]>;
  templates: StudioTemplateDefinition[];
}

export interface ClipboardImageResult {
  path: string;
  url: string;
  mime: string;
  width: number;
  height: number;
  size: number;
}

export interface LinkPassageResult {
  passage_id: number | null;
  stimulus_ref: string;
  title: string;
  linked_question_ids: number[];
  linked_numbers: number[];
  passage_count: number;
  content_version: number;
}

export interface LivePreviewQuestion {
  id: number;
  text: string;
  question_type: string;
  points: number;
  order?: number;
  config?: Record<string, unknown>;
  choices?: { id: number; text: string; position?: number }[];
  gap_blanks?: { id: number; position: number }[];
  matching_prompts?: { id: number; text: string; position?: number }[];
  matching_options?: { id: number; text: string; position?: number }[];
  reading_passage?: number | null;
  section?: { id: number; name: string; code: string } | null;
  group?: { id: number; title: string; instructions: string; image?: string | null; options_label?: string } | null;
}

export interface LiveStudentPreviewResponse {
  test: StudioTestSummary;
  passages: {
    id: number;
    title: string;
    content: string;
    stimulus_ref: string;
    section_id: number | null;
  }[];
  questions: LivePreviewQuestion[];
  question_count: number;
  diagnostics: ValidationDiagnostics;
}

export interface StudioDetail {
  test: StudioTestSummary;
  blocks: StudioBlock[];
  issues: StudioIssue[];
  diagnostics?: ValidationDiagnostics;
  assignments: StudioAssignment[];
  links: StudioLinks;
}

export interface RashLibraryEntry {
  id: number;
  title: string;
  links: StudioLinks;
  assignments: StudioAssignment[];
}

export interface StudioListItem {
  id: number;
  title: string;
  subject: string;
  assessment_category?: AssessmentCategory;
  is_timed?: boolean;
  time_limit_minutes?: number;
  status: StudioTestSummary['status'];
  mock_code: string;
  questions: number;
  attempts: number;
  is_studio: boolean;
  updated_at: string | null;
}

export interface ParseResult {
  blocks: StudioBlock[];
  report: { total_questions: number; valid_questions: number; missing_answers: number };
  answer_key: Record<string, string>;
  warnings: { code: string; number?: number; line?: number }[];
}

export interface ItemStat {
  question_id: number;
  number: number;
  text: string;
  question_type: string;
  correct: number;
  answered: number;
  total: number;
  accuracy: number | null;
  flagged: boolean;
}

export interface ItemAnalysis {
  test_id: number;
  title: string;
  students: number;
  total_assigned?: number;
  submitted_count?: number;
  unsubmitted_count?: number;
  pending_review_count?: number;
  flag_threshold: number;
  average: number | null;
  median: number | null;
  distribution: { from: number; to: number; count: number }[];
  items: ItemStat[];
  /** Per-topic accuracy from real answers, weakest first (tagged questions only). */
  topics?: { topic: string; questions: number; correct: number; possible: number; accuracy: number | null }[];
  matrix: {
    attempt_id: number;
    student: string;
    percentage: number | null;
    is_pending?: boolean;
    status?: string;
    cells: (boolean | null)[];
  }[];
  assignments: StudioAssignment[];
}

export interface FileImportResult {
  blocks: StudioBlock[];
  questions_count: number;
  detected_answers: number;
  title?: string;
  subject?: string;
  duration_minutes?: number;
  enable_rash?: boolean;
  warnings: { row?: number; code: string; question?: number; number?: number; slide?: number }[];
  source?: {
    kind: 'text' | 'csv' | 'xlsx' | 'docx' | 'pdf' | 'pptx' | 'image' | 'json';
    filename: string;
    page_count?: number;
    /** PPTX: question number → slide it starts on. */
    question_slides?: Record<string, number>;
  };
  report?: {
    total_questions: number;
    valid_questions: number;
    missing_answers: number;
    duplicate_options: number;
    too_few_options: number;
    duplicate_numbers: number[];
    warnings_count: number;
  };
}

export type StudioAudience = 'GROUP_ONLY' | 'GROUP_AND_SUBSCRIBERS' | 'PUBLIC_FREE';
export const STUDIO_AUDIENCES: StudioAudience[] = ['GROUP_ONLY', 'GROUP_AND_SUBSCRIBERS', 'PUBLIC_FREE'];

export interface TestPayload {
  title: string;
  subject: string;
  assessment_category?: AssessmentCategory;
  time_limit_minutes: number;
  enable_rash?: boolean;
  shuffle_questions?: boolean;
  shuffle_options?: boolean;
  max_tab_switches?: number | null;
  is_timed?: boolean;
  available_from?: string | null;
  available_until?: string | null;
  description?: string;
  audience?: StudioAudience;
  blocks: StudioBlock[];
  expected_updated_at?: string;
}

export interface StudioDraftRevision {
  id: number;
  created_at: string;
  title: string;
}

const BASE = '/api/v1/teacher/studio';

/** Drop client-only fields before sending. */
function clean(blocks: StudioBlock[]): StudioBlock[] {
  return blocks.map(({ key: _k, audio_url: _a, image_url: _i, questions, ...rest }) => ({
    ...rest,
    questions: (questions || []).map(({ image_url: _qi, option_image_urls: _qoi, id: _qid, ...qRest }) => qRest),
  })) as StudioBlock[];
}

export const StudioApi = {
  rashLibrary: () => api.get<RashLibraryEntry[]>(`${BASE}/rash-library/`),
  list: (params?: { q?: string; status?: string; subject?: string; category?: string; assessment_category?: string }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set('q', params.q);
    if (params?.status && params.status !== 'all') sp.set('status', params.status);
    if (params?.subject && params.subject !== 'all') sp.set('subject', params.subject);
    const cat = params?.category ?? params?.assessment_category;
    if (cat && cat !== 'all') sp.set('category', cat);
    const qs = sp.toString();
    return api.get<StudioListItem[]>(`${BASE}/tests/${qs ? `?${qs}` : ''}`);
  },
  detail: (id: number | string) => api.get<StudioDetail>(`${BASE}/tests/${id}/`),
  draftHistory: (id: number | string) => api.get<{ revisions: StudioDraftRevision[] }>(`${BASE}/tests/${id}/draft-history/`),
  restoreDraftRevision: (id: number | string, revisionId: number, expectedUpdatedAt: string) =>
    api.post<StudioDetail>(`${BASE}/tests/${id}/draft-history/`, { revision_id: revisionId, expected_updated_at: expectedUpdatedAt }),
  duplicate: (id: number | string, reorderQuestions = false) =>
    api.post<StudioDetail>(`${BASE}/tests/${id}/duplicate/`, { reorder_questions: reorderQuestions }),
  delete: (id: number | string) => api<{ deleted: boolean }>(`${BASE}/tests/${id}/`, { method: 'DELETE' }),
  parse: (text: string, section: SectionCode = 'GENERAL') =>
    api.post<ParseResult>(`${BASE}/parse/`, { text, section }),
  importFile: (file: File, section: SectionCode = 'GENERAL') => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('section', section);
    return api.post<FileImportResult>(`${BASE}/import-file/`, fd);
  },
  exportUrl: (id: number | string) => `${BASE}/tests/${id}/export/`,
  validatePackage: (payload: unknown, template = false) =>
    api.post<{ valid: boolean; errors: unknown[]; warnings: unknown[]; summary: Record<string, unknown> }>(
      `${BASE}/package/validate/${template ? '?template=1' : ''}`,
      payload,
    ),
  importPackage: (payload: unknown, template = false) =>
    api.post<StudioDetail>(`${BASE}/package/import/${template ? '?template=1' : ''}`, payload),
  exportPackage: (id: number | string, template = false) =>
    api.get<Record<string, unknown>>(`${BASE}/tests/${id}/package/${template ? '?template=1' : ''}`),
  profileCheck: (id: number | string) => api.get<ProfileCheckResult>(`${BASE}/tests/${id}/profile-check/`),
  checkReadiness: (id: number | string) =>
    api.get<{ ready: boolean; issues: StudioIssue[] }>(`${BASE}/tests/${id}/readiness/`),
  validate: (blocks: StudioBlock[]) =>
    api.post<{ issues: StudioIssue[] }>(`${BASE}/validate/`, { blocks: clean(blocks) }),
  validateDetailed: (blocks: StudioBlock[], subject = 'uzbek') =>
    api.post<{
      issues: StudioIssue[];
      diagnostics: ValidationDiagnostics;
      ready_count: number;
      issue_count: number;
      ready_to_publish: boolean;
      subject: string;
    }>(`${BASE}/validate/`, { blocks: clean(blocks), subject }),
  fastPastePreview: (payload: {
    text: string;
    answer_key?: string;
    subject?: string;
    section?: SectionCode;
    auto_format_chemistry?: boolean;
    rash_mode?: boolean;
  }) => api.post<FastPastePreviewResult>(`${BASE}/fast-paste/preview/`, payload),
  formatChemistryText: (text: string) =>
    api.post<{ text: string; replacements: number; changed: boolean }>(`${BASE}/format-chemistry/`, { text }),
  formatChemistryBlocks: (blocks: StudioBlock[]) =>
    api.post<{ blocks: StudioBlock[]; replacements: number }>(`${BASE}/format-chemistry/`, { blocks: clean(blocks) }),
  uploadClipboardImage: (
    file: File,
    opts?: { test_id?: number; target?: 'question' | 'option' | 'block' },
  ) => {
    const fd = new FormData();
    fd.append('file', file);
    if (opts?.test_id !== undefined) fd.append('test_id', String(opts.test_id));
    if (opts?.target) fd.append('target', opts.target);
    return api.post<ClipboardImageResult>(`${BASE}/clipboard-image/`, fd);
  },
  templates: (subject?: string) =>
    api.get<StudioTemplatesResponse>(
      `${BASE}/templates/${subject ? `?subject=${encodeURIComponent(subject)}` : ''}`,
    ),
  linkPassage: (
    id: number | string,
    payload: {
      title?: string;
      passage: string;
      question_numbers?: number[];
      from_question?: number;
      to_question?: number;
      stimulus_ref?: string;
      section?: SectionCode;
    },
  ) => api.post<LinkPassageResult>(`${BASE}/tests/${id}/link-passage/`, payload),
  reorderQuestions: (id: number | string, order: number[]) =>
    api.post<{ blocks: StudioBlock[]; content_version: number; question_count: number }>(
      `${BASE}/tests/${id}/reorder-questions/`,
      { order },
    ),
  duplicateQuestion: (id: number | string, question_number: number) =>
    api.post<{ blocks: StudioBlock[]; duplicated_from: number; content_version: number; question_count: number }>(
      `${BASE}/tests/${id}/duplicate-question/`,
      { question_number },
    ),
  bulkEditQuestions: (
    id: number | string,
    payload: {
      question_numbers: number[];
      updates: {
        points?: number;
        topic?: string;
        explanation?: string;
        section?: SectionCode;
        delete?: boolean;
      };
    },
  ) =>
    api.post<{ affected_count: number; deleted: boolean; blocks: StudioBlock[]; content_version: number }>(
      `${BASE}/tests/${id}/bulk-edit/`,
      payload,
    ),
  livePreview: (id: number | string) => api.get<LiveStudentPreviewResponse>(`${BASE}/tests/${id}/preview/`),
  create: (payload: TestPayload) =>
    api.post<StudioDetail>(`${BASE}/tests/`, { ...payload, blocks: clean(payload.blocks) }),
  update: (id: number | string, payload: TestPayload) =>
    api<StudioDetail>(`${BASE}/tests/${id}/`, {
      method: 'PUT',
      body: JSON.stringify({ ...payload, blocks: clean(payload.blocks) }),
    }),
  publish: (id: number | string) => api.post<StudioDetail>(`${BASE}/tests/${id}/publish/`),
  assign: (
    id: number | string,
    dataOrGroupId:
      | number
      | {
          group_id?: number | null;
          group_ids?: number[];
          student_id?: number | null;
          student_ids?: number[];
          due_at: string;
          available_from?: string | null;
          time_limit_minutes?: number;
          max_attempts?: number;
          show_results_immediately?: boolean;
          unlock_retake?: boolean;
          idempotency_key?: string;
        },
    dueAt?: string,
  ) => {
    const payload =
      typeof dataOrGroupId === 'number'
        ? { group_id: dataOrGroupId, due_at: dueAt ?? '' }
        : dataOrGroupId;
    return api.post<StudioLinks & { assignment: StudioAssignment; assignments?: StudioAssignment[] }>(
      `${BASE}/tests/${id}/assign/`,
      payload,
    );
  },
  analysis: (id: number | string, groupId?: number | null) =>
    api.get<ItemAnalysis>(`${BASE}/tests/${id}/analysis/${groupId ? `?group=${groupId}` : ''}`),
  bank: (params: { subject?: string; q?: string; type?: string; topic?: string; exclude_test?: number }) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') sp.set(k, String(v)); });
    return api<{ results: BankItem[] }>(`/api/v1/teacher/studio/bank/?${sp.toString()}`);
  },
  uploadMedia: (file: File, kind: 'audio' | 'image') => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('kind', kind);
    return api.post<{ path: string; url: string }>(`${BASE}/media/`, fd);
  },
};

/* ------------------------------------------------------------- helpers */

let keySeq = 0;
export const newKey = () => `b${Date.now().toString(36)}${(keySeq++).toString(36)}`;

export const withKeys = (blocks: StudioBlock[]): StudioBlock[] =>
  blocks.map((b) => ({ ...b, key: b.key || newKey() }));

export const GAP_RE = /\[(\d{1,3})(?:\s*:\s*([^\]]*))?\]/g;

/** One question per [n:answer] marker, in text order. */
export function gapQuestions(gapText: string): StudioQuestion[] {
  const out: StudioQuestion[] = [];
  for (const m of gapText.matchAll(GAP_RE)) {
    out.push({ number: Number(m[1]), text: '', options: [], answer: m[2] ?? '' });
  }
  return out;
}

/** Rewrite the answer of gap `n` inside the gap text (answer key matrix edits). */
export function setGapAnswer(gapText: string, n: number, answer: string): string {
  // Not trimmed while typing (multi-word answers); the server trims on save.
  const safe = answer.replace(/[[\]\n]/g, '');
  return gapText.replace(GAP_RE, (whole, num: string) =>
    Number(num) === n ? (safe.trim() ? `[${num}:${safe}]` : `[${num}]`) : whole,
  );
}

/**
 * What the exam screen shows for gap `n` (mirrors studio_parser.gap_sentence):
 * the line holding it, split into [before, after] around its input; other gaps
 * in that line appear as "(m) …".
 */
export function gapSentence(gapText: string, n: number): [string, string] {
  for (const line of gapText.split('\n')) {
    const nums = [...line.matchAll(GAP_RE)].map((m) => Number(m[1]));
    if (!nums.includes(n)) continue;
    const pieces = line.length > 200 ? line.trim().split(/(?<=[.!?])\s+/) : [line.trim()];
    const piece = pieces.find((p) => [...p.matchAll(GAP_RE)].some((m) => Number(m[1]) === n)) ?? line;
    const marker = '\u0000';
    const text = piece.replace(GAP_RE, (_w, num: string) => (Number(num) === n ? marker : `(${num}) …`));
    const [before, after = ''] = text.split(marker);
    return [before, after];
  }
  return ['', ''];
}

/** Gap-text lines without gaps (headings, labels): shown as the text. */
export function gapContext(gapText: string): string {
  return gapText
    .split('\n')
    .filter((line) => line.trim() && !new RegExp(GAP_RE.source).test(line))
    .join('\n')
    .trim();
}

export function nextNumber(blocks: StudioBlock[]): number {
  let max = 0;
  for (const b of blocks) for (const q of b.questions) max = Math.max(max, q.number);
  return max + 1;
}

export function emptyBlock(type: BlockType, start: number, section: SectionCode = 'GENERAL'): StudioBlock {
  const q = (n: number): StudioQuestion => ({
    number: n,
    text: '',
    options: type === 'mcq' ? ['', '', ''] : [],
    answer: '',
    ...(type === 'multipart' ? { subparts: ['', ''], answers: ['', ''] } : {}),
  });
  return {
    key: newKey(),
    type,
    section,
    title: '',
    instructions: '',
    passage: '',
    gap_text: type === 'gap' ? `[${start}:]` : '',
    options: type === 'matching' ? ['', '', ''] : type === 'tfng' ? [...TF_LABELS] : [],
    questions: type === 'gap' ? [{ number: start, text: '', options: [], answer: '' }] : [q(start)],
  };
}

/** A blank multiple-choice block of ``count`` questions (4 empty options each) —
 *  the "10/20/30/40 savollik test" starter. Publish validation flags anything
 *  left empty, so nothing incomplete can be published. */
export function blankMcqBlock(count: number, start: number, section: SectionCode = 'GENERAL'): StudioBlock {
  const b = emptyBlock('mcq', start, section);
  b.questions = Array.from({ length: count }, (_, i) => ({
    number: start + i,
    text: '',
    options: ['', '', '', ''],
    answer: '',
  }));
  return b;
}

/** Change a block's type keeping what still fits. */
export function convertBlock(b: StudioBlock, type: BlockType): StudioBlock {
  if (b.type === type) return b;
  if (type === 'gap') {
    const text = b.questions.map((q) => `${q.text} [${q.number}:${q.answer}]`).join('\n');
    return { ...b, type, gap_text: text, options: [], questions: gapQuestions(text) };
  }
  const questions = (b.type === 'gap' ? gapQuestions(b.gap_text) : b.questions).map((q) => ({
    ...q,
    options: type === 'mcq' ? (q.options.length ? q.options : ['', '', '']) : [],
    answer: type === 'short' || type === 'multipart' ? q.answer : '',
    ...(type === 'multipart'
      ? {
          subparts: q.subparts?.length === 2 ? q.subparts : ['a)', 'b)'],
          answers: q.answers?.length === 2 ? q.answers : ['', ''],
        }
      : {}),
  }));
  return {
    ...b,
    type,
    gap_text: '',
    options: type === 'tfng' ? [...TF_LABELS] : type === 'matching' ? (b.options.length ? b.options : ['', '', '']) : [],
    questions,
  };
}

/** Questions as the student sees them, in number order (gap blocks derived). */
export function blockQuestions(b: StudioBlock): StudioQuestion[] {
  return b.type === 'gap' ? gapQuestions(b.gap_text) : b.questions;
}

export function answerChoices(b: StudioBlock, q: StudioQuestion): string[] | null {
  if (b.type === 'mcq') return q.options.map((_, i) => LETTERS[i]);
  if (b.type === 'matching') return b.options.map((_, i) => LETTERS[i]);
  if (b.type === 'tfng') return b.options.length ? b.options : TF_LABELS;
  return null;
}



export type { BankItem, SubjectTemplate } from './studioBuilder';
export { blocksFromBank, blocksFromTemplate, SUBJECT_TEMPLATES } from './studioBuilder';
