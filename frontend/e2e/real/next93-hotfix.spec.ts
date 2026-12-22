import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

const api = process.env.LMS_DJANGO_URL || 'http://127.0.0.1:8000';
const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const password = 'E2e-Journey-2026!';
const widths = [320, 360, 390, 430, 768, 1024, 1366, 1920];
type Tokens = { access: string; refresh: string };

function shell(source: string) {
  return execFileSync(process.env.E2E_PYTHON || 'python', ['manage.py', 'shell', '--no-imports', '-c', source], {
    cwd: repo, env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' },
  }).toString().trim();
}

async function login(request: APIRequestContext, role: string) {
  const response = await request.post(`${api}/api/auth/login/`, { data: { email: `e2e-${role}@example.test`, password } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as { tokens: Tokens; user: { id: number } };
}

async function authenticate(page: Page, tokens: Tokens, theme = 'light', lang = 'en') {
  await page.addInitScript(({ tokens, theme, lang }) => {
    sessionStorage.setItem('lms_access', tokens.access);
    sessionStorage.setItem('lms_refresh', tokens.refresh);
    localStorage.setItem('theme_v2', theme);
    localStorage.setItem('lms_lang', lang);
  }, { tokens, theme, lang });
}

const auth = (tokens: Tokens) => ({ Authorization: `Bearer ${tokens.access}` });

test('superadmin reviews and permanently removes an eligible result on mobile', async ({ browser, request }) => {
  const name = `Reviewed result fixture ${Date.now()}`;
  const [result, attempt] = shell(
    'from apps.accounts.models import User; from apps.tests.mock_service import _get_or_create_mock_course; '
    + 'from apps.tests.models import Test, TestAttempt; from apps.tests.services import SubmitAttemptService; '
    + 'from apps.results.models import Result; '
    + 'admin=User.objects.get(email="e2e-platform-admin@example.test"); admin.is_superuser=True; admin.save(); '
    + 'teacher=User.objects.get(email="e2e-teacher@example.test"); student=User.objects.get(email="e2e-student1@example.test"); '
    + `exam=Test.objects.create(title="${name}",course=_get_or_create_mock_course(teacher),created_by=teacher); `
    + 'attempt=TestAttempt.objects.create(test=exam,student=student); SubmitAttemptService.execute(attempt.pk,student); '
    + 'print(Result.objects.get(attempt=attempt).pk, attempt.pk)',
  ).split('\n').at(-1)!.split(' ');
  const admin = await login(request, 'platform-admin');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, admin.tokens, 'dark');
  await page.goto('/panel/resources');
  await page.getByRole('button', { name: 'Search resources', exact: true }).click();
  await page.getByRole('dialog').getByRole('searchbox').fill(name);
  await expect(page.getByRole('dialog').getByRole('button', { name: new RegExp(name) }).first()).toBeVisible();
  await page.keyboard.press('Escape');
  const results = page.getByRole('button', { name: /^Exam results/ });
  await results.click();
  await page.getByRole('searchbox').fill(name);
  const row = page.locator('tr', { hasText: name });
  await expect(row).toBeVisible();
  await row.getByRole('button').last().click();
  await page.getByRole('menuitem').filter({ hasText: /review deletion/i }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('checkbox', { name: 'Include eligible exam records' }).check();
  await expect(dialog.getByText(`DELETE results ${result}`, { exact: false })).toBeVisible();
  await dialog.locator('#rc-delete-reason').fill('Removing synthetic exam result through the mobile browser');
  await dialog.locator('#rc-delete-confirm').fill(`DELETE results ${result}`);
  await dialog.locator('#rc-delete-password').fill(password);
  await expect(dialog.getByRole('button', { name: 'Permanently delete', exact: true })).toBeEnabled();
  await dialog.getByRole('button', { name: 'Permanently delete', exact: true }).click();
  await expect(dialog).toBeHidden();
  expect(shell('from apps.results.models import Result; from apps.tests.models import TestAttempt; '
    + `print(Result.all_objects.filter(pk=${result}).exists(), bool(TestAttempt.objects.get(pk=${attempt}).voided_at))`)).toBe('False True');
  await page.close();
});

test('converter imports a text PDF, stays draft until reviewed, then a student takes it', async ({ browser, request }) => {
  const teacher = await login(request, 'teacher');
  const student = await login(request, 'student1');
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await authenticate(page, teacher.tokens);
  await page.goto('/teacher/ai-converter');
  const file = execFileSync(process.env.E2E_PYTHON || 'python', ['-c',
    'import django, sys; django.setup(); from tests.test_next93_document_converter import digital_pdf; sys.stdout.buffer.write(digital_pdf(1, 2))',
  ], { cwd: repo, env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' } });
  await page.locator('input[type=file][multiple]').setInputFiles({ name: `Converter fixture ${Date.now()}.pdf`, mimeType: 'application/pdf', buffer: file });
  await page.getByRole('button', { name: 'Import questions' }).click();
  await expect(page.locator('.gx-converter__counts')).toContainText('2');
  const selectedJob = await page.getByRole('button', { pressed: true }).filter({ hasText: /^#\d+ ·/ }).innerText();
  await page.locator('.gx-converter__extracted summary').first().click();
  const question = page.locator('.gx-converter__extracted textarea').first();
  await question.fill('Reviewed question from the source PDF?');
  await expect(page.getByText('Review draft is saved on the server', { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: selectedJob, exact: true }).click();
  await page.locator('.gx-converter__extracted summary').first().click();
  await expect(question).toHaveValue('Reviewed question from the source PDF?');
  await page.getByRole('button', { name: 'Open draft in Smart Builder' }).click();
  await expect(page).toHaveURL(/\/teacher\/studio\/\d+\/edit$/);
  const id = page.url().split('/').at(-2)!;
  const detail = `${api}/api/v1/teacher/studio/tests/${id}/`;
  const T = auth(teacher.tokens);
  const draft = await (await request.get(detail, { headers: T })).json();
  expect(draft.test.status).toBe('draft');
  expect(draft.blocks[0].questions[0].text).toBe('Reviewed question from the source PDF?');
  const publish = page.waitForResponse((response) => response.url().endsWith(`/tests/${id}/publish/`));
  await page.getByRole('button', { name: 'Publish', exact: true }).first().click();
  expect((await publish).status()).toBe(200);
  await context.close();

  const groupResponse = await request.post(`${api}/api/v1/school/groups/`, {
    headers: T, data: { name: `Converter group ${id}`, subject: 'uzbek' },
  });
  expect(groupResponse.ok(), await groupResponse.text()).toBe(true);
  const group = await groupResponse.json();
  expect((await request.post(`${api}/api/v1/school/groups/${group.id}/members/`, {
    headers: T, data: { add: [student.user.id] },
  })).status()).toBe(200);
  const assignmentResponse = await request.post(`${detail}assign/`, {
    headers: T, data: { group_id: group.id, due_at: new Date(Date.now() + 172_800_000).toISOString() },
  });
  expect(assignmentResponse.status(), await assignmentResponse.text()).toBe(201);
  const assignment = (await assignmentResponse.json()).assignment.id;
  const S = auth(student.tokens);
  const started = await request.post(`${api}/api/v1/school/student/homeworks/${assignment}/start/`, { headers: S });
  expect(started.ok(), await started.text()).toBe(true);
  const attempt = (await started.json()).attempt_id;
  const studentPage = await browser.newPage({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
  await authenticate(studentPage, student.tokens);
  await studentPage.goto(`/take/${attempt}`);
  await expect(studentPage.getByText('Reviewed question from the source PDF?', { exact: false })).toBeVisible();
  await studentPage.getByRole('button', { name: 'Second option' }).click();
  await studentPage.getByRole('button', { name: 'Next question' }).click();
  await expect(studentPage.getByText('Sample examination question number 2?', { exact: false })).toBeVisible();
  const attemptDetail = await (await request.get(`${api}/api/tests/attempts/${attempt}/`, { headers: S })).json();
  const finalQuestionId = attemptDetail.questions[1].id;
  let finalSaves = 0;
  let releaseSave = () => {};
  const delayedSave = new Promise<void>((resolve) => { releaseSave = resolve; });
  const answerUrl = `**/api/tests/attempts/${attempt}/save-answer/`;
  await studentPage.route(answerUrl, async (route) => {
    if (route.request().postDataJSON().question_id === finalQuestionId) {
      finalSaves += 1;
      await delayedSave;
    }
    await route.continue();
  });
  await studentPage.getByRole('button', { name: 'Second option' }).click();
  await expect(studentPage.getByText(/2\/2/).first()).toBeVisible();
  await expect.poll(() => finalSaves).toBe(1);
  await studentPage.getByRole('button', { name: 'Finish test', exact: true }).click();
  await studentPage.getByRole('dialog').getByRole('button', { name: 'Confirm', exact: true }).click();
  releaseSave();
  await expect.poll(async () => {
    const list = await (await request.get(`${api}/api/v1/school/student/homeworks/`, { headers: S })).json();
    const match = list.results.find((entry: { id: number }) => entry.id === assignment);
    return match ? `${match.status} ${match.score_display}` : 'missing';
  }).toBe('graded 2.00/2.00');
  expect(finalSaves).toBe(1);
  await studentPage.close();
});

for (const subject of ['chemistry', 'biology', 'law']) {
  test(`${subject} reviewed mock goes from converter to student result and teacher feedback`, async ({ browser, request }) => {
    const stamp = Date.now();
    const studentFixture = `student-rash-${subject}-${stamp}`;
    shell('from apps.accounts.models import User; '
      + 'u=User.objects.get(email="e2e-platform-admin@example.test"); u.is_superuser=True; '
      + `u.set_password("${password}"); u.save(); `
      + 'teacher=User.objects.get(email="e2e-teacher@example.test"); '
      + `student=User.objects.create_user(email="e2e-${studentFixture}@example.test", password="${password}", role="student", `
      + 'learning_center=teacher.learning_center, branch=teacher.branch); '
      + 'student.profile.onboarding_completed=True; student.profile.save(update_fields=["onboarding_completed"])');
    const owner = await login(request, 'platform-admin');
    const teacher = await login(request, 'teacher');
    const student = await login(request, studentFixture);
    const teacherHeaders = auth(teacher.tokens);
    const studentHeaders = auth(student.tokens);
    const title = `Reviewed ${subject} ${stamp}`;
    const missedQuestion = `${title} second question?`;
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await authenticate(page, teacher.tokens);
    await page.goto('/teacher/ai-converter');
    await page.locator('.gx-converter__settings select').nth(0).selectOption(subject);
    await page.locator('.gx-converter__settings select').nth(1).selectOption('quick');
    await page.locator('.gx-converter__settings select').nth(2).selectOption('full_mock');
    await page.locator('input[type=file][multiple]').setInputFiles({
      name: `${title}.txt`, mimeType: 'text/plain', buffer: Buffer.from(
        `1. ${title} first question?\nA) Correct option\nB) Incorrect option\nANSWER: A\n`
        + `2. ${missedQuestion}\nA) Incorrect option\nB) Correct option\nANSWER: B`,
      ),
    });
    await page.getByRole('button', { name: 'Import questions' }).click();
    await expect(page.locator('.gx-converter__extracted summary')).toHaveCount(2);
    await page.getByRole('button', { name: 'Open draft in Smart Builder' }).click();
    await expect(page).toHaveURL(/\/teacher\/studio\/\d+\/edit$/);
    const testId = page.url().split('/').at(-2)!;
    const studio = `${api}/api/v1/teacher/studio/tests/${testId}/`;
    const draftResponse = await request.get(studio, { headers: teacherHeaders });
    expect(draftResponse.ok()).toBe(true);
    expect((await draftResponse.json()).test).toMatchObject({ subject, status: 'draft', assessment_category: 'full_mock' });
    const approval = await request.post(`${api}/api/v1/panel/rash/packages/register/`, {
      headers: auth(owner.tokens), data: { test_id: Number(testId), confirm_review: true, confirm_distribution: true },
    });
    expect(approval.ok(), await approval.text()).toBe(true);
    const published = page.waitForResponse((response) => response.url().endsWith(`/tests/${testId}/publish/`));
    await page.getByRole('button', { name: 'Publish', exact: true }).first().click();
    expect((await published).status()).toBe(200);

    const groupResponse = await request.post(`${api}/api/v1/school/groups/`, {
      headers: teacherHeaders, data: { name: title, subject },
    });
    expect(groupResponse.ok(), await groupResponse.text()).toBe(true);
    const { id: groupId } = await groupResponse.json();
    const members = await request.post(`${api}/api/v1/school/groups/${groupId}/members/`, {
      headers: teacherHeaders, data: { add: [student.user.id] },
    });
    expect(members.ok(), await members.text()).toBe(true);
    const assignment = await request.post(`${studio}assign/`, {
      headers: teacherHeaders, data: { group_id: groupId, due_at: new Date(Date.now() + 86_400_000).toISOString() },
    });
    expect(assignment.status(), await assignment.text()).toBe(201);
    const { assignment: { id: homeworkId } } = await assignment.json();
    const started = await request.post(`${api}/api/v1/school/student/homeworks/${homeworkId}/start/`, { headers: studentHeaders });
    expect(started.ok(), await started.text()).toBe(true);
    const { attempt_id: attemptId } = await started.json();

    const learner = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await authenticate(learner, student.tokens, 'dark');
    await learner.goto(`/take/${attemptId}`);
    await learner.getByRole('button', { name: 'Correct option', exact: true }).click();
    await learner.getByRole('button', { name: 'Next question' }).click();
    await learner.getByRole('button', { name: 'Incorrect option', exact: true }).click();
    await learner.getByRole('button', { name: 'Finish test', exact: true }).click();
    const submitted = learner.waitForResponse((response) => response.url().endsWith(`/attempts/${attemptId}/submit/`));
    await learner.getByRole('dialog').getByRole('button', { name: 'Confirm', exact: true }).click();
    expect((await submitted).status()).toBe(200);
    const resultId = shell('from apps.results.models import Result; '
      + `print(Result.objects.get(attempt_id=${attemptId}).pk)`);
    const result = await request.get(`${api}/api/results/${resultId}/detail/`, { headers: studentHeaders });
    expect(result.ok(), await result.text()).toBe(true);
    expect((await result.json()).rash_assessment).toMatchObject({ state: 'calibration_pending', objective_raw: 1 });
    await learner.goto(`/results/${resultId}`);
    await expect(learner.locator('main')).toContainText(title);

    await page.goto(`/teacher/studio/${testId}/results`);
    await page.getByRole('button', { name: 'Review answers' }).click();
    const review = page.getByRole('dialog', { name: 'Review answers' });
    await expect(review).toContainText(missedQuestion);
    await expect(review).toContainText('Awarded points 0/1');

    await learner.goto(`/learning?subject=${subject}`);
    await learner.getByRole('button', { name: 'Start review', exact: true }).click();
    await expect(learner.locator('.lp-review')).toContainText(missedQuestion);
    await page.close();
    await learner.close();
  });
}

for (const examType of ['ielts_academic', 'cefr_multilevel']) {
  test(`${examType} listening retries a private download and preserves the exhausted allowance on reload`, async ({ browser, request }) => {
    const [attemptId, partId] = shell(
      'from django.core.files.base import ContentFile; from apps.accounts.models import User; '
      + 'from apps.tests.mock_service import _get_or_create_mock_course; '
      + 'from apps.tests.models import Choice, ExamPart, ExamSection, Question, QuestionGroup, Test, TestAttempt; '
      + 'from tests.test_next8_phase8_speaking import _make_wav_bytes; '
      + 'teacher=User.objects.get(email="e2e-teacher@example.test"); student=User.objects.get(email="e2e-student2@example.test"); '
      + `test=Test.objects.create(title="Synthetic ${examType} listening", course=_get_or_create_mock_course(teacher), `
      + `created_by=teacher, subject="english", exam_type="${examType}"); `
      + 'section=ExamSection.objects.create(test=test, code="LISTENING", name="Listening", order=1); '
      + 'part=ExamPart.objects.create(section=section, number="1", audio_play_limit=1); '
      + 'part.audio.save("synthetic-listening.wav", ContentFile(_make_wav_bytes(3))); '
      + 'group=QuestionGroup.objects.create(part=part); '
      + 'question=Question.objects.create(test=test, section=section, group=group, text="Synthetic question?", position=1); '
      + 'Choice.objects.create(question=question, text="First answer", is_correct=True); '
      + 'attempt=TestAttempt.objects.create(test=test, student=student, study_mode="strict"); print(attempt.pk, part.pk)',
    ).split(' ');
    const student = await login(request, 'student2');
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
    await authenticate(page, student.tokens);
    let audioRequests = 0;
    await page.route(`**/api/tests/attempts/${attemptId}/listening/${partId}/audio/`, (route) => {
      audioRequests += 1;
      return audioRequests === 1 ? route.abort('internetdisconnected') : route.continue();
    });
    await page.goto(`/english-exam/${attemptId}`);
    await expect(page.getByRole('alert').filter({ hasText: 'Audio could not be loaded.' })).toBeVisible();
    await page.getByRole('button', { name: 'Try again', exact: true }).click();
    const audio = page.locator('audio.cd-audio');
    const allowance = page.locator('.cd-audio-bar .pill-badge');
    await expect(audio).toHaveAttribute('src', /^blob:/);
    await expect(allowance).toContainText('1');
    await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.paused)).toBe(true);
    await audio.evaluate(async (element: HTMLAudioElement) => {
      element.muted = true;
      await element.play();
    });
    await expect(allowance).toContainText('0');
    await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThan(0);
    await page.reload();
    await expect(allowance).toContainText('0');
    await expect(audio).toHaveCount(0);
    expect(audioRequests).toBe(2);
    await page.close();
  });
}

test('student can switch subject centers on the website and Mini App', async ({ browser, request }) => {
  const student = await login(request, 'student1');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true });
  await authenticate(page, student.tokens);
  await page.goto('/uzbek');
  const centers = page.getByRole('navigation', { name: 'Subject centers' });
  for (const [subject, title] of [['chemistry', 'Chemistry'], ['biology', 'Biology'], ['law', 'Law']]) {
    const loaded = page.waitForResponse((response) => response.url().endsWith(`/subjects/${subject}/center/`));
    await centers.getByRole('link', { name: title, exact: true }).click();
    expect((await loaded).ok()).toBe(true);
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  }
  await expect(page.getByRole('heading', { name: 'Law practice tests' })).toBeVisible();
  await page.getByRole('link', { name: 'Learning Path', exact: true }).last().click();
  await expect(page).toHaveURL(/\/learning\?subject=law$/);
  await expect(page.locator('main select').first()).toHaveValue('law');
  await page.goto('/tma/?tab=chemistry');
  const miniCenters = page.getByRole('navigation', { name: 'Subject centers' });
  await expect(page.getByRole('heading', { name: 'Chemistry', exact: true })).toBeVisible();
  await miniCenters.getByRole('button', { name: 'Biology', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Biology', exact: true })).toBeVisible();
  await expect(miniCenters.getByRole('link', { name: 'English', exact: true })).toHaveAttribute('href', '/english');
  await page.close();
});

test('account preview reports Arena history, and mobile account actions delete only an unused synthetic account', async ({ browser, request }) => {
  const stamp = Date.now();
  const result = shell('from apps.accounts.models import User; from apps.arena.services import create_bot_room; '
    + `target=User.objects.create_user(email="unused-${stamp}@example.test",first_name="Unused fixture ${stamp}",is_active=False); `
    + 'admin=User.objects.get(email="e2e-platform-admin@example.test"); admin.is_superuser=True; admin.save(); '
    + 's=User.objects.get(email="e2e-student1@example.test"); create_bot_room(s); print(target.pk)');
  const admin = await login(request, 'platform-admin');
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await authenticate(page, admin.tokens, 'dark');
  await page.goto('/panel/users');
  const search = page.getByRole('searchbox');
  await search.fill('Arena Bot');
  const bot = page.locator('.pu-row').filter({ hasText: 'Arena Bot' });
  await bot.getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('button', { name: 'Review account deletion' }).click();
  const review = page.getByRole('dialog');
  await expect(review).toContainText('Arena rooms');
  await expect(review).toContainText('Arena player records');
  await expect(review).toContainText('ARENA_BOT_ENABLED=false');
  await expect(review.locator('button[type=submit]')).toHaveCount(0);
  if (process.env.NEXT93_EVIDENCE === '1') {
    await page.screenshot({ path: path.join(repo, 'docs/ux-evidence/next9-3/after-arena-dependencies-390.jpg'), type: 'jpeg', quality: 76 });
  }
  await page.keyboard.press('Escape');
  await search.fill(`Unused fixture ${stamp}`);
  await page.locator('.pu-row').filter({ hasText: `Unused fixture ${stamp}` }).getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('button', { name: 'Review account deletion' }).click();
  await review.locator('#account-permanent-deletion-reason').fill('Deleting the synthetic account from this browser test.');
  await review.locator('#account-permanent-deletion-confirm').fill(`DELETE ACCOUNT ${result}`);
  await review.locator('#account-permanent-deletion-password').fill(password);
  await review.getByRole('button', { name: 'Permanently delete' }).click();
  await expect(review).toBeHidden();
  expect(shell(`from apps.accounts.models import User; print(User.objects.filter(pk=${result}).exists(), User.objects.filter(email="e2e-student1@example.test").exists())`)).toBe('False True');
  await context.close();
});

test('teacher, user, converter and Mini App layouts fit eight widths in all locales and both themes', async ({ browser, request }) => {
  test.setTimeout(240_000);
  const admin = await login(request, 'platform-admin');
  const teacher = await login(request, 'teacher');
  const student = await login(request, 'student1');
  const failures: string[] = [];
  for (const lang of ['uz', 'ru', 'en']) for (const theme of ['light', 'dark']) {
    const contexts = await Promise.all([admin, teacher, student].map(async ({ tokens }) => {
      const context = await browser.newContext({ viewport: { width: 1366, height: 860 }, reducedMotion: 'reduce' });
      const page = await context.newPage();
      await authenticate(page, tokens, theme, lang);
      return page;
    }));
    const [staff, tutor, learner] = contexts;
    const locations: Array<[Page, string, string]> = [
      [staff, '/panel/teachers', '.gx-teacher-filters'], [staff, '/panel/users', '.pu-list'],
      [tutor, '/teacher/ai-converter', '.gx-converter'], [learner, '/tma/?tab=classroom', '.tma-nav'],
    ];
    for (const [page, route, selector] of locations) {
      await page.goto(route);
      await page.locator(selector).first().waitFor();
      for (const width of widths) {
        await page.setViewportSize({ width, height: 860 });
        if (route === '/panel/users' && width <= 620) {
          const toggle = page.locator('.pu-filters__toggle');
          if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
        }
        const issue = await page.evaluate(() => {
          const bounds = Array.from(document.querySelectorAll('.gx-management-filters input, .gx-management-filters select'))
            .filter((item) => item.getClientRects().length).map((item) => item.getBoundingClientRect());
          const overlap = bounds.some((a, i) => bounds.slice(i + 1).some((b) =>
            a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1));
          return { overflow: document.documentElement.scrollWidth - innerWidth, overlap };
        });
        if (issue.overflow > 1 || issue.overlap) failures.push(`${route} ${width} ${lang} ${theme}: ${JSON.stringify(issue)}`);
      }
    }
    await Promise.all(contexts.map((page) => page.context().close()));
  }
  expect(failures).toEqual([]);
});

test('teacher splits a JSON review and restores a saved Studio draft on mobile', async ({ browser, request }) => {
  const teacher = await login(request, 'teacher');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, teacher.tokens);
  const title = `JSON classroom review ${Date.now()}`;
  const content = {
    schemaVersion: '1.0',
    title,
    sections: [{ code: 'GENERAL', parts: [{ groups: [{ questions: [{
      number: 27, type: 'MCQ', text: 'First stem? Second stem?', options: ['One', 'Two'], answer: 'B',
    }] }] }] }],
  };
  await page.goto('/teacher/ai-converter');
  await page.locator('input[type=file][multiple]').setInputFiles({
    name: 'review.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(content)),
  });
  await page.getByRole('button', { name: 'Import questions' }).click();
  await expect(page.getByRole('heading', { name: 'Review in Smart Builder' })).toBeVisible();
  const extracted = page.locator('.gx-converter__extracted');
  await extracted.locator('summary').first().click();
  const stem = extracted.locator('textarea').first();
  await expect(stem).toHaveValue('First stem? Second stem?');
  const screenshotDir = process.env.RASH_QA_SCREENSHOTS;
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'json-before-split-390.png'), fullPage: true });
  await stem.focus();
  await stem.press('Home');
  for (let i = 0; i < 'First stem? '.length; i += 1) await stem.press('ArrowRight');
  await extracted.getByRole('button', { name: 'Split question' }).click();
  await expect(extracted.locator('summary')).toHaveText(['#27 First stem?', '#28 Second stem?']);
  expect(await extracted.evaluate((element) => element.scrollHeight - element.clientHeight)).toBeLessThanOrEqual(1);
  await expect(page.getByText('Review draft is saved on the server', { exact: true })).toBeVisible();
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'json-after-split-390.png'), fullPage: true });
  await extracted.getByRole('button', { name: 'Merge with next question' }).click();
  await expect(extracted.locator('summary')).toHaveCount(1);
  await expect(page.getByText('Review draft is saved on the server', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Open draft in Smart Builder' }).click();
  await expect(page).toHaveURL(/\/teacher\/studio\/\d+\/edit$/);

  const id = page.url().split('/').at(-2)!;
  const headers = auth(teacher.tokens);
  const detailUrl = `${api}/api/v1/teacher/studio/tests/${id}/`;
  const draft = await (await request.get(detailUrl, { headers })).json();
  const updated = await request.put(detailUrl, { headers, data: {
    title: 'A second title', subject: draft.test.subject, time_limit_minutes: draft.test.time_limit_minutes,
    expected_updated_at: draft.test.updated_at, blocks: draft.blocks,
  } });
  expect(updated.status(), await updated.text()).toBe(200);
  await page.reload();
  await page.getByText('Draft history', { exact: true }).click();
  await expect(page.getByText(title, { exact: false }).last()).toBeVisible();
  await page.getByRole('button', { name: 'Restore draft', exact: true }).click();
  await page.getByRole('button', { name: 'Confirm', exact: true }).click();
  await expect(page.getByText('The draft version was restored.', { exact: true })).toBeVisible();
  const restored = await (await request.get(detailUrl, { headers })).json();
  expect(restored.test.title).toBe(title);
  expect(restored.blocks[0].questions[0].answer).toBe('B');
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'studio-restored-draft-390.png'), fullPage: true });
  await page.close();
});

test('teacher attaches a reviewed embedded diagram to the Studio draft', async ({ browser, request }) => {
  const teacher = await login(request, 'teacher');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, teacher.tokens);
  await page.goto('/teacher/ai-converter');
  const buffer = execFileSync(process.env.E2E_PYTHON || 'python', ['-c',
    'import django, sys; django.setup(); from tests.test_next93_document_converter import diagram_pdf; sys.stdout.buffer.write(diagram_pdf())',
  ], { cwd: repo, env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' } });
  await page.locator('input[type=file][multiple]').setInputFiles({
    name: `Reviewed diagram ${Date.now()}.pdf`, mimeType: 'application/pdf', buffer,
  });
  await page.getByRole('button', { name: 'Import questions' }).click();
  await page.getByLabel('PDF diagrams').selectOption('1');
  await expect(page.getByRole('img', { name: 'Review required' })).toBeVisible();
  await page.locator('.gx-converter__extracted summary').first().click();
  await page.getByRole('button', { name: 'Attach selected diagram to question block' }).click();
  await expect(page.getByRole('button', { name: 'Remove', exact: true })).toBeVisible();
  await expect(page.getByText('Review draft is saved on the server', { exact: true })).toBeVisible();
  const screenshotDir = process.env.RASH_QA_SCREENSHOTS;
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'converter-reviewed-diagram-390.png'), fullPage: true });
  await page.getByRole('button', { name: 'Open draft in Smart Builder' }).click();
  await expect(page).toHaveURL(/\/teacher\/studio\/\d+\/edit$/);
  const id = page.url().split('/').at(-2)!;
  const detailResponse = await request.get(`${api}/api/v1/teacher/studio/tests/${id}/`, { headers: auth(teacher.tokens) });
  expect(detailResponse.ok()).toBe(true);
  const detail = await detailResponse.json();
  expect(detail.test.status).toBe('draft');
  expect(detail.blocks[0].image_path).toMatch(/^exams\/images\/studio\/.*\.jpg$/);
  await page.close();
});

test('owner creates, edits and permanently removes a center through the mobile Resource Center', async ({ browser, request }) => {
  shell('from apps.accounts.models import User; '
    + 'u=User.objects.get(email="e2e-platform-admin@example.test"); u.is_superuser=True; u.is_verified=True; '
    + `u.set_password("${password}"); u.save()`);
  const owner = await login(request, 'platform-admin');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, owner.tokens);
  await page.goto('/panel/resources');
  await page.getByRole('button', { name: /Learning centers/ }).click();
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const title = `Owner lifecycle ${Date.now()}`;
  await dialog.locator('#rc-field-name').fill(title);
  await dialog.locator('#rc-field-owner_id').fill(String(owner.user.id));
  await dialog.locator('#rc-field-student_seat_limit').fill('25');
  await dialog.locator('#rc-edit-reason').fill('Create a disposable center to verify the owner lifecycle.');
  const create = page.waitForResponse((response) => response.url().endsWith('/resources/centers/') && response.request().method() === 'POST');
  await dialog.getByRole('button', { name: 'Save' }).click();
  const created = await create;
  expect(created.status(), await created.text()).toBe(201);
  const { id } = await created.json();
  const row = page.getByRole('row').filter({ hasText: title });
  await row.getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('menuitem', { name: 'Edit', exact: true }).click();
  await dialog.locator('#rc-field-name').fill(`${title} edited`);
  await dialog.locator('#rc-edit-reason').fill('Rename the disposable center to verify the audit path.');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(row).toContainText(`${title} edited`);
  await row.getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('menuitem', { name: 'Review deletion' }).click();
  await expect(dialog.getByText(`DELETE centers ${id}`)).toBeVisible();
  const screenshotDir = process.env.RASH_QA_SCREENSHOTS;
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'owner-center-deletion-review-390.png'), fullPage: true });
  await dialog.locator('#rc-delete-reason').fill('Delete the disposable center created in this browser test.');
  await dialog.locator('#rc-delete-confirm').fill(`DELETE centers ${id}`);
  await dialog.locator('#rc-delete-password').fill(password);
  await dialog.locator('button[type="submit"]').click();
  await expect(row).toHaveCount(0);
  const response = await request.get(`${api}/api/v1/panel/resources/centers/${id}/`, { headers: auth(owner.tokens) });
  expect(response.status()).toBe(404);
  await page.close();
});

test('owner creates, revises and permanently removes an empty attendance register on mobile', async ({ browser, request }) => {
  const title = `Owner attendance ${Date.now()}`;
  const groupId = shell('from apps.accounts.models import User; from apps.courses.models import StudentGroup; '
    + 'u=User.objects.get(email="e2e-platform-admin@example.test"); u.is_superuser=True; '
    + `u.set_password("${password}"); u.save(); `
    + 'teacher=User.objects.get(email="e2e-teacher@example.test"); '
    + `print(StudentGroup.objects.create(name="${title}", teacher=teacher).pk)`);
  const owner = await login(request, 'platform-admin');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, owner.tokens, 'dark');
  await page.goto('/panel/resources');
  await page.getByRole('button', { name: /Attendance Sessions/i }).click();
  await page.getByRole('button', { name: 'Create', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Classroom ID').fill(groupId);
  await dialog.getByLabel('Lesson date').fill('2026-10-01');
  await dialog.getByLabel('Title', { exact: true }).fill(title);
  await dialog.locator('#rc-edit-reason').fill('Create a disposable attendance register during mobile acceptance.');
  const created = page.waitForResponse((response) => response.url().endsWith('/resources/attendance_sessions/') && response.request().method() === 'POST');
  await dialog.getByRole('button', { name: 'Save', exact: true }).click();
  const response = await created;
  expect(response.status(), await response.text()).toBe(201);
  const { id } = await response.json();
  const row = page.getByRole('row').filter({ hasText: title });
  await row.getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('menuitem', { name: 'Edit', exact: true }).click();
  await dialog.getByLabel('Lesson date').fill('2026-10-02');
  await dialog.locator('#rc-edit-reason').fill('Reschedule the disposable draft attendance register.');
  await dialog.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(row).toContainText('2026-10-02');
  await row.getByRole('button', { name: 'Actions' }).click();
  await page.getByRole('menuitem', { name: 'Review deletion' }).click();
  await expect(dialog.getByText(`DELETE attendance_sessions ${id}`)).toBeVisible();
  const screenshotDir = process.env.RASH_QA_SCREENSHOTS;
  if (screenshotDir) await page.screenshot({ path: path.join(screenshotDir, 'owner-attendance-deletion-review-390.png'), fullPage: true });
  await dialog.locator('#rc-delete-reason').fill('Remove the empty draft attendance register after review.');
  await dialog.locator('#rc-delete-confirm').fill(`DELETE attendance_sessions ${id}`);
  await dialog.locator('#rc-delete-password').fill(password);
  await dialog.getByRole('button', { name: 'Permanently delete' }).click();
  await expect(row).toHaveCount(0);
  expect(shell('from apps.courses.models import StudentGroup; from apps.attendance.models import AttendanceSession; '
    + `print(StudentGroup.objects.filter(pk=${groupId}).exists(), AttendanceSession.objects.filter(pk=${id}).exists())`)).toBe('True False');
  await page.close();
});

test('teacher creates a reordered Studio variant without changing the source keys', async ({ browser, request }) => {
  const teacher = await login(request, 'teacher');
  const headers = auth(teacher.tokens);
  const studio = `${api}/api/v1/teacher/studio/tests/`;
  const title = `Variant source ${Date.now()}`;
  const questions = [
    { number: 1, text: 'First independent question?', answer: 'A', options: ['Correct', 'Incorrect'] },
    { number: 2, text: 'Second independent question?', answer: 'B', options: ['Incorrect', 'Correct'] },
  ];
  const original = await request.post(studio, { headers, data: {
    title, subject: 'biology', time_limit_minutes: 15,
    blocks: [{ type: 'mcq', section: 'GENERAL', questions }],
  } });
  expect(original.status(), await original.text()).toBe(201);
  const source = await original.json();
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, teacher.tokens);
  await page.goto('/teacher/studio');
  const row = page.locator('.studio-list__item').filter({ has: page.getByText(title, { exact: true }) });
  await row.getByRole('button', { name: 'Create reordered variant' }).click();
  await expect(page).toHaveURL(/\/teacher\/studio\/\d+\/edit$/);
  const variantId = page.url().split('/').at(-2)!;
  expect(Number(variantId)).not.toBe(source.test.id);
  const variant = await (await request.get(`${studio}${variantId}/`, { headers })).json();
  expect(variant.test.status).toBe('draft');
  const details = variant.blocks[0].questions;
  expect(details.map(({ number, text, answer }: typeof questions[number]) => [number, text, answer])).toEqual([
    [1, 'Second independent question?', 'B'], [2, 'First independent question?', 'A'],
  ]);
  const unchanged = await (await request.get(`${studio}${source.test.id}/`, { headers })).json();
  expect(unchanged.blocks).toEqual(source.blocks);
  await page.close();
});

test('teacher applies a refreshed extraction to one reviewed question', async ({ browser, request }) => {
  const teacher = await login(request, 'teacher');
  const fixture = shell('import uuid; from copy import deepcopy; '
    + 'from apps.tests.models import ConversionJob, ConversionSource; '
    + 'from apps.tests.ai_converter import convert_document_to_test_data; '
    + 'from apps.tests.converter_batch import combine_converted; '
    + 'from tests.test_next93_document_converter import digital_pdf; '
    + 'data=digital_pdf(1,2); '
    + 'output=combine_converted([convert_document_to_test_data(data, "sample.pdf", "application/pdf", mode="quick")]); '
    + 'blocks=deepcopy(output["blocks"]); blocks[0]["questions"][1]["text"]="Keep my reviewed second question?"; '
    + 'output["blocks"][0]["questions"][0]["text"]="Fresh OCR for the first question?"; '
    + `job=ConversionJob.objects.create(owner_id=${teacher.user.id}, request_key=uuid.uuid4(), `
    + 'subject="uzbek", mode="auto", status="complete", retries=1, total_sources=1, completed_sources=1, '
    + 'output=output, review_draft={"revision":1,"based_on_retry":0,"blocks":blocks}); '
    + 'ConversionSource.objects.create(job=job, position=0, filename="sample.pdf", size=len(data), content=data); print(job.pk)');
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await authenticate(page, teacher.tokens);
  await page.goto('/teacher/ai-converter');
  await page.getByRole('button').filter({ hasText: new RegExp(`^#${fixture} ·`) }).click();
  const extracted = page.locator('.gx-converter__extracted');
  const first = extracted.locator('details').first();
  await first.locator('summary').click();
  await first.getByRole('button', { name: 'Apply the refreshed text and answers to this question' }).click();
  await expect(extracted.locator('summary')).toHaveText(['#1 Fresh OCR for the first question?', '#2 Keep my reviewed second question?']);
  await expect(page.getByText('Review draft is saved on the server', { exact: true })).toBeVisible();
  const job = await (await request.get(`${api}/api/v1/tests/conversion-jobs/${fixture}/`, { headers: auth(teacher.tokens) })).json();
  expect(job.review.blocks[0].questions.map(({ text }: { text: string }) => text))
    .toEqual(['Fresh OCR for the first question?', 'Keep my reviewed second question?']);
  await page.close();
});
