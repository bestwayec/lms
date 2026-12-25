/**
 * Centralized locale-controlled date/time formatter for GRANDEC UI.
 *
 * Strictly formats dates and relative labels using the active app language
 * (`uz` | `ru` | `en`) rather than the browser or OS locale, eliminating
 * accidental OS-language leakage.
 */

export type DateLang = 'uz' | 'ru' | 'en';

const pad2 = (n: number): string => String(n).padStart(2, '0');

const MONTHS_SHORT: Record<DateLang, readonly string[]> = {
  uz: ['yan', 'fev', 'mar', 'apr', 'may', 'iyn', 'iyl', 'avg', 'sen', 'okt', 'noy', 'dek'],
  ru: ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'],
  en: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
};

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

/** Format date with short month name strictly matching app language (`uz`|`ru`|`en`). */
export function formatDateLocalized(
  value: string | number | Date | null | undefined,
  lang: DateLang = 'uz',
  fallback = '—',
): string {
  const d = parseDate(value);
  if (!d) return fallback;
  const safeLang: DateLang = lang === 'ru' || lang === 'en' ? lang : 'uz';
  const month = MONTHS_SHORT[safeLang][d.getMonth()] || pad2(d.getMonth() + 1);
  if (safeLang === 'en') {
    return `${month} ${pad2(d.getDate())}, ${d.getFullYear()}`;
  }
  return `${pad2(d.getDate())} ${month} ${d.getFullYear()}`;
}

/** Format date + time strictly matching app language (`uz`|`ru`|`en`). */
export function formatDateTimeLocalized(
  value: string | number | Date | null | undefined,
  lang: DateLang = 'uz',
  fallback = '—',
): string {
  const d = parseDate(value);
  if (!d) return fallback;
  return `${formatDateLocalized(d, lang, fallback)}, ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** Relative time label (`Hozir`, `5 daqiqa oldin`, etc.) strictly matching app language. */
export function formatRelativeTime(
  value: string | number | Date | null | undefined,
  lang: DateLang = 'uz',
  nowMs: number = Date.now(),
): string {
  const d = parseDate(value);
  if (!d) return '—';
  const safeLang: DateLang = lang === 'ru' || lang === 'en' ? lang : 'uz';
  const diffSec = Math.max(0, Math.round((nowMs - d.getTime()) / 1000));
  if (diffSec < 60) {
    return safeLang === 'ru' ? 'только что' : safeLang === 'en' ? 'just now' : 'hozirgina';
  }
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) {
    return safeLang === 'ru' ? `${mins} мин. назад` : safeLang === 'en' ? `${mins}m ago` : `${mins} daqiqa oldin`;
  }
  const hours = Math.floor(mins / 60);
  if (hours < 24) {
    return safeLang === 'ru' ? `${hours} ч. назад` : safeLang === 'en' ? `${hours}h ago` : `${hours} soat oldin`;
  }
  const days = Math.floor(hours / 24);
  if (days < 7) {
    return safeLang === 'ru' ? `${days} дн. назад` : safeLang === 'en' ? `${days}d ago` : `${days} kun oldin`;
  }
  return formatDateDMY(d);
}
