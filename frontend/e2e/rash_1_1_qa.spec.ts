import { test, expect, type Page } from '@playwright/test';
import path from 'node:path';
import fs from 'node:fs';

const QA_DIR = path.resolve(process.cwd(), '..', 'docs', 'rash-qa-1-1');

function ensureQaDir() {
  fs.mkdirSync(QA_DIR, { recursive: true });
}

const SYNTHETIC_SCAFFOLD = {
  schema_version: 'rash-manifest-1.0',
  identifier: 'synthetic-builder-preview-1-1',
  mode: 'full',
  revision: 'v1',
  attribution: 'GRANDEC Synthetic Fixture',
  title: 'Sintetik RASH 1.1 Imtihoni',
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
        subparts: ['Birinchi qism', 'Ikkinchi qism'],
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
    enrolled_subjects: role === 'student' ? ['uzbek', 'english'] : [],
    onboarding_completed: true,
    plan: 'PRO',
  };
  await page.addInitScript(({ isDark }) => {
    localStorage.setItem('lms_lang', 'uz');
    localStorage.setItem('theme_v2', isDark ? 'dark' : 'light');
    sessionStorage.setItem('lms_access', 'local-rash-1-1-token');
  }, { isDark: dark });
  await page.emulateMedia({ colorScheme: dark ? 'dark' : 'light' });

  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    if (p === '/api/auth/me/') return route.fulfill({ json: user });
    if (p.endsWith('/billing/entitlement/')) return route.fulfill({ json: { tier: 'pro', is_admin: role === 'admin', is_unlimited: true, limits: {} } });
    if (p.endsWith('/gamification/streak/')) return route.fulfill({ json: { current_streak: 4, xp_points: 1250, week_days: [] } });
    if (p === '/api/v1/rash/builder/scaffold/') return route.fulfill({ json: SYNTHETIC_SCAFFOLD });
    if (p === '/api/v1/rash/builder/inspect/') {
      return route.fulfill({
        json: {
          valid: false,
          blocking_count: 1,
          warning_count: 1,
          summary: { questions: 44, objective_fields: 49, passages: 3, missing_keys: 1, editorial_issues_count: 0, time_limit_minutes: 150, has_essay: true },
          categories: {},
          items: [
            { category: 'incomplete_keys', severity: 'blocking', question_number: 1, message: '1-savol uchun to‘g‘ri javob kaliti kiritilmagan.' },
            { category: 'missing_passages', severity: 'warning', question_number: 18, message: '18-savol matn parchasini tekshiring.' },
          ],
        },
      });
    }
    if (p === '/api/v1/rash/builder/question-bank/') {
      return route.fulfill({
        json: {
          count: 1,
          results: [{
            id: 700,
            test_id: 50,
            test_title: 'Sintetik RASH 1.1 Imtihoni',
            rash_label: '1',
            kind: 'single_choice',
            topic: 'fonetika',
            text: 'Qaysi qatorda unli tovushlar to‘g‘ri tasniflangan?',
            choices: [{ label: 'A', text: 'a, o, u' }, { label: 'B', text: 'b, d, g' }, { label: 'C', text: 'm, n, l' }, { label: 'D', text: 's, t, k' }],
            correct_choice: 'A',
            correct_answers: [],
            explanation: 'Unli tovushlar.',
            passage_title: '',
            fragment: '',
          }],
        },
      });
    }
    if (p === '/api/v1/rash/imports/') return route.fulfill({ json: { results: [] } });
    if (p === '/api/v1/rash/teacher/workspace/') {
      return route.fulfill({
        json: {
          my_exams: [{ id: 50, title: 'Sintetik RASH 1.1 Full Mock', status: 'published', mode: 'full', revision: 'v1', questions_count: 49, updated_at: '2026-12-03T10:00:00Z' }],
          assigned_exams: [{ assignment_id: 101, test_id: 50, title: '11-A Guruh Sinov', group_id: 7, group_name: '11-A Ona tili', due_date: '2026-12-10T18:00:00Z', live_url: '/api/v1/school/teacher/homeworks/101/live/', report_url: '/api/v1/teacher/studio/tests/50/report/?group=7' }],
          my_groups: [{ id: 7, name: '11-A Ona tili', subject: 'uzbek', student_count: 6, telegram_connected: true }],
          counts: { my_exams: 1, assigned_exams: 1, my_groups: 1, active_attempts: 2, completed_attempts: 3, pending_online_essays: 1, pending_external_claims: 1, certificates: 1 },
          pending_online_essays: [{ submission_id: 901, attempt_id: 501, student_name: 'Aziza Karimova', test_title: 'Sintetik RASH 1.1 Full Mock', word_count: 285, submitted_at: '2026-12-03T09:40:00Z', review_url: '/teacher/essays/901/review' }],
          pending_external_claims: [{ attempt_id: 502, student_name: 'Jasur Aliyev', test_title: 'Sintetik RASH 1.1 Full Mock', claim: '21.5', has_evidence: true, revision: 1, updated_at: '2026-12-03T09:50:00Z' }],
        },
      });
    }
    if (p === '/api/v1/teacher/studio/tests/50/report/') {
      return route.fulfill({
        json: {
          test_id: 50,
          title: 'Sintetik RASH 1.1 Full Mock',
          summary: { students_attempted: 3, average_percentage: 68.4, median_percentage: 71.0, pass_rate: 66.7 },
          student_question_matrix: {
            columns: ['1', '2', '3', '39', '40', '41'],
            rows: [
              { student_id: 6, student_name: 'Dilnoza Saidova', attempt_id: 601, result_id: 801, score: 86, correct_count: 42, total_questions: 49, cells: { '1': 'correct', '2': 'correct', '3': 'correct', '39': 'correct', '40': 'correct', '41': 'partial_multipart' } },
              { student_id: 4, student_name: 'Aziza Karimova', attempt_id: 602, result_id: 802, score: 52, correct_count: 25, total_questions: 49, cells: { '1': 'correct', '2': 'incorrect', '3': 'unanswered', '39': 'incorrect', '40': 'partial_multipart', '41': 'incorrect' } },
            ],
          },
          students_needing_support: [
            { student_id: 4, student_name: 'Aziza Karimova', attempt_id: 602, percentage: 52.0, weak_topics: ['sintaksis', 'adabiyot'] },
          ],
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
            test_title: 'Sintetik RASH 1.1 Full Mock',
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
            uzbek_rash_only_enforced: true,
            smart_builder_2_1: true,
            jmle_calibration_engine: true,
            telegram_outbox_diagnostics: true,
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
              title: 'Sintetik RASH 1.1 Full Mock',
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
          telegram_readiness: { connected_groups: 2, rash_outbox_by_status: { pending: 1, sent: 4, dead: 1 } },
          import_history: [],
        },
      });
    }
    if (p === '/api/v1/panel/rash/telegram-outbox/') {
      return route.fulfill({
        json: {
          counts_by_status: { pending: 1, sent: 4, dead: 1 },
          results: [{
            id: 42,
            event: 'rash_group_summary',
            status: 'dead',
            recipient_id: 2,
            recipient_email: 'teacher@grandec.test',
            dedup_key: 'rash-grp:101',
            attempts: 5,
            max_attempts: 5,
            last_error: 'Timeout contacting Telegram API',
            external_id: '',
            next_attempt_at: null,
            sent_at: null,
            created_at: '2026-12-03T09:00:00Z',
            can_retry: true,
          }],
        },
      });
    }
    if (p === '/api/v1/subjects/uzbek/center/') {
      return route.fulfill({
        json: {
          subject: 'uzbek',
          learning: { progress: { results_total: 2, average_30d: 78, trend: 6 }, topics: [], weak_topics: [{ topic: 'sintaksis', accuracy: 55 }], review_due: 4, review_total: 9 },
          areas: [{ area: 'fonetika', correct: 9, answered: 10, accuracy: 90 }, { area: 'sintaksis', correct: 11, answered: 20, accuracy: 55 }],
          tracks: [{ key: 'national_certificate', category: 'national_certificate', count: 1, tests: [{ id: 50, title: 'Sintetik RASH 1.1 Full Mock', questions: 49, time_limit_minutes: 150, attempted: true }] }],
          assigned_exams: [{ id: 50, title: '11-A Biriktirilgan RASH Sinov', questions: 49, time_limit_minutes: 150, mode: 'full', is_assigned: true, is_pro: false, attempted: false }],
          pro_exams: [{ id: 52, title: 'PRO RASH Mock #2', questions: 49, time_limit_minutes: 150, mode: 'full', is_assigned: false, is_pro: true, attempted: false }],
          practice_exams: [{ id: 51, title: 'RASH Mashq #1', questions: 49, time_limit_minutes: 90, mode: 'practice', is_assigned: false, is_pro: false, attempted: true }],
          full_mock_exams: [{ id: 50, title: '11-A Biriktirilgan RASH Sinov', questions: 49, time_limit_minutes: 150, mode: 'full', is_assigned: true, is_pro: false, attempted: false }],
          active_attempts: [],
          pending_reviews: [],
          certificates: [{ id: 77, certificate_number: 'GR-MOCK-2026-0001', test_title: 'Sintetik RASH 1.1 Full Mock', score: '71.40', level: 'A+', status: 'generated', verify_url: '/verify/GR-MOCK-2026-0001', download_url: '/api/certificates/77/download/' }],
          essays: { graded_count: 1, criteria: [{ criterion: 1, name: 'Mavzuning ochib berilishi', average: 1.5, count: 1, maximum: 2 }], recent: [{ id: 901, title: 'Ma’naviyat va ilm-fan', score: 19.5, max_score: 24, status: 'teacher_reviewed', teacher_verified: true }], assignments: [] },
          history: [],
          calibrated_grade_history: [{ result_id: 801, test_id: 50, title: 'Sintetik RASH 1.1 Full Mock', category: 'national_certificate', score_kind: 'calibrated_rash', percentage: 84, calibrated_score: 71.4, rash_level: 'A+', rash_state: 'final', calculated_at: '2026-12-03T09:30:00Z' }],
          raw_practice_history: [{ result_id: 802, test_id: 51, title: 'RASH Mashq #1', category: 'national_certificate', score_kind: 'raw_practice', percentage: 74, rash_state: 'practice', calculated_at: '2026-12-02T14:00:00Z' }],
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
          due_count: 2,
          mastered_count: 1,
          spaced_review_intervals_days: { '1': 1, '2': 3, '3': 7, '4': 14, '5': 30 },
          weak_topics: [{ topic: 'sintaksis', error_count: 2 }],
          available_exams: [{ test_id: 50, title: 'Sintetik RASH 1.1 Full Mock' }],
          mistakes: [{
            question_id: 402,
            question_number: 40,
            rash_label: '40a',
            question_text: 'G‘azal baytidagi badiiy san’atni yozing.',
            topic: 'adabiyot',
            test_id: 50,
            test_title: 'Sintetik RASH 1.1 Full Mock',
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
            box: 2,
            interval_days: 3,
            next_review_at: '2026-12-03T09:00:00Z',
            is_due: true,
            reviews: 1,
            lapses: 0,
            date: '2026-12-03T09:30:00Z',
          }],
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

test('RASH 1.1 Visual QA & interactive workflows across all 6 viewports (360, 390, 768, 1024, 1366, 1920px)', async ({ page }) => {
  ensureQaDir();

  // 1. Smart RASH Builder 2.1: Validation Inspector + Question Bank + Live Preview at 1366px
  const teacherErrors = await setupRole(page, 'teacher', false);
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/teacher/rash-builder');
  await page.getByRole('tab', { name: /3\. Tekshirish va tayinlash/ }).click();
  await expect(page.getByRole('button', { name: /Tekshirish/ })).toBeVisible();
  await page.getByRole('button', { name: /Tekshirish/ }).click();
  await expect(page.getByText(/Imtihon Validatsiya Inspektori/)).toBeVisible();
  await page.getByRole('tab', { name: /2\. Savollar/ }).click();
  await page.getByRole('tab', { name: /Qo‘lda tahrirlash/ }).click();
  await page.getByRole('button', { name: /Savollar banki/ }).click();
  await expect(page.getByText(/O‘zbek tili RASH Savollar Banki/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1368);
  await page.screenshot({ path: path.join(QA_DIR, 'builder-2-1-inspector-1366.png'), fullPage: false, animations: 'disabled' });

  // 2. Teacher Studio redirect from legacy /teacher/rash at 1920px & 360px
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto('/teacher/rash');
  await expect(page).toHaveURL(/\/teacher\/studio$/);
  await expect(page.getByRole('heading', { name: /Ustoz Studiyasi/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1922);
  await page.screenshot({ path: path.join(QA_DIR, 'teacher-analytics-matrix-1920.png'), fullPage: false, animations: 'disabled' });

  await page.setViewportSize({ width: 360, height: 800 });
  await expect(page.getByRole('heading', { name: /Ustoz Studiyasi/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(362);
  await page.screenshot({ path: path.join(QA_DIR, 'teacher-workspace-360.png'), fullPage: false, animations: 'disabled' });

  // 3. Essay Review Studio 2.1 side-by-side at 1024px
  await page.setViewportSize({ width: 1024, height: 900 });
  await page.goto('/teacher/essays/901/review');
  await expect(page.getByText(/Inline Annotations/)).toBeVisible();
  await expect(page.getByText('Chiroyli tashbeh')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1026);
  await page.screenshot({ path: path.join(QA_DIR, 'essay-studio-2-1-1024.png'), fullPage: false, animations: 'disabled' });
  expect(teacherErrors).toEqual([]);

  // 4. Admin RASH Release & Calibration redirect from legacy /panel/rash at 1366px (dark)
  const adminErrors = await setupRole(page, 'admin', true);
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto('/panel/rash');
  await expect(page).toHaveURL(/\/panel\/rash-admin$/);
  await expect(page.getByRole('heading', { name: /RASH Reliz va Kalibratsiya/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1368);
  await page.screenshot({ path: path.join(QA_DIR, 'admin-outbox-1366-dark.png'), fullPage: false, animations: 'disabled' });
  expect(adminErrors).toEqual([]);

  // 5. Student Uzbek Center Library & Mistake Notebook Spaced Review at 768px and 390px
  const studentErrors = await setupRole(page, 'student', false);
  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/uzbek');
    await expect(page.locator('#uzc-rash-library')).toHaveText(/Testlar/);
    await expect(page.getByText(/Box 2/)).toBeVisible();
    await expect(page.getByRole('button', { name: /Esladim/ })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 2);
    await page.screenshot({ path: path.join(QA_DIR, `student-uzbek-center-${width}.png`), fullPage: false, animations: 'disabled' });
  }
  expect(studentErrors).toEqual([]);
});

const F14_WIDTHS = [360, 390, 767, 768, 769, 820, 1024, 1366, 1920] as const;

async function assertCleanTopbarGeometry(
  page: Page,
  width: number,
  expectSubjectSwitcher: 'rail' | 'responsive' | 'none',
  label: string,
  shell: 'workspace' | 'panel' = 'workspace',
) {
  await expect
    .poll(
      async () => {
        const report = await page.evaluate(
          ({ w, expectSwitcher, shellKind }) => {
            const issues: string[] = [];
            const docOverflow = document.documentElement.scrollWidth - w;
            if (docOverflow > 1) issues.push(`horizontal overflow ${docOverflow}px`);

            const headerSel = shellKind === 'panel' ? 'header.panel-command-header' : 'header.app-topbar';
            const header = document.querySelector<HTMLElement>(headerSel);
            if (!header) return { issues: [`missing ${headerSel}`] };
            const hr = header.getBoundingClientRect();
            if (hr.width <= 0 || hr.height <= 0) issues.push('header not visible');
            if (hr.right > w + 1) issues.push(`header right ${hr.right.toFixed(1)} > viewport ${w}`);

            if (w >= 768) {
              const sidebar = document.querySelector<HTMLElement>('aside.sidebar');
              if (sidebar) {
                const sr = sidebar.getBoundingClientRect();
                if (sr.right > hr.left + 1) {
                  issues.push(`sidebar (${sr.right.toFixed(1)}) overlaps topbar (${hr.left.toFixed(1)})`);
                }
              }
            }

            const inner = shellKind === 'panel'
              ? header
              : header.querySelector<HTMLElement>('.topbar-inner');
            if (!inner) return { issues: [...issues, 'missing .topbar-inner'] };

            const visibleSections = Array.from(inner.children)
              .map((el) => ({ el: el as HTMLElement, rect: el.getBoundingClientRect() }))
              .filter(({ el, rect }) => getComputedStyle(el).display !== 'none' && rect.width > 0 && rect.height > 0);

            for (let i = 0; i < visibleSections.length; i++) {
              const s = visibleSections[i];
              if (s.rect.top < hr.top - 1 || s.rect.bottom > hr.bottom + 1) {
                issues.push(
                  `topbar section #${i} overflows vertically (${s.rect.top.toFixed(1)}..${s.rect.bottom.toFixed(1)} vs header ${hr.top.toFixed(1)}..${hr.bottom.toFixed(1)})`,
                );
              }
              if (s.rect.left < hr.left - 1 || s.rect.right > hr.right + 1) {
                issues.push(
                  `topbar section #${i} overflows horizontally (${s.rect.left.toFixed(1)}..${s.rect.right.toFixed(1)} vs header ${hr.left.toFixed(1)}..${hr.right.toFixed(1)})`,
                );
              }
              if (i > 0) {
                const prev = visibleSections[i - 1];
                const horizOverlap = Math.min(prev.rect.right, s.rect.right) - Math.max(prev.rect.left, s.rect.left);
                const vertOverlap = Math.min(prev.rect.bottom, s.rect.bottom) - Math.max(prev.rect.top, s.rect.top);
                if (horizOverlap > 1 && vertOverlap > 1) {
                  issues.push(
                    `topbar section #${i - 1} right (${prev.rect.right.toFixed(1)}) overlaps section #${i} left (${s.rect.left.toFixed(1)})`,
                  );
                }
              }
            }

            const visibleSwitchers = Array.from(document.querySelectorAll<HTMLElement>('.subject-switcher-scroll')).filter(
              (el) => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              },
            );

            if (expectSwitcher !== 'none') {
              if (visibleSwitchers.length !== 1) {
                issues.push(`expected 1 visible subject switcher, found ${visibleSwitchers.length}`);
              } else {
                const sw = visibleSwitchers[0];
                const root = sw.closest<HTMLElement>('.subject-switcher-root');
                const goal = root?.querySelector<HTMLElement>('.subject-goal-control');
                const swr = sw.getBoundingClientRect();
                const inRail = expectSwitcher === 'rail' || w < 1280;

                if (inRail) {
                  const rail = sw.closest<HTMLElement>('.gx-subject-rail');
                  if (!rail) {
                    issues.push(`expected switcher inside .gx-subject-rail at ${w}px`);
                  } else {
                    const rr = rail.getBoundingClientRect();
                    if (hr.bottom > rr.top + 1) {
                      issues.push(`topbar bottom (${hr.bottom.toFixed(1)}) overlaps subject rail top (${rr.top.toFixed(1)})`);
                    }
                    if (rr.right > w + 1) {
                      issues.push(`subject rail right (${rr.right.toFixed(1)}) exceeds viewport ${w}`);
                    }
                  }
                } else {
                  if (!header.contains(sw)) {
                    issues.push(`expected inline switcher inside topbar at ${w}px`);
                  }
                  if (swr.top < hr.top - 1 || swr.bottom > hr.bottom + 1) {
                    issues.push(
                      `inline switcher overflows topbar vertically (${swr.top.toFixed(1)}..${swr.bottom.toFixed(1)} vs ${hr.top.toFixed(1)}..${hr.bottom.toFixed(1)})`,
                    );
                  }
                }

                if (goal) {
                  const gr = goal.getBoundingClientRect();
                  if (gr.width <= 0 || gr.height <= 0) {
                    issues.push('exam goal selector not visible');
                  } else {
                    const horizOverlap = Math.min(swr.right, gr.right) - Math.max(swr.left, gr.left);
                    const vertOverlap = Math.min(swr.bottom, gr.bottom) - Math.max(swr.top, gr.top);
                    if (horizOverlap > 1 && vertOverlap > 1) {
                      issues.push(
                        `subject pills (${swr.left.toFixed(1)}..${swr.right.toFixed(1)}, ${swr.top.toFixed(1)}..${swr.bottom.toFixed(1)}) overlap exam goal (${gr.left.toFixed(1)}..${gr.right.toFixed(1)}, ${gr.top.toFixed(1)}..${gr.bottom.toFixed(1)})`,
                      );
                    }
                    if (gr.right > w + 1) {
                      issues.push(`exam goal right (${gr.right.toFixed(1)}) exceeds viewport ${w}`);
                    }
                  }
                }
              }
            } else if (visibleSwitchers.length > 0) {
              issues.push(`unexpected visible subject switcher (${visibleSwitchers.length}) on non-student workspace`);
            }

            return { issues };
          },
          { w: width, expectSwitcher: expectSubjectSwitcher, shellKind: shell },
        );
        return report.issues;
      },
      { message: `${label} @ ${width}px`, timeout: 2000 },
    )
    .toEqual([]);
}

for (const theme of ['light', 'dark'] as const) {
  test(`F-14 global Layout topbar has zero overlap across 9 viewports (${theme} theme: student, teacher, admin, TMA)`, async ({ browser }) => {
    ensureQaDir();
    const isDark = theme === 'dark';

    // Student workspace (/uzbek — 5-item topbar nav + SubjectSwitcher rail below)
    const studentCtx = await browser.newContext();
    const studentPage = await studentCtx.newPage();
    const studentErrors = await setupRole(studentPage, 'student', isDark);
    await studentPage.setViewportSize({ width: 768, height: 900 });
    await studentPage.goto('/uzbek');
    await expect(studentPage.locator('#uzc-rash-library')).toHaveText(/Testlar/);
    for (const width of F14_WIDTHS) {
      await studentPage.setViewportSize({ width, height: 900 });
      await assertCleanTopbarGeometry(studentPage, width, 'rail', `student/${theme}`);
      if (
        (theme === 'light' && [768, 820, 1024, 1366, 1920].includes(width))
        || (theme === 'dark' && [768, 1366].includes(width))
      ) {
        const suffix = isDark ? '-dark' : '';
        const name = width === 768 && !isDark
          ? 'student-uzbek-center-768.png'
          : `f14-student-${width}${suffix}.png`;
        await studentPage.screenshot({ path: path.join(QA_DIR, name), fullPage: false, animations: 'disabled' });
      }
    }
    expect(studentErrors).toEqual([]);
    await studentCtx.close();

    // Teacher workspace (/teacher/rash redirects to /teacher/studio — context title + workspace badge)
    const teacherCtx = await browser.newContext();
    const teacherPage = await teacherCtx.newPage();
    const teacherErrors = await setupRole(teacherPage, 'teacher', isDark);
    await teacherPage.setViewportSize({ width: 768, height: 900 });
    await teacherPage.goto('/teacher/rash');
    await expect(teacherPage).toHaveURL(/\/teacher\/studio$/);
    await expect(teacherPage.getByRole('heading', { name: /Ustoz Studiyasi/ })).toBeVisible();
    for (const width of F14_WIDTHS) {
      await teacherPage.setViewportSize({ width, height: 900 });
      await assertCleanTopbarGeometry(teacherPage, width, 'none', `teacher/${theme}`);
      if (width === 768 && isDark) {
        await teacherPage.screenshot({ path: path.join(QA_DIR, 'f14-teacher-768-dark.png'), fullPage: false, animations: 'disabled' });
      }
    }
    expect(teacherErrors).toEqual([]);
    await teacherCtx.close();

    // Admin workspace (/panel/rash redirects to /panel/rash-admin inside AdminCommandShell)
    const adminCtx = await browser.newContext();
    const adminPage = await adminCtx.newPage();
    const adminErrors = await setupRole(adminPage, 'admin', isDark);
    await adminPage.setViewportSize({ width: 768, height: 900 });
    await adminPage.goto('/panel/rash');
    await expect(adminPage).toHaveURL(/\/panel\/rash-admin$/);
    await expect(adminPage.getByRole('heading', { name: /RASH Reliz va Kalibratsiya/ })).toBeVisible();
    for (const width of F14_WIDTHS) {
      await adminPage.setViewportSize({ width, height: 900 });
      await assertCleanTopbarGeometry(adminPage, width, 'none', `admin/${theme}`, 'panel');
      if (width === 768 && !isDark) {
        await adminPage.screenshot({ path: path.join(QA_DIR, 'f14-admin-768.png'), fullPage: false, animations: 'disabled' });
      }
    }
    expect(adminErrors).toEqual([]);
    await adminCtx.close();

    // Telegram Mini App (/tma — standalone shell, zero regression at mobile widths)
    const tmaCtx = await browser.newContext();
    const tmaPage = await tmaCtx.newPage();
    const tmaErrors = await setupRole(tmaPage, 'student', isDark);
    await tmaPage.route('**/tma/api/tests/11/start/?runner=structured', (route) => route.fulfill({
      json: { attempt_id: 87, attempt_status: 'in_progress', structured_exam: true },
    }));
    await tmaPage.route('**/api/tests/attempts/87/', (route) => route.fulfill({
      json: {
        id: 87,
        test_title: 'RASH · Synthetic TMA Mock',
        remaining_seconds: 5400,
        status: 'in_progress',
        structure: [{
          section_id: 4,
          code: 'WRITING',
          name: 'Esse',
          duration_minutes: 0,
          parts: [{
            id: 7,
            number: '1',
            title: 'Esse',
            groups: [{ id: 9, title: 'Esse', instructions: '', answer_rule: '', passage_id: null, image_url: '', options_label: '' }],
          }],
        }],
        questions: [{
          id: 2,
          group_id: 9,
          section_id: 4,
          question_type: 'WRITTEN',
          text: 'Ma’naviyat va ilm-fan uyg‘unligi haqida mulohaza yozing.',
          written_text: 'Ilm-fan insoniyat taraqqiyotining asosidir.',
          config: { number: 45, rash_label: '45' },
          choices: [],
        }],
      },
    }));
    for (const width of [360, 390]) {
      await tmaPage.setViewportSize({ width, height: 844 });
      await tmaPage.goto('/tma/?test=11');
      await expect(tmaPage.locator('textarea')).toBeVisible();
      expect(await tmaPage.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 2);
      if (width === 390 && isDark) {
        await tmaPage.screenshot({ path: path.join(QA_DIR, 'f14-tma-390-dark.png'), fullPage: false, animations: 'disabled' });
      }
    }
    expect(tmaErrors).toEqual([]);
    await tmaCtx.close();
  });
}
