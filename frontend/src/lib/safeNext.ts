/** Same-origin in-app path from a ?next= value, or null. Blocks //host and /\host. */
export function safeNext(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const value = raw.trim();
  if (!value.startsWith('/') || value.startsWith('//') || value.startsWith('/\\')) return null;
  if (/^\/(login|register)(\/|\?|$)/.test(value)) return null;
  return value;
}

/** /login?next=<current path> for a protected page the visitor opened. */
export function loginRedirectFor(pathname: string, search = '', hash = ''): string {
  const next = safeNext(`${pathname}${search}${hash}`);
  return next && next !== '/' ? `/login?next=${encodeURIComponent(next)}` : '/login';
}
