/** Pure helpers for Teacher Fast Paster diagnostic jump targets, key reconciliation & clipboard media checks. */
import type {
  FastPasteKeyReconciliation,
  FastPastePreviewResult,
  StudioBlock,
  ValidationDiagnosticIssue,
  ValidationDiagnostics,
} from './studio';

export interface DiagnosticJumpTarget {
  cardId: string;
  blockId: string;
  fieldElementId: string | null;
  itemIndex: number | null;
  blockIndex: number;
  questionIndex: number | null;
  questionNumber: number | null;
  field: string;
  issueType: 'missing_key' | 'conflicting_key' | 'invalid_key' | 'structure';
}

export const CLIPBOARD_MAX_BYTES = 5 * 1024 * 1024;
export const CLIPBOARD_ALLOWED_TYPES = new Set(['image/png', 'image/jpeg', 'image/jpg', 'image/webp']);

/** Validate an image pasted via Ctrl+V before sending it to /clipboard-image/. */
export function validateClipboardImageFile(file: { size: number; type: string; name?: string }): {
  ok: true;
} | {
  ok: false;
  errorCode: 'bad_media_type' | 'media_too_large';
} {
  const mime = (file.type || '').toLowerCase();
  const extMatch = (file.name || '').toLowerCase().match(/\.(png|jpe?g|webp)$/);
  if (!CLIPBOARD_ALLOWED_TYPES.has(mime) && !extMatch) {
    return { ok: false, errorCode: 'bad_media_type' };
  }
  if (!file.size || file.size <= 0) {
    return { ok: false, errorCode: 'bad_media_type' };
  }
  if (file.size > CLIPBOARD_MAX_BYTES) {
    return { ok: false, errorCode: 'media_too_large' };
  }
  return { ok: true };
}

/** Classify a diagnostic issue for explicit UI highlighting (never silent guessing). */
export function classifyDiagnosticIssue(
  issue: Pick<ValidationDiagnosticIssue, 'error_code' | 'field'>,
): DiagnosticJumpTarget['issueType'] {
  if (issue.error_code === 'conflicting_key') return 'conflicting_key';
  if (issue.error_code === 'invalid_answer_option' || issue.error_code === 'invalid_key_option') {
    return 'invalid_key';
  }
  if (issue.error_code === 'missing_answer' || issue.field === 'answer') return 'missing_key';
  return 'structure';
}

/** Compute deterministic DOM scroll & focus targets for a diagnostic item (1-click jump). */
export function buildDiagnosticJumpTarget(
  issue: Pick<
    ValidationDiagnosticIssue,
    'block_index' | 'question_index' | 'item_index' | 'question_number' | 'field' | 'error_code' | 'option_index'
  >,
  scope: 'fast-paste' | 'studio' = 'fast-paste',
): DiagnosticJumpTarget {
  const bi = issue.block_index;
  const qi = issue.question_index;
  const idx = issue.item_index;
  const field = issue.field || 'answer';
  const issueType = classifyDiagnosticIssue(issue);

  if (scope === 'fast-paste') {
    const cardId =
      idx !== null && idx !== undefined
        ? `fp-card-item-${idx}`
        : qi !== null && qi !== undefined && bi >= 0
        ? `fp-card-b${bi}-q${qi}`
        : `fp-block-${Math.max(0, bi)}`;
    const fieldElementId =
      idx !== null && idx !== undefined
        ? `${cardId}-field-${field}`
        : qi !== null && qi !== undefined
        ? `fp-card-b${bi}-q${qi}-field-${field}`
        : null;
    return {
      cardId,
      blockId: `fp-block-${Math.max(0, bi)}`,
      fieldElementId,
      itemIndex: idx ?? null,
      blockIndex: bi,
      questionIndex: qi ?? null,
      questionNumber: issue.question_number ?? null,
      field,
      issueType,
    };
  }

  const blockId = `studio-block-${Math.max(0, bi)}`;
  const cardId = qi !== null && qi !== undefined && bi >= 0 ? `studio-q-${bi}-${qi}` : blockId;
  const optSuffix = issue.option_index !== null && issue.option_index !== undefined ? `-opt-${issue.option_index}` : '';
  const fieldElementId =
    qi !== null && qi !== undefined && bi >= 0 ? `${cardId}-field-${field}${optSuffix}` : blockId;

  return {
    cardId,
    blockId,
    fieldElementId,
    itemIndex: idx ?? null,
    blockIndex: bi,
    questionIndex: qi ?? null,
    questionNumber: issue.question_number ?? null,
    field,
    issueType,
  };
}

export interface CardDiagnosticSummary {
  hasIssue: boolean;
  hasMissingKey: boolean;
  hasConflict: boolean;
  hasInvalidKey: boolean;
  hasEmptyText: boolean;
  issues: ValidationDiagnosticIssue[];
}

/** Collect all validation issues & explicit missing/conflicting key flags for one rendered question card. */
export function getCardDiagnosticSummary(
  diagnostics: ValidationDiagnostics | null | undefined,
  keyReconciliation: FastPasteKeyReconciliation | null | undefined,
  itemIndex: number,
  questionNumber: number | null | undefined,
): CardDiagnosticSummary {
  const matched = (diagnostics?.issues ?? []).filter((iss) => {
    if (iss.item_index !== null && iss.item_index !== undefined) return iss.item_index === itemIndex;
    if (questionNumber != null && iss.question_number != null) return iss.question_number === questionNumber;
    return false;
  });

  const isConflictingFromRecon =
    questionNumber != null && (keyReconciliation?.conflicting_questions ?? []).includes(questionNumber);
  const isMissingFromRecon =
    questionNumber != null && (keyReconciliation?.missing_questions ?? []).includes(questionNumber);
  const isInvalidFromRecon =
    questionNumber != null && (keyReconciliation?.invalid_key_options ?? []).includes(questionNumber);

  const hasConflict = isConflictingFromRecon || matched.some((m) => m.error_code === 'conflicting_key');
  const hasInvalidKey =
    isInvalidFromRecon ||
    matched.some((m) => m.error_code === 'invalid_answer_option' || m.error_code === 'invalid_key_option');
  const hasMissingKey =
    !hasConflict &&
    !hasInvalidKey &&
    (isMissingFromRecon || matched.some((m) => m.error_code === 'missing_answer'));
  const hasEmptyText = matched.some((m) => m.error_code === 'missing_question_text' || m.error_code === 'empty_question');

  return {
    hasIssue: matched.length > 0 || hasConflict || hasMissingKey || hasInvalidKey,
    hasMissingKey,
    hasConflict,
    hasInvalidKey,
    hasEmptyText,
    issues: matched,
  };
}

const KEY_BOUNDARY_SPLIT_RE =
  /(?:,\s*|\s*;\s*|\n+|\s+)(?=\d{1,3}[ab]?\s*(?:[-–—:=)]|\.(?!\d)))/i;
const SINGLE_KEY_PAIR_RE = /^\s*(\d{1,3}[ab]?)\s*(?:[-–—:=)]|\.(?!\d))\s*(.+?)\s*$/i;
const COMPACT_KEY_LINE_RE = /^\s*(?:[A-F]{3,}(?:\s+[A-F]{3,})*|[А-Ж]{3,}(?:\s+[А-Ж]{3,})*|[a-f]{8,})\s*$/;
const WORD_CHAR_RE = /[A-Za-z0-9\u0400-\u04FF]/;
const CYR_ORDER = 'АБВГДЕЖ';
const CYR_LOOKALIKE: Record<string, string> = { А: 'A', В: 'B', С: 'C', Е: 'E' };
const LATIN_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

function normalizeOptionLetter(raw: string, russianOrder: boolean): string {
  const v = raw.trim().replace(/[.)]+$/g, '').toUpperCase();
  if (v.length !== 1 || LATIN_LETTERS.includes(v)) return raw;
  if (russianOrder && CYR_ORDER.includes(v)) return LATIN_LETTERS[CYR_ORDER.indexOf(v)];
  if (CYR_LOOKALIKE[v]) return CYR_LOOKALIKE[v];
  if (CYR_ORDER.includes(v)) return LATIN_LETTERS[CYR_ORDER.indexOf(v)];
  return raw;
}

export interface ParsedBulkKeys {
  answers: Record<string, string>;
  intAnswers: Record<number, string>;
  multipartAnswers: Record<number, [string, string]>;
  conflicts: string[];
  russianOrder: boolean;
}

/**
 * Boundary-aware bulk answer-key parser supporting:
 * - Standard pairs: `1-B, 2-A, ..., 35-A`
 * - Compact letter strings (standalone or prefix): `BAADDBCACB...`
 * - Punctuation & hyphenated short answers: `37-:":-:,-:"., 38--ish`
 * - Two-part a/b keys: `40a-Bog'liq, 40b-o'rin holi` and `40. Bog'liq/o'rin holi`
 */
export function parseBulkAnswerKeys(keyText: string): ParsedBulkKeys {
  const rawPairs: [string, string][] = [];
  const lines = (keyText || '').replace(/\r\n?/g, '\n').split('\n');

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    if (!line) continue;
    if (/^(?:answer\s*keys?|answers?|keys?|javoblar|javob\s*kaliti|kalitlar|kalit|жавоблар|ответы|ключи?)\s*[:\-–—]?\s*$/i.test(line)) {
      continue;
    }
    if (/^\d{1,3}(?:\s+\d{1,3})+$/.test(line) && i + 1 < lines.length) {
      const nums = line.split(/\s+/);
      const ansTokens = lines[i + 1].trim().split(/\s+/);
      if (nums.length === ansTokens.length) {
        for (let k = 0; k < nums.length; k += 1) {
          rawPairs.push([nums[k].toLowerCase(), ansTokens[k]]);
        }
        i += 1;
        continue;
      }
    }
    if (COMPACT_KEY_LINE_RE.test(line)) {
      const letters = line.replace(/\s+/g, '');
      for (let k = 0; k < letters.length; k += 1) {
        rawPairs.push([String(k + 1), letters[k].toUpperCase()]);
      }
      continue;
    }
    const chunks = line.split(KEY_BOUNDARY_SPLIT_RE).map((c) => c.trim()).filter(Boolean);
    let matchedAny = false;
    for (let cIdx = 0; cIdx < chunks.length; cIdx += 1) {
      const chunk = chunks[cIdx];
      if (cIdx === 0 && COMPACT_KEY_LINE_RE.test(chunk)) {
        const letters = chunk.replace(/\s+/g, '');
        for (let k = 0; k < letters.length; k += 1) {
          rawPairs.push([String(k + 1), letters[k].toUpperCase()]);
        }
        matchedAny = true;
        continue;
      }
      const m = chunk.match(SINGLE_KEY_PAIR_RE);
      if (m) {
        let val = m[2].trim();
        if (WORD_CHAR_RE.test(val)) {
          val = val.replace(/[,;]+$/, '').trim();
        }
        if (val) {
          rawPairs.push([m[1].toLowerCase(), val]);
          matchedAny = true;
        }
      }
    }
    if (!matchedAny) {
      const ws = line.match(/^(\d{1,3}[ab]?)\s+(\S+)$/i);
      if (ws) {
        rawPairs.push([ws[1].toLowerCase(), ws[2].trim()]);
      }
    }
  }

  const russianOrder = rawPairs.some(([, v]) => /[БГДЖбгдж]/.test(v));
  const answers: Record<string, string> = {};
  const conflictSet = new Set<string>();

  for (const [label, rawVal] of rawPairs) {
    const val = normalizeOptionLetter(rawVal, russianOrder);
    if (!val) continue;
    if (label in answers) {
      if (answers[label].toLowerCase() !== val.toLowerCase()) {
        conflictSet.add(label);
      }
    } else {
      answers[label] = val;
    }
  }

  const intAnswers: Record<number, string> = {};
  const multipartAnswers: Record<number, [string, string]> = {};

  for (const [label, val] of Object.entries(answers)) {
    if (/^\d+$/.test(label)) {
      intAnswers[Number(label)] = val;
    } else {
      const sub = label.match(/^(\d+)([ab])$/);
      if (sub) {
        const num = Number(sub[1]);
        const prev = multipartAnswers[num] ?? ['', ''];
        multipartAnswers[num] = sub[2] === 'a' ? [val, prev[1]] : [prev[0], val];
      }
    }
  }

  return {
    answers,
    intAnswers,
    multipartAnswers,
    conflicts: [...conflictSet].sort(),
    russianOrder,
  };
}

/** Upsert a question number (or 40a/40b subpart) -> answer key without corrupting punctuation keys. */
export function upsertBulkAnswerKeyEntry(
  currentKeyText: string,
  questionNumber: number,
  newAnswer: string,
  subpart?: 'a' | 'b',
): string {
  const cleanVal = newAnswer.trim();
  const label = subpart ? `${questionNumber}${subpart}` : String(questionNumber);
  const parsed = parseBulkAnswerKeys(currentKeyText || '');
  const entries = new Map<string, string>(Object.entries(parsed.answers));

  if (cleanVal) {
    entries.set(label, subpart ? cleanVal : cleanVal.length === 1 ? cleanVal.toUpperCase() : cleanVal);
  } else {
    entries.delete(label);
  }

  const sortKey = (k: string): [number, string] => {
    const m = k.match(/^(\d+)([ab]?)$/);
    return m ? [Number(m[1]), m[2] || ''] : [999999, k];
  };

  return [...entries.entries()]
    .sort(([a], [b]) => {
      const [na, sa] = sortKey(a);
      const [nb, sb] = sortKey(b);
      return na !== nb ? na - nb : sa.localeCompare(sb);
    })
    .map(([k, v]) => `${k}-${v}`)
    .join(', ');
}

const QUESTION_LINE_RE =
  /^\s*(?:Q(?:uestion)?\s*|#|№\s*|(?:Savol|Савол)\s+)?(\d{1,3})(?:\s*[-–]?\s*(?:savol|topshiriq|савол|топшириқ|вопрос|задание)\s*[.):\-–]?|\s*[.)])\s+(\S.*)$/i;
const EXPLICIT_Q_PREFIX_RE =
  /^\s*(?:Q(?:uestion)?\s*\d|#|№\s*\d|(?:Savol|Савол)\s+\d|\d{1,3}\s*[-–]?\s*(?:savol|topshiriq|савол|топшириқ|вопрос|задание)\b)/i;
const OPTION_LINE_RE = /^\s*([*+])?\s*[([ ]?([A-Ha-hА-Жа-жСс])\s*[.):\]]\s+(.+?)\s*([*])?\s*$/;
const SUBPART_LINE_RE = /^\s*([abаб])\s*[.)\]]\s+(.+?)\s*$/;
const RANGE_HEADER_RE =
  /^\s*(?:topshiriqlar|savollar|топшириқлар|саволлар)?\s*[\(\[]?\d{1,3}\s*[-–—]\s*\d{1,3}[\)\]]?\s*[-–—]?\s*(?:savol|topshiriq|савол|топшириқ|va\s+javob)/i;
const PASSAGE_HEADER_RE =
  /^\s*(?:\d+\s*[-–.]?\s*(?:matn|матн)|(?:ilmiy(?:-ommabop)?|badiiy|adabiy)\s+matn|g['’‘ʻʼ]?azal|matn\s*\d*)\b[:.\-–—]?\s*(.*)$/i;

function resolveOptLetter(raw: string, expectedIdx: number): string {
  const up = raw.toUpperCase();
  const expected = LATIN_LETTERS[expectedIdx] ?? '';
  if (LATIN_LETTERS.includes(up)) return up;
  const russian = CYR_ORDER.includes(up) ? LATIN_LETTERS[CYR_ORDER.indexOf(up)] : '';
  const look = CYR_LOOKALIKE[up] ?? '';
  if (expected && (expected === russian || expected === look)) return expected;
  return russian || look;
}

export interface LocalFastPasteParseResult {
  blocks: StudioBlock[];
  questions: {
    number: number;
    type: StudioBlock['type'];
    text: string;
    options: string[];
    subparts?: string[];
    answers?: string[];
    answer: string;
  }[];
  duplicateNumbers: number[];
  optionErrors: number[];
}

/**
 * Deterministic monotonic FastPaster parser (mirrors backend `studio_parser.py` + `fast_paster.py`).
 * Prevents inner numbered lists (1. ... 4. / 1) ... 6)) from splitting into duplicate questions,
 * and supports RASH MCQ (1-32), 6-option matching (33-35), short-answer (36-39), and a/b multipart (40-44).
 */
export function parseFastPasterText(
  rawText: string,
  answerKeyText = '',
  opts?: { rashMode?: boolean; subject?: string },
): LocalFastPasteParseResult {
  const rashMode = Boolean(opts?.rashMode);
  const lines = (rawText || '')
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

  type DraftQ = {
    number: number;
    text: string;
    options: string[];
    subparts: string[];
    answer: string;
    answers?: [string, string];
    passage?: string;
    passageTitle?: string;
  };

  const parsedQs: DraftQ[] = [];
  let currentPassageTitle = '';
  let currentPassageLines: string[] = [];
  let pendingSharedOptions: string[] = [];
  let lastQ: DraftQ | null = null;
  let afterOptions = false;
  let innerListLast = 0;

  const isTwoPartSubpart = (startIdx: number, q: DraftQ): boolean => {
    const subM = lines[startIdx].match(SUBPART_LINE_RE);
    if (!subM) return false;
    const lbl = subM[1].toLowerCase();
    if (q.subparts.length > 0) return q.subparts.length === 1 && (lbl === 'b' || lbl === 'б');
    if (lbl !== 'a' && lbl !== 'а') return false;
    if (rashMode && q.number >= 40 && q.number <= 44) return true;
    if (q.number < 40) return false;
    let sawB = false;
    for (let k = startIdx + 1; k < Math.min(lines.length, startIdx + 12); k += 1) {
      const ahead = lines[k];
      if (QUESTION_LINE_RE.test(ahead) || RANGE_HEADER_RE.test(ahead)) break;
      const optM = ahead.match(OPTION_LINE_RE);
      if (optM) {
        const lt = resolveOptLetter(optM[2], sawB ? 2 : 1);
        if (lt === 'B' && optM[2] === optM[2].toLowerCase()) {
          sawB = true;
          continue;
        }
        if (lt === 'C') return false;
      }
    }
    return sawB;
  };

  const innerLeadsToOptions = (startIdx: number, curNum: number, itemNum: number): boolean => {
    let expectedInner = itemNum;
    let optStart = -1;
    for (let k = startIdx + 1; k < Math.min(lines.length, startIdx + 22); k += 1) {
      const ahead = lines[k];
      if (RANGE_HEADER_RE.test(ahead) || PASSAGE_HEADER_RE.test(ahead)) return false;
      const subM = ahead.match(SUBPART_LINE_RE);
      if (subM && (subM[1].toLowerCase() === 'a' || subM[1].toLowerCase() === 'а')) {
        optStart = k;
        break;
      }
      const optM = ahead.match(OPTION_LINE_RE);
      if (optM && resolveOptLetter(optM[2], 0) === 'A') {
        optStart = k;
        break;
      }
      const qm = ahead.match(QUESTION_LINE_RE);
      if (qm) {
        if (EXPLICIT_Q_PREFIX_RE.test(ahead)) return false;
        const nextN = Number(qm[1]);
        if (nextN === expectedInner + 1) {
          expectedInner = nextN;
          continue;
        }
        return false;
      }
    }
    if (optStart < 0) return false;
    let nextQNum: number | null = null;
    for (let k = optStart + 1; k < Math.min(lines.length, optStart + 20); k += 1) {
      const ahead = lines[k];
      if (RANGE_HEADER_RE.test(ahead) || PASSAGE_HEADER_RE.test(ahead)) break;
      if (OPTION_LINE_RE.test(ahead) || SUBPART_LINE_RE.test(ahead)) continue;
      const qm = ahead.match(QUESTION_LINE_RE);
      if (qm) {
        nextQNum = Number(qm[1]);
        break;
      }
    }
    return nextQNum === null || nextQNum === curNum + 1 || nextQNum !== itemNum + 1;
  };

  const isInnerItem = (idx: number, num: number, line: string): boolean => {
    if (!lastQ || EXPLICIT_Q_PREFIX_RE.test(line) || lastQ.options.length > 0 || lastQ.subparts.length > 0 || afterOptions) {
      return false;
    }
    if (num <= lastQ.number) {
      if (num === 1 && lastQ.number === 1 && innerListLast === 0) {
        for (let k = idx + 1; k < Math.min(lines.length, idx + 12); k += 1) {
          if (OPTION_LINE_RE.test(lines[k]) || SUBPART_LINE_RE.test(lines[k])) return true;
          const qm = lines[k].match(QUESTION_LINE_RE);
          if (qm && Number(qm[1]) === 2) return true;
        }
        return false;
      }
      return true;
    }
    if (innerListLast > 0 && num === innerListLast + 1) {
      return innerLeadsToOptions(idx, lastQ.number, num);
    }
    return false;
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];

    if (RANGE_HEADER_RE.test(line) && !QUESTION_LINE_RE.test(line)) {
      lastQ = null;
      afterOptions = false;
      innerListLast = 0;
      pendingSharedOptions = [];
      continue;
    }

    if (PASSAGE_HEADER_RE.test(line) && line.length <= 100 && !QUESTION_LINE_RE.test(line)) {
      lastQ = null;
      afterOptions = false;
      innerListLast = 0;
      currentPassageTitle = line;
      currentPassageLines = [];
      continue;
    }

    const qm = line.match(QUESTION_LINE_RE);
    if (qm) {
      const num = Number(qm[1]);
      if (isInnerItem(i, num, line)) {
        lastQ!.text = `${lastQ!.text}\n${line}`.trim();
        innerListLast = num;
        continue;
      }
      innerListLast = 0;
      const q: DraftQ = {
        number: num,
        text: qm[2].trim(),
        options: [],
        subparts: [],
        answer: '',
        ...(currentPassageLines.length > 0
          ? { passage: currentPassageLines.join('\n'), passageTitle: currentPassageTitle }
          : {}),
      };
      if (pendingSharedOptions.length > 0 && num <= 35) {
        q.options = [...pendingSharedOptions];
      }
      parsedQs.push(q);
      lastQ = q;
      afterOptions = false;
      continue;
    }

    if (lastQ && lastQ.options.length === 0 && SUBPART_LINE_RE.test(line) && isTwoPartSubpart(i, lastQ)) {
      const sm = line.match(SUBPART_LINE_RE)!;
      lastQ.subparts.push(sm[2].trim());
      innerListLast = 0;
      afterOptions = true;
      continue;
    }

    const om = line.match(OPTION_LINE_RE);
    if (om) {
      const body = om[3].trim();
      if (lastQ && lastQ.subparts.length === 0) {
        const expected = LATIN_LETTERS[lastQ.options.length] ?? '';
        const letter = resolveOptLetter(om[2], lastQ.options.length);
        if (letter === expected) {
          lastQ.options.push(body);
          afterOptions = true;
          innerListLast = 0;
          continue;
        }
      } else if (!lastQ) {
        const expected = LATIN_LETTERS[pendingSharedOptions.length] ?? '';
        const letter = resolveOptLetter(om[2], pendingSharedOptions.length);
        if (letter === expected) {
          pendingSharedOptions.push(body);
          continue;
        }
      }
    }

    if (lastQ && !afterOptions && lastQ.options.length === 0 && lastQ.subparts.length === 0) {
      lastQ.text = `${lastQ.text}\n${line}`.trim();
      continue;
    }
    if (!lastQ && currentPassageTitle) {
      currentPassageLines.push(line);
    }
  }

  // Detect shared trailing matching options (e.g. Q33, Q34 empty + Q35 with 6 A-F options)
  const matchingRanges = new Set<number>();
  const sharedMatchingOpts = new Map<number, string[]>();
  for (let i = 0; i < parsedQs.length; i += 1) {
    if (parsedQs[i].options.length === 0 && parsedQs[i].subparts.length === 0) {
      let j = i;
      while (j < parsedQs.length && parsedQs[j].options.length === 0 && parsedQs[j].subparts.length === 0) {
        j += 1;
      }
      if (j < parsedQs.length && parsedQs[j].options.length >= 5) {
        const shared = [...parsedQs[j].options];
        for (let k = i; k <= j; k += 1) {
          matchingRanges.add(k);
          sharedMatchingOpts.set(k, shared);
        }
        parsedQs[j].options = [];
        i = j;
      }
    }
  }

  const keys = parseBulkAnswerKeys(answerKeyText);
  const blocks: StudioBlock[] = [];
  const flatOut: LocalFastPasteParseResult['questions'] = [];
  const seen = new Set<number>();
  const duplicateNumbers: number[] = [];
  const optionErrors: number[] = [];

  for (let i = 0; i < parsedQs.length; i += 1) {
    const q = parsedQs[i];
    if (seen.has(q.number)) duplicateNumbers.push(q.number);
    seen.add(q.number);

    let btype: StudioBlock['type'];
    let blockOpts: string[] = [];
    if (q.subparts.length > 0 || (rashMode && q.number >= 40 && q.number <= 44)) {
      btype = 'multipart';
    } else if (matchingRanges.has(i)) {
      btype = 'matching';
      blockOpts = sharedMatchingOpts.get(i) ?? [];
    } else if (q.options.length > 0) {
      btype = 'mcq';
    } else if (rashMode && q.number >= 36) {
      btype = 'short';
    } else if (q.number >= 36) {
      btype = 'short';
    } else {
      btype = 'mcq';
      optionErrors.push(q.number);
    }

    let answer = '';
    let answersPair: [string, string] | undefined;
    if (btype === 'multipart') {
      const mp = keys.multipartAnswers[q.number];
      const rawInt = keys.intAnswers[q.number];
      if (mp) {
        answersPair = [mp[0], mp[1]];
      } else if (rawInt) {
        const sep = rawInt.includes('/') ? '/' : '|';
        const [a = '', b = ''] = rawInt.split(sep, 2);
        answersPair = [a.trim(), b.trim()];
      } else {
        answersPair = ['', ''];
      }
      answer = answersPair[0] && answersPair[1] ? `${answersPair[0]} / ${answersPair[1]}` : answersPair[0] || answersPair[1];
    } else {
      answer = keys.intAnswers[q.number] ?? '';
    }

    const qItem = {
      number: q.number,
      text: q.text,
      options: btype === 'mcq' ? [...q.options] : [],
      answer,
      ...(btype === 'multipart' ? { subparts: q.subparts.slice(0, 2), answers: answersPair } : {}),
    };

    flatOut.push({
      number: q.number,
      type: btype,
      text: q.text,
      options: btype === 'matching' ? blockOpts : btype === 'mcq' ? [...q.options] : [],
      ...(btype === 'multipart' ? { subparts: q.subparts.slice(0, 2), answers: answersPair } : {}),
      answer,
    });

    const lastBlock = blocks[blocks.length - 1];
    const canAppend =
      lastBlock &&
      lastBlock.type === btype &&
      (lastBlock.passage || '') === (q.passage || '') &&
      JSON.stringify(lastBlock.options) === JSON.stringify(blockOpts);
    if (canAppend) {
      lastBlock.questions.push(qItem);
    } else {
      blocks.push({
        type: btype,
        section: q.passage ? 'READING' : 'GENERAL',
        title: q.passageTitle || '',
        instructions: '',
        passage: q.passage || '',
        gap_text: '',
        options: blockOpts,
        questions: [qItem],
      });
    }
  }

  return { blocks, questions: flatOut, duplicateNumbers, optionErrors };
}

/** Subject-gate for the Chemistry formula formatter button (shown ONLY on chemistry). */
export function shouldShowChemistryFormatButton(subject: string | null | undefined): boolean {
  return (subject || '').trim().toLowerCase() === 'chemistry';
}

/** Interpolate `{n}` in `fp_pill_ready` (e.g. `"Tayyor: {n}"` -> `"Tayyor: 44"`). */
export function formatFastPasterReadyPill(template: string, count: number): string {
  return template.includes('{n}') ? template.replace(/\{n\}/g, String(count)) : `${template}: ${count}`;
}

/** Interpolate `{n}` in `fp_pill_issues` (e.g. `"Kalitsiz/Xato: {n}"` -> `"Kalitsiz/Xato: 0"`). */
export function formatFastPasterIssuesPill(template: string, count: number): string {
  return template.includes('{n}') ? template.replace(/\{n\}/g, String(count)) : `${template}: ${count}`;
}

/** Interpolate `{opts}` in `fp_invalid_key_opts` (e.g. `"Faqat berilgan variantlardan tanlang ({opts})"` -> `"... (A–D)"`). */
export function formatFastPasterInvalidKeyOpts(template: string, maxOptionCount = 4): string {
  const clamped = Math.max(2, Math.min(LATIN_LETTERS.length, maxOptionCount));
  const optsRange = `A–${LATIN_LETTERS[clamped - 1]}`;
  return template.includes('{opts}') ? template.replace(/\{opts\}/g, optsRange) : template;
}

/** Ensure `fp_jump_hint` never renders a duplicate trailing colon (`::`). */
export function formatFastPasterJumpHint(template: string): string {
  const trimmed = template.trim().replace(/:+$/, '');
  return `${trimmed}:`;
}

/** Interpolate `{n}` in `fp_files_selected` (e.g. `"{n} ta fayl tanlandi"` -> `"2 ta fayl tanlandi"`). */
export function formatFastPasterFilesSelected(template: string, count: number): string {
  return template.includes('{n}') ? template.replace(/\{n\}/g, String(count)) : `${count} ${template}`;
}

/** Flatten blocks into ordered card items for preview/inspection while preserving original coordinates. */
export function flattenPreviewCards(blocks: StudioBlock[]): {
  itemIndex: number;
  blockIndex: number;
  questionIndex: number;
  block: StudioBlock;
  question: StudioBlock['questions'][number];
}[] {
  const out: {
    itemIndex: number;
    blockIndex: number;
    questionIndex: number;
    block: StudioBlock;
    question: StudioBlock['questions'][number];
  }[] = [];
  let idx = 0;
  blocks.forEach((block, blockIndex) => {
    (block.questions || []).forEach((question, questionIndex) => {
      out.push({ itemIndex: idx++, blockIndex, questionIndex, block, question });
    });
  });
  return out;
}

/** Quick helper verifying whether FastPaster preview has zero unresolved key/content errors. */
export function isFastPasteReady(preview: FastPastePreviewResult | null): boolean {
  if (!preview) return false;
  return preview.diagnostics.ready_to_publish && preview.key_reconciliation.conflicting_questions.length === 0;
}
