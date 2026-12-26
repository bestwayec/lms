/**
 * Pure URL & share helpers for Teacher classroom handoff (PIN Live & Groups).
 * Zero external QR image APIs — all URLs point to grandec.uz or t.me/share/url.
 */

export const DEFAULT_PUBLIC_ORIGIN = 'https://grandec.uz';

export function resolvePublicOrigin(): string {
  if (typeof window !== 'undefined' && window.location?.origin) {
    const origin = window.location.origin;
    if (/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(origin)) {
      return DEFAULT_PUBLIC_ORIGIN;
    }
    return origin.replace(/\/$/, '');
  }
  return DEFAULT_PUBLIC_ORIGIN;
}

export function buildLiveJoinUrl(pin: string, origin = DEFAULT_PUBLIC_ORIGIN): string {
  const cleanPin = pin.replace(/\D/g, '').slice(0, 12);
  return `${origin.replace(/\/$/, '')}/live?pin=${encodeURIComponent(cleanPin)}`;
}

export function buildGroupInviteUrl(
  codeOrToken: string | number,
  origin = DEFAULT_PUBLIC_ORIGIN,
): string {
  const clean = String(codeOrToken ?? '').trim();
  return `${origin.replace(/\/$/, '')}/join/${encodeURIComponent(clean)}`;
}

export function buildTelegramShareUrl(url: string, text: string): string {
  return `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
}
