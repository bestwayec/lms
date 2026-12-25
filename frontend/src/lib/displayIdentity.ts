/**
 * Pure identity display helpers — hide internal synthetic Telegram emails
 * (e.g. `tg_5636907095@telegram.tma`, `tg_123_1@grandec.uz`) behind clean
 * localized labels without touching real user email addresses.
 */

const SYNTHETIC_TG_EMAIL_RE = /\btg_\d+(?:_\d+)?@(?:telegram\.tma|grandec\.uz)\b/gi;
const FULL_SYNTHETIC_TG_EMAIL_RE = /^tg_\d+(?:_\d+)?@(?:telegram\.tma|grandec\.uz)$/i;
const TEACHER_PROFILE_QUOTA_RE =
  /^TeacherProfile:\s*(.*?)\s*\(PRO:\s*(\d+),\s*PREMIUM:\s*(\d+)\)\s*$/i;

export function isSyntheticTelegramEmail(email: string | null | undefined): boolean {
  if (!email) return false;
  return FULL_SYNTHETIC_TG_EMAIL_RE.test(email.trim());
}

/** Return clean localized label for synthetic Telegram emails; preserve real emails. */
export function formatDisplayEmail(
  email: string | null | undefined,
  telegramLabel = 'Telegram',
  emptyFallback = '—',
): string {
  const trimmed = (email || '').trim();
  if (!trimmed) return emptyFallback;
  if (isSyntheticTelegramEmail(trimmed)) return telegramLabel;
  return trimmed;
}

/** Clean owner/display strings such as `"Ali (tg_5636907095@telegram.tma)"` or bare synthetic emails. */
export function formatOwnerLabel(
  label: string | null | undefined,
  telegramLabel = 'Telegram',
  emptyFallback = '—',
): string {
  const trimmed = (label || '').trim();
  if (!trimmed) return emptyFallback;
  if (isSyntheticTelegramEmail(trimmed)) return telegramLabel;
  return trimmed
    .replace(/\s*<tg_\d+(?:_\d+)?@(?:telegram\.tma|grandec\.uz)>/gi, ` (${telegramLabel})`)
    .replace(SYNTHETIC_TG_EMAIL_RE, telegramLabel);
}

/**
 * Format dependency sample labels cleanly so raw `TeacherProfile: Name (PRO: 9999, PREMIUM: 0)`
 * clearly displays quota balance wording instead of looking like 9999 database records.
 */
export function formatDependencySampleLabel(
  label: string | null | undefined,
  telegramLabel = 'Telegram',
  quotaFormatter?: (name: string, pro: string, premium: string) => string,
): string {
  const clean = formatOwnerLabel(label, telegramLabel, '');
  const m = TEACHER_PROFILE_QUOTA_RE.exec(clean);
  if (m) {
    const [, rawName, pro, premium] = m;
    const name = rawName.trim() || '—';
    if (quotaFormatter) return quotaFormatter(name, pro, premium);
    return `${name} (PRO: ${pro}, PREMIUM: ${premium})`;
  }
  return clean;
}
