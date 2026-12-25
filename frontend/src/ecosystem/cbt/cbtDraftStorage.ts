/**
 * Resilient full-answer CBT draft storage (`cbt_attempt_draft_<attemptId>`)
 * and split-screen passage detector shared by TakeTest & Node unit tests.
 */

export interface CbtDraftSnapshot {
  answers: Record<
    number,
    {
      choices: number[];
      text: string;
      gaps?: Record<string, string>;
      matching?: Record<string, number | null>;
      written?: string;
    }
  >;
  flags: number[];
  eliminated: Record<number, number[]>;
  currentQIndex: number;
  updatedAt: number;
}

export function cbtDraftStorageKey(attemptId: number | string): string {
  return `cbt_attempt_draft_${attemptId}`;
}

export function saveCbtFullDraft(
  storage: Pick<Storage, 'setItem'> | null | undefined,
  attemptId: number | string,
  snapshot: CbtDraftSnapshot,
): void {
  if (!storage) return;
  try {
    storage.setItem(cbtDraftStorageKey(attemptId), JSON.stringify(snapshot));
  } catch {
    /* quota / private browsing */
  }
}

export function loadCbtFullDraft(
  storage: Pick<Storage, 'getItem'> | null | undefined,
  attemptId: number | string,
): CbtDraftSnapshot | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(cbtDraftStorageKey(attemptId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<CbtDraftSnapshot>;
    if (!parsed || typeof parsed !== 'object') return null;
    return {
      answers: parsed.answers && typeof parsed.answers === 'object' ? parsed.answers : {},
      flags: Array.isArray(parsed.flags) ? parsed.flags : [],
      eliminated: parsed.eliminated && typeof parsed.eliminated === 'object' ? parsed.eliminated : {},
      currentQIndex: typeof parsed.currentQIndex === 'number' ? parsed.currentQIndex : 0,
      updatedAt: typeof parsed.updatedAt === 'number' ? parsed.updatedAt : Date.now(),
    };
  } catch {
    return null;
  }
}

export function clearCbtFullDraft(
  storage: Pick<Storage, 'removeItem'> | null | undefined,
  attemptId: number | string,
): void {
  if (!storage) return;
  try {
    storage.removeItem(cbtDraftStorageKey(attemptId));
  } catch {
    /* ignore */
  }
}

const SPLIT_SUBJECTS = new Set(['ona_tili', 'uzbek', 'huquq', 'law', 'ingliz_tili', 'english']);

export function shouldUseSplitScreen(
  subject: string | null | undefined,
  passageText: string | null | undefined,
  promptText: string | null | undefined,
): boolean {
  const s = String(subject ?? '').trim().toLowerCase();
  if (!SPLIT_SUBJECTS.has(s)) return false;
  if (String(passageText ?? '').trim().length > 60) return true;
  return String(promptText ?? '').trim().length > 260;
}
