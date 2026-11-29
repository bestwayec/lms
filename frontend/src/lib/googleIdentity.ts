/**
 * Loads Google Identity Services only when Google sign-in is configured and
 * about to be used. It used to be a blocking-priority <script> in index.html
 * (~270 KB on every page, including the Telegram Mini App).
 */
let pending: Promise<void> | null = null;

export function loadGoogleIdentity(): Promise<void> {
  if (typeof window === 'undefined') return Promise.resolve();
  if ((window as unknown as { google?: { accounts?: unknown } }).google?.accounts) return Promise.resolve();
  if (pending) return pending;
  pending = new Promise<void>((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      pending = null;
      reject(new Error('gsi_load_failed'));
    };
    document.head.appendChild(script);
  });
  return pending;
}
