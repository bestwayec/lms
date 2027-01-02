import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { formatGradeLabel } from '../src/lib/gradeFormat.ts';
import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('translations.json has 100% uz/ru/en symmetry, placeholder parity, and all Stage 1-3 keys', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)]
      .map((m) => m[0])
      .sort()
      .join('|');

  const requiredKeys = [
    'grade_not_passed',
    'panel_cmd_placeholder',
    'sp_exam_type_topic_practice',
    'sp_is_free_toggle',
    'sp_topic_selector_label',
    'sp_topic_auto_option',
    'sp_load_topic_template_btn',
    'sp_topic_template_loaded',
    'pt_topic_manager_btn',
    'pt_topic_manager_title',
    'pt_topic_manager_desc',
    'pt_topic_add_btn',
    'eco_err_drill_requires_plan',
    'eco_err_no_drill_questions',
    'eco_err_drill_generic',
    'eco_cta_choose_plan',
    'eco_cta_go_exams',
    'eco_topic_coming_soon',
    'eco_topic_packs_and_questions',
    'eco_topic_questions_only',
    'eco_topic_locked_questions',
    'eco_drawer_packs_title',
    'eco_drawer_quick_drill_title',
    'eco_drawer_start_drill_btn',
    'take_instant_check_toggle',
    'take_instant_check_btn',
    'take_instant_correct',
    'take_instant_wrong',
    'take_instant_correct_answer',
    'pset_key_configured_yes',
    'pset_key_configured_no',
    'pset_diag_ok',
    'pset_diag_missing_key',
    'pset_diag_invalid_key',
    'pset_diag_insufficient_credits',
    'pset_diag_rate_limited',
    'pset_diag_timeout',
    'pset_diag_upstream',
  ];

  for (const key of requiredKeys) {
    assert.ok(key in data.uz, `Missing required i18n key: ${key}`);
    for (const lang of ['uz', 'ru', 'en'] as const) {
      const val = data[lang][key];
      assert.ok(typeof val === 'string' && val.trim().length > 0, `${lang}.${key} must be non-empty`);
      assert.doesNotMatch(val, /\b(usdt|bitcoin|btc|eth|crypto|toncoin)\b/i, `Forbidden crypto term in ${lang}.${key}`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }

  // Admin search placeholder must NOT contain duplicate "(Ctrl+K)" text alongside ⌘K badge
  for (const lang of ['uz', 'ru', 'en'] as const) {
    assert.doesNotMatch(data[lang].panel_cmd_placeholder, /Ctrl\+K/i, `${lang}.panel_cmd_placeholder must not include (Ctrl+K)`);
  }

  assert.equal(data.uz.grade_not_passed, 'O‘tilmadi');
  assert.equal(data.ru.grade_not_passed, 'Не сдан');
  assert.equal(data.en.grade_not_passed, 'Not passed');
});

test('formatGradeLabel localizes raw Fail across uz/ru/en and preserves valid certificate grades', () => {
  const uzT = (k: string, fb?: string) => (k === 'grade_not_passed' ? 'O‘tilmadi' : fb || k);
  const ruT = (k: string, fb?: string) => (k === 'grade_not_passed' ? 'Не сдан' : fb || k);
  const enT = (k: string, fb?: string) => (k === 'grade_not_passed' ? 'Not passed' : fb || k);

  assert.equal(formatGradeLabel('Fail', uzT), 'O‘tilmadi');
  assert.equal(formatGradeLabel('fail', ruT), 'Не сдан');
  assert.equal(formatGradeLabel('FAILED', enT), 'Not passed');
  assert.equal(formatGradeLabel('A+', uzT), 'A+');
  assert.equal(formatGradeLabel('B', uzT), 'B');
  assert.equal(formatGradeLabel(null, uzT), '');
});

test('TopicsShell maps drill error codes cleanly, renders Topic Packs + Quick Drill drawer, and never leaks raw codes', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/pages/TopicsShell.tsx'), 'utf8');

  assert.match(src, /DRILL_REQUIRES_PLAN/, 'TopicsShell must handle DRILL_REQUIRES_PLAN');
  assert.match(src, /NO_DRILL_QUESTIONS/, 'TopicsShell must map NO_DRILL_QUESTIONS');
  assert.match(src, /eco_err_drill_requires_plan/, 'TopicsShell must localize DRILL_REQUIRES_PLAN');
  assert.match(src, /eco_err_no_drill_questions/, 'TopicsShell must localize NO_DRILL_QUESTIONS');
  assert.match(src, /eco_topic_coming_soon/, 'TopicsShell must show coming soon for empty topics');
  assert.match(src, /eco_drawer_packs_title/, 'TopicsShell must render Topic Packs drawer section');
  assert.match(src, /eco_drawer_quick_drill_title/, 'TopicsShell must render Quick Adaptive Drill section');
  assert.match(src, /TeacherCodeUnlockModal/, 'TopicsShell must offer teacher code unlock CTA for locked topics');
  assert.match(src, /to="\/subscribe"/, 'TopicsShell must offer plan upgrade CTA for locked topics');
});

test('TakeTest instant practice mode is strictly gated by instant_feedback_enabled and calls check-answer', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/pages/TakeTest.tsx'), 'utf8');

  assert.match(src, /instant_feedback_enabled/, 'TakeTest must gate instant practice on server flag instant_feedback_enabled');
  assert.match(src, /\/check-answer\//, 'TakeTest must call /api/tests/attempts/:id/check-answer/');
  assert.match(src, /take_instant_check_toggle/, 'TakeTest must render localized instant check toggle');
  assert.match(src, /take_instant_correct/, 'TakeTest must render localized correct feedback');
  assert.match(src, /take_instant_wrong/, 'TakeTest must render localized wrong feedback');
});

test('SmartPasteStudio supports topic_practice preset, topic dropdown, is_free toggle, and PanelTests embeds TopicManagerModal', () => {
  const spSrc = fs.readFileSync(path.join(ROOT, 'src/ecosystem/smartPaste/SmartPasteStudio.tsx'), 'utf8');
  const ptSrc = fs.readFileSync(path.join(ROOT, 'src/pages/PanelTests.tsx'), 'utf8');

  assert.match(spSrc, /topic_practice/, 'SmartPasteStudio must support topic_practice exam type');
  assert.match(spSrc, /sp_load_topic_template_btn/, 'SmartPasteStudio must offer 1-click Mavzuli test template button');
  assert.match(spSrc, /sp_topic_selector_label/, 'SmartPasteStudio must offer Topic dropdown selector');
  assert.match(spSrc, /sp_is_free_toggle/, 'SmartPasteStudio must support is_free starter toggle');
  assert.match(ptSrc, /TopicManagerModal/, 'PanelTests must integrate lightweight TopicManagerModal');
});

test('PanelSettings handles structured AI diagnostics, key_configured badge, ok log status, and save button flex gap', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/pages/PanelSettings.tsx'), 'utf8');

  assert.match(src, /MISSING_API_KEY/, 'PanelSettings must localize MISSING_API_KEY');
  assert.match(src, /INVALID_API_KEY/, 'PanelSettings must localize INVALID_API_KEY');
  assert.match(src, /INSUFFICIENT_CREDITS/, 'PanelSettings must localize INSUFFICIENT_CREDITS');
  assert.match(src, /RATE_LIMITED/, 'PanelSettings must localize RATE_LIMITED');
  assert.match(src, /MODEL_TIMEOUT/, 'PanelSettings must localize MODEL_TIMEOUT');
  assert.match(src, /key_configured/, 'PanelSettings must show key_configured indicator');
  assert.match(src, /row\.status === 'ok'/, 'PanelSettings must recognize AICallLog status="ok" as success');
  assert.match(src, /inline-flex items-center gap-2/, 'Save settings button must have proper icon-label gap');
});

test('Dashboard deduplicates top-bar code button, localizes Fail, and unifies weak topics; UI polish & invariants preserved', () => {
  const dashSrc = fs.readFileSync(path.join(ROOT, 'src/pages/Dashboard.tsx'), 'utf8');
  const navSrc = fs.readFileSync(path.join(ROOT, 'src/components/Navbar.tsx'), 'utf8');
  const cmdSrc = fs.readFileSync(path.join(ROOT, 'src/components/panel/AdminCommandShell.tsx'), 'utf8');
  const footerSrc = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const botHookSrc = fs.readFileSync(path.join(ROOT, 'src/lib/telegramBot.ts'), 'utf8');
  const layoutSrc = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');

  // Deduplicated top-bar button (QuickCodeRedeemCard handles inline redeem, modal still wired)
  assert.match(dashSrc, /QuickCodeRedeemCard/, 'Dashboard must render QuickCodeRedeemCard');
  assert.match(dashSrc, /TeacherCodeUnlockModal/, 'Dashboard must keep TeacherCodeUnlockModal');
  assert.doesNotMatch(dashSrc, /setCodeModalOpen\(true\)/, 'Dashboard top plan bar must not duplicate code redeem button');
  assert.match(dashSrc, /formatGradeLabel/, 'Dashboard must localize Fail via formatGradeLabel');
  assert.match(dashSrc, /data\?\.weak_topics/, 'Dashboard must read normalized weak_topics matching /topics');

  // Student double nav fix
  assert.match(navSrc, /workspace === 'student' && sidebarCollapsed/, 'Navbar must hide duplicate student topbar pills when sidebar is expanded');

  // Admin search placeholder clean
  assert.doesNotMatch(cmdSrc, /\(Ctrl\+K\)/, 'AdminCommandShell placeholder fallback must not contain (Ctrl+K)');

  // Preserved invariants: FooterCredit Instagram, dynamic bot username, sidebar budgets (Admin <= 8, Teacher <= 5)
  assert.match(footerSrc, /https:\/\/www\.instagram\.com\/rozievkomiljon\//, 'FooterCredit must preserve Instagram URL');
  assert.match(botHookSrc, /grandec_uz_bot/, 'useTelegramBotUsername fallback must stay grandec_uz_bot');

  const adminTotal = getVisiblePanelNavGroups().reduce((sum, g) => sum + g.items.length, 0);
  assert.ok(adminTotal <= 8, `Admin sidebar budget exceeded: ${adminTotal} > 8`);

  // Teacher sidebar base items (excluding conditional OMR) must stay <= 5
  const teacherSectionMatch = layoutSrc.match(/workspace === 'teacher' && \(([\s\S]*?)workspace === 'student'/);
  assert.ok(teacherSectionMatch, 'Layout must contain teacher sidebar section');
  const teacherBaseLinks = (teacherSectionMatch[1].match(/<NavLink\b/g) || []).length - (teacherSectionMatch[1].includes('can_use_titul_omr') ? 1 : 0);
  assert.ok(teacherBaseLinks <= 5, `Teacher sidebar budget exceeded: ${teacherBaseLinks} > 5`);
});
