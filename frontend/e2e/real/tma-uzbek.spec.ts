import { test, expect, type APIRequestContext } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** Real Django: Ona tili va adabiyot is reachable from Telegram Mini App navigation. */
const API = process.env.LMS_DJANGO_URL || 'http://127.0.0.1:8000';
const PASSWORD = 'E2e-Journey-2026!';
const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const EVIDENCE = path.join(REPO, 'docs/ux-evidence/next9-2-opus');
type Tokens = { access: string; refresh: string };

async function login(request: APIRequestContext, email: string): Promise<Tokens> {
  const r = await request.post(`${API}/api/auth/login/`, { data: { email, password: PASSWORD } });
  expect(r.status(), await r.text()).toBe(200);
  return (await r.json()).tokens;
}

test('Mini App home → Ona tili panel → National Certificate test opens in the Mini App flow', async ({ browser, request }) => {
  const teacher = await login(request, 'e2e-teacher@example.test');
  const headers = { Authorization: `Bearer ${teacher.access}` };
  const title = `MS mini ${Date.now()}`;
  const built = await (await request.post(`${API}/api/v1/teacher/studio/tests/`, {
    headers,
    data: {
      title, subject: 'uzbek', assessment_category: 'national_cert',
      blocks: [{ type: 'mcq', questions: [{ number: 1, text: 'Imlo savoli', options: ['a', 'b'], answer: 'A' }] }],
    },
  })).json();
  expect((await request.post(`${API}/api/v1/teacher/studio/tests/${built.test.id}/publish/`, { headers })).status()).toBe(200);
  // Assigned to the student's classroom: free for classroom members, no public quota.
  const groupId = execFileSync(process.env.E2E_PYTHON || 'python', ['manage.py', 'shell', '--no-imports', '-c',
    'from apps.accounts.models import User; from apps.courses.models import StudentGroup;'
    + `g=StudentGroup.objects.create(teacher=User.objects.get(email="e2e-teacher@example.test"), name="TMA ${Date.now()}", subject="uzbek");`
    + 'g.students.add(User.objects.get(email="e2e-student1@example.test")); print(g.pk)'],
  { cwd: REPO, env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' } }).toString().trim().split('\n').pop();
  const group = { id: Number(groupId) };
  const assigned = await request.post(`${API}/api/v1/teacher/studio/tests/${built.test.id}/assign/`, {
    headers, data: { group_id: group.id, due_at: new Date(Date.now() + 86_400_000).toISOString() },
  });
  expect(assigned.status(), await assigned.text()).toBe(201);
  const student = await login(request, 'e2e-student1@example.test');

  for (const theme of ['light', 'dark'] as const) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
    const page = await context.newPage();
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route('https://telegram.org/**', (route) => route.abort());
    await page.addInitScript(([a, r, th]) => {
      sessionStorage.setItem('lms_access', a);
      sessionStorage.setItem('lms_refresh', r);
      localStorage.setItem('lms_lang', 'uz');
      localStorage.setItem('theme_v2', th);
    }, [student.access, student.refresh, theme]);
    await page.goto('/tma');
    const entry = page.locator('.tma-uzbek-entry');
    await expect(entry).toBeVisible({ timeout: 20_000 });
    await entry.click();
    await expect(page.locator('.tma-uzbek__title')).toHaveText('Ona tili va adabiyot');
    await expect(page.locator('.tma-uzbek__section h3').first()).toBeVisible();
    const card = page.locator('.tma-uzbek__section .tma-card', { hasText: title });
    await expect(card).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    if (process.env.NEXT92_EVIDENCE === '1') {
      fs.mkdirSync(EVIDENCE, { recursive: true });
      await page.screenshot({ path: path.join(EVIDENCE, `tma-uzbek-${theme}-390.jpg`), type: 'jpeg', quality: 70 });
    }
    if (theme === 'light') {
      await card.click();
      await expect(page.getByRole('button', { name: /boshlash/i })).toBeVisible();
    }
    expect(errors).toEqual([]);
    await context.close();
  }
});
