import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('translations.json maintains 100% uz/ru/en symmetry with zero empty keys and matching placeholders', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)].map((m) => m[0]).sort().join('|');

  for (const key of uzKeys.filter((k) => k.startsWith('tac_') || k.startsWith('jg_tg'))) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[lang][key]?.trim().length > 0, `${lang}.${key} must not be empty`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
});

test('Dynamic bot_username removes stale hardcoded uz_essaygrader_bot references across src/', () => {
  const walk = (dir: string): string[] =>
    fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) return walk(full);
      if (/\.(ts|tsx|json)$/.test(entry.name)) return [full];
      return [];
    });

  const files = walk(path.join(ROOT, 'src'));
  for (const file of files) {
    const content = fs.readFileSync(file, 'utf8');
    assert.doesNotMatch(
      content,
      /uz_essaygrader_bot/,
      `Stale hardcoded uz_essaygrader_bot found in ${path.relative(ROOT, file)}`,
    );
  }

  assert.match(fs.readFileSync(path.join(ROOT, 'src/pages/Landing.tsx'), 'utf8'), /useTelegramBotUsername/);
  assert.match(fs.readFileSync(path.join(ROOT, 'src/pages/JoinGroup.tsx'), 'utf8'), /useTelegramBotUsername/);
  assert.match(fs.readFileSync(path.join(ROOT, 'src/components/MobileNavDrawer.tsx'), 'utf8'), /useTelegramBotUsername/);
});

test('27,000 UZS unlock modal, teacher code manager, FooterCredit, and sidebar budgets are wired', () => {
  const unlock = fs.readFileSync(path.join(ROOT, 'src/components/TeacherCodeUnlockModal.tsx'), 'utf8');
  const mgr = fs.readFileSync(path.join(ROOT, 'src/components/studio/TeacherAccessCodesPanel.tsx'), 'utf8');
  const testsPage = fs.readFileSync(path.join(ROOT, 'src/pages/Tests.tsx'), 'utf8');
  const detailPage = fs.readFileSync(path.join(ROOT, 'src/pages/TestDetail.tsx'), 'utf8');
  const studio = fs.readFileSync(path.join(ROOT, 'src/pages/TeacherStudio.tsx'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');

  assert.match(unlock, /27000/);
  assert.match(unlock, /TeacherAccessCodesApi\.redeem/);
  assert.match(unlock, /\/subscribe\?plan=premium/);

  assert.match(mgr, /TeacherAccessCodesApi\.create/);
  assert.match(mgr, /TeacherAccessCodesApi\.deactivate/);
  assert.match(mgr, /t\.me\/share\/url/);

  assert.match(testsPage, /TeacherCodeUnlockModal/);
  assert.match(detailPage, /TeacherCodeUnlockModal/);
  assert.match(studio, /TeacherAccessCodesPanel/);

  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar exceeded budget: ${adminItems.length} > 8`);

  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar exceeded budget: ${teacherNavLinks.length} > 5`);

  // Neon audit hardening assertions
  const app = fs.readFileSync(path.join(ROOT, 'src/App.tsx'), 'utf8');
  const httpClient = fs.readFileSync(path.join(ROOT, 'src/lib/httpClient.ts'), 'utf8');
  const indexCss = fs.readFileSync(path.join(ROOT, 'src/index.css'), 'utf8');

  assert.match(app, /path="\/subscribe" element=\{<SubscribeEntry \/>\}/);
  assert.match(app, /function SubscribeEntry\(\)/);
  assert.match(httpClient, /reasonCode\?: string/);
  assert.match(detailPage, /isSubscriptionDenied/);
  assert.match(unlock, /ev\.key === 'Escape'/);
  assert.match(unlock, /TeacherCodeUnlockDialog/);
  assert.match(indexCss, /@media \(max-width: 767px\)[\s\S]*?\.q-palette-badge[\s\S]*?min-width: 44px;[\s\S]*?height: 44px;/);
});
