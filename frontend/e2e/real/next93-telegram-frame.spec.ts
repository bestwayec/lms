import { createHmac, randomUUID } from 'node:crypto';
import { test, expect, chromium, type BrowserContext, type Page } from '@playwright/test';

const app = process.env.LMS_TMA_FRAME_URL;
const fixtureKey = process.env.LMS_TMA_TEST_KEY;
const sdkFile = process.env.LMS_TMA_SDK_FILE;
test.setTimeout(45_000);
const trusted = 'https://web.telegram.org';
const untrusted = 'https://untrusted.example.test';

// Serve synthetic parent documents locally. The iframe navigates to the actual
// local Nginx TLS vhost, which serves the production build and proxies Django.
test.skip(!app || !fixtureKey, 'Requires isolated Nginx/Django and a synthetic signing key');

function launchData(id: number) {
  const fields = new URLSearchParams({
    auth_date: String(Math.floor(Date.now() / 1000)),
    query_id: randomUUID(),
    user: JSON.stringify({ id, first_name: 'Frame Fixture', language_code: 'en' }),
  });
  const check = [...fields].sort(([a], [b]) => a.localeCompare(b)).map(([key, value]) => `${key}=${value}`).join('\n');
  const key = createHmac('sha256', 'WebAppData').update(fixtureKey!).digest();
  fields.set('hash', createHmac('sha256', key).update(check).digest('hex'));
  return fields.toString();
}

async function parent(page: Page, context: BrowserContext, origin: string, target: string) {
  await context.route(`${origin}/**`, (route) => route.fulfill({
    contentType: 'text/html',
    body: `<title>Telegram framing fixture</title><iframe title="Grandec" src="${target.replaceAll('&', '&amp;')}"></iframe>
      <script>
        window.readyEvents = 0;
        addEventListener('message', (event) => {
          if (event.origin !== ${JSON.stringify(new URL(app!).origin)}) return;
          try { if (JSON.parse(event.data).eventType === 'web_app_ready') window.readyEvents++; } catch {}
        });
      </script>`,
  }));
  await page.goto(`${origin}/fixture`);
  return page.frameLocator('iframe');
}

async function withBrowser(run: (page: Page, context: BrowserContext) => Promise<void>) {
  const host = new URL(app!).hostname;
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    // The synthetic public parent intentionally embeds a loopback test service.
    args: ['--no-proxy-server', '--disable-features=LocalNetworkAccessChecks', `--host-resolver-rules=MAP ${host} 127.0.0.1`],
  });
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' });
  if (sdkFile) {
    await context.route('https://telegram.org/js/telegram-web-app.js*', (route) =>
      route.fulfill({ path: sdkFile, contentType: 'application/javascript' }));
  }
  try {
    await run(await context.newPage(), context);
  } finally {
    await browser.close();
  }
}

test('trusted Telegram Web loads the site, runs the actual SDK and signs into Django', async () => {
  await withBrowser(async (page, context) => {
    const signed = launchData(Date.now());
    const hash = new URLSearchParams({
      tgWebAppData: signed, tgWebAppVersion: '8.0', tgWebAppPlatform: 'weba',
      tgWebAppThemeParams: JSON.stringify({ bg_color: '#ffffff' }),
    });
    const auth = page.waitForResponse((event) => event.url().endsWith('/tma/api/auth/') && event.request().method() === 'POST');
    const frame = await parent(page, context, trusted, `${app}/tma/?tab=classroom#${hash}`);
    expect((await auth).status()).toBe(200);
    await expect(frame.locator('.tma-nav button[aria-current="page"]')).toContainText(/class|sinf|kurs|класс/i);
    await expect.poll(() => page.evaluate(() => (window as unknown as { readyEvents: number }).readyEvents)).toBeGreaterThan(0);

    const replay = await page.locator('iframe').contentFrame().locator('body').evaluate(async (initData) => {
      const result = await fetch('/tma/api/auth/', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ init_data: initData }),
      });
      return { status: result.status, hasTokens: Boolean((await result.json()).tokens) };
    }, signed);
    expect(replay).toEqual({ status: 401, hasTokens: false });

    const restoredFrame = page.frames().find((item) => item.url().startsWith(`${app}/tma/`));
    await restoredFrame?.evaluate(() => location.reload());
    await expect(frame.locator('.tma-nav')).toBeVisible();
  });
});

test('Telegram and unrelated parents cannot embed protected routes; unrelated parent cannot embed TMA', async () => {
  await withBrowser(async (page, context) => {
    for (const [origin, route] of [[untrusted, '/tma'], [untrusted, '/panel/users'], [trusted, '/login']]) {
      const refused = page.waitForEvent('console', { predicate: (event) => /frame-ancestors|X-Frame-Options/i.test(event.text()) });
      await parent(page, context, origin, `${app}${route}`);
      await refused;
      expect(page.frames().some((frame) => frame.url() === `${app}${route}`)).toBe(false);
    }
  });
});

test('normal browser reaches both entry paths and sees a safe sign-in', async () => {
  await withBrowser(async (page) => {
    for (const path of ['/tma', '/tma/']) {
      const response = await page.goto(`${app}${path}`);
      expect(response?.status()).toBe(200);
      const headers = response?.headers();
      expect(headers?.['x-frame-options']).toBeUndefined();
      expect(headers?.['content-security-policy']).toContain('frame-ancestors https://web.telegram.org');
      expect(headers?.['cache-control']).toBe('no-store');
      await expect(page.locator('.tma-auth a[href="/login"]')).toBeVisible();
    }
  });
});
