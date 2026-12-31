import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');
const read = (rel: string) => fs.readFileSync(path.join(ROOT, rel), 'utf8');

test('translations.json has 100% uz/ru/en symmetry, placeholder parity, and ZERO duplicate Esse topshiriqlari', () => {
  const data = JSON.parse(read('src/i18n/translations.json')) as Record<
    'uz' | 'ru' | 'en',
    Record<string, string>
  >;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  // Deduplicated resource pill labels in Uzbek
  const rcUzValues = Object.entries(data.uz)
    .filter(([k]) => k.startsWith('rc_res_'))
    .map(([, v]) => v);
  assert.equal(
    rcUzValues.filter((v) => v === 'Esse topshiriqlari').length,
    1,
    'Uzbek rc_res_* must not contain duplicate "Esse topshiriqlari"',
  );
  assert.notEqual(data.uz.rc_res_essay_assignments, data.uz.rc_res_essay_submissions);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)]
      .map((m) => m[0])
      .sort()
      .join('|');

  const requiredKeys = [
    'teacher_bonus_badge',
    'teacher_bonus_banner_msg',
    'teacher_bonus_continue_cta',
    'tac_quick_card_title',
    'tac_quick_card_desc',
    'tac_joined_group_success',
    'tac_unlocked_count_badge',
    'tac_go_to_tests_cta',
    'panel_live_pin_cta',
    'panel_more_tools_btn',
    'panel_assign_live_pin_action',
    'panel_results_export_action',
    'pt_safe_force_delete',
    'rc_advanced_tables_toggle',
    'grp_code_copied_toast',
    'grp_code_created_toast',
    'grp_assign_test_ok',
    'grp_live_pin_started_toast',
    'grp_copy_bonus_code',
    'grp_create_bonus_code',
    'grp_assign_test_btn',
    'grp_start_live_pin_btn',
    'export_excel_btn',
    'export_pdf_btn',
    'export_send_telegram_btn',
    'lb_rasch_title',
    'lb_col_rank',
    'lb_col_student',
    'lb_col_raw_accuracy',
    'lb_col_essay',
    'lb_col_rasch',
    'lb_col_grade',
    'lb_col_trust',
  ];

  for (const key of requiredKeys) {
    assert.ok(key in data.uz, `Missing key ${key}`);
    for (const lang of ['uz', 'ru', 'en'] as const) {
      const val = data[lang][key];
      assert.ok(typeof val === 'string' && val.trim().length > 0, `${lang}.${key} must be non-empty`);
      assert.doesNotMatch(val, /\b(usdt|bitcoin|btc|eth|crypto|toncoin)\b/i);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
  assert.ok(
    data.uz.teacher_bonus_banner_msg.includes('{teacher_name}'),
    'teacher_bonus_banner_msg must interpolate {teacher_name}',
  );
});

test('TeacherBonusBanner & upgraded auto-group Code UX are wired on TestDetail, LiveShell, Tests, and Dashboard', () => {
  const banner = read('src/components/TeacherBonusBanner.tsx');
  assert.match(banner, /teacher_bonus_banner_msg/);
  assert.match(banner, /\{teacher_name\}/);
  assert.match(banner, /minHeight:\s*44/);

  const testDetail = read('src/pages/TestDetail.tsx');
  assert.match(testDetail, /TeacherBonusBanner/);
  assert.match(testDetail, /access_bonus/);

  const liveShell = read('src/pages/LiveShell.tsx');
  assert.match(liveShell, /TeacherBonusBanner/);
  assert.match(liveShell, /RaschLeaderboardCard/);

  const modal = read('src/components/TeacherCodeUnlockModal.tsx');
  assert.match(modal, /tac_joined_group_success/);
  assert.match(modal, /tac_go_to_tests_cta/);
  assert.match(modal, /joined_group/);

  const quickCard = read('src/components/QuickCodeRedeemCard.tsx');
  assert.match(quickCard, /TeacherAccessCodesApi\.redeem/);
  assert.match(quickCard, /tac_joined_group_success/);

  assert.match(read('src/pages/Tests.tsx'), /QuickCodeRedeemCard/);
  assert.match(read('src/pages/Dashboard.tsx'), /QuickCodeRedeemCard/);
});

test('PanelTests & PanelResources are decluttered and Groups integrates GroupQuickActionsBar', () => {
  const panelTests = read('src/pages/PanelTests.tsx');
  assert.match(panelTests, /panel_more_tools_btn/);
  assert.match(panelTests, /panel_live_pin_cta/);
  assert.match(panelTests, /pt_safe_force_delete/);
  assert.match(panelTests, /AdminForceDeleteModal/);

  const panelResources = read('src/pages/PanelResources.tsx');
  assert.match(panelResources, /CORE_RESOURCE_KEYS/);
  assert.match(panelResources, /rc-advanced-accordion/);
  assert.match(panelResources, /rc_advanced_tables_toggle/);

  const groups = read('src/pages/Groups.tsx');
  assert.match(groups, /GroupQuickActionsBar/);
  const quickBar = read('src/components/GroupQuickActionsBar.tsx');
  assert.match(quickBar, /target_group_id/);
  assert.match(quickBar, /\/api\/v1\/ecosystem\/live\/sessions\//);
  assert.match(quickBar, /grp_start_live_pin_btn/);
});

test('RaschLeaderboardCard & TeacherReportExportBar expose A+..C badges and PDF/Excel/Telegram exports', () => {
  const lb = read('src/components/RaschLeaderboardCard.tsx');
  for (const grade of ['A+', 'A', 'B+', 'B', 'C+', 'C']) {
    assert.ok(lb.includes(`'${grade}'`) || lb.includes(` ${grade}:`), `Missing grade ${grade} styling`);
  }
  assert.match(lb, /TeacherReportExportBar/);

  const exportBar = read('src/components/TeacherReportExportBar.tsx');
  assert.match(exportBar, /export_excel_btn/);
  assert.match(exportBar, /export_pdf_btn/);
  assert.match(exportBar, /export_send_telegram_btn/);
  assert.match(exportBar, /\/api\/v1\/teacher\/tests\/\$\{testId\}\/export\//);
  assert.match(exportBar, /\/api\/v1\/teacher\/tests\/\$\{testId\}\/send-report-telegram\//);

  assert.match(read('src/pages/TeacherStudioResults.tsx'), /TeacherReportExportBar/);
  assert.match(read('src/pages/LiveHostConsole.tsx'), /RaschLeaderboardCard/);
});

test('Platform invariants preserved: FooterCredit Instagram link, grandec_uz_bot, and sidebar budgets (Admin <= 8, Teacher <= 5)', () => {
  const footer = read('src/components/FooterCredit.tsx');
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);

  const botHook = read('src/lib/telegramBot.ts');
  assert.match(botHook, /grandec_uz_bot/);

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar item count must stay <= 8, got ${adminItems.length}`);

  const layoutSrc = read('src/components/Layout.tsx');
  const teacherSectionMatch = layoutSrc.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(
    /\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/,
    '',
  );
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(
    teacherNavLinks.length <= 5,
    `Teacher sidebar item count must stay <= 5, got ${teacherNavLinks.length}`,
  );
});
