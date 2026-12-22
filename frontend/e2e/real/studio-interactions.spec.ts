import { test, expect, type APIRequestContext } from '@playwright/test';

/**
 * Real Django + React (no mocks): Smart Builder editing interactions.
 * Keyboard reordering, drag-and-drop, bulk points and duplication, Question Bank
 * insertion, then a save that the API reads back.
 */
const API = process.env.LMS_DJANGO_URL || 'http://127.0.0.1:8000';
const PASSWORD = 'E2e-Journey-2026!';
type Tokens = { access: string; refresh: string };

async function login(request: APIRequestContext, email: string): Promise<Tokens> {
  const r = await request.post(`${API}/api/auth/login/`, { data: { email, password: PASSWORD } });
  expect(r.status(), await r.text()).toBe(200);
  return (await r.json()).tokens;
}

const mcq = (n: number, text: string, answer = 'A') => ({ number: n, text, options: ['bir', 'ikki', 'uch'], answer });

test('Smart Builder: keyboard and drag reordering, bulk edit and Question Bank survive save', async ({ browser, request }) => {
  const tokens = await login(request, 'e2e-teacher@example.test');
  const headers = { Authorization: `Bearer ${tokens.access}` };
  const stamp = Date.now();
  // A published source test feeds the Question Bank.
  const source = await (await request.post(`${API}/api/v1/teacher/studio/tests/`, {
    headers, data: { title: `Bank manbasi ${stamp}`, subject: 'uzbek', blocks: [{ type: 'mcq', questions: [mcq(1, `Bankdagi savol ${stamp}`, 'B')] }] },
  })).json();
  expect((await request.post(`${API}/api/v1/teacher/studio/tests/${source.test.id}/publish/`, { headers })).status()).toBe(200);
  const target = await (await request.post(`${API}/api/v1/teacher/studio/tests/`, {
    headers, data: { title: `Tartib ${stamp}`, subject: 'uzbek', blocks: [{ type: 'mcq', questions: [mcq(1, 'Alfa'), mcq(2, 'Beta'), mcq(3, 'Gamma')] }] },
  })).json();

  const context = await browser.newContext({ viewport: { width: 1366, height: 900 } });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(([a, r]) => {
    sessionStorage.setItem('lms_access', a);
    sessionStorage.setItem('lms_refresh', r);
    localStorage.setItem('lms_lang', 'uz');
  }, [tokens.access, tokens.refresh]);
  await page.goto(`/teacher/studio/${target.test.id}/edit`);

  const texts = () => page.locator('.studio-block').first().locator('textarea.studio-q__text').evaluateAll((els) => els.map((e) => (e as HTMLTextAreaElement).value));
  await expect.poll(texts).toEqual(['Alfa', 'Beta', 'Gamma']);

  // Keyboard: move the first question down.
  const grips = page.locator('.studio-block').first().locator('.studio-q__grip');
  await grips.nth(0).focus();
  await page.keyboard.press('ArrowDown');
  await expect.poll(texts).toEqual(['Beta', 'Alfa', 'Gamma']);
  await expect(grips.nth(1)).toBeFocused();

  // Drag and drop: drag the last question onto the first.
  const dataTransfer = await page.evaluateHandle(() => new DataTransfer());
  const rows = page.locator('.studio-block').first().locator('li.studio-q');
  await grips.nth(2).dispatchEvent('dragstart', { dataTransfer });
  await rows.nth(0).dispatchEvent('dragover', { dataTransfer });
  await rows.nth(0).dispatchEvent('drop', { dataTransfer });
  await grips.nth(2).dispatchEvent('dragend', { dataTransfer });
  await expect.poll(texts).toEqual(['Gamma', 'Beta', 'Alfa']);

  // Bulk: select two questions, set 5 points, duplicate them.
  const block = page.locator('.studio-block').first();
  await block.locator('.studio-q__select').nth(0).check();
  await block.locator('.studio-q__select').nth(1).check();
  const toolbar = page.getByRole('toolbar', { name: 'Tanlangan savollar bilan amallar' });
  await toolbar.locator('input[type=number]').fill('5');
  await toolbar.getByRole('button', { name: 'Ballni qo‘llash' }).click();
  await expect(toolbar).toBeHidden(); // each bulk action clears the selection
  await block.locator('.studio-q__select').nth(0).check();
  await block.locator('.studio-q__select').nth(1).check();
  await toolbar.getByRole('button', { name: 'Nusxalash' }).click();
  await expect.poll(async () => (await texts()).length).toBe(5);

  // Question Bank: insert the published question.
  await page.getByRole('button', { name: 'Savollar banki' }).first().click();
  const bank = page.getByRole('dialog');
  await bank.getByRole('searchbox').fill(`Bankdagi savol ${stamp}`);
  await bank.locator('.studio-bank input[type=checkbox]').first().check();
  await bank.getByRole('button', { name: /ta savolni qo‘shish/ }).click();
  await expect(page.locator('textarea.studio-q__text').filter({ hasText: `Bankdagi savol ${stamp}` })).toHaveCount(1);

  const saved = page.waitForResponse((r) => r.url().includes(`/teacher/studio/tests/${target.test.id}/`) && r.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Qoralamani saqlash' }).click();
  expect((await saved).status()).toBe(200);

  const detail = await (await request.get(`${API}/api/v1/teacher/studio/tests/${target.test.id}/`, { headers })).json();
  const all = detail.blocks.flatMap((b: { questions: { text: string; points: number; answer: string }[] }) => b.questions);
  expect(all.slice(0, 3).map((q: { text: string }) => q.text)).toEqual(['Gamma', 'Beta', 'Alfa']);
  expect(all.filter((q: { points: number }) => q.points === 5)).toHaveLength(4);
  const banked = all.find((q: { text: string }) => q.text === `Bankdagi savol ${stamp}`);
  expect(banked?.answer).toBe('B');
  expect(errors).toEqual([]);
  await context.close();
});
