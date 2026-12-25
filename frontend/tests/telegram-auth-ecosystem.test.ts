import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import { loginRedirectFor, safeNext } from '../src/lib/safeNext.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('safeNext blocks open redirects and permits internal deep links', () => {
  assert.equal(safeNext('/live?pin=123456'), '/live?pin=123456');
  assert.equal(safeNext('/tests/42'), '/tests/42');
  assert.equal(safeNext('/profile#subject-choose'), '/profile#subject-choose');

  assert.equal(safeNext('//evil.com'), null);
  assert.equal(safeNext('/\\evil.com'), null);
  assert.equal(safeNext('https://evil.com/phish'), null);
  assert.equal(safeNext('javascript:alert(1)'), null);
  assert.equal(safeNext('/login'), null);
  assert.equal(safeNext('/register?next=/dashboard'), null);

  assert.equal(
    loginRedirectFor('/live', '?pin=123456', ''),
    '/login?next=%2Flive%3Fpin%3D123456',
  );
});

test('TelegramAuthButton, TelegramLinkCard, Login, Register, Profile wiring intact', () => {
  const login = fs.readFileSync(path.join(ROOT, 'src/pages/Login.tsx'), 'utf8');
  const register = fs.readFileSync(path.join(ROOT, 'src/pages/Register.tsx'), 'utf8');
  const profile = fs.readFileSync(path.join(ROOT, 'src/pages/Profile.tsx'), 'utf8');
  const btn = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  const card = fs.readFileSync(path.join(ROOT, 'src/components/TelegramLinkCard.tsx'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');

  assert.match(login, /TelegramAuthButton/);
  assert.match(login, /safeNext\(searchParams\.get\('next'\)\)/);
  assert.match(login, /\/profile#subject-choose/);
  assert.match(register, /TelegramAuthButton/);
  assert.match(profile, /TelegramLinkCard/);
  assert.doesNotMatch(profile, /ProfileApi\.linkTelegram/);

  assert.match(btn, /uz_essaygrader_bot/);
  assert.match(btn, /createBotSession/);
  assert.match(btn, /pollBotSession/);
  assert.match(btn, /loginWithInitData/);
  assert.match(btn, /telegram-widget\.js/);

  assert.match(card, /startLinkSession/);
  assert.match(card, /TelegramAuth\.unlink/);
  assert.match(card, /tg_unlink_lockout/);

  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
});

test('translations.json keeps 100% uz/ru/en symmetry and matching placeholders for new tg_* keys', () => {
  const raw = fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8');
  const data = JSON.parse(raw) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz);
  const ruKeys = Object.keys(data.ru);
  const enKeys = Object.keys(data.en);
  assert.equal(uzKeys.length, ruKeys.length);
  assert.equal(uzKeys.length, enKeys.length);

  const requiredKeys = [
    'tg_auth_cta',
    'tg_auth_opening',
    'tg_auth_waiting',
    'tg_auth_bot_hint',
    'tg_auth_open_bot',
    'tg_auth_copy_link',
    'tg_auth_copied',
    'tg_auth_cancel',
    'tg_auth_expired',
    'tg_auth_err_generic',
    'tg_auth_widget_label',
    'tg_status_linked',
    'tg_status_linked_user',
    'tg_link_btn',
    'tg_link_reconnect_btn',
    'tg_link_waiting',
    'tg_link_success',
    'tg_unlink_btn',
    'tg_unlink_success',
    'tg_unlink_lockout',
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
});
