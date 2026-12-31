import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('translations.json maintains 100% uz/ru/en symmetry and placeholder parity for Wave B keys', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)].map((m) => m[0]).sort().join('|');

  const prefixes = ['nm_', 'ai_explain_'];
  const waveBKeys = uzKeys.filter((k) => prefixes.some((p) => k.startsWith(p)));
  assert.ok(waveBKeys.length >= 60, `Expected >= 60 Wave B i18n keys, found ${waveBKeys.length}`);

  for (const key of waveBKeys) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[lang][key]?.trim().length > 0, `${lang}.${key} must not be empty`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
});

test('Wave B public /verify/:code route, National Mock tab, QR certificate modal, and safe AI Explain invariants hold', () => {
  const appTsx = fs.readFileSync(path.join(ROOT, 'src/App.tsx'), 'utf8');
  const verifyPage = fs.readFileSync(path.join(ROOT, 'src/pages/VerifyCertificate.tsx'), 'utf8');
  const testsPage = fs.readFileSync(path.join(ROOT, 'src/pages/Tests.tsx'), 'utf8');
  const nationalMockPanel = fs.readFileSync(path.join(ROOT, 'src/components/NationalMockPanel.tsx'), 'utf8');
  const qrCertModal = fs.readFileSync(path.join(ROOT, 'src/components/QrCertificateModal.tsx'), 'utf8');
  const resultsPage = fs.readFileSync(path.join(ROOT, 'src/pages/Results.tsx'), 'utf8');
  const questionReview = fs.readFileSync(path.join(ROOT, 'src/components/QuestionReview.tsx'), 'utf8');
  const apiTs = fs.readFileSync(path.join(ROOT, 'src/lib/api.ts'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');
  const tgBot = fs.readFileSync(path.join(ROOT, 'src/lib/telegramBot.ts'), 'utf8');

  // Feature #4: Public /verify/:code route & HMAC verification card
  assert.match(appTsx, /path="\/verify\/:code"/);
  assert.match(apiTs, /\/api\/v1\/certificates\/verify\//);
  assert.match(apiTs, /\/api\/v1\/national-mocks\//);
  assert.match(apiTs, /\/api\/v1\/results\/\$\{resultId\}\/certificate\//);
  assert.match(verifyPage, /nm_cert_verified_badge/);
  assert.match(verifyPage, /nm_cert_hmac_verified/);
  assert.match(verifyPage, /FooterCredit/);

  // Feature #4: National Mock tab (?tab=mocks) coexists with ?tab=errors in Tests.tsx
  assert.match(testsPage, /searchParams\.get\('tab'\) === 'mocks'/);
  assert.match(testsPage, /searchParams\.get\('tab'\) === 'errors'/);
  assert.match(testsPage, /NationalMockPanel/);
  assert.match(nationalMockPanel, /formatCountdown/);
  assert.match(nationalMockPanel, /NationalMocks\.leaderboard/);
  assert.match(nationalMockPanel, /QrCertificateModal/);
  assert.match(qrCertModal, /QRCode\.toDataURL/);
  assert.match(qrCertModal, /grandec\.uz\/verify\//);
  assert.match(qrCertModal, /t\.me\/share\/url/);
  assert.match(resultsPage, /QrCertificateModal/);
  assert.match(resultsPage, /nm_cert_download_share_btn/);

  // Feature #5: Cached AI Explain button (>=44px), XSS-safe FormulaText rendering, zero dangerouslySetInnerHTML
  assert.match(apiTs, /\/api\/v1\/attempts\/\$\{attemptId\}\/questions\/\$\{questionId\}\/explain\//);
  assert.match(questionReview, /CachedAiExplain\.explain/);
  assert.match(questionReview, /ai_explain_solve_btn/);
  assert.match(questionReview, /ai_explain_cached_badge/);
  assert.match(questionReview, /FormulaText/);
  assert.match(questionReview, /minHeight: 44/);
  assert.doesNotMatch(questionReview, /dangerouslySetInnerHTML/);
  assert.doesNotMatch(verifyPage, /dangerouslySetInnerHTML/);
  assert.doesNotMatch(nationalMockPanel, /dangerouslySetInnerHTML/);

  // Platform invariants: FooterCredit Instagram link, dynamic grandec_uz_bot, sidebar budgets (Admin <= 8, Teacher <= 5)
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
  assert.match(tgBot, /grandec_uz_bot/);

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar budget exceeded: ${adminItems.length} > 8`);

  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar budget exceeded: ${teacherNavLinks.length} > 5`);
});
