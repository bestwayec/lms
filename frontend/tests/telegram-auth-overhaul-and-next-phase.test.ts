import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import {
  clearPendingTelegramSession,
  loadPendingTelegramSession,
  PENDING_TG_AUTH_STORAGE_KEY,
  resolveInitialAuthTab,
  savePendingTelegramSession,
  type StorageLike,
} from '../src/lib/telegramAuthSession.ts';
import {
  buildGroupInviteUrl,
  buildLiveJoinUrl,
  buildTelegramShareUrl,
} from '../src/lib/shareHelpers.ts';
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

test('resolveInitialAuthTab defaults to staff for /panel, /teacher, /enterprise and student otherwise', () => {
  assert.equal(resolveInitialAuthTab('/panel'), 'staff');
  assert.equal(resolveInitialAuthTab('/panel/users?role=teacher'), 'staff');
  assert.equal(resolveInitialAuthTab('/teacher'), 'staff');
  assert.equal(resolveInitialAuthTab('/teacher/live'), 'staff');
  assert.equal(resolveInitialAuthTab('/enterprise'), 'staff');

  assert.equal(resolveInitialAuthTab('/live?pin=123456'), 'student');
  assert.equal(resolveInitialAuthTab('/dashboard'), 'student');
  assert.equal(resolveInitialAuthTab('/tests/42'), 'student');
  assert.equal(resolveInitialAuthTab(''), 'student');
  assert.equal(resolveInitialAuthTab(null), 'student');
  assert.equal(resolveInitialAuthTab('//evil.com/panel'), 'student');
});

test('sessionStorage pending Telegram bot session persists, resumes, prunes expired, and clears cleanly', () => {
  const storage = makeMemoryStorage();
  const now = 1_750_000_000_000;

  savePendingTelegramSession(
    {
      session_token: 'tok_abc123',
      bot_url: 'https://t.me/uz_essaygrader_bot?start=auth_tok_abc123',
      bot_username: 'uz_essaygrader_bot',
      expires_at: now + 180_000,
      next: '/live?pin=654321',
    },
    storage,
  );

  const loaded = loadPendingTelegramSession(now + 10_000, storage);
  assert.ok(loaded);
  assert.equal(loaded.session_token, 'tok_abc123');
  assert.equal(loaded.next, '/live?pin=654321');
  assert.equal(loaded.bot_username, 'uz_essaygrader_bot');

  // Expired session is pruned and returns null
  assert.equal(loadPendingTelegramSession(now + 181_000, storage), null);
  assert.equal(storage.getItem(PENDING_TG_AUTH_STORAGE_KEY), null);

  // Explicit cancel clears sessionStorage
  savePendingTelegramSession(
    {
      session_token: 'tok_xyz',
      bot_url: 'https://t.me/uz_essaygrader_bot?start=auth_tok_xyz',
      bot_username: 'uz_essaygrader_bot',
      expires_at: now + 180_000,
      next: null,
    },
    storage,
  );
  clearPendingTelegramSession(storage);
  assert.equal(loadPendingTelegramSession(now + 1000, storage), null);
});

test('Login.tsx and TelegramAuthButton.tsx prevent duplicate widgets and wire visibilitychange/focus resume', () => {
  const login = fs.readFileSync(path.join(ROOT, 'src/pages/Login.tsx'), 'utf8');
  const btn = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  const linkCard = fs.readFileSync(path.join(ROOT, 'src/components/TelegramLinkCard.tsx'), 'utf8');
  const reg = fs.readFileSync(path.join(ROOT, 'src/pages/Register.tsx'), 'utf8');

  // Login uses smart tab resolution and localized single-line tabs
  assert.match(login, /resolveInitialAuthTab\(nextParam\)/);
  assert.match(login, /t\('login_tab_student'\)/);
  assert.match(login, /t\('login_tab_staff'\)/);
  assert.match(login, /whiteSpace:\s*'nowrap'/);
  assert.match(login, /t\('login_staff_tg_shortcut'\)/);

  // TelegramAuthButton gates widget mount behind explicit user toggle (never duplicate by default)
  assert.match(btn, /const \[showWidget, setShowWidget\] = useState\(false\)/);
  assert.match(btn, /if \(!showWidget \|\| !config\.widget_enabled/);
  assert.match(btn, /\{showWidget && \(/);
  assert.match(btn, /t\('tg_auth_widget_toggle'\)/);

  // Session resume + immediate visibilitychange & focus polling hooks
  assert.match(btn, /loadPendingTelegramSession/);
  assert.match(btn, /savePendingTelegramSession/);
  assert.match(btn, /clearPendingTelegramSession/);
  assert.match(btn, /addEventListener\('visibilitychange'/);
  assert.match(btn, /addEventListener\('focus'/);
  assert.match(btn, /tg_auth_rate_limited/);
  assert.match(btn, /tg_auth_account_disabled/);
  assert.match(btn, /tg_auth_retry/);

  // TelegramLinkCard also polls immediately on visibilitychange/focus
  assert.match(linkCard, /addEventListener\('visibilitychange'/);
  assert.match(linkCard, /addEventListener\('focus'/);

  // Register guards onboarding redirect to students only
  assert.match(reg, /adopted\.role === 'student'/);
});

test('Classroom share helpers, LiveHostConsole/Groups QR wiring, PostExamNextActionCard, and synthetic email cleanup', () => {
  assert.equal(buildLiveJoinUrl('123456'), 'https://grandec.uz/live?pin=123456');
  assert.equal(buildGroupInviteUrl('GR-42'), 'https://grandec.uz/join/GR-42');
  const tgUrl = buildTelegramShareUrl('https://grandec.uz/live?pin=123456', 'Join PIN 123456');
  assert.ok(tgUrl.startsWith('https://t.me/share/url?url='));
  assert.ok(tgUrl.includes(encodeURIComponent('https://grandec.uz/live?pin=123456')));

  const liveHost = fs.readFileSync(path.join(ROOT, 'src/pages/LiveHostConsole.tsx'), 'utf8');
  const groups = fs.readFileSync(path.join(ROOT, 'src/pages/Groups.tsx'), 'utf8');
  const shareCard = fs.readFileSync(path.join(ROOT, 'src/components/ClassroomShareCard.tsx'), 'utf8');
  const results = fs.readFileSync(path.join(ROOT, 'src/pages/Results.tsx'), 'utf8');
  const liveShell = fs.readFileSync(path.join(ROOT, 'src/pages/LiveShell.tsx'), 'utf8');
  const essayResult = fs.readFileSync(path.join(ROOT, 'src/pages/EssayResult.tsx'), 'utf8');
  const nextCard = fs.readFileSync(path.join(ROOT, 'src/components/PostExamNextActionCard.tsx'), 'utf8');
  const panelUsers = fs.readFileSync(path.join(ROOT, 'src/pages/PanelUsers.tsx'), 'utf8');
  const panelAttempts = fs.readFileSync(path.join(ROOT, 'src/pages/PanelTestAttempts.tsx'), 'utf8');
  const panelResults = fs.readFileSync(path.join(ROOT, 'src/pages/PanelResults.tsx'), 'utf8');
  const panelBilling = fs.readFileSync(path.join(ROOT, 'src/pages/PanelBilling.tsx'), 'utf8');

  // Share + SVG QR wiring (client-side qrcode SVG, zero external QR image API)
  assert.match(liveHost, /ClassroomShareCard/);
  assert.match(liveHost, /buildLiveJoinUrl/);
  assert.match(liveHost, /formatOwnerLabel/);
  assert.match(groups, /ClassroomShareCard/);
  assert.match(groups, /buildGroupInviteUrl/);
  assert.match(groups, /buildTelegramShareUrl/);
  assert.match(shareCard, /QRCode\.toString/);
  assert.match(shareCard, /sanitizeSvg/);
  assert.doesNotMatch(shareCard, /api\.qrserver\.com|chart\.googleapis\.com/i);

  // Student post-exam retention loop wired on Results, LiveShell, EssayResult
  assert.match(results, /PostExamNextActionCard/);
  assert.match(liveShell, /PostExamNextActionCard/);
  assert.match(essayResult, /PostExamNextActionCard/);
  assert.match(nextCard, /to="\/topics"/);
  assert.match(nextCard, /to="\/profile"/);

  // Synthetic email cleanup across remaining admin/teacher pages
  assert.match(panelUsers, /isSyntheticTelegramEmail/);
  assert.match(panelUsers, /formatDisplayEmail/);
  assert.match(panelAttempts, /formatDisplayEmail/);
  assert.match(panelAttempts, /formatDateDMY/);
  assert.match(panelResults, /formatDisplayEmail/);
  assert.match(panelBilling, /formatDisplayEmail/);
  assert.match(groups, /formatDisplayEmail/);
  assert.match(groups, /formatDateTimeDMY/);
});

test('translations.json 100% uz/ru/en symmetry, FooterCredit Instagram, @uz_essaygrader_bot, and sidebar budgets', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz);
  const ruKeys = Object.keys(data.ru);
  const enKeys = Object.keys(data.en);
  assert.equal(uzKeys.length, ruKeys.length);
  assert.equal(uzKeys.length, enKeys.length);

  const requiredKeys = [
    'tg_auth_tma_loading',
    'tg_auth_tma_err',
    'tg_auth_reopen_bot',
    'tg_auth_widget_toggle',
    'tg_auth_rate_limited',
    'tg_auth_account_disabled',
    'tg_auth_retry',
    'login_tab_student',
    'login_tab_staff',
    'login_tg_banner_title',
    'login_tg_banner_desc',
    'login_staff_desc',
    'login_staff_tg_shortcut',
    'login_tg_auto_signup_hint',
    'login_register_email_cta',
    'share_classroom_title',
    'share_copy_link_btn',
    'share_copied_toast',
    'share_telegram_btn',
    'share_show_qr_btn',
    'share_hide_qr_btn',
    'share_projector_qr_btn',
    'share_qr_scan_hint',
    'share_live_tg_text',
    'share_group_tg_text',
    'next_action_title',
    'next_action_weak_desc',
    'next_action_practice_weak_topics',
    'next_action_link_tg_prompt',
    'next_action_link_tg_btn',
  ];

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{[a-zA-Z0-9_]+\}/g)].map((m) => m[0]).sort().join(',');

  for (const key of requiredKeys) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[lang][key] && data[lang][key].trim().length > 0, `Missing ${lang}.${key}`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }

  // Brand invariants
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const btn = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
  assert.match(btn, /uz_essaygrader_bot/);

  // Sidebar budgets: Admin <= 8 items, Teacher <= 5 items
  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar exceeded budget: ${adminItems.length} > 8`);

  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');
  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar exceeded budget: ${teacherNavLinks.length} > 5`);
});
