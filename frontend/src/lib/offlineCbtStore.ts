/**
 * Offline-resilient CBT persistence & telemetry store (IndexedDB + localStorage fallback).
 *
 * Guarantees zero lost answers across network drops, mobile TMA reloads, and tab crashes,
 * while tracking per-question elapsed time (`time_spent_ms`) and monotonic `answer_changes`.
 */

export interface OfflineAnswerValue {
  choices: number[];
  text: string;
  gaps?: Record<number, string>;
  matching?: Record<number, number | null>;
  written?: string;
}

export interface OfflineCbtSnapshot {
  attemptId: string;
  answers: Record<number, OfflineAnswerValue>;
  flags: number[];
  eliminated: Record<number, number[]>;
  timeSpentMs: Record<number, number>;
  answerChanges: Record<number, number>;
  dirtyQuestionIds: number[];
  updatedAt: number;
}

export interface SyncAnswerItemPayload {
  question_id: number;
  answer_payload: {
    choice_ids: number[];
    text_answer: string;
    gap_answers: Record<string, string>;
    matching: Record<string, number | null>;
    written_text?: string;
  };
  time_spent_ms: number;
  answer_changes: number;
  client_updated_at: string;
}

const DB_NAME = 'grandec_cbt_offline_v1';
const STORE_NAME = 'attempt_snapshots';
const LS_PREFIX = 'grandec_cbt_offline_v1:';
const MAX_LOCAL_TIME_MS = 7_200_000;

function lsKey(attemptId: string): string {
  return `${LS_PREFIX}${attemptId}`;
}

function openCbtDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME, { keyPath: 'attemptId' });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function persistOfflineCbtSnapshot(snapshot: OfflineCbtSnapshot): Promise<void> {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(lsKey(snapshot.attemptId), JSON.stringify(snapshot));
    }
  } catch {
    /* quota or restricted WebView */
  }
  const db = await openCbtDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      tx.objectStore(STORE_NAME).put(snapshot);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

export async function loadOfflineCbtSnapshot(attemptId: string): Promise<OfflineCbtSnapshot | null> {
  let lsSnap: OfflineCbtSnapshot | null = null;
  try {
    if (typeof localStorage !== 'undefined') {
      const raw = localStorage.getItem(lsKey(attemptId));
      if (raw) {
        const parsed = JSON.parse(raw) as OfflineCbtSnapshot;
        if (parsed && typeof parsed === 'object') lsSnap = parsed;
      }
    }
  } catch {
    lsSnap = null;
  }

  const db = await openCbtDb();
  let idbSnap: OfflineCbtSnapshot | null = null;
  if (db) {
    idbSnap = await new Promise<OfflineCbtSnapshot | null>((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).get(attemptId);
        req.onsuccess = () => resolve((req.result as OfflineCbtSnapshot) || null);
        req.onerror = () => resolve(null);
      } catch {
        resolve(null);
      }
    });
  }

  if (idbSnap && lsSnap) {
    return (idbSnap.updatedAt || 0) >= (lsSnap.updatedAt || 0) ? idbSnap : lsSnap;
  }
  return idbSnap || lsSnap;
}

export async function clearOfflineCbtSnapshot(attemptId: string): Promise<void> {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem(lsKey(attemptId));
    }
  } catch {
    /* ignore */
  }
  const db = await openCbtDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, 'readwrite');
      tx.objectStore(STORE_NAME).delete(attemptId);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

function answerHasData(entry: OfflineAnswerValue | undefined): boolean {
  if (!entry) return false;
  if (Array.isArray(entry.choices) && entry.choices.length > 0) return true;
  if (typeof entry.text === 'string' && entry.text.trim().length > 0) return true;
  if (entry.gaps && Object.values(entry.gaps).some((v) => String(v || '').trim().length > 0)) return true;
  if (entry.matching && Object.values(entry.matching).some((v) => v != null)) return true;
  if (typeof entry.written === 'string' && entry.written.trim().length > 0) return true;
  return false;
}

/**
 * Merge server answers with an unsynced local crash-recovery snapshot.
 * Dirty local answers take precedence so offline edits are never clobbered on reload.
 */
export function mergeOfflineAndServerAnswers(
  serverAnswers: Record<number, OfflineAnswerValue>,
  localSnapshot: OfflineCbtSnapshot | null,
): { merged: Record<number, OfflineAnswerValue>; pendingQuestionIds: number[] } {
  const merged: Record<number, OfflineAnswerValue> = { ...serverAnswers };
  if (!localSnapshot || !localSnapshot.answers) {
    return { merged, pendingQuestionIds: [] };
  }
  const dirtySet = new Set<number>(
    (localSnapshot.dirtyQuestionIds || []).map(Number).filter(Number.isFinite),
  );
  const pending = new Set<number>();

  for (const [rawQid, localVal] of Object.entries(localSnapshot.answers)) {
    const qid = Number(rawQid);
    if (!Number.isFinite(qid) || !answerHasData(localVal)) continue;
    const serverVal = serverAnswers[qid];
    if (dirtySet.has(qid) || !answerHasData(serverVal)) {
      merged[qid] = localVal;
      pending.add(qid);
    }
  }
  return { merged, pendingQuestionIds: Array.from(pending) };
}

/**
 * Update per-question elapsed time (ms) and monotonic answer change counter.
 */
export function recordAnswerTelemetry(params: {
  prevTimeMs: number;
  prevChanges: number;
  hadPriorAnswer: boolean;
  deltaMs: number;
  answerChanged: boolean;
}): { timeSpentMs: number; answerChanges: number } {
  const safeDelta = Number.isFinite(params.deltaMs) && params.deltaMs > 0 ? Math.round(params.deltaMs) : 0;
  const timeSpentMs = Math.min(MAX_LOCAL_TIME_MS, Math.max(0, Math.round(params.prevTimeMs || 0) + safeDelta));
  const nextChanges =
    params.hadPriorAnswer && params.answerChanged
      ? Math.min(500, Math.max(0, Math.round(params.prevChanges || 0) + 1))
      : Math.max(0, Math.round(params.prevChanges || 0));
  return { timeSpentMs, answerChanges: nextChanges };
}

/**
 * Build the batch payload for `POST /api/v1/attempts/<id>/sync-answers/`.
 */
export function buildOfflineSyncAnswers(
  questionIds: number[],
  answers: Record<number, OfflineAnswerValue>,
  timeSpentMs: Record<number, number>,
  answerChanges: Record<number, number>,
  nowIso: string = new Date().toISOString(),
): SyncAnswerItemPayload[] {
  const out: SyncAnswerItemPayload[] = [];
  for (const qid of questionIds) {
    const entry = answers[qid];
    if (!answerHasData(entry)) continue;
    const gapPayload: Record<string, string> = {};
    if (entry.gaps) {
      for (const [pos, val] of Object.entries(entry.gaps)) {
        gapPayload[String(pos)] = String(val ?? '');
      }
    }
    const matchingPayload: Record<string, number | null> = {};
    if (entry.matching) {
      for (const [pid, oid] of Object.entries(entry.matching)) {
        matchingPayload[String(pid)] = oid ?? null;
      }
    }
    out.push({
      question_id: qid,
      answer_payload: {
        choice_ids: Array.isArray(entry.choices) ? entry.choices : [],
        text_answer: entry.text || '',
        gap_answers: gapPayload,
        matching: matchingPayload,
        ...(entry.written !== undefined ? { written_text: entry.written } : {}),
      },
      time_spent_ms: Math.min(MAX_LOCAL_TIME_MS, Math.max(0, Math.round(timeSpentMs[qid] || 0))),
      answer_changes: Math.min(500, Math.max(0, Math.round(answerChanges[qid] || 0))),
      client_updated_at: nowIso,
    });
  }
  return out;
}
