/**
 * Universal CBT 5.0 Reliability, Subject Isolation & Sync State Helpers.
 *
 * Pure TypeScript module shared by TakeTest, CdExamInterface, and unit tests.
 */

export type CbtSubject = 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english';

export interface CbtSubjectMeta {
  subject: CbtSubject;
  isEnglish: boolean;
  showRaschBadges: boolean;
  pillTone: 'emerald' | 'indigo' | 'violet' | 'amber' | 'gold';
  labelKey: string;
}

export interface ServerAckPayload {
  confirmed?: boolean;
  acknowledged_at?: string;
  server_time?: string;
  revision?: number;
  attempt_last_revision?: number;
  confirmed_blank_keys?: string[];
  confirmed_matching_prompt_ids?: number[];
  confirmed_keys?: string[];
  confirmed_question_ids?: number[];
  saved_count?: number;
  remaining_seconds?: number | null;
  deadline?: string | null;
}

export interface CbtSyncTracker {
  pendingIds: number[];
  confirmedIds: number[];
  serverRevision: number;
  confirmedBlankKeys: string[];
  confirmedMatchingPromptIds: number[];
  lastSyncedAt: string | null;
  state: 'confirmed' | 'pending' | 'syncing' | 'offline' | 'conflict' | 'expired' | 'submitted';
}

export interface ReliabilityErrorInfo {
  kind: 'expired' | 'closed' | 'session_taken_over' | 'stale_revision' | 'network' | 'unknown';
  code: string;
  message: string;
  shouldRedirect: boolean;
  redirectPath: string;
  serverRevision: number | null;
}

/**
 * Resolve canonical subject metadata and enforce strict zero-Rasch isolation on English.
 */
export function resolveCbtSubjectMeta(input: {
  subject?: string | null;
  exam_type?: string | null;
  is_english?: boolean;
}): CbtSubjectMeta {
  const raw = `${input.subject || ''} ${input.exam_type || ''}`.toLowerCase();
  const isEnglish =
    Boolean(input.is_english) ||
    raw.includes('english') ||
    raw.includes('ielts') ||
    raw.includes('cefr') ||
    raw.includes('multilevel');

  if (isEnglish) {
    return {
      subject: 'english',
      isEnglish: true,
      showRaschBadges: false,
      pillTone: 'indigo',
      labelKey: 'subject_english',
    };
  }
  if (raw.includes('chem') || raw.includes('kimyo')) {
    return {
      subject: 'chemistry',
      isEnglish: false,
      showRaschBadges: true,
      pillTone: 'violet',
      labelKey: 'subject_chemistry',
    };
  }
  if (raw.includes('bio') || raw.includes('biologiya')) {
    return {
      subject: 'biology',
      isEnglish: false,
      showRaschBadges: true,
      pillTone: 'emerald',
      labelKey: 'subject_biology',
    };
  }
  if (raw.includes('law') || raw.includes('huquq')) {
    return {
      subject: 'law',
      isEnglish: false,
      showRaschBadges: true,
      pillTone: 'amber',
      labelKey: 'subject_law',
    };
  }
  return {
    subject: 'uzbek',
    isEnglish: false,
    showRaschBadges: true,
    pillTone: 'gold',
    labelKey: 'subject_uzbek',
  };
}

export function createInitialSyncTracker(
  initialConfirmedIds: number[] = [],
  initialPendingIds: number[] = [],
  initialRevision = 0,
): CbtSyncTracker {
  const pendingSet = new Set(initialPendingIds.map(Number).filter(Number.isFinite));
  const confirmedSet = new Set(
    initialConfirmedIds
      .map(Number)
      .filter((id) => Number.isFinite(id) && !pendingSet.has(id)),
  );
  return {
    pendingIds: Array.from(pendingSet),
    confirmedIds: Array.from(confirmedSet),
    serverRevision: Math.max(0, initialRevision),
    confirmedBlankKeys: [],
    confirmedMatchingPromptIds: [],
    lastSyncedAt: null,
    state: pendingSet.size > 0 ? 'pending' : 'confirmed',
  };
}

/**
 * Mark a question as locally pending (e.g., user edited while offline or before server ACK).
 */
export function markQuestionPending(tracker: CbtSyncTracker, questionId: number): CbtSyncTracker {
  const pending = new Set(tracker.pendingIds);
  pending.add(questionId);
  const confirmed = tracker.confirmedIds.filter((id) => id !== questionId);
  return {
    ...tracker,
    pendingIds: Array.from(pending),
    confirmedIds: confirmed,
    state: tracker.state === 'conflict' || tracker.state === 'expired' ? tracker.state : 'pending',
  };
}

/**
 * Reconcile a server ACK payload (`save-answer`, `save-batch`, or `session-takeover`)
 * while preserving any newer locally pending edits not included in `ackedQuestionIds`.
 */
export function reconcileServerAck(
  tracker: CbtSyncTracker,
  ack: ServerAckPayload | null | undefined,
  ackedQuestionIds: number[],
): CbtSyncTracker {
  if (!ack || ack.confirmed === false) {
    return tracker;
  }

  const ackSet = new Set(
    [
      ...ackedQuestionIds,
      ...(Array.isArray(ack.confirmed_question_ids) ? ack.confirmed_question_ids : []),
    ]
      .map(Number)
      .filter(Number.isFinite),
  );

  const nextPending = tracker.pendingIds.filter((id) => !ackSet.has(id));
  const confirmedSet = new Set(tracker.confirmedIds);
  for (const id of ackSet) {
    confirmedSet.add(id);
  }
  for (const id of nextPending) {
    confirmedSet.delete(id);
  }

  const nextRev = Math.max(
    tracker.serverRevision,
    Number(ack.attempt_last_revision ?? ack.revision ?? 0) || 0,
  );

  const nextBlankKeys = Array.isArray(ack.confirmed_blank_keys)
    ? Array.from(new Set([...tracker.confirmedBlankKeys, ...ack.confirmed_blank_keys]))
    : tracker.confirmedBlankKeys;

  const nextMatchingIds = Array.isArray(ack.confirmed_matching_prompt_ids)
    ? Array.from(new Set([...tracker.confirmedMatchingPromptIds, ...ack.confirmed_matching_prompt_ids]))
    : tracker.confirmedMatchingPromptIds;

  return {
    pendingIds: nextPending,
    confirmedIds: Array.from(confirmedSet),
    serverRevision: nextRev,
    confirmedBlankKeys: nextBlankKeys,
    confirmedMatchingPromptIds: nextMatchingIds,
    lastSyncedAt: ack.acknowledged_at || ack.server_time || new Date().toISOString(),
    state: nextPending.length > 0 ? 'pending' : 'confirmed',
  };
}

export interface BatchAnswerEntry {
  question_id: number;
  choice_ids?: number[];
  text_answer?: string;
  gap_answers?: Record<string, string>;
  matching?: Record<string, number | null>;
  written_text?: string;
  revision?: number;
}

export function buildBatchSyncPayload(
  attemptId: number | string,
  answers: BatchAnswerEntry[],
  sessionToken?: string,
): {
  attempt_id: number | string;
  session_token?: string;
  ignore_stale: boolean;
  answers: BatchAnswerEntry[];
} {
  return {
    attempt_id: Number(attemptId) || attemptId,
    ...(sessionToken ? { session_token: sessionToken } : {}),
    ignore_stale: false,
    answers,
  };
}

/**
 * Classify Phase 2C backend reliability errors (408 ATTEMPT_EXPIRED/DEADLINE_EXCEEDED,
 * 409 SESSION_TAKEN_OVER/STALE_REVISION, 400 ATTEMPT_CLOSED, network errors).
 */
export function classifyReliabilityError(
  err: unknown,
  options: { isMiniApp?: boolean } = {},
): ReliabilityErrorInfo {
  const e = (err ?? {}) as {
    status?: number;
    code?: string;
    message?: string;
    detail?: string;
    error?: string;
    result_id?: number | string | null;
    server_revision?: number;
    time_expired?: boolean;
    deadline_exceeded?: boolean;
  };

  const code = String(e.code || '').toUpperCase();
  const status = Number(e.status || 0);
  const message = String(e.message || e.error || e.detail || '');
  const baseResults = options.isMiniApp ? '/tma/?tab=results' : '/results';
  const redirectPath =
    e.result_id != null && !options.isMiniApp
      ? `/results/${e.result_id}`
      : e.result_id != null && options.isMiniApp
        ? `/tma/results/${e.result_id}`
        : baseResults;

  if (
    status === 408 ||
    code === 'ATTEMPT_EXPIRED' ||
    code === 'DEADLINE_EXCEEDED' ||
    e.time_expired === true ||
    e.deadline_exceeded === true
  ) {
    return {
      kind: 'expired',
      code: code || 'ATTEMPT_EXPIRED',
      message,
      shouldRedirect: true,
      redirectPath,
      serverRevision: null,
    };
  }

  if (code === 'ATTEMPT_CLOSED') {
    return {
      kind: 'closed',
      code: 'ATTEMPT_CLOSED',
      message,
      shouldRedirect: true,
      redirectPath,
      serverRevision: null,
    };
  }

  if (code === 'SESSION_TAKEN_OVER' || (status === 409 && code !== 'STALE_REVISION')) {
    return {
      kind: 'session_taken_over',
      code: 'SESSION_TAKEN_OVER',
      message,
      shouldRedirect: false,
      redirectPath: '',
      serverRevision: typeof e.server_revision === 'number' ? e.server_revision : null,
    };
  }

  if (code === 'STALE_REVISION') {
    return {
      kind: 'stale_revision',
      code: 'STALE_REVISION',
      message,
      shouldRedirect: false,
      redirectPath: '',
      serverRevision: typeof e.server_revision === 'number' ? e.server_revision : null,
    };
  }

  if (status === 0 && typeof navigator !== 'undefined' && !navigator.onLine) {
    return {
      kind: 'network',
      code: 'OFFLINE',
      message,
      shouldRedirect: false,
      redirectPath: '',
      serverRevision: null,
    };
  }

  return {
    kind: 'unknown',
    code: code || 'UNKNOWN',
    message,
    shouldRedirect: false,
    redirectPath: '',
    serverRevision: null,
  };
}

/**
 * Compute authoritative remaining seconds from server payload (`remaining_seconds` or `deadline` + `server_time`).
 */
export function computeServerRemainingSeconds(payload: {
  remaining_seconds?: number | null;
  deadline?: string | null;
  server_time?: string | null;
  time_limit_minutes?: number | null;
}): number | null {
  if (payload.time_limit_minutes === 0 && !payload.deadline) {
    return null;
  }
  if (typeof payload.remaining_seconds === 'number' && Number.isFinite(payload.remaining_seconds)) {
    return Math.max(0, Math.floor(payload.remaining_seconds));
  }
  if (payload.deadline) {
    const deadlineMs = Date.parse(payload.deadline);
    const serverMs = payload.server_time ? Date.parse(payload.server_time) : Date.now();
    if (Number.isFinite(deadlineMs) && Number.isFinite(serverMs)) {
      return Math.max(0, Math.floor((deadlineMs - serverMs) / 1000));
    }
  }
  return null;
}

export function countEssayStats(text: string): {
  words: number;
  chars: number;
  nonSpaceChars: number;
} {
  const trimmed = text.trim();
  const words = trimmed === '' ? 0 : trimmed.split(/\s+/).filter(Boolean).length;
  return {
    words,
    chars: text.length,
    nonSpaceChars: text.replace(/\s+/g, '').length,
  };
}

export function summarizeSubmitState(
  questionIds: number[],
  answeredSet: Set<number>,
  flaggedSet: Set<number>,
  tracker: CbtSyncTracker,
): {
  total: number;
  answered: number;
  unanswered: number;
  flaggedCount: number;
  pendingCount: number;
  confirmedCount: number;
  unansweredNumbers: number[];
} {
  const unansweredNumbers: number[] = [];
  let answered = 0;
  let flaggedCount = 0;

  questionIds.forEach((qid, idx) => {
    if (answeredSet.has(qid)) {
      answered += 1;
    } else {
      unansweredNumbers.push(idx + 1);
    }
    if (flaggedSet.has(qid)) {
      flaggedCount += 1;
    }
  });

  return {
    total: questionIds.length,
    answered,
    unanswered: unansweredNumbers.length,
    flaggedCount,
    pendingCount: tracker.pendingIds.length,
    confirmedCount: tracker.confirmedIds.length,
    unansweredNumbers,
  };
}
