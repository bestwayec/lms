import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('translations.json maintains 100% uz/ru/en symmetry, placeholder parity, and clean UZS terminology', () => {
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

  const requiredStageKeys = [
    'ai_explain_not_submitted',
    'afd_title',
    'afd_warning',
    'afd_confirm_btn',
    'afd_action_btn',
    'dsh_plan_bar_aria',
    'dsh_plan_free',
    'dsh_plan_pro',
    'dsh_plan_premium',
    'dsh_plan_expires',
    'dsh_essay_quota_label',
    'dsh_essay_quota_ratio',
    'dsh_essay_full',
    'dsh_essay_locked',
    'dsh_enter_teacher_code',
    'dsh_upgrade_btn',
    'dsh_next_step_label',
    'dsh_live_mock_badge',
    'dsh_start_live_mock',
    'dsh_error_notebook_cta',
    'dsh_start_full_exam',
    'dsh_weak_topic_title',
    'dsh_recent_attempts_title',
    'sp_preview_check_btn',
    'sp_count_mcq',
    'sp_count_open',
    'sp_count_matching',
  ];

  for (const key of requiredStageKeys) {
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
});

test('Student Dashboard has top plan bar, essay quota, single next-step hero, teacher code modal, DD.MM.YYYY, and zero .tma leaks', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/pages/Dashboard.tsx'), 'utf8');

  assert.match(src, /TeacherCodeUnlockModal/, 'Dashboard must integrate 1-click TeacherCodeUnlockModal');
  assert.match(src, /TargetPickerModal/, 'Dashboard must preserve TargetPickerModal');
  assert.match(src, /dsh_plan_bar_aria/, 'Dashboard must render Top Plan & Access Bar');
  assert.match(src, /essay_quota/, 'Dashboard must display AI Essay quota');
  assert.match(src, /dsh_next_step_label/, 'Dashboard must render single primary Next Step hero');
  assert.match(src, /live_national_mock/, 'Next-step hero must detect live National Mock');
  assert.match(src, /error_notebook_due/, 'Next-step hero must detect due Error Notebook entries');
  assert.match(src, /formatDateDMY/, 'Dashboard dates must use DD.MM.YYYY helper');
  assert.match(src, /minHeight:\s*44|min-h-\[44px\]/, 'Dashboard primary controls must meet >= 44px mobile touch target');
  assert.doesNotMatch(src, /@telegram\.tma/, 'Dashboard must never leak synthetic .tma emails');
});

test('QuestionReview gates AI Explain PLAN_REQUIRED with clean /subscribe upgrade CTA', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/components/QuestionReview.tsx'), 'utf8');

  assert.match(src, /PLAN_REQUIRED/, 'QuestionReview must handle PLAN_REQUIRED error code');
  assert.match(src, /to="\/subscribe"/, 'QuestionReview must provide upgrade CTA to /subscribe');
  assert.match(src, /minHeight:\s*44|min-h-\[44px\]/, 'Upgrade CTA must satisfy >= 44px touch target');
});

test('Admin force-delete modal & pages call ?force=true cleanly and protect self-delete', () => {
  const modalSrc = fs.readFileSync(path.join(ROOT, 'src/components/panel/AdminForceDeleteModal.tsx'), 'utf8');
  const apiSrc = fs.readFileSync(path.join(ROOT, 'src/lib/api.ts'), 'utf8');
  const testsPageSrc = fs.readFileSync(path.join(ROOT, 'src/pages/PanelTests.tsx'), 'utf8');
  const usersPageSrc = fs.readFileSync(path.join(ROOT, 'src/pages/PanelUsers.tsx'), 'utf8');

  assert.match(modalSrc, /Panel\.forceDelete/, 'AdminForceDeleteModal must call Panel.forceDelete');
  assert.match(modalSrc, /afd_warning/, 'Modal must warn about permanent cascade deletion');
  assert.match(modalSrc, /minHeight:\s*44|min-h-\[44px\]/, 'Modal buttons must satisfy >= 44px touch target');
  assert.match(apiSrc, /force-delete\/\$\{encodeURIComponent\(entityType\)\}\/\$\{id\}\/\?force=true/, 'Panel.forceDelete must pass ?force=true');
  assert.match(testsPageSrc, /AdminForceDeleteModal/, 'PanelTests must wire AdminForceDeleteModal');
  assert.match(usersPageSrc, /AdminForceDeleteModal/, 'PanelUsers must wire AdminForceDeleteModal');
  assert.match(usersPageSrc, /actor\?\.id !== user\.id/, 'PanelUsers must prevent self-delete trigger');
});

test('SmartPasteStudio includes preview step, BMB MCQ+Open+Matching sample JSON, AI template copy, and >= 44px targets', () => {
  const src = fs.readFileSync(path.join(ROOT, 'src/ecosystem/smartPaste/SmartPasteStudio.tsx'), 'utf8');

  assert.match(src, /sp_preview_check_btn/, 'SmartPasteStudio must have localized Preview button');
  assert.match(src, /sp_count_mcq/, 'SmartPasteStudio must show MCQ parsed count');
  assert.match(src, /sp_count_open/, 'SmartPasteStudio must show Open parsed count');
  assert.match(src, /sp_count_matching/, 'SmartPasteStudio must show Matching parsed count');
  assert.match(src, /sp_ai_prompt_copied/, 'SmartPasteStudio must support 1-click AI template copy');
  assert.match(src, /matching/, 'Sample JSON must cover BMB matching format');
  assert.match(src, /open/, 'Sample JSON must cover BMB open short-answer format');
  assert.match(src, /min-h-\[44px\]/, 'Toolbar buttons must satisfy >= 44px touch targets');
});

test('Platform invariants preserved: FooterCredit Instagram, dynamic grandec_uz_bot, and sidebar budgets (Admin <= 8, Teacher <= 5)', () => {
  const footerSrc = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  assert.match(
    footerSrc,
    /https:\/\/www\.instagram\.com\/rozievkomiljon\//,
    'FooterCredit Instagram link must be preserved',
  );

  const tgHookSrc = fs.readFileSync(path.join(ROOT, 'src/lib/telegramBot.ts'), 'utf8');
  assert.match(tgHookSrc, /grandec_uz_bot/, 'Dynamic Telegram bot hook must preserve grandec_uz_bot fallback');

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar items must be <= 8, got ${adminItems.length}`);

  const layoutSrc = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');
  const teacherSectionMatch = layoutSrc.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar items must be <= 5, got ${teacherNavLinks.length}`);
});
