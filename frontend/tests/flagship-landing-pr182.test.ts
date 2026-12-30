import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('PR #182 flagship landing page wires interactive workbench, Bento grid, CTAs, and brand invariants', () => {
  const landing = fs.readFileSync(path.join(ROOT, 'src/pages/Landing.tsx'), 'utf8');
  const css = fs.readFileSync(path.join(ROOT, 'src/styles/landing.css'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');

  // Dual theme (dark default #070B12, light #F8FAFC)
  assert.match(landing, /data-lp-theme=\{activeTheme\}/);
  assert.match(css, /#070B12/i);
  assert.match(css, /#F8FAFC/i);
  assert.match(css, /tabular-nums/);
  assert.match(css, /prefers-reduced-motion/);

  // Interactive 3-tab hero workbench
  assert.match(landing, /role="tablist"/);
  assert.match(landing, /setWbTab\('rasch'\)/);
  assert.match(landing, /setWbTab\('live'\)/);
  assert.match(landing, /setWbTab\('essay'\)/);
  assert.match(landing, /PIN: 482 910/);

  // Asymmetric Bento + 3-step + Audience + Multi-platform + Footer sections
  assert.match(landing, /id="rasch-ai"/);
  assert.match(landing, /id="ecosystem"/);
  assert.match(landing, /id="audience"/);
  assert.match(landing, /id="platform"/);
  assert.match(landing, /glp-bcard--rasch/);
  assert.match(landing, /glp-bcard--paste/);
  assert.match(landing, /glp-bcard--essay/);
  assert.match(landing, /glp-bcard--weak/);
  assert.match(landing, /glp-bcard--bank/);
  assert.match(landing, /glp-watermark/);

  // Required routes & brand links preserved
  assert.match(landing, /to="\/login"/);
  assert.match(landing, /to="\/live"/);
  assert.match(landing, /to="\/register"/);
  assert.match(landing, /to="\/tma"/);
  assert.match(landing, /useTelegramBotUsername/);
  assert.match(landing, /<FooterCredit\b/);
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);

  // Uses clean glp_ keys instead of legacy lp2_ copy
  assert.doesNotMatch(landing, /t\('lp2_/);

  // Sidebar budgets: Admin <= 8, Teacher <= 5
  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar exceeded budget: ${adminItems.length} > 8`);

  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar exceeded budget: ${teacherNavLinks.length} > 5`);
});

test('PR #182 translations.json keeps 100% uz/ru/en symmetry with zero empty keys and matching placeholders', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  const ruKeys = Object.keys(data.ru).sort();
  const enKeys = Object.keys(data.en).sort();
  assert.deepEqual(ruKeys, uzKeys, 'ru keys must exactly match uz keys');
  assert.deepEqual(enKeys, uzKeys, 'en keys must exactly match uz keys');

  const glpKeys = uzKeys.filter((k) => k.startsWith('glp_'));
  assert.ok(glpKeys.length >= 120, `expected >= 120 glp_ keys, got ${glpKeys.length}`);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)].map((m) => m[0]).sort().join('|');

  for (const key of glpKeys) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      const val = data[lang][key];
      assert.equal(typeof val, 'string', `${lang}.${key} must be a string`);
      assert.ok(val.trim().length > 0, `${lang}.${key} must not be empty`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
});
