/**
 * Centralized locale-independent date/time formatter for GRANDEC UI.
 *
 * Always formats dates as strict `DD.MM.YYYY` and timestamps as
 * `DD.MM.YYYY, HH:mm` regardless of OS or browser locale, eliminating
 * accidental Russian month abbreviations ("дек.", "нояб.").
 */

const pad2 = (n: number): string => String(n).padStart(2, '0');

function parseDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** Format as `DD.MM.YYYY` (e.g. `24.12.2026`), or `fallback` if empty/invalid. */
export function formatDateDMY(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const d = parseDate(value);
  if (!d) return fallback;
  return `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}.${d.getFullYear()}`;
}

/** Format as `DD.MM.YYYY, HH:mm` (e.g. `24.12.2026, 14:35`), or `fallback` if empty/invalid. */
export function formatDateTimeDMY(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const d = parseDate(value);
  if (!d) return fallback;
  return `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}.${d.getFullYear()}, ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** Format as `HH:mm` (e.g. `14:35`), or `fallback` if empty/invalid. */
export function formatTimeHM(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const d = parseDate(value);
  if (!d) return fallback;
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}
