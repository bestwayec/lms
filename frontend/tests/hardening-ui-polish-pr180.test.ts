import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import {
  formatDependencySampleLabel,
  formatDisplayEmail,
  formatOwnerLabel,
  isSyntheticTelegramEmail,
} from '../src/lib/displayIdentity.ts';
import { formatModelLabel } from '../src/lib/panelGovernance.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('synthetic Telegram email helpers hide internal emails while preserving real ones', () => {
  assert.equal(isSyntheticTelegramEmail('tg_5636907095@telegram.tma'), true);
  assert.equal(isSyntheticTelegramEmail('tg_5582178765_1@telegram.tma'), true);
  assert.equal(isSyntheticTelegramEmail('tg_123456@grandec.uz'), true);
  assert.equal(isSyntheticTelegramEmail('teacher@grandec.uz'), false);
  assert.equal(isSyntheticTelegramEmail('student@gmail.com'), false);

  assert.equal(formatDisplayEmail('tg_5636907095@telegram.tma', 'Telegram foydalanuvchi'), 'Telegram foydalanuvchi');
  assert.equal(formatDisplayEmail('tg_123@grandec.uz', 'Telegram user'), 'Telegram user');
  assert.equal(formatDisplayEmail('ali@grandec.uz', 'Telegram user'), 'ali@grandec.uz');

  assert.equal(
    formatOwnerLabel('Ali Valiyev (tg_5636907095@telegram.tma)', 'Telegram foydalanuvchi'),
    'Ali Valiyev (Telegram foydalanuvchi)',
  );
  assert.equal(
    formatDependencySampleLabel(
      'TeacherProfile: Komiljon (PRO: 9999, PREMIUM: 12)',
      'Telegram user',
      (name, pro, premium) => `${name} — Pro quota: ${pro}, Premium quota: ${premium}`,
    ),
    'Komiljon — Pro quota: 9999, Premium quota: 12',
  );
});

test('PR #180 UI polish wiring: Finance cleanup, deletion checklist, anti-autofill, model labels, and FooterCredit', () => {
  const finance = fs.readFileSync(path.join(ROOT, 'src/pages/TeacherFinanceDashboard.tsx'), 'utf8');
  const confirmSec = fs.readFileSync(path.join(ROOT, 'src/components/panel/PanelConfirmationSection.tsx'), 'utf8');
  const impactModal = fs.readFileSync(path.join(ROOT, 'src/components/panel/ImpactPreviewDeleteModal.tsx'), 'utf8');
  const permReview = fs.readFileSync(path.join(ROOT, 'src/pages/PermanentDeletionReview.tsx'), 'utf8');
  const panelRes = fs.readFileSync(path.join(ROOT, 'src/pages/PanelResources.tsx'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');

  // TeacherFinance: no vocab generator button, uses formatDateDMY & formatDisplayEmail
  assert.doesNotMatch(finance, /vocab-generator/);
  assert.doesNotMatch(finance, /tf_vocab/);
  assert.match(finance, /formatDateDMY/);
  assert.match(finance, /formatDisplayEmail/);

  // Confirmation section: checklist + anti-autofill
  assert.match(confirmSec, /panel_delete_checklist_title/);
  assert.match(confirmSec, /autoComplete="new-password"/);
  assert.match(confirmSec, /autoComplete="off"/);

  // Dynamic non-contradicting purge banner
  assert.match(impactModal, /s2_purge_banner_active/);
  assert.match(permReview, /s2_purge_banner_active/);
  assert.match(permReview, /pu_teacher_quota_note/);

  // PanelResources hides synthetic Telegram emails in Owner column & uses formatModelLabel
  assert.match(panelRes, /formatOwnerLabel/);
  assert.match(panelRes, /formatModelLabel/);

  // Localized org models
  assert.equal(formatModelLabel('organizations.learningcenter', 'en'), 'Learning centers');
  assert.equal(formatModelLabel('organizations.learningcenter', 'ru'), 'Учебные центры');

  // Student sidebar excludes OMR/Titul
  assert.match(layout, /caps\?\.can_use_titul_omr === true/);

  // Preserved FooterCredit Instagram link & @uz_essaygrader_bot handle
  const tgBtn = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
  assert.match(tgBtn, /uz_essaygrader_bot/);
});

test('translations.json keeps 100% uz/ru/en symmetry for PR #180 keys', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  assert.equal(Object.keys(data.uz).length, Object.keys(data.ru).length);
  assert.equal(Object.keys(data.uz).length, Object.keys(data.en).length);

  const keys = [
    'tg_user_badge',
    'panel_delete_checklist_title',
    'panel_missing_reason',
    'panel_missing_phrase',
    'panel_missing_password',
    's2_purge_banner_active',
    'pu_teacher_quota_note',
    'pu_teacher_quota_sample',
    'rc_res_enrollments',
  ];
  const ph = (s: string) => [...s.matchAll(/\{[a-zA-Z0-9_]+\}/g)].map((m) => m[0]).sort().join(',');
  for (const k of keys) {
    for (const l of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[l][k] && data[l][k].trim().length > 0, `Missing ${l}.${k}`);
    }
    assert.equal(ph(data.ru[k]), ph(data.uz[k]), `Placeholder mismatch ru.${k}`);
    assert.equal(ph(data.en[k]), ph(data.uz[k]), `Placeholder mismatch en.${k}`);
  }
});
