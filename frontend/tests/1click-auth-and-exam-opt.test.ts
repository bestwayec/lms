import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import {
  PENDING_TG_AUTH_STORAGE_KEY,
  TG_AUTH_BROADCAST_CHANNEL,
  TG_AUTH_BROADCAST_STORAGE_KEY,
  clearPendingTelegramSession,
  loadPendingTelegramSession,
  savePendingTelegramSession,
  type StorageLike,
} from '../src/lib/telegramAuthSession.ts';
import { safeNext } from '../src/lib/safeNext.ts';
import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

function makeMemoryStorage(): StorageLike {
  const map = new Map<string, string>();
  return {
    getItem: (k) => (map.has(k) ? map.get(k)! : null),
    setItem: (k, v) => {
      map.set(k, v);
    },
    removeItem: (k) => {
      map.delete(k);
    },
  };
}

test('translations.json keeps 100% uz/ru/en key symmetry, placeholder parity, and zero forbidden crypto wording', () => {
  const raw = fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8');
  const data = JSON.parse(raw) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  const requiredKeys = [
    'integrity_trust_score',
    'integrity_trust_high',
    'integrity_trust_medium',
    'integrity_trust_low',
    'integrity_tab_switches',
    'integrity_copy_attempts',
    'integrity_auto_submitted_badge',
    'integrity_warning_progress',
    'integrity_warning_auto_submitted',
    'integrity_settings_title',
    'integrity_shuffle_questions',
    'integrity_shuffle_options',
    'integrity_max_tabs_label',
    'integrity_max_tabs_off',
    'integrity_max_tabs_n',
    'cbt_hotkey_hint_bar',
    'cbt_hotkey_pick_hint',
  ];

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{[a-zA-Z0-9_]+\}/g)].map((m) => m[0]).sort().join(',');

  for (const key of requiredKeys) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[lang][key] && data[lang][key].trim().length > 0, `Missing ${lang}.${key}`);
      assert.doesNotMatch(data[lang][key], /\b(crypto|blockchain|nft|web3)\b/i);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
});

test('1-click browser login (?tg_exchange=), BroadcastChannel sync, localStorage session, and open-redirect protection', () => {
  const storage = makeMemoryStorage();
  const now = 1_760_000_000_000;

  // Open-redirect protection on next param
  assert.equal(safeNext('//evil.com/phish'), null);
  assert.equal(safeNext('https://evil.com'), null);
  assert.equal(safeNext('/dashboard'), '/dashboard');

  // Pending session stores safe next & expires cleanly
  savePendingTelegramSession(
    {
      session_token: 'tok_cross_tab_123',
      bot_url: 'https://t.me/grandec_uz_bot?start=auth_tok_cross_tab_123',
      bot_username: 'grandec_uz_bot',
      expires_at: now + 180_000,
      next: '//evil.com',
    },
    storage,
  );
  const loaded = loadPendingTelegramSession(now + 5_000, storage);
  assert.ok(loaded);
  assert.equal(loaded.next, null, 'unsafe next URL must be stripped');
  clearPendingTelegramSession(storage);
  assert.equal(storage.getItem(PENDING_TG_AUTH_STORAGE_KEY), null);
  assert.equal(TG_AUTH_BROADCAST_CHANNEL, 'grandec_tg_auth_sync');
  assert.equal(TG_AUTH_BROADCAST_STORAGE_KEY, 'grandec_tg_auth_completed');

  const sessionSrc = fs.readFileSync(path.join(ROOT, 'src/lib/telegramAuthSession.ts'), 'utf8');
  const loginSrc = fs.readFileSync(path.join(ROOT, 'src/pages/Login.tsx'), 'utf8');
  const btnSrc = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  const authCtxSrc = fs.readFileSync(path.join(ROOT, 'src/auth/AuthContext.tsx'), 'utf8');
  const apiSrc = fs.readFileSync(path.join(ROOT, 'src/lib/api.ts'), 'utf8');
  const tmaHelperSrc = fs.readFileSync(path.join(ROOT, 'src/pages/tma/telegram.ts'), 'utf8');

  // localStorage + BroadcastChannel cross-tab sync
  assert.match(sessionSrc, /window\.localStorage/);
  assert.match(sessionSrc, /new BroadcastChannel/);
  assert.match(sessionSrc, /broadcastAuthCompleted/);
  assert.match(sessionSrc, /subscribeAuthCompleted/);

  // Login handles ?tg_exchange= + strips URL immediately via replaceState + redirects authenticated users
  assert.match(loginSrc, /searchParams\.get\('tg_exchange'\)/);
  assert.match(loginSrc, /TelegramAuth\.exchangeBotCode/);
  assert.match(loginSrc, /window\.history\.replaceState/);
  assert.match(loginSrc, /subscribeAuthCompleted/);
  assert.match(loginSrc, /broadcastAuthCompleted/);

  // TMA 0-click auto-login never traps TMA users in browser deep-link loop
  assert.match(tmaHelperSrc, /getTelegramInitData/);
  assert.match(tmaHelperSrc, /TelegramWebviewProxy/);
  assert.match(authCtxSrc, /getTelegramInitData/);
  assert.match(authCtxSrc, /authenticateWithTma/);
  assert.match(btnSrc, /inTelegramMiniApp/);
  assert.match(btnSrc, /TelegramAuth\.createBotSession\(lang\)/);
  assert.match(apiSrc, /\/api\/v1\/auth\/telegram\/bot-exchange\//);
});

test('Exam Engine memoization, keyboard shortcut input guards, Trust Score UI, FooterCredit, bot handle & sidebar budgets', () => {
  const takeTestSrc = fs.readFileSync(path.join(ROOT, 'src/pages/TakeTest.tsx'), 'utf8');
  const formulaSrc = fs.readFileSync(path.join(ROOT, 'src/components/FormulaText.tsx'), 'utf8');
  const trustSrc = fs.readFileSync(path.join(ROOT, 'src/components/IntegrityTrustBadge.tsx'), 'utf8');
  const resultsSrc = fs.readFileSync(path.join(ROOT, 'src/pages/Results.tsx'), 'utf8');
  const examReportSrc = fs.readFileSync(path.join(ROOT, 'src/components/studio/ExamReport.tsx'), 'utf8');
  const studioEditorSrc = fs.readFileSync(path.join(ROOT, 'src/pages/TeacherStudioEditor.tsx'), 'utf8');
  const footerSrc = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const btnSrc = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');

  // Memoization & keyboard shortcut input guards
  assert.match(formulaSrc, /React\.memo/);
  assert.match(takeTestSrc, /const PaletteBadge = memo\(/);
  assert.match(takeTestSrc, /AttemptIntegrityApi\.recordEvent/);
  assert.match(takeTestSrc, /tag === 'input' \|\|\s*tag === 'textarea'/);
  assert.match(takeTestSrc, /cbt_hotkey_hint_bar/);

  // Trust Score badge rendered on Results & TeacherStudioResults (ExamReport) + Teacher Studio settings toggles
  assert.match(trustSrc, /integrity_trust_score/);
  assert.match(trustSrc, /integrity_tab_switches/);
  assert.match(trustSrc, /integrity_copy_attempts/);
  assert.match(resultsSrc, /IntegrityTrustBadge/);
  assert.match(examReportSrc, /IntegrityTrustBadge/);
  assert.match(studioEditorSrc, /integrity_shuffle_questions/);
  assert.match(studioEditorSrc, /integrity_shuffle_options/);
  assert.match(studioEditorSrc, /integrity_max_tabs_label/);

  // Brand & sidebar invariants
  assert.match(footerSrc, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
  assert.match(btnSrc, /grandec_uz_bot/);

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar exceeded budget: ${adminItems.length} > 8`);

  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');
  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar exceeded budget: ${teacherNavLinks.length} > 5`);
});
