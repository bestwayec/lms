import { test, expect, type APIRequestContext } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Real Django: the NEXT 9.2 continuation screens at all eight target widths in both
 * themes. Asserts no document-level horizontal overflow and no page errors.
 * NEXT92_EVIDENCE=1 saves 390 and 1366 px captures.
 */
const API = process.env.LMS_DJANGO_URL || 'http://127.0.0.1:8000';
const PASSWORD = 'E2e-Journey-2026!';
const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const EVIDENCE = path.join(REPO, 'docs/ux-evidence/next9-2-opus');
const WIDTHS = [320, 360, 390, 430, 768, 1024, 1366, 1920];
type Tokens = { access: string; refresh: string };

function djangoShell(code: string): string {
  return execFileSync(process.env.E2E_PYTHON || 'python', ['manage.py', 'shell', '--no-imports', '-c', code], {
    cwd: REPO, env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' },
  }).toString().trim();
}

async function login(request: APIRequestContext, email: string): Promise<Tokens> {
  const r = await request.post(`${API}/api/auth/login/`, { data: { email, password: PASSWORD } });
  expect(r.status(), await r.text()).toBe(200);
  return (await r.json()).tokens;
}

test.describe.configure({ mode: 'serial' });

test('continuation screens fit every target width in both themes', async ({ browser, request }) => {
  test.setTimeout(600_000);
  djangoShell('from apps.accounts.models import User; u=User.objects.get(email="e2e-platform-admin@example.test");'
    + `u.set_password("${PASSWORD}"); u.save()`);
  const admin = await login(request, 'e2e-platform-admin@example.test');
  const teacher = await login(request, 'e2e-teacher@example.test');
  const student = await login(request, 'e2e-student1@example.test');
  const groups = await (await request.get(`${API}/api/v1/classroom/teacher/overview/`, { headers: { Authorization: `Bearer ${teacher.access}` } })).json();
  const groupId = (groups.groups ?? groups.results ?? [])[0]?.id;
  const built = await (await request.post(`${API}/api/v1/teacher/studio/tests/`, {
    headers: { Authorization: `Bearer ${teacher.access}` },
    data: { title: `Sweep ${Date.now()}`, subject: 'uzbek', blocks: [{ type: 'mcq', questions: [{ number: 1, text: 'Savol', options: ['a', 'b'], answer: 'A' }] }] },
  })).json();

  const screens: { name: string; path: string; tokens: Tokens; ready: string }[] = [
    { name: 'resource-center', path: '/panel/resources', tokens: admin, ready: '.rc-types' },
    { name: 'uzbek-center', path: '/uzbek', tokens: student, ready: '.uzc-track' },
    { name: 'teacher-report', path: `/teacher/studio/${built.test.id}/results`, tokens: teacher, ready: '.exr-section' },
  ];
  if (groupId) screens.push({ name: 'classroom', path: `/groups/manage/${groupId}`, tokens: teacher, ready: 'main' });
  screens.push({ name: 'mini-app-home', path: '/tma', tokens: student, ready: '.tma-uzbek-entry' });
  screens.push({ name: 'learning', path: '/learning', tokens: student, ready: 'main h1' });

  const failures: string[] = [];
  for (const screen of screens) {
    for (const theme of ['light', 'dark'] as const) {
      for (const width of WIDTHS) {
        const context = await browser.newContext({ viewport: { width, height: 900 } });
        const page = await context.newPage();
        const errors: string[] = [];
        page.on('pageerror', (e) => errors.push(e.message));
        await page.addInitScript(([a, r, th]) => {
          sessionStorage.setItem('lms_access', a);
          sessionStorage.setItem('lms_refresh', r);
          localStorage.setItem('lms_lang', 'uz');
          localStorage.setItem('theme_v2', th);
        }, [screen.tokens.access, screen.tokens.refresh, theme]);
        await page.route('https://telegram.org/**', (route) => route.abort());
        await page.goto(screen.path);
        await page.locator(screen.ready).first().waitFor({ timeout: 20_000 });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 1) failures.push(`${screen.name} ${theme} ${width}: overflow ${overflow}px`);
        if (errors.length) failures.push(`${screen.name} ${theme} ${width}: ${errors.join('; ')}`);
        if (process.env.NEXT92_EVIDENCE === '1' && (width === 390 || width === 1366) && screen.name !== 'resource-center' && screen.name !== 'uzbek-center') {
          fs.mkdirSync(EVIDENCE, { recursive: true });
          await page.screenshot({ path: path.join(EVIDENCE, `${screen.name}-${theme}-${width}.jpg`), type: 'jpeg', quality: 70 });
        }
        await context.close();
      }
    }
  }
  expect(failures).toEqual([]);
});
