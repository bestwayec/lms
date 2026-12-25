/** Pure duration validation helpers shared by UI and Node unit tests. */

export const DURATION_PRESETS = [30, 45, 60, 90, 120, 150, 180] as const;
export const MIN_CUSTOM_DURATION = 5;
export const MAX_CUSTOM_DURATION = 360;
export const DEFAULT_RASCH_DURATION = 120;

export function validateDurationInput(
  durationMinutes: number | null | undefined,
  isUntimed = false,
): { ok: boolean; durationMinutes: number | null; isUntimed: boolean } {
  if (isUntimed || durationMinutes === null || durationMinutes === undefined) {
    return { ok: true, durationMinutes: null, isUntimed: true };
  }
  const n = Math.round(Number(durationMinutes));
  if (!Number.isFinite(n) || n < MIN_CUSTOM_DURATION || n > MAX_CUSTOM_DURATION) {
    return { ok: false, durationMinutes: null, isUntimed: false };
  }
  return { ok: true, durationMinutes: n, isUntimed: false };
}

export function formatCountdownLabel(seconds: number | null, isUntimed = false): string {
  if (isUntimed || seconds === null) return '∞';
  const s = Math.max(0, Math.floor(seconds));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const pad = (v: number) => String(v).padStart(2, '0');
  return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}
