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

/** Upsert a question number -> answer key assignment inside a teacher's bulk key string without losing other keys. */
export function upsertBulkAnswerKeyEntry(currentKeyText: string, questionNumber: number, newAnswer: string): string {
  const cleanVal = newAnswer.trim().toUpperCase();
  const entries = new Map<number, string>();
  const lines = (currentKeyText || '').split(/[\n,;]+/);
  const leftover: string[] = [];

  for (const raw of lines) {
    const part = raw.trim();
    if (!part) continue;
    const m = part.match(/^(\d{1,3})\s*[-.:)]\s*(.+)$/);
    if (m) {
      entries.set(Number(m[1]), m[2].trim());
    } else {
      leftover.push(part);
    }
  }

  if (cleanVal) {
    entries.set(questionNumber, cleanVal);
  } else {
    entries.delete(questionNumber);
  }

  const formatted = [...entries.entries()]
    .sort(([a], [b]) => a - b)
    .map(([num, ans]) => `${num}-${ans}`);

  return [...formatted, ...leftover].join(', ');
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
