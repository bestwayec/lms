import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * NEXT 9.2 continuation, real Django (no mocks):
 *  - superadmin deletes a fixture group through the Resource Center review dialog;
 *  - a student opens the Ona tili va adabiyot center in light and dark themes.
 * Screenshots go to docs/ux-evidence/next9-2-opus when NEXT92_EVIDENCE=1.
 */
const API = process.env.LMS_DJANGO_URL || 'http://127.0.0.1:8000';
const PASSWORD = 'E2e-Journey-2026!';
const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const EVIDENCE = path.join(REPO, 'docs/ux-evidence/next9-2-opus');
type Tokens = { access: string; refresh: string };

function djangoShell(code: string): string {
  const py = process.env.E2E_PYTHON || 'python';
  return execFileSync(py, ['manage.py', 'shell', '--no-imports', '-c', code], {
    cwd: REPO,
    env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' },
  }).toString().trim();
}

async function login(request: APIRequestContext, email: string): Promise<Tokens> {
  const r = await request.post(`${API}/api/auth/login/`, { data: { email, password: PASSWORD } });
  expect(r.status(), await r.text()).toBe(200);
  return (await r.json()).tokens;
}

async function asUser(page: Page, tokens: Tokens, theme: 'light' | 'dark') {
  await page.addInitScript(([a, r, th]) => {
    sessionStorage.setItem('lms_access', a);
    sessionStorage.setItem('lms_refresh', r);
    localStorage.setItem('lms_lang', 'uz');
    localStorage.setItem('theme_v2', th);
  }, [tokens.access, tokens.refresh, theme]);
}

async function evidence(page: Page, name: string) {
  if (process.env.NEXT92_EVIDENCE !== '1') return;
  fs.mkdirSync(EVIDENCE, { recursive: true });
  await page.screenshot({ path: path.join(EVIDENCE, `${name}.jpg`), type: 'jpeg', quality: 70 });
}

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

test.describe.configure({ mode: 'serial' });

for (const vp of [{ w: 1366, h: 900, theme: 'light' as const }, { w: 390, h: 844, theme: 'dark' as const }]) {
  test(`superadmin deletes an eligible fixture group after the dependency review (${vp.w}, ${vp.theme})`, async ({ browser, request }) => {
    const name = `RC fixture ${vp.w} ${Date.now()}`;
    const groupId = djangoShell(
      'from apps.courses.models import StudentGroup; from apps.accounts.models import User;'
      + `t=User.objects.get(email="e2e-teacher@example.test"); g=StudentGroup.objects.create(teacher=t, name="${name}");`
      + 'g.students.add(User.objects.get(email="e2e-student2@example.test")); print(g.pk)',
    );
    // The journey seed creates the platform admin without a password (disposable E2E database only).
    djangoShell('from apps.accounts.models import User; u=User.objects.get(email="e2e-platform-admin@example.test");'
      + `u.set_password("${PASSWORD}"); u.is_verified=True; u.save()`);
    const tokens = await login(request, 'e2e-platform-admin@example.test');
    const context = await browser.newContext({ viewport: { width: vp.w, height: vp.h } });
    const page = await context.newPage();
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await asUser(page, tokens, vp.theme);

    await page.goto('/panel/resources');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await page.getByRole('searchbox').fill(name);
    const row = page.locator('tr', { hasText: name });
    await expect(row).toBeVisible();
    await noHorizontalOverflow(page);
    await evidence(page, `resource-center-${vp.theme}-${vp.w}`);

    await row.locator('.g-dropdown, [aria-haspopup], button, span.pt-more').last().click();
    await page.getByRole('menuitem').filter({ hasText: /o'chirish|deletion/i }).first().click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByText(`DELETE groups ${groupId}`)).toBeVisible();
    await expect(dialog.locator('.rc-dep').first()).toBeVisible();
    await evidence(page, `resource-center-review-${vp.theme}-${vp.w}`);

    await dialog.locator('#rc-delete-reason').fill('Removing synthetic browser fixture');
    await dialog.locator('#rc-delete-confirm').fill(`DELETE groups ${groupId}`);
    await dialog.locator('#rc-delete-password').fill(PASSWORD);
    await dialog.locator('button[type="submit"]').click();
    await expect(dialog).toBeHidden();
    await expect(page.locator('tr', { hasText: name })).toHaveCount(0);

    expect(djangoShell(`from apps.courses.models import StudentGroup; print(StudentGroup.objects.filter(pk=${groupId}).exists())`)).toBe('False');
    expect(djangoShell('from apps.accounts.models import User; print(User.objects.filter(email="e2e-student2@example.test").exists())')).toBe('True');
    expect(djangoShell(`from apps.accounts.models import AdministrativeAuditEvent as A; print(A.objects.filter(action="resource.permanent_delete", subject_id=${groupId}).count())`)).toBe('1');
    expect(errors).toEqual([]);
    await context.close();
  });
}

for (const vp of [{ w: 390, h: 844 }, { w: 1366, h: 900 }]) {
  for (const theme of ['light', 'dark'] as const) {
    test(`student opens the Ona tili center (${vp.w}, ${theme})`, async ({ browser, request }) => {
      const tokens = await login(request, 'e2e-student1@example.test');
      const context = await browser.newContext({ viewport: { width: vp.w, height: vp.h } });
      const page = await context.newPage();
      const errors: string[] = [];
      page.on('pageerror', (e) => errors.push(e.message));
      await asUser(page, tokens, theme);
      await page.goto('/uzbek');
      await expect(page.getByRole('heading', { level: 1 })).toContainText(/Ona tili/i);
      await expect(page.locator('.uzc-track')).toHaveCount(4);
      await noHorizontalOverflow(page);
      await evidence(page, `uzbek-center-${theme}-${vp.w}`);
      expect(errors).toEqual([]);
      await context.close();
    });
  }
}
