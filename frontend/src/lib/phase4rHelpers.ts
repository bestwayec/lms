/**
 * Pure presentation & workflow helpers for Phase 4R:
 * - Simplified 3-Step Smart RASH Builder (strictly excluding English)
 * - TeacherStudio status tabs, archived restore/delete capabilities & Essay Queue cards
 */
import type { RashManifest, RashMode, RashPassage, RashQuestionRow } from './rash';
import type { StudioBlock, StudioListItem, StudioTemplateDefinition } from './studio';

export const RASH_BUILDER_SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law'] as const;
export type RashBuilderSubject = (typeof RASH_BUILDER_SUBJECTS)[number];

export function isValidRashBuilderSubject(subject: string | null | undefined): subject is RashBuilderSubject {
  if (!subject) return false;
  const norm = subject.trim().toLowerCase();
  return (RASH_BUILDER_SUBJECTS as readonly string[]).includes(norm);
}

export interface RashBuilderTemplatePreset {
  id: string;
  subject: RashBuilderSubject;
  mode: RashMode;
  engine: 'rash44' | 'studio';
  durationMinutes: number;
  hasPassages: boolean;
  hasEssay: boolean;
  titleKey: string;
  descKey: string;
  badgeText: string;
  /** Optional Studio template ID to prefill blocks from StudioApi.templates(subject) */
  studioTemplateId?: string;
  questionCountHint?: number;
}

export const RASH_TEMPLATE_PRESETS: readonly RashBuilderTemplatePreset[] = [
  {
    id: 'uzbek-rash-practice',
    subject: 'uzbek',
    mode: 'practice',
    engine: 'rash44',
    durationMinutes: 150,
    hasPassages: true,
    hasEssay: false,
    titleKey: 'r4_tpl_uzbek_practice_title',
    descKey: 'r4_tpl_uzbek_practice_desc',
    badgeText: '44 / 49',
    questionCountHint: 44,
  },
  {
    id: 'uzbek-rash-full',
    subject: 'uzbek',
    mode: 'full',
    engine: 'rash44',
    durationMinutes: 180,
    hasPassages: true,
    hasEssay: true,
    titleKey: 'r4_tpl_uzbek_full_title',
    descKey: 'r4_tpl_uzbek_full_desc',
    badgeText: '44 + Esse',
    questionCountHint: 44,
  },
  {
    id: 'chemistry-practice-quick',
    subject: 'chemistry',
    mode: 'practice',
    engine: 'studio',
    durationMinutes: 60,
    hasPassages: false,
    hasEssay: false,
    titleKey: 'r4_tpl_chem_practice_title',
    descKey: 'r4_tpl_chem_practice_desc',
    badgeText: 'Kimyo · RASH Mashq',
    studioTemplateId: 'chemistry-stoichiometry',
    questionCountHint: 15,
  },
  {
    id: 'chemistry-full-mock',
    subject: 'chemistry',
    mode: 'full',
    engine: 'studio',
    durationMinutes: 180,
    hasPassages: false,
    hasEssay: false,
    titleKey: 'r4_tpl_chem_full_title',
    descKey: 'r4_tpl_chem_full_desc',
    badgeText: 'Kimyo · RASH Sinov',
    studioTemplateId: 'chemistry-stoichiometry',
    questionCountHint: 40,
  },
  {
    id: 'biology-practice-quick',
    subject: 'biology',
    mode: 'practice',
    engine: 'studio',
    durationMinutes: 60,
    hasPassages: false,
    hasEssay: false,
    titleKey: 'r4_tpl_bio_practice_title',
    descKey: 'r4_tpl_bio_practice_desc',
    badgeText: 'Biologiya · RASH Mashq',
    studioTemplateId: 'biology-diagram-matching',
    questionCountHint: 15,
  },
  {
    id: 'biology-full-mock',
    subject: 'biology',
    mode: 'full',
    engine: 'studio',
    durationMinutes: 180,
    hasPassages: false,
    hasEssay: false,
    titleKey: 'r4_tpl_bio_full_title',
    descKey: 'r4_tpl_bio_full_desc',
    badgeText: 'Biologiya · RASH Sinov',
    studioTemplateId: 'biology-diagram-matching',
    questionCountHint: 40,
  },
  {
    id: 'law-practice-quick',
    subject: 'law',
    mode: 'practice',
    engine: 'studio',
    durationMinutes: 60,
    hasPassages: true,
    hasEssay: false,
    titleKey: 'r4_tpl_law_practice_title',
    descKey: 'r4_tpl_law_practice_desc',
    badgeText: 'Huquq · RASH Mashq',
    studioTemplateId: 'law-case-study',
    questionCountHint: 15,
  },
  {
    id: 'law-full-mock',
    subject: 'law',
    mode: 'full',
    engine: 'studio',
    durationMinutes: 90,
    hasPassages: true,
    hasEssay: true,
    titleKey: 'r4_tpl_law_full_title',
    descKey: 'r4_tpl_law_full_desc',
    badgeText: 'Huquq · RASH Sinov',
    studioTemplateId: 'law-case-study',
    questionCountHint: 30,
  },
];

export function getRashTemplatesForSubject(subject: RashBuilderSubject): RashBuilderTemplatePreset[] {
  return RASH_TEMPLATE_PRESETS.filter((p) => p.subject === subject);
}

/** Shared passages accordion is shown only for subjects/templates that use shared passages. */
export function shouldShowPassagesSection(opts: {
  subject: RashBuilderSubject;
  passagesCount: number;
  templateHasPassages?: boolean;
}): boolean {
  if (opts.subject === 'uzbek') return true;
  if (opts.passagesCount > 0) return true;
  return Boolean(opts.templateHasPassages);
}

/**
 * Show the Q45 / written essay block ONLY when the chosen subject/template includes an essay
 * (never forced on chemistry/biology/practice templates without essay).
 */
export function shouldShowEssaySection(opts: {
  subject: RashBuilderSubject;
  mode: RashMode;
  templateHasEssay?: boolean;
  hasExistingEssayContent?: boolean;
}): boolean {
  if (opts.templateHasEssay) return true;
  if (opts.subject === 'uzbek' && opts.mode === 'full') return true;
  return Boolean(opts.hasExistingEssayContent && opts.subject === 'uzbek');
}

export type QuestionPaletteStatus = 'ready' | 'issue' | 'empty';

export function classifyRashQuestionStatus(q: Pick<RashQuestionRow, 'number' | 'text' | 'options' | 'subparts' | 'answers'>): QuestionPaletteStatus {
  const hasText = q.text.trim().length > 0;
  const hasAnyAnswer = q.answers.some((grp) => grp.some((a) => a.trim().length > 0));
  if (!hasText && !hasAnyAnswer) return 'empty';
  const allAnswersReady = q.answers.length > 0 && q.answers.every((grp) => grp.some((a) => a.trim().length > 0));
  const subpartsOk = q.number < 40 || (Array.isArray(q.subparts) && q.subparts.length === 2 && q.subparts.every((s) => s.trim().length > 0));
  if (hasText && allAnswersReady && subpartsOk) return 'ready';
  return 'issue';
}

export function findNextIncompleteQuestionNumber(
  questions: readonly Pick<RashQuestionRow, 'number' | 'text' | 'options' | 'subparts' | 'answers'>[],
  currentNumber: number,
): number | null {
  if (!questions.length) return null;
  const sorted = [...questions].sort((a, b) => a.number - b.number);
  const startIdx = Math.max(0, sorted.findIndex((q) => q.number === currentNumber));
  for (let offset = 1; offset <= sorted.length; offset += 1) {
    const candidate = sorted[(startIdx + offset) % sorted.length];
    if (classifyRashQuestionStatus(candidate) !== 'ready') {
      return candidate.number;
    }
  }
  return null;
}

export interface RashReadinessIssue {
  number: number;
  reason: 'empty' | 'missing_text' | 'missing_key' | 'incomplete_subparts';
}

export interface RashReadinessSummary {
  total: number;
  readyCount: number;
  issueCount: number;
  emptyCount: number;
  missingItems: RashReadinessIssue[];
  readyToPublish: boolean;
}

export function computeRashReadiness(
  questions: readonly Pick<RashQuestionRow, 'number' | 'text' | 'options' | 'subparts' | 'answers'>[],
): RashReadinessSummary {
  let readyCount = 0;
  let issueCount = 0;
  let emptyCount = 0;
  const missingItems: RashReadinessIssue[] = [];

  for (const q of questions) {
    const st = classifyRashQuestionStatus(q);
    if (st === 'ready') {
      readyCount += 1;
      continue;
    }
    if (st === 'empty') {
      emptyCount += 1;
      missingItems.push({ number: q.number, reason: 'empty' });
      continue;
    }
    issueCount += 1;
    if (!q.text.trim()) {
      missingItems.push({ number: q.number, reason: 'missing_text' });
    } else if (q.number >= 40 && (!q.subparts || q.subparts.length < 2 || q.subparts.some((s) => !s.trim()))) {
      missingItems.push({ number: q.number, reason: 'incomplete_subparts' });
    } else {
      missingItems.push({ number: q.number, reason: 'missing_key' });
    }
  }

  return {
    total: questions.length,
    readyCount,
    issueCount,
    emptyCount,
    missingItems,
    readyToPublish: questions.length > 0 && readyCount === questions.length,
  };
}

const SCAFFOLD_OPT_RE = /^[A-F]\s+variant$/i;
const SCAFFOLD_PASSAGE_RE = /parcha matnini shu yerga kiriting|Badiiy matnning birinchi parchasi|Birinchi bayt yoki band/i;

function incomingRichness(block: StudioBlock, q: StudioBlock['questions'][number]): number {
  const opts = block.type === 'matching' && block.options.length > 0 ? block.options.length : (q.options?.length ?? 0);
  const subs = q.subparts?.filter((s) => s.trim()).length ?? 0;
  const textLen = (q.text || '').trim().length;
  return opts * 100 + subs * 100 + Math.min(textLen, 99);
}

/** Map StudioBlock[] (e.g. from FastPasterWorkbench or Studio templates) into RashManifest slots. */
export function mergeFastPasteBlocksIntoManifest(
  manifest: RashManifest,
  blocks: readonly StudioBlock[],
): { nextManifest: RashManifest; updatedCount: number; skippedNumbers: number[] } {
  const byNumber = new Map<number, { block: StudioBlock; q: StudioBlock['questions'][number] }>();
  let incomingEssayTitle = '';
  let incomingEssayPrompt = '';

  for (const block of blocks) {
    if (block.type === 'written') {
      incomingEssayTitle = block.title?.trim() || incomingEssayTitle;
      incomingEssayPrompt = block.questions[0]?.text?.trim() || incomingEssayPrompt;
      continue;
    }
    for (const q of block.questions) {
      if (q.number >= 1) {
        const prev = byNumber.get(q.number);
        if (!prev || incomingRichness(block, q) > incomingRichness(prev.block, prev.q)) {
          byNumber.set(q.number, { block, q });
        }
      }
    }
  }

  let updatedCount = 0;
  const matchedNums = new Set<number>();
  const existingPassages: RashPassage[] = manifest.passages.map((p) => ({ ...p }));

  const nextQuestions = manifest.questions.map((row) => {
    const incoming = byNumber.get(row.number);
    if (!incoming) return row;
    matchedNums.add(row.number);
    updatedCount += 1;

    const { block, q } = incoming;
    const isMultipartRow = block.type === 'multipart' || row.number >= 40;
    let answers = row.answers;
    if (isMultipartRow) {
      const rawA = q.answers?.[0]?.trim() ?? '';
      const rawB = q.answers?.[1]?.trim() ?? '';
      if (rawA || rawB) {
        answers = [
          rawA ? rawA.split('|').map((s) => s.trim()).filter(Boolean) : [],
          rawB ? rawB.split('|').map((s) => s.trim()).filter(Boolean) : [],
        ];
      } else if (q.answer?.trim()) {
        const sep = q.answer.includes('/') ? '/' : '|';
        const [p0 = '', p1 = ''] = q.answer.split(sep, 2);
        answers = [
          p0.trim() ? p0.split('|').map((s) => s.trim()).filter(Boolean) : [],
          p1.trim() ? p1.split('|').map((s) => s.trim()).filter(Boolean) : [],
        ];
      } else {
        answers = [[], []];
      }
    } else if (row.options.length > 0) {
      const letter = (q.answer || '').trim().toUpperCase().split(',')[0]?.trim() ?? '';
      answers = letter ? [[letter]] : [[]];
    } else {
      const alts = (q.answer || '')
        .split('|')
        .map((s) => s.trim())
        .filter(Boolean);
      answers = [alts];
    }

    const incomingOptions =
      block.type === 'matching' && block.options.length > 0
        ? block.options
        : q.options || [];
    let options = row.options;
    if (row.options.length > 0 && incomingOptions.length > 0) {
      options = row.options.map((oldOpt, idx) => {
        const nextOpt = incomingOptions[idx]?.trim();
        if (nextOpt) return nextOpt;
        return SCAFFOLD_OPT_RE.test(oldOpt.trim()) ? '' : oldOpt;
      });
    }

    let subparts = row.subparts;
    if (isMultipartRow && Array.isArray(q.subparts) && q.subparts.length > 0) {
      subparts = [
        q.subparts[0]?.trim() || row.subparts?.[0] || '',
        q.subparts[1]?.trim() || row.subparts?.[1] || '',
      ];
    }

    let passageId = row.passage;
    if (block.passage?.trim()) {
      const trimmedPassage = block.passage.trim();
      const slug = (block.stimulus_ref || row.passage || `matn-${row.number}`).slice(0, 40);
      const exactMatch = existingPassages.find((p) => p.text.trim() === trimmedPassage);
      if (exactMatch) {
        passageId = exactMatch.identifier;
      } else {
        const targetSlot =
          existingPassages.find((p) => p.identifier === slug && SCAFFOLD_PASSAGE_RE.test(p.text)) ??
          existingPassages.find((p) => SCAFFOLD_PASSAGE_RE.test(p.text));
        if (targetSlot) {
          targetSlot.text = trimmedPassage;
          if (block.title?.trim()) targetSlot.title = block.title.trim();
          passageId = targetSlot.identifier;
        } else {
          const uniqueSlug = existingPassages.some((p) => p.identifier === slug)
            ? `${slug}-${existingPassages.length + 1}`
            : slug;
          existingPassages.push({
            identifier: uniqueSlug,
            title: block.title?.trim() || `Matn (${uniqueSlug})`,
            text: trimmedPassage,
          });
          passageId = uniqueSlug;
        }
      }
    }

    const nextText = (q.text || '').trim();
    return {
      ...row,
      text: nextText || row.text,
      topic: q.topic || block.topic || row.topic,
      options,
      ...(isMultipartRow ? { subparts } : {}),
      answers,
      passage: passageId,
      explanation: q.explanation ?? row.explanation,
    };
  });

  const skippedNumbers = [...byNumber.keys()].filter((n) => !matchedNums.has(n)).sort((a, b) => a - b);

  return {
    nextManifest: {
      ...manifest,
      essay_title: incomingEssayTitle || manifest.essay_title,
      essay_prompt: incomingEssayPrompt || manifest.essay_prompt,
      passages: existingPassages,
      questions: nextQuestions,
    },
    updatedCount,
    skippedNumbers,
  };
}

/** Canonical state-merge helper for applying FastPaster blocks onto a RASH builder draft. */
export const applyFastPasterToRashDraft = mergeFastPasteBlocksIntoManifest;

/** Parse and normalize a `rash-manifest-1.0` JSON file for 1-click import in Step 2. */
export function parseRashManifestJson(rawJson: string): RashManifest {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    throw new Error('JSON fayl formati noto‘g‘ri.');
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('JSON manifest obyekt ko‘rinishida bo‘lishi kerak.');
  }
  const obj = parsed as Record<string, unknown>;
  if (obj.schema_version && obj.schema_version !== 'rash-manifest-1.0') {
    throw new Error(`Qo‘llab-quvvatlanmaydigan schema_version: ${String(obj.schema_version)}`);
  }
  if (!Array.isArray(obj.questions) || obj.questions.length === 0) {
    throw new Error('Manifestda savollar (questions) ro‘yxati topilmadi.');
  }

  const passages: RashPassage[] = Array.isArray(obj.passages)
    ? obj.passages
        .filter((p): p is Record<string, unknown> => Boolean(p && typeof p === 'object'))
        .map((p, idx) => ({
          identifier: String(p.identifier || `matn-${idx + 1}`).trim(),
          title: String(p.title || `Matn ${idx + 1}`).trim(),
          ...(p.kind === 'informational' || p.kind === 'literary' || p.kind === 'ghazal' ? { kind: p.kind } : {}),
          text: String(p.text || ''),
        }))
    : [];

  const questions: RashQuestionRow[] = obj.questions
    .filter((q): q is Record<string, unknown> => Boolean(q && typeof q === 'object'))
    .map((q, idx) => {
      const num = Number(q.number ?? idx + 1);
      const isMulti = num >= 40;
      const options = Array.isArray(q.options) ? q.options.map((o) => String(o ?? '')) : [];
      const subparts = Array.isArray(q.subparts) ? q.subparts.map((s) => String(s ?? '')) : undefined;
      let answers: string[][];
      if (Array.isArray(q.answers)) {
        answers = q.answers.map((grp) =>
          Array.isArray(grp) ? grp.map((a) => String(a ?? '').trim()).filter(Boolean) : [String(grp ?? '').trim()].filter(Boolean),
        );
      } else {
        answers = isMulti ? [[], []] : [[]];
      }
      if (isMulti && answers.length < 2) {
        while (answers.length < 2) answers.push([]);
      }
      return {
        number: num,
        page: Number(q.page ?? 1) || 1,
        text: String(q.text ?? ''),
        topic: String(q.topic || 'aralash'),
        options,
        ...(subparts && subparts.length ? { subparts } : isMulti ? { subparts: ['', ''] } : {}),
        answers,
        ...(q.passage ? { passage: String(q.passage) } : {}),
        ...(q.fragment ? { fragment: String(q.fragment) } : {}),
        explanation: String(q.explanation ?? ''),
      };
    })
    .sort((a, b) => a.number - b.number);

  const mode: RashMode = obj.mode === 'full' ? 'full' : 'practice';
  const title = String(obj.title || 'Import qilingan RASH imtihoni').trim();
  return {
    schema_version: 'rash-manifest-1.0',
    identifier: String(obj.identifier || 'imported-rash-exam').trim(),
    mode,
    revision: String(obj.revision || 'v1').trim(),
    attribution: String(obj.attribution || 'Imported RASH manifest').trim(),
    title,
    time_limit_minutes: Number(obj.time_limit_minutes) || (mode === 'full' ? 180 : 150),
    essay_title: String(obj.essay_title || `${title} — Esse`),
    essay_prompt: String(obj.essay_prompt || ''),
    passages,
    questions,
  };
}

export function studioBlocksToRashQuestions(blocks: readonly StudioBlock[]): {
  questions: RashQuestionRow[];
  passages: RashPassage[];
  essayTitle: string;
  essayPrompt: string;
  hasEssay: boolean;
} {
  const passages: RashPassage[] = [];
  const questions: RashQuestionRow[] = [];
  let essayTitle = '';
  let essayPrompt = '';
  let hasEssay = false;

  for (const block of blocks) {
    if (block.type === 'written') {
      hasEssay = true;
      essayTitle = block.title || 'Esse mavzusi';
      essayPrompt = block.questions[0]?.text || '';
      continue;
    }
    let passageId: string | undefined;
    if (block.passage?.trim()) {
      const slug = block.stimulus_ref || `matn-${passages.length + 1}`;
      if (!passages.some((p) => p.identifier === slug)) {
        passages.push({
          identifier: slug,
          title: block.title || `Matn ${passages.length + 1}`,
          text: block.passage.trim(),
        });
      }
      passageId = slug;
    }
    for (const q of block.questions) {
      const isMulti = block.type === 'multipart';
      const answers: string[][] = isMulti
        ? [
            q.answers?.[0]?.trim() ? [q.answers[0].trim()] : [],
            q.answers?.[1]?.trim() ? [q.answers[1].trim()] : [],
          ]
        : q.options.length > 0
        ? [q.answer.trim() ? [q.answer.trim().toUpperCase()] : []]
        : [q.answer.split('|').map((s) => s.trim()).filter(Boolean)];
      questions.push({
        number: q.number,
        page: 1,
        text: q.text,
        topic: q.topic || block.topic || 'aralash',
        options: block.type === 'matching' && block.options.length ? [...block.options] : [...(q.options || [])],
        ...(isMulti ? { subparts: q.subparts?.length === 2 ? [...q.subparts] : ['a)', 'b)'] } : {}),
        answers,
        ...(passageId ? { passage: passageId } : {}),
        explanation: q.explanation || '',
      });
    }
  }

  questions.sort((a, b) => a.number - b.number);
  return { questions, passages, essayTitle, essayPrompt, hasEssay };
}

export function rashQuestionsToStudioBlocks(
  questions: readonly RashQuestionRow[],
  passages: readonly RashPassage[],
  opts?: { essayTitle?: string; essayPrompt?: string; includeEssay?: boolean },
): StudioBlock[] {
  const passageMap = new Map(passages.map((p) => [p.identifier, p]));
  const blocks: StudioBlock[] = [];
  let currentKey = '';
  let currentBlock: StudioBlock | null = null;

  for (const q of [...questions].sort((a, b) => a.number - b.number)) {
    const isMulti = q.number >= 40 || Boolean(q.subparts?.length);
    const type = isMulti ? 'multipart' : q.options.length > 0 ? 'mcq' : 'short';
    const passageObj = q.passage ? passageMap.get(q.passage) : undefined;
    const key = `${type}|${q.passage || ''}|${q.topic || ''}`;

    if (!currentBlock || key !== currentKey) {
      currentBlock = {
        type,
        section: passageObj ? 'READING' : 'GENERAL',
        title: passageObj?.title || (type === 'multipart' ? 'Ko‘p qismli topshiriq' : ''),
        topic: q.topic || 'aralash',
        instructions: '',
        passage: passageObj?.text || '',
        stimulus_ref: passageObj?.identifier,
        gap_text: '',
        options: [],
        questions: [],
      };
      blocks.push(currentBlock);
      currentKey = key;
    }

    currentBlock.questions.push({
      number: q.number,
      text: q.text,
      options: [...q.options],
      answer: isMulti
        ? `${(q.answers[0] || []).join('|')}|${(q.answers[1] || []).join('|')}`
        : q.options.length > 0
        ? (q.answers[0]?.[0] || '')
        : (q.answers[0] || []).join('|'),
      ...(isMulti
        ? {
            subparts: q.subparts?.length === 2 ? [...q.subparts] : ['a)', 'b)'],
            answers: [(q.answers[0] || []).join('|'), (q.answers[1] || []).join('|')],
          }
        : {}),
      topic: q.topic,
      explanation: q.explanation || '',
    });
  }

  if (opts?.includeEssay && (opts.essayPrompt?.trim() || opts.essayTitle?.trim())) {
    const maxNum = questions.reduce((m, q) => Math.max(m, q.number), 0);
    blocks.push({
      type: 'written',
      section: 'GENERAL',
      title: opts.essayTitle?.trim() || 'Esse mavzusi',
      instructions: '',
      passage: '',
      gap_text: '',
      options: [],
      questions: [
        {
          number: maxNum + 1,
          text: opts.essayPrompt?.trim() || opts.essayTitle?.trim() || '',
          options: [],
          answer: '',
          points: 24,
        },
      ],
    });
  }

  return blocks;
}

export function applyStudioTemplateToBuilder(
  tpl: StudioTemplateDefinition,
  mode: RashMode,
): {
  questions: RashQuestionRow[];
  passages: RashPassage[];
  essayTitle: string;
  essayPrompt: string;
  hasEssay: boolean;
} {
  const conv = studioBlocksToRashQuestions(tpl.blocks);
  return {
    ...conv,
    hasEssay: mode === 'full' ? conv.hasEssay || tpl.subject === 'uzbek' : conv.hasEssay,
  };
}

// ---------------------------------------------------------------------------
// TeacherStudio Filter Tabs, Archived Actions & Essay Queue Card Helpers
// ---------------------------------------------------------------------------

export type StudioStatusTab = 'all' | 'published' | 'draft' | 'archived';

export interface StudioStatusCounts {
  all: number;
  published: number;
  draft: number;
  archived: number;
}

export function computeStudioStatusCounts(tests: readonly Pick<StudioListItem, 'status'>[]): StudioStatusCounts {
  let published = 0;
  let draft = 0;
  let archived = 0;
  for (const item of tests) {
    if (item.status === 'published') published += 1;
    else if (item.status === 'draft') draft += 1;
    else if (item.status === 'archived') archived += 1;
  }
  return {
    all: published + draft + archived,
    published,
    draft,
    archived,
  };
}

export function filterStudioTestsByStatus<T extends Pick<StudioListItem, 'status'>>(
  tests: readonly T[],
  tab: StudioStatusTab,
): T[] {
  if (tab === 'all') return [...tests];
  return tests.filter((t) => t.status === tab);
}

export interface StudioCardCapabilities {
  canEdit: boolean;
  canView: boolean;
  canAssign: boolean;
  canRestore: boolean;
  canArchive: boolean;
  canImpactDelete: boolean;
  canDirectDelete: boolean;
}

export function getStudioCardCapabilities(
  test: Pick<StudioListItem, 'status' | 'attempts' | 'is_studio'>,
  opts: { isAdmin: boolean },
): StudioCardCapabilities {
  const isArchived = test.status === 'archived';
  const isPublished = test.status === 'published';
  return {
    canEdit: test.is_studio && test.attempts === 0 && !isArchived,
    canView: test.is_studio && test.attempts > 0 && !isArchived,
    canAssign: isPublished,
    canRestore: isArchived,
    canArchive: !isArchived,
    canImpactDelete: isArchived && opts.isAdmin,
    canDirectDelete: !opts.isAdmin && test.attempts === 0 && !isPublished,
  };
}

export interface EssayQueueCardPresentation {
  title: string | null;
  hasFallbackTitle: boolean;
  hasAiScore: boolean;
  scoreText: string | null;
  pendingPillKey: 'essay_ai_not_graded' | 'essay_awaiting_review';
}

export function getEssayQueueCardPresentation(card: {
  topic?: string | null;
  test_title?: string | null;
  total_score?: number | null;
  max_score?: number | null;
  status?: string | null;
  ai_graded?: boolean;
  ai_status?: string | null;
}): EssayQueueCardPresentation {
  const rawTitle = (card.topic ?? '').trim() || (card.test_title ?? '').trim();
  const title = rawTitle || null;
  const hasFallbackTitle = title === null;

  const status = (card.status ?? '').trim().toLowerCase();
  const explicitlyNotGraded =
    card.ai_graded === false ||
    card.ai_status === 'not_graded' ||
    card.total_score === null ||
    card.total_score === undefined ||
    Number.isNaN(Number(card.total_score)) ||
    status === 'pending' ||
    status === 'draft' ||
    (card.ai_graded !== true && Number(card.total_score) === 0);

  const hasAiScore = !explicitlyNotGraded;
  const maxScore = card.max_score ?? 20;
  return {
    title,
    hasFallbackTitle,
    hasAiScore,
    scoreText: hasAiScore ? `${card.total_score}/${maxScore}` : null,
    pendingPillKey: status === 'pending' ? 'essay_awaiting_review' : 'essay_ai_not_graded',
  };
}
