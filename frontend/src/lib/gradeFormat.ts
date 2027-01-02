/**
 * Localizes raw canonical BMB / Rasch grade codes (specifically "Fail")
 * so UI never renders raw English "Fail" to Uzbek/Russian/English learners.
 */
export function formatGradeLabel(
  grade: string | null | undefined,
  t: (key: string, fallback?: string) => string,
): string {
  const clean = (grade || '').trim();
  if (!clean) return '';
  const lower = clean.toLowerCase();
  if (lower === 'fail' || lower === 'failed' || lower === 'no_cert') {
    return t('grade_not_passed', "O‘tilmadi");
  }
  return clean;
}
