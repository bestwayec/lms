import { test, expect, type Page } from '@playwright/test';

const initialUser = { id: 42, email: 'student@example.test', first_name: 'Student', full_name: 'Student Test', role: 'student', active_subject: 'english', onboarding_completed: true, exam_target: 'ielts', target_exam: 'ielts', target_grade: 'Band 7.0', daily_goal_minutes: 30, reminder_slot: 'evening', plan: 'FREE' };
const emptyDashboard = { subject: 'english', tier: 'free', resume: null, recent: [], weak_parts: [], recommended_practice: [], goal: null, daily_goal: { goal_minutes: 30, completed_minutes: 0, goal_questions: 30, completed_questions: 0, target_exam: 'ielts', target_grade: 'Band 7.0' }, indicators: { tests_taken: 0, average_percentage: null, best_percentage: null, best_grade: null, best_sections: {}, best_overall: null, essays: { count: 0, recent: [] }, streak: 0 } };

async function mockApp(page: Page, options: { role?: string; onboarded?: boolean; dashboardFailure?: boolean } = {}) {
  let user = { ...initialUser, role: options.role || 'student', onboarding_completed: options.onboarded ?? true };
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.stack || e.message));
  await page.addInitScript(() => { localStorage.setItem('lms_lang', 'uz'); sessionStorage.setItem('lms_access', 'local-test'); });
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/school/teacher/')) return route.fulfill({ json: { groups: [], student_count: 0, published_tests: 0, active_topics: 0, recent_results: [] } });
    if (path.endsWith('/school/analytics/')) return route.fulfill({ json: { labels: [], attempts: [], avg_percentage: [], totals: { attempts: 0, passed: 0 } } });
    if (path.endsWith('/school/essay-leaderboard/')) return route.fulfill({ json: { podium: [], results: [], total_essays: 0, total_students: 0 } });
    if (path.endsWith('/referrals/my-code/')) return route.fulfill({ json: { referral_code: 'LOCAL', referral_link: 'https://grandec.uz/r/LOCAL', referred_count: 0 } });
    if (path === '/api/auth/me/') return route.fulfill({ json: user });
    if (path === '/api/auth/onboarding/') {
      user = { ...user, ...route.request().postDataJSON(), onboarding_completed: true };
      return route.fulfill({ json: { onboarding_completed: true, user } });
    }
    if (path === '/api/v1/dashboard/') return route.fulfill(options.dashboardFailure ? { status: 503, json: { detail: 'Unavailable' } } : { json: emptyDashboard });
    if (path.endsWith('/gamification/streak/')) return route.fulfill({ json: { current_streak: 0, week_days: Array.from({ length: 7 }, (_, i) => ({ day: String(i), date: '2026-11-12', is_active: false })) } });
    if (path.endsWith('/billing/entitlement/')) return route.fulfill({ json: { tier: 'free', is_admin: false, is_unlimited: false, limits: {} } });
    return route.fulfill({ json: { results: [], count: 0, enabled: false } });
  });
  return errors;
}

for (const path of ['/tests', '/essays', '/pricing']) {
  test(`anonymous direct and client navigation: ${path}`, async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.stack || e.message));
    // Guest route tests must work in CI without a running Django server.
    await page.route('**/api/**', (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith('/session/status/')) return route.fulfill({ json: { authenticated: false, user: null, tokens: null } });
      return route.fulfill({ json: { results: [], count: 0, my_plan_id: null, enabled: false } });
    });
    // Public /pricing stays put; protected pages send the guest to /login and
    // keep the requested page in ?next= so login returns there.
    const expectGuestLanding = async () => {
      if (path === '/pricing') {
        await expect(page).toHaveURL(/\/pricing$/);
        return;
      }
      await expect.poll(() => new URL(page.url()).pathname).toBe('/login');
      expect(new URL(page.url()).searchParams.get('next')).toBe(path);
    };
    await page.goto('/');
    await page.locator(`a[href="${path}"]`).first().click();
    await expectGuestLanding();
    await page.goto(path);
    await expectGuestLanding();
    await expect(page.locator('.error-boundary')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test('landing navigation opens and closes by keyboard at 320px', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.addInitScript(() => localStorage.setItem('lms_lang', 'en'));
  await page.route('**/api/**', (route) => route.fulfill({ json: { authenticated: false, user: null, results: [] } }));
  await page.goto('/');
  const menu = page.locator('.lp2-menu');
  const trigger = menu.locator('summary');
  await expect(trigger).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.locator('.skip-link')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();

  await trigger.focus();
  await page.keyboard.press('Enter');
  await expect(menu).toHaveAttribute('open', '');
  await page.keyboard.press('Escape');
  await expect(menu).not.toHaveAttribute('open', '');
  await expect(trigger).toBeFocused();
  await trigger.click();
  const language = menu.getByRole('button', { name: 'Language' });
  await language.click();
  const english = menu.getByRole('option', { name: 'English' });
  await expect(english).toBeVisible();
  const option = await english.evaluate((element) => {
    const { left, right, height } = element.getBoundingClientRect();
    return { left, right, height };
  });
  expect(option.left).toBeGreaterThanOrEqual(0);
  expect(option.right).toBeLessThanOrEqual(320);
  expect(option.height).toBeGreaterThanOrEqual(44);
  await english.click();
  await menu.locator('a[href="#pricing"]').click();
  await expect(page).toHaveURL(/#pricing$/);
  await expect(menu).not.toHaveAttribute('open', '');
  expect(await page.locator('.lp2-nav').evaluate((nav) => nav.scrollWidth - nav.clientWidth)).toBe(0);
  await expect(page.locator('.lp2-subject')).toHaveCount(5);
});

test('landing product previews show localized headings', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 850 });
  await page.route('**/api/**', (route) => route.fulfill({ json: { authenticated: false, user: null, results: [] } }));
  await page.goto('/');
  for (const [locale, heading] of [
    ['EN', 'Inside GRANDEC'],
    ['UZ', 'GRANDEC qanday ishlaydi'],
    ['RU', 'Как работает GRANDEC'],
  ]) {
    const language = page.getByRole('group', { name: 'Language' }).getByRole('button', { name: locale, exact: true });
    await language.click();
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
  }
});

test('the public hero renders both real product images without loading the Telegram SDK', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 850 });
  await page.addInitScript(() => localStorage.setItem('lms_lang', 'en'));
  await page.route('**/api/**', (route) => route.fulfill({ json: { authenticated: false, user: null, results: [] } }));
  const sdkRequests: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/telegram-web-app.js')) sdkRequests.push(request.url());
  });
  await page.goto('/');
  const preview = page.locator('.lp2-hero__product');
  await expect(preview.getByRole('img', { name: 'GRANDEC exam screen with a sample practice question' })).toBeVisible();
  await expect(preview.getByRole('img', { name: 'Home screen of the GRANDEC Telegram Mini App' })).toBeVisible();
  expect(await preview.locator('img').evaluateAll((images) => images.every((image) => (
    image instanceof HTMLImageElement && image.complete && image.naturalWidth > 0
  )))).toBe(true);
  expect(sdkRequests).toEqual([]);
});

test('a Telegram launch loads the bridge once across app and Mini App boot', async ({ page }) => {
  await page.route('**/api/**', (route) => route.fulfill({ json: { authenticated: false, user: null, results: [] } }));
  let requests = 0;
  await page.route('https://telegram.org/js/telegram-web-app.js', (route) => {
    requests += 1;
    return route.fulfill({
      contentType: 'application/javascript',
      body: 'window.Telegram = { WebApp: { initData: "", colorScheme: "light", ready() {}, expand() {} } };',
    });
  });
  await page.goto('/tma#tgWebAppVersion=8.0&tgWebAppPlatform=android');
  await expect(page.locator('.tma-auth-card')).toBeVisible();
  expect(requests).toBe(1);
});

test('onboarding rejection preserves selections, retry saves once and survives refresh', async ({ page }) => {
  const errors = await mockApp(page, { onboarded: false });
  await page.goto('/onboarding');
  await page.getByRole('button', { name: /IELTS Academic/ }).click();
  await page.getByRole('button', { name: 'Davom etish →' }).click();
  await page.getByRole('button', { name: 'Davom etish →' }).click();
  let count = 0;
  await page.route('**/api/auth/onboarding/', async (route) => { count++; return route.fulfill({ status: 400, json: { detail: 'Rejected' } }); });
  await page.getByRole('button', { name: /Tayyor! LMS/ }).click();
  await expect(page.getByRole('alert')).toContainText('Reja saqlanmadi');
  await expect(page).toHaveURL(/onboarding/);
  expect(await page.evaluate(() => localStorage.getItem('grandec_onboarding_done'))).toBeNull();
  await page.unroute('**/api/auth/onboarding/');
  // Reinstall the successful canonical response; route order is newest first.
  const saved = { ...initialUser, onboarding_completed: true };
  await page.route('**/api/auth/onboarding/', async (route) => { count++; await new Promise((r) => setTimeout(r, 200)); return route.fulfill({ json: { onboarding_completed: true, user: saved } }); });
  await page.getByRole('button', { name: 'Qayta urinish' }).dblclick();
  await expect(page).toHaveURL(/dashboard/);
  expect(count).toBe(2);
  await page.route('**/api/auth/me/', (route) => route.fulfill({ json: saved }));
  await page.reload();
  await expect(page.getByRole('dialog', { name: /Smart Onboarding/ })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('timeout does not complete onboarding and allows retry', async ({ page }) => {
  await mockApp(page, { onboarded: false });
  await page.addInitScript(() => { AbortSignal.timeout = () => AbortSignal.abort(new DOMException('Timeout', 'TimeoutError')); });
  await page.goto('/onboarding');
  await page.getByRole('button', { name: /O‘tkazib yuborish/ }).click();
  await expect(page.getByRole('alert')).toContainText('Reja saqlanmadi');
  await expect(page).toHaveURL(/onboarding/);
  await expect(page.getByRole('button', { name: /O‘tkazib yuborish/ })).toBeEnabled();
});

test('empty dashboard uses no invented scores or active days', async ({ page }) => {
  const errors = await mockApp(page);
  await page.goto('/dashboard');
  await expect(page.locator('.shome-target')).toBeVisible();
  await expect(page.locator('.shome-level').first().locator('.shome-level__value')).toHaveText('—');
  await expect(page.locator('.shome-level').first().locator('.shome-level__note')).toHaveCount(0);
  await expect(page.locator('.shome-chip--streak')).toHaveCount(0);
  await expect(page.getByRole('link', { name: /Imtihonni boshlash/i }).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test('dashboard API failure is retryable, with no performance cards', async ({ page }) => {
  await mockApp(page, { dashboardFailure: true });
  await page.goto('/dashboard');
  await expect(page.locator('.shome-target')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Qayta/ }).first()).toBeVisible();
});

test('center admin enters scoped enterprise UI and cannot enter global panel', async ({ page }) => {
  await mockApp(page, { role: 'center_admin' });
  await page.goto('/dashboard');
  await expect(page).toHaveURL(/enterprise/);
  await page.goto('/panel');
  await expect(page).toHaveURL(/enterprise/);
});

for (const theme of ['light', 'dark']) {
  test(`dashboard responsive layouts and goal editor (${theme})`, async ({ page }, testInfo) => {
    const errors = await mockApp(page);
    await page.addInitScript((value) => localStorage.setItem('theme_v2', value), theme);
    await page.goto('/dashboard');
    await expect(page.locator('.shome-target')).toBeVisible();
    for (const width of [320, 375, 390, 768, 1024, 1440, 1920]) {
      await page.setViewportSize({ width, height: 1000 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `overflow at ${width}`).toBeTruthy();
      const actionsFit = await page.locator('.shome-target').evaluate((card) => {
        const cardRect = card.getBoundingClientRect();
        const actions = Array.from(card.querySelectorAll<HTMLElement>('.shome-target__actions a, .shome-target__actions button'));
        return actions.length > 0 && actions.every((el) => el.getBoundingClientRect().right <= cardRect.right + 1);
      });
      expect(actionsFit, `target actions clipped at ${width}`).toBeTruthy();
      if ([375, 1440].includes(width)) await page.screenshot({ path: testInfo.outputPath(`dashboard-${theme}-${width}.png`), fullPage: true });
    }
    await page.screenshot({ path: testInfo.outputPath(`dashboard-${theme}.png`), fullPage: true });
    await page.getByRole('button', { name: /Kunlik reja/i }).first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByRole('combobox', { name: 'Eslatma vaqti' })).toBeVisible();
    await expect(page).toHaveURL(/dashboard/);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test('legacy local completion flags cannot hide a server-required onboarding flow', async ({ page }) => {
  await mockApp(page, { onboarded: false });
  await page.addInitScript(() => localStorage.setItem('grandec_onboarding_done', 'true'));
  await page.goto('/dashboard');
  await expect(page.getByRole('dialog', { name: /Smart Onboarding/ })).toBeVisible();
});

test('goal edit rejection stays open, retry persists one plan without introduction', async ({ page }) => {
  const errors = await mockApp(page);
  await page.goto('/dashboard');
  await page.getByRole('button', { name: /Kunlik reja/i }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  const reminder = page.getByRole('dialog').getByRole('combobox', { name: 'Eslatma vaqti' });
  await reminder.selectOption('morning');
  await page.route('**/api/auth/onboarding/', (route) => route.fulfill({ status: 400, json: { detail: 'Rejected' } }));
  await page.getByRole('button', { name: /Rejani saqlash/ }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(reminder).toHaveValue('morning');
  await page.unroute('**/api/auth/onboarding/');
  const request = page.waitForRequest('**/api/auth/onboarding/');
  await page.getByRole('button', { name: /Rejani saqlash/ }).click();
  expect((await request).postDataJSON().reminder_slot).toBe('morning');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page).toHaveURL(/dashboard/);
  expect(errors).toEqual([]);
});

test('a stale lazy module after deployment recovers once via full reload', async ({ page }) => {
  await mockApp(page);
  await page.goto('/dashboard');
  await expect(page.locator('.shome-target')).toBeVisible();
  let failed = false;
  await page.route('**/src/pages/Tests.tsx*', async (route) => {
    if (!failed) { failed = true; return route.abort('failed'); }
    return route.continue();
  });
  const reloaded = page.waitForEvent('load');
  await page.locator('a[href="/tests"]').first().click();
  await reloaded;
  await expect(page).toHaveURL(/tests$/);
  await expect(page.locator('.error-boundary')).toHaveCount(0);
  await expect.poll(() => failed).toBe(true);
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('grandec:chunk-reload-at'))).not.toBeNull();
});

test('student direct URLs cannot enter teacher or global admin routes', async ({ page }) => {
  const errors = await mockApp(page);
  for (const route of ['/panel', '/teacher']) {
    await page.goto(route);
    await expect(page).toHaveURL(/dashboard$/);
    await expect(page.locator('.shome-target')).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test('teacher dashboard loads without student onboarding', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('grandec_feature_flags', JSON.stringify({ repeatedConverterBanners: true }));
  });
  const errors = await mockApp(page, { role: 'teacher', onboarded: false });
  await page.goto('/dashboard');
  await expect(page.locator('.error-boundary')).toHaveCount(0);
  await expect(page.getByRole('dialog', { name: /Smart Onboarding/ })).toHaveCount(0);
  await expect(page.locator('.shome-target')).toHaveCount(0);
  await expect(page.getByRole('main')).toContainText(/Test|Guruh|Ustoz/);
  await page.goto('/dashboard?tab=live');
  await expect(page.getByRole('button', { name: 'Test QR-kodi va kirish kodi' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Jonli Natijalar Tablosi' })).toBeDisabled();
  expect(errors).toEqual([]);
});

test('unlimited platform admin pricing route redirects to the panel', async ({ page }) => {
  await mockApp(page, { role: 'admin' });
  await page.goto('/pricing');
  await expect(page).toHaveURL(/panel$/);
  await expect(page.locator('.public-plans')).toHaveCount(0);
});

test('teacher live controls use the created test identity and canonical QR route', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('grandec_feature_flags', JSON.stringify({ repeatedConverterBanners: true }));
  });
  const errors = await mockApp(page, { role: 'teacher' });
  const created = { ok: true, test_id: 1007, mock_code: 'LOCAL7', title: 'Local fixture exam', questions_count: 4, time_limit: 60, passing_score: 50 };
  await page.route('**/api/tests/mock/create/', (route) => route.fulfill({ json: created }));
  await page.goto('/dashboard?tab=live');
  await page.getByRole('button', { name: /\+\s*Yangi test/i }).first().click();
  const wizard = page.getByRole('dialog');
  await expect(wizard).toBeVisible();
  await wizard.getByRole('radio', { name: /RASH Mock/i }).click();
  await wizard.getByPlaceholder('Milliy Sertifikat Mock #1').fill(created.title);
  await wizard.locator('textarea[required]').fill('ABCD');
  await wizard.getByRole('button', { name: '⚡ Mock test yaratish', exact: true }).click();
  await expect(wizard).toContainText('LOCAL7');
  await wizard.getByRole('button', { name: 'Yopish' }).last().click();
  await expect(page.getByRole('button', { name: 'Test QR-kodi va kirish kodi' })).toBeEnabled();
  await page.getByRole('button', { name: 'Test QR-kodi va kirish kodi' }).click();
  const modal = page.getByRole('dialog');
  await expect(modal).toContainText('LOCAL7');
  await expect(modal.locator('a[href="http://127.0.0.1:5173/tests/1007"]')).toBeVisible();
  expect(errors).toEqual([]);
});

test('subject changes only after server confirmation and preserves goal on failure', async ({ page }) => {
  await mockApp(page);
  let fail = true;
  const activePayload = (code: string, legacy: string) => ({
    subject_code: code,
    legacy_subject: legacy,
    exam_type: 'milliy_sertifikat',
    target_grade: 'A+',
    subject_capabilities: { has_essay_module: code === 'ona_tili' || code === 'ingliz_tili' },
    available_subjects: [
      { subject_code: 'ingliz_tili', legacy_subject: 'english', title: 'Ingliz tili', has_essay_module: true, badge_label: 'Test + Esse', default_rasch_duration_minutes: 120 },
      { subject_code: 'biologiya', legacy_subject: 'biology', title: 'Biologiya', has_essay_module: false, badge_label: 'Yopiq + Ochiq Rasch test', default_rasch_duration_minutes: 120 },
    ],
    exam_type_options: [{ value: 'milliy_sertifikat', label: 'Milliy sertifikat' }],
    target_grade_options: ['A+', 'A', 'B+', 'B', 'C+', 'C'],
    has_active_attempt: false,
    active_attempt_id: null,
  });
  await page.route('**/api/v1/profile/active-subject/', async (route) => {
    if (route.request().method() === 'GET') {
      return route.fulfill({ json: activePayload('ingliz_tili', 'english') });
    }
    if (fail) {
      return route.fulfill({ status: 503, json: { detail: 'Saqlanmadi: server band' } });
    }
    const body = route.request().postDataJSON();
    const legacy = body.subject_code === 'biologiya' ? 'biology' : 'english';
    return route.fulfill({ json: { ...activePayload(body.subject_code, legacy), message: 'Saqlandi' } });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/profile');
  const chooser = page.locator('#subject-choose');
  const english = chooser.getByRole('button', { name: /Ingliz/i });
  const biology = chooser.getByRole('button', { name: /Biolog/i });
  const saveBtn = chooser.getByRole('button', { name: /saqlash/i });
  await expect(english).toHaveAttribute('aria-pressed', 'true');
  await biology.click();
  await saveBtn.click();
  await expect(chooser.getByRole('alert').first()).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('lms_subject'))).not.toBe('biology');
  fail = false;
  await saveBtn.click();
  await expect(chooser.getByRole('status').first()).toBeVisible();
  await expect(biology).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(() => localStorage.getItem('lms_subject'))).toBe('biology');
});

for (const width of [375, 1440]) {
  test(`OMR lists only the active subject and requires explicit test selection at ${width}px`, async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('grandec_feature_flags', JSON.stringify({ omr: true }));
    });
    await mockApp(page);
    await page.route('**/api/v1/tests/scan-omr/', (route) => route.fulfill({ json: { ok: true, count: 2, tests: [
      { id: 1, title: 'English test', mock_code: '', exam_type: 'cefr', subject: 'english', total_questions: 10, time_limit_minutes: 30 },
      { id: 2, title: 'Biology test', mock_code: '', exam_type: 'national', subject: 'biology', total_questions: 10, time_limit_minutes: 30 },
    ] } }));
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/tests/scan-omr');
    const select = page.locator('select.omr-input').first();
    await expect(select).toBeVisible();
    await expect(select).toHaveValue('');
    await expect(select.locator('option')).toContainText(['Testni tanlang', 'English test']);
    await expect(select.locator('option', { hasText: 'Biology test' })).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await select.selectOption('1');
    await expect(select).toHaveValue('1');
  });
}


test('CBT highlights the selected passage when the same words occur in two passages', async ({ page }) => {
  const errors = await mockApp(page);
  const groups = [11, 12].map((id) => ({
    id, passage_id: id, title: '', instructions: '', answer_rule: '', image_url: '', options_label: '',
  }));
  await page.route('**/api/tests/attempts/86/', (route) => route.fulfill({ json: {
    id: 86, test_title: 'Reading', remaining_seconds: null,
    structure: [{ section_id: 2, code: 'READING', name: 'Reading', duration_minutes: 0, parts: [{
      id: 7, number: '1', title: 'Reading', groups,
    }] }],
    passages: groups.map(({ id }) => ({ id, title: `Passage ${id}`, content: 'The shared phrase appears in both passages.' })),
    questions: groups.map(({ id }) => ({ id, group_id: id, section_id: 2, question_type: 'MULTIPLE_CHOICE',
      text: 'Question', config: { number: id }, choices: [{ id: 1, text: 'A' }] })),
  } }));
  await page.goto('/english-exam/86');
  const second = page.locator('[data-exam-passage="12"]');
  await second.evaluate((element) => {
    const range = document.createRange();
    range.setStart(element.firstChild!, 4);
    range.setEnd(element.firstChild!, 17);
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);
    element.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
  });
  await page.locator('.cd-sel-toolbar__btn.is-yellow').click();
  await expect(second.locator('mark')).toHaveText('shared phrase');
  await expect(page.locator('[data-exam-passage="11"] mark')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('private CBT listening audio uses session auth and the server playback count', async ({ page }) => {
  const errors = await mockApp(page);
  const audioPath = '/api/tests/attempts/85/listening/7/audio/';
  const wav = Buffer.alloc(44 + 8000);
  wav.write('RIFF', 0);
  wav.writeUInt32LE(wav.length - 8, 4);
  wav.write('WAVEfmt ', 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(8000, 24);
  wav.writeUInt32LE(8000, 28);
  wav.writeUInt16LE(1, 32);
  wav.writeUInt16LE(8, 34);
  wav.write('data', 36);
  wav.writeUInt32LE(8000, 40);
  wav.fill(128, 44);
  let auth = '';
  let plays = 0;
  let audioRequests = 0;
  await page.route('**/api/tests/attempts/85/', (route) => route.fulfill({ json: {
    id: 85, test_title: 'Listening', remaining_seconds: null,
    structure: [{ section_id: 2, code: 'LISTENING', name: 'Listening', duration_minutes: 0, parts: [{
      id: 7, number: '1', title: 'Listening', audio_url: audioPath, private_audio_url: audioPath,
      groups: [{ id: 9, title: '', instructions: '', answer_rule: '', passage_id: null, image_url: '', options_label: '' }],
    }] }],
    questions: [{ id: 1, group_id: 9, section_id: 2, question_type: 'MULTIPLE_CHOICE', text: 'Question', config: { number: 1 }, choices: [{ id: 1, text: 'A' }] }],
  } }));
  await page.route(`**${audioPath}`, (route) => {
    audioRequests += 1;
    auth = route.request().headers().authorization;
    return route.fulfill({ contentType: 'audio/wav', body: wav });
  });
  await page.route('**/api/tests/attempts/85/listening/7/play/', (route) => {
    if (route.request().method() === 'POST') plays += 1;
    return route.fulfill({ json: { remaining_plays: 1 - plays, can_play: plays === 0 } });
  });
  await page.goto('/english-exam/85');
  const audio = page.locator('audio.cd-audio');
  await expect(audio).toHaveAttribute('src', /^blob:/);
  expect(auth).toBe('Bearer local-test');
  expect(plays).toBe(0);
  await audio.evaluate((element: HTMLAudioElement) => { element.muted = true; return element.play(); });
  await expect.poll(() => plays).toBe(1);
  await expect(page.locator('.cd-audio-bar .pill-badge')).toContainText('0');
  await page.reload();
  await expect(page.locator('.cd-audio-bar .pill-badge')).toContainText('0');
  await expect(audio).toHaveCount(0);
  expect(audioRequests).toBe(1);
  expect(errors).toEqual([]);
});

test('RASH jumps to a unique fragment and leaves ambiguous markers unlinked', async ({ page }, testInfo) => {
  const errors = await mockApp(page);
  await page.route('**/api/tests/attempts/86/', (route) => route.fulfill({ json: {
    id: 86, test_title: 'RASH practice · synthetic exam', remaining_seconds: null,
    structure: [{ section_id: 3, code: 'READING', name: 'Reading', duration_minutes: 0, parts: [{
      id: 7, number: '1', title: 'Passage analysis',
      groups: [{ id: 9, title: '', instructions: '', answer_rule: '', passage_id: 4, image_url: '', options_label: '' }],
    }] }],
    passages: [{ id: 4, title: 'A practice passage', content: '[1] The students visited the observatory.\n[2] The guide explained how light travels.\n[3] They discussed stars.\n[3] They recorded their observations.' }],
    questions: [
      { id: 1, group_id: 9, section_id: 3, question_type: 'SINGLE_CHOICE', text: 'What did the guide explain?', config: { number: 26, rash_fragment: '2' }, choices: [{ id: 1, text: 'How light travels', position: 0 }, { id: 2, text: 'How planets form', position: 1 }] },
      { id: 2, group_id: 9, section_id: 3, question_type: 'TEXT_MATCH', text: 'Write the word used for the location.', config: { number: 40, rash_label: '40a', rash_fragment: '3' }, choices: [] },
    ],
  } }));
  for (const width of [360, 390, 768, 1024, 1366, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/english-exam/86');
    const jump = page.getByRole('button', { name: /\[2\]/ });
    const questionsTab = page.getByRole('tab', { name: /Savollar/ });
    await expect(jump.or(questionsTab)).toBeVisible();
    if (await questionsTab.isVisible()) await questionsTab.click();
    await expect(jump).toBeVisible();
    await expect(page.getByRole('textbox', { name: /40a/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /\[3\]/ })).toHaveCount(0);
    await jump.click();
    await expect(page.locator('#rash-fragment-4-2')).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    const path = testInfo.outputPath('rash-passage-' + width + '.png');
    await page.screenshot({ path, animations: 'disabled' });
    await testInfo.attach('RASH passage at ' + width + 'px', { path, contentType: 'image/png' });
  }
  expect(errors).toEqual([]);
});

test('RASH Mini App opens the structured runner and restores its private result after reload', async ({ page }, testInfo) => {
  const errors = await mockApp(page);
  await page.setViewportSize({ width: 390, height: 860 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.addInitScript(() => localStorage.setItem('theme_v2', 'dark'));
  await page.route('**/tma/api/tests/11/start/?runner=structured', (route) => route.fulfill({ json: {
    attempt_id: 87, attempt_status: 'in_progress', structured_exam: true,
  } }));
  let completed = false;
  await page.route('**/api/tests/attempts/87/', (route) => route.fulfill({ json: {
    id: 87, test_title: 'RASH · Synthetic mock', remaining_seconds: null,
    rash_result_id: completed ? 7 : null, status: completed ? 'completed' : 'in_progress',
    structure: [{ section_id: 4, code: 'WRITING', name: 'Esse', duration_minutes: 0, parts: [{
      id: 7, number: '1', title: 'Esse',
      groups: [{ id: 9, title: 'Esse', instructions: '', answer_rule: '', passage_id: null, image_url: '', options_label: '' }],
    }] }],
    questions: [{ id: 2, group_id: 9, section_id: 4, question_type: 'WRITTEN', text: 'Synthetic essay prompt',
      written_text: 'Draft from the server', config: { number: 45, rash_label: '45' }, choices: [] }],
  } }));
  await page.route('**/api/results/7/detail/', (route) => route.fulfill({ json: {
    scoring_version: 'rash:fixture', test_title: 'RASH · Synthetic mock', attempt_id: 87,
    correct_answers: 35, total_questions: 49, rash_assessment: { state: 'calibration_pending', level: '', score: null },
  } }));
  await page.route('**/api/tests/attempts/87/rash-external-essay/', (route) => route.fulfill({ json: {
    status: 'missing', claim: null, verified_score: null, comment: '', revision: 0, can_review: false, has_online: true,
    grading_state: 'calibration_pending',
  } }));
  await page.goto('/tma/?test=11');
  await expect(page).toHaveURL(/\/tma\/exam\/87$/);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('textarea')).toHaveValue('Draft from the server');
  const capture = testInfo.outputPath('rash-mini-app-390.png');
  await page.screenshot({ path: capture, animations: 'disabled' });
  await testInfo.attach('RASH Mini App at 390px', { path: capture, contentType: 'image/png' });
  completed = true;
  await page.reload();
  await expect(page).toHaveURL(/\/tma\/results\/7$/);
  await expect(page.getByText('35/49')).toBeVisible();
  await expect(page.getByText('Onlayn esse yuborilgan.')).toBeVisible();
  expect(errors).toEqual([]);
});

test('private speaking audio is fetched with the Bearer header and played from a blob URL, never a /media/ URL', async ({ page }) => {
  const errors = await mockApp(page);
  const wav = Buffer.concat([Buffer.from('RIFF$\x00\x00\x00WAVEfmt ', 'binary'), Buffer.alloc(24)]);
  let fileAuth: string | null = null;
  const submission = {
    id: 7, topic_id: 1, topic_title: 'Journey', part: 'part2', part_label: 'Part 2', audio_url: '/api/v1/files/speaking/7/audio/',
    duration_seconds: 60, transcript: 'hello', fluency_score: 6, lexical_score: 6, grammar_score: 6, pronunciation_score: 6,
    overall_band: 6, status: 'completed',
  };
  await page.route('**/api/v1/speaking/submissions/7/', (route) => route.fulfill({ json: submission }));
  await page.route('**/api/v1/files/speaking/7/audio/', (route) => {
    fileAuth = route.request().headers()['authorization'] ?? null;
    return route.fulfill({ status: 200, contentType: 'audio/wav', body: wav });
  });
  await page.goto('/speaking/result/7');
  const audio = page.locator('audio');
  await expect(audio).toHaveCount(1);
  await expect(audio).toHaveAttribute('src', /^blob:/);
  expect(fileAuth).toBe('Bearer local-test');
  expect(await page.content()).not.toContain('/media/');
  expect(errors).toEqual([]);
});

test('private audio that the server refuses shows an error instead of a broken player', async ({ page }) => {
  const errors = await mockApp(page);
  await page.route('**/api/v1/speaking/submissions/8/', (route) => route.fulfill({ json: {
    id: 8, topic_id: 1, topic_title: 'Journey', part: 'part2', part_label: 'Part 2', audio_url: '/api/v1/files/speaking/8/audio/',
    duration_seconds: 60, transcript: 'hello', fluency_score: 6, lexical_score: 6, grammar_score: 6, pronunciation_score: 6,
    overall_band: 6, status: 'completed' } }));
  await page.route('**/api/v1/files/speaking/8/audio/', (route) => route.fulfill({ status: 404, json: { detail: 'Not found.' } }));
  await page.goto('/speaking/result/8');
  await expect(page.getByRole('alert').filter({ hasText: 'Faylni yuklab bo‘lmadi' })).toBeVisible();
  await expect(page.locator('audio')).toHaveCount(0);
  expect(errors).toEqual([]);
});


test('tokens in the URL are never adopted and are stripped from the address bar', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.stack || e.message));
  await page.route('**/api/**', (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/session/status/')) return route.fulfill({ json: { authenticated: false, user: null, tokens: null } });
    return route.fulfill({ json: { results: [], count: 0, enabled: false } });
  });
  await page.goto('/login?access=ATTACKER_ACCESS&refresh=ATTACKER_REFRESH&oauth=google&keep=1');
  await expect(page).toHaveURL(/\/login\?keep=1$/);
  const stored = await page.evaluate(() => ({ a: sessionStorage.getItem('lms_access'), r: sessionStorage.getItem('lms_refresh'), l: localStorage.getItem('lms_access') }));
  expect(stored).toEqual({ a: null, r: null, l: null });
  expect(errors).toEqual([]);
});
