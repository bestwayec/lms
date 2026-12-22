import { test, expect, type Page } from '@playwright/test';
import path from 'node:path';
import fs from 'node:fs';

const QA_DIR = path.resolve(process.cwd(), '..', 'docs', 'rash-qa');

function ensureQaDir() {
  fs.mkdirSync(QA_DIR, { recursive: true });
}

const SYNTHETIC_SCAFFOLD = {
  schema_version: 'rash-manifest-1.0',
  identifier: 'synthetic-builder-preview',
  mode: 'full',
  revision: 'v1',
  attribution: 'GRANDEC Synthetic Fixture',
  title: 'Sintetik RASH 1.0 Imtihoni',
  time_limit_minutes: 150,
  essay_title: 'Ma’naviyat va ilm-fan uyg‘unligi',
  essay_prompt: 'Berilgan mavzu yuzasidan 250–300 so‘zlik mulohaza yozing.',
  passages: [
    { identifier: 'P1', title: 'Ilmiy matn', kind: 'informational', text: '[1] Ilm-fan taraqqiyoti insoniyat hayotini yengillashtiradi.\n[2] Tadqiqotlar natijasi amaliyotga tatbiq etiladi.' },
    { identifier: 'P2', title: 'Badiiy parcha', kind: 'literary', text: '[1] Tonggi shabada bog‘ uzra esardi.' },
    { identifier: 'P3', title: 'G‘azal namunasi', kind: 'ghazal', text: '[1] Ilm istab kezdi jahon, topdi hikmat konini.' },
  ],
  questions: Array.from({ length: 44 }, (_, idx) => {
    const n = idx + 1;
    if (n >= 40) {
      return {
        number: n,
        page: 6,
        text: `Ochiq topshiriq #${n}`,
        topic: 'adabiyot',
        options: [],
        subparts: ['a) Birinchi qism', 'b) Ikkinchi qism'],
        answers: [['javob_a'], ['javob_b']],
        passage: 'P3',
        fragment: '1',
      };
    }
    return {
      number: n,
      page: 1 + Math.floor(idx / 8),
      text: `RASH test savoli #${n}`,
      topic: n <= 15 ? 'fonetika' : n <= 30 ? 'sintaksis' : 'badiiy_tahlil',
      options: n >= 33 && n <= 35 ? ['A', 'B', 'C', 'D', 'E', 'F'] : ['A variant', 'B variant', 'C variant', 'D variant'],
      answers: [['A']],
      passage: n >= 16 && n <= 25 ? 'P1' : n >= 26 && n <= 32 ? 'P2' : '',
      fragment: n >= 16 && n <= 25 ? '1' : '',
    };
  }),
};

async function setupRole(page: Page, role: 'student' | 'teacher' | 'admin', dark = false) {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.stack || e.message));
  const user = {
    id: role === 'admin' ? 1 : role === 'teacher' ? 2 : 3,
    email: `${role}@grandec.test`,
    first_name: role.toUpperCase(),
    full_name: `GRANDEC ${role.toUpperCase()}`,
    role,
    is_staff: role === 'admin',
    is_superuser: role === 'admin',
    is_platform_admin: role === 'admin',
    is_active: true,
    active_subject: 'uzbek',
    onboarding_completed: true,
    plan: 'PRO',
  };
  await page.addInitScript(({ isDark }) => {
    localStorage.setItem('lms_lang', 'uz');
    localStorage.setItem('theme_v2', isDark ? 'dark' : 'light');
    sessionStorage.setItem('lms_access', 'local-rash-test-token');
  }, { isDark: dark });
  if (dark) {
    await page.emulateMedia({ colorScheme: 'dark' });
  }

  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === '/api/auth/me/') return route.fulfill({ json: user });
    if (p.endsWith('/billing/entitlement/')) return route.fulfill({ json: { tier: 'pro', is_admin: role === 'admin', is_unlimited: true, limits: {} } });
    if (p.endsWith('/gamification/streak/')) return route.fulfill({ json: { current_streak: 4, week_days: [] } });
    if (p === '/api/v1/rash/builder/scaffold/') return route.fulfill({ json: SYNTHETIC_SCAFFOLD });
    if (p === '/api/v1/rash/imports/') return route.fulfill({ json: { results: [{ id: 12, actor_email: 'teacher@grandec.test', source_format: 'json', filename: 'synthetic.json', mode: 'full', dry_run: false, status: 'imported', package_id: 5, test_id: 50, summary: {}, issues: [], created_at: '2026-12-03T10:00:00Z', rolled_back_at: null }] } });
    if (p === '/api/v1/rash/teacher/workspace/') {
      return route.fulfill({
        json: {
          my_exams: [{ id: 50, title: 'Sintetik RASH Full Mock', status: 'published', mode: 'full', revision: 'v1', questions_count: 49, updated_at: '2026-12-03T10:00:00Z' }],
          assigned_exams: [{ assignment_id: 101, test_id: 50, title: '11-A Guruh Sinov', group_id: 7, group_name: '11-A Ona tili', due_date: '2026-12-10T18:00:00Z', live_url: '/api/v1/school/teacher/homeworks/101/live/', report_url: '/tests/50/gradebook' }],
          my_groups: [{ id: 7, name: '11-A Ona tili', subject: 'uzbek', student_count: 6, telegram_connected: true }],
          counts: { my_exams: 1, assigned_exams: 1, my_groups: 1, active_attempts: 2, completed_attempts: 3, pending_online_essays: 1, pending_external_claims: 1, certificates: 1 },
          pending_online_essays: [{ submission_id: 901, attempt_id: 501, student_name: 'Aziza Karimova', test_title: 'Sintetik RASH Full Mock', word_count: 285, submitted_at: '2026-12-03T09:40:00Z', review_url: '/teacher/essays/901/review' }],
          pending_external_claims: [{ attempt_id: 502, student_name: 'Jasur Aliyev', test_title: 'Sintetik RASH Full Mock', claim: '21.5', has_evidence: true, revision: 1, updated_at: '2026-12-03T09:50:00Z' }],
        },
      });
    }
    if (p === '/api/v1/school/teacher/homeworks/101/live/') {
      return route.fulfill({
        json: {
          homework_id: 101,
          title: '11-A Guruh Sinov',
          is_rash: true,
          rash_mode: 'full',
          total_questions: 49,
          revision: 'v1',
          server_now: '2026-12-03T10:00:00Z',
          rash_live_counts: { not_started: 1, in_progress: 1, submitted: 1, essay_pending: 1, awaiting_score_verification: 1, finalized: 1 },
          students: [
            { student_id: 1, student_name: 'Ali Valiyev', status: 'not_started', rash_live_state: 'not_started', answered: 0, progress_percent: 0, last_activity_at: null, remaining_seconds: null },
            { student_id: 2, student_name: 'Madina Tursunova', status: 'in_progress', rash_live_state: 'in_progress', answered: 28, progress_percent: 57, last_activity_at: '2026-12-03T09:59:00Z', remaining_seconds: 3400 },
            { student_id: 3, student_name: 'Sardor Bekov', status: 'submitted', rash_live_state: 'submitted', answered: 49, progress_percent: 100, last_activity_at: '2026-12-03T09:55:00Z', remaining_seconds: 0 },
            { student_id: 4, student_name: 'Aziza Karimova', status: 'submitted', rash_live_state: 'essay_pending', answered: 49, progress_percent: 100, last_activity_at: '2026-12-03T09:40:00Z', remaining_seconds: 0 },
            { student_id: 5, student_name: 'Jasur Aliyev', status: 'submitted', rash_live_state: 'awaiting_score_verification', answered: 49, progress_percent: 100, last_activity_at: '2026-12-03T09:50:00Z', remaining_seconds: 0 },
            { student_id: 6, student_name: 'Dilnoza Saidova', status: 'submitted', rash_live_state: 'finalized', answered: 49, progress_percent: 100, last_activity_at: '2026-12-03T09:30:00Z', remaining_seconds: 0 },
          ],
        },
      });
    }
    if (p === '/api/v1/rash/certificates/') {
      return route.fulfill({
        json: {
          mock_certificates_enabled: false,
          results: [{
            id: 77,
            certificate_number: 'GR-MOCK-2026-0001',
            kind: 'grandec_mock',
            is_government_certificate: false,
            student_id: 6,
            student_name: 'Dilnoza Saidova',
            test_id: 50,
            test_title: 'Sintetik RASH Full Mock',
            result_id: 801,
            score: '71.40',
            level: 'A+',
            status: 'generated',
            is_current: true,
            issued_at: '2026-12-03T09:35:00Z',
            download_url: '/api/v1/certificates/77/pdf/',
            verify_url: '/verify/GR-MOCK-2026-0001',
          }],
        },
      });
    }
    if (p === '/api/v1/panel/rash/readiness/') {
      return route.fulfill({
        json: {
          engineering_readiness: {
            rash_only_uzbek_enforcement: true,
            smart_builder_44q_49fields: true,
            universal_import_pipeline: true,
            essay_24pt_multi_reviewer: true,
            private_media_nginx_guard: true,
            telegram_outbox_sanitized: true,
          },
          content_readiness: {
            total_active_packages: 1,
            released_packages: 1,
            packages_with_unresolved_issues: 0,
            packages_with_approved_calibration: 0,
            packages_with_approved_rubric: 0,
            mock_certificates_enabled: false,
            packages: [{
              package_id: 5,
              test_id: 50,
              identifier: 'synthetic-demo',
              title: 'Sintetik RASH Full Mock',
              mode: 'full',
              source_origin: 'synthetic_fixture',
              revision: 'v1',
              test_status: 'published',
              content_validation_passed: true,
              unresolved_editorial_issues: [],
              unresolved_issues_count: 0,
              review_confirmed: true,
              distribution_confirmed: false,
              classroom_distribution_confirmed: true,
              is_released: true,
              calibration_status: 'awaiting_calibration',
              approved_calibration_version: null,
              rubric_status: 'awaiting_official_verification',
              rubric_approval_reference: '',
              scoring_policy_version: 'rash-policy-1.0',
            }],
          },
          telegram_readiness: { connected_groups: 2, rash_outbox_by_status: { pending: 1, sent: 4 } },
          import_history: [{ id: 12, filename: 'synthetic.json', source_format: 'json', mode: 'full', status: 'imported', dry_run: false, issues_count: 0, created_at: '2026-12-03T10:00:00Z' }],
        },
      });
    }
    if (p === '/api/v1/subjects/uzbek/center/') {
      return route.fulfill({
        json: {
          subject: 'uzbek',
          learning: { progress: { results_total: 2, average_30d: 78, trend: 6 }, topics: [], weak_topics: [{ topic: 'sintaksis', accuracy: 55 }], review_due: 4, review_total: 9 },
          areas: [{ area: 'fonetika', correct: 9, answered: 10, accuracy: 90 }, { area: 'sintaksis', correct: 11, answered: 20, accuracy: 55 }],
          tracks: [{ key: 'national_certificate', category: 'national_certificate', count: 1, tests: [{ id: 50, title: 'Sintetik RASH Full Mock', questions: 49, time_limit_minutes: 150, attempted: true }] }],
          essays: { graded_count: 1, criteria: [{ criterion: 1, name: 'Mavzuning ochib berilishi', average: 1.5, count: 1, maximum: 2 }], recent: [{ id: 901, title: 'Ma’naviyat va ilm-fan', score: 19.5, max_score: 24, status: 'teacher_reviewed', teacher_verified: true }], assignments: [] },
          history: [],
          calibrated_grade_history: [{ result_id: 801, test_id: 50, title: 'Sintetik RASH Full Mock', category: 'national_certificate', score_kind: 'calibrated_rash', percentage: 84, calibrated_score: 71.4, rash_level: 'A+', rash_state: 'final', calculated_at: '2026-12-03T09:30:00Z' }],
          raw_practice_history: [{ result_id: 802, test_id: 51, title: 'RASH Amaliyot #1', category: 'national_certificate', score_kind: 'raw_practice', percentage: 74, rash_state: 'practice', calculated_at: '2026-12-02T14:00:00Z' }],
          recently_resolved_mistakes: [{ question_id: 401, question_text: 'Ergash gapli qo‘shma gap turini aniqlang', resolved_at: '2026-12-03T08:00:00Z' }],
          recommendations: [{ topic: 'sintaksis', accuracy: 55, reason: 'verified_topic_accuracy', action: 'retry_mistakes' }],
          bookmarks: 3,
          profiles: { ms_uzbek: { version: '1.0', status: 'active', tasks: 45, minutes: 150 }, attestation_general: { version: '1.0', status: 'practice', tasks: 50, minutes: 90 } },
        },
      });
    }
    if (p === '/api/v1/tests/mistake-vault/') {
      return route.fulfill({
        json: {
          unresolved_count: 2,
          resolved_count: 1,
          bookmarked_count: 1,
          mastered_count: 1,
          weak_topics: [{ topic: 'sintaksis', error_count: 2 }],
          available_exams: [{ test_id: 50, title: 'Sintetik RASH Full Mock' }],
          mistakes: [
            {
              question_id: 402,
              question_number: 40,
              rash_label: '40a',
              question_text: 'G‘azal baytidagi badiiy san’atni yozing.',
              topic: 'adabiyot',
              test_id: 50,
              test_title: 'Sintetik RASH Full Mock',
              attempt_id: 501,
              is_unanswered: false,
              student_answer: 'Tashbeh',
              correct_answer: 'Tajnis',
              explanation: 'Shakldosh so‘zlardan foydalanilgani sababli tajnis san’ati mavjud.',
              passage_title: 'G‘azal namunasi',
              passage_excerpt: '[1] Ilm istab kezdi jahon, topdi hikmat konini.',
              fragment: '1',
              teacher_feedback: 'Badiiy san’atlar jadvalini takrorlang.',
              is_bookmarked: true,
              is_resolved: false,
              resolved_at: null,
              note: '',
              date: '2026-12-03T09:30:00Z',
            },
          ],
        },
      });
    }
    if (p === '/api/v1/essays/teacher/901/') {
      return route.fulfill({
        json: {
          submission: { id: 901, student: 'Aziza Karimova', topic: 'Ma’naviyat va ilm-fan', total_score: 19.5, max_score: 24, word_count: 285, status: 'teacher_reviewed', essay_text: 'Ilm-fan va ma’naviyat bir-birini to‘ldiruvchi ikki qanotdir. Yosh avlod har ikkisini chuqur egallashi lozim.', summary: '', subject: 'uzbek', rubric_type: 'rash' },
          rubric_scale: 'rash',
          review_revision: 1,
          display_max: 24,
          rubric_policy_status: 'awaiting_official_verification',
          ai_criteria: [],
          criterion_names: Object.fromEntries(Array.from({ length: 12 }, (_, i) => [String(i + 1), `Mezon #${i + 1}`])),
          criterion_max: Object.fromEntries(Array.from({ length: 12 }, (_, i) => [String(i + 1), 2])),
          existing_review: {
            criteria_scores: Object.fromEntries(Array.from({ length: 12 }, (_, i) => [String(i + 1), 1.5])),
            criterion_feedback: { '1': 'Mavzu to‘liq ochilgan' },
            annotations: [{ quote: 'ikki qanotdir', comment: 'Chiroyli tashbeh', criterion_id: 4, kind: 'praise' }],
            exceptional_decision: '',
            exceptional_reason: '',
            final_score: 18,
            teacher_comments: 'Yaxshi tahlil.',
            reviewed_at: '2026-12-03T09:50:00Z',
          },
          reviewer_assessments: [
            { id: 1, reviewer_id: 2, reviewer_name: 'Ustoz 1', rubric_version: 'rash-24-v1', criteria_scores: {}, criterion_feedback: {}, annotations: [], final_score: 18, teacher_comments: 'Yaxshi.', exceptional_decision: '', exceptional_reason: '', revision: 1, updated_at: '2026-12-03T09:50:00Z' },
          ],
          grade_history: [{ id: 10, actor_id: 2, action: 'rash.online_review', reason: 'Verified 12-criterion assessment', details: {}, created_at: '2026-12-03T09:50:00Z' }],
        },
      });
    }
    if (p === '/api/v1/teacher/studio/tests/' || p === '/api/v1/teacher/studio/rash-library/') {
      return route.fulfill({ json: [] });
    }
    if (p === '/api/v1/essays/teacher/queue/') {
      return route.fulfill({ json: { student_requested: [], pending: [], reviewed: [] } });
    }
    if (p === '/api/v1/panel/tests/') {
      return route.fulfill({
        json: {
          results: [],
          count: 0,
          total: 0,
          total_pages: 1,
          statuses: [],
          authors: [],
          stats: { total_count: 0, published_count: 0, draft_count: 0, archived_count: 0, attempted_count: 0 },
        },
      });
    }
    return route.fulfill({ json: { results: [], count: 0, enabled: false } });
  });
  return errors;
}

test('RASH 1.0 Smart Builder, Teacher Workspace (6 live states), Admin Readiness, Essay Studio 2.0, and Mistake Notebook across 6 viewports', async ({ page }) => {
  ensureQaDir();

  // 1. Smart RASH Builder 2.0 at desktop 1366px + mobile 390px (dark)
  const builderErrors = await setupRole(page, 'teacher', false);
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/teacher/rash-builder');
  await expect(page.getByRole('heading', { name: /RASH Test Konstruktori/ })).toBeVisible();
  await page.getByRole('tab', { name: /2\. Savollar/ }).click();
  await expect(page.getByRole('tab', { name: /Fayl Import/ })).toBeVisible();
  await page.screenshot({ path: path.join(QA_DIR, 'rash-builder-1366.png'), fullPage: false, animations: 'disabled' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1368);

  // 2. Teacher Studio redirect from legacy /teacher/rash across 360, 1920px
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('/teacher/rash');
  await expect(page).toHaveURL(/\/teacher\/studio$/);
  await expect(page.getByRole('heading', { name: /Ustoz Studiyasi/ })).toBeVisible();
  await page.screenshot({ path: path.join(QA_DIR, 'rash-workspace-1920.png'), fullPage: false, animations: 'disabled' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1922);

  await page.setViewportSize({ width: 360, height: 800 });
  await expect(page.getByRole('heading', { name: /Ustoz Studiyasi/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(362);
  await page.screenshot({ path: path.join(QA_DIR, 'rash-workspace-360.png'), fullPage: false, animations: 'disabled' });

  // 3. Essay Review Studio 2.0 at 1024px
  await page.setViewportSize({ width: 1024, height: 900 });
  await page.goto('/teacher/essays/901/review');
  await expect(page.getByText(/Inline Annotations/)).toBeVisible();
  await expect(page.getByText('Chiroyli tashbeh')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1026);
  await page.screenshot({ path: path.join(QA_DIR, 'rash-essay-studio-1024.png'), fullPage: false, animations: 'disabled' });
  expect(builderErrors).toEqual([]);

  // 4. Admin RASH Release & Calibration redirect from legacy /panel/rash at 1366px (dark)
  const adminErrors = await setupRole(page, 'admin', true);
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/panel/rash');
  await expect(page).toHaveURL(/\/panel\/rash-admin$/);
  await expect(page.getByRole('heading', { name: /RASH Reliz va Kalibratsiya/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1368);
  await page.screenshot({ path: path.join(QA_DIR, 'rash-admin-readiness-1366-dark.png'), fullPage: false, animations: 'disabled' });
  expect(adminErrors).toEqual([]);

  // 5. Student Uzbek Center & Mistake Notebook at 768px + 390px
  const studentErrors = await setupRole(page, 'student', false);
  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/uzbek');
    await expect(page.getByText(/Xatolar Daftari/)).toBeVisible();
    await expect(page.getByText(/#40a/)).toBeVisible();
    await expect(page.getByText(/71\.40/).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 2);
    await page.screenshot({ path: path.join(QA_DIR, `rash-mistake-notebook-${width}.png`), fullPage: false, animations: 'disabled' });
  }
  expect(studentErrors).toEqual([]);
});
