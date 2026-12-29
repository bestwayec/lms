import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const ROOT = path.resolve(import.meta.dirname, '..');

test('Sticky topbar eliminates bleed-through in both Dark and Light modes and wires 60fps animations', () => {
  const css = fs.readFileSync(path.join(ROOT, 'src/styles/landing.css'), 'utf8');
  const landing = fs.readFileSync(path.join(ROOT, 'src/pages/Landing.tsx'), 'utf8');

  // High-opacity sticky header backgrounds (>= 0.92) + blur(16px)
  const darkHeaderMatch = css.match(/--glp-header-bg:\s*rgba\(7,\s*11,\s*18,\s*([0-9.]+)\)/);
  const lightHeaderMatch = css.match(/--glp-header-bg:\s*rgba\(248,\s*250,\s*252,\s*([0-9.]+)\)/);
  assert.ok(darkHeaderMatch && Number(darkHeaderMatch[1]) >= 0.92, 'Dark header opacity must be >= 0.92');
  assert.ok(lightHeaderMatch && Number(lightHeaderMatch[1]) >= 0.92, 'Light header opacity must be >= 0.92');
  assert.match(css, /backdrop-filter:\s*blur\(16px\)/);

  // Keyframe animations & scroll-reveal
  assert.match(css, /@keyframes glpFadeUp/);
  assert.match(css, /@keyframes glpPanelIn/);
  assert.match(css, /@keyframes glpBarGrow/);
  assert.match(css, /@keyframes glpPulseGlow/);
  assert.match(css, /@keyframes glpScorePop/);
  assert.match(css, /\[data-reveal\]\.is-revealed/);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)/);

  // Lightweight IntersectionObserver scroll-reveal + workbench tab replay
  assert.match(landing, /IntersectionObserver/);
  assert.match(landing, /prefers-reduced-motion: reduce/);
  assert.match(landing, /key="rasch"/);
  assert.match(landing, /key="live"/);
  assert.match(landing, /key="essay"/);
  assert.match(landing, /data-reveal/);
});

test('Telegram Auth Button polls fast (1.5s), handles focus/visibilitychange, and shows approved state', () => {
  const btn = fs.readFileSync(path.join(ROOT, 'src/components/TelegramAuthButton.tsx'), 'utf8');
  const api = fs.readFileSync(path.join(ROOT, 'src/lib/api.ts'), 'utf8');
  const authCtx = fs.readFileSync(path.join(ROOT, 'src/auth/AuthContext.tsx'), 'utf8');
  const tma = fs.readFileSync(path.join(ROOT, 'src/pages/tma/telegram.ts'), 'utf8');

  assert.match(btn, /1500/);
  assert.match(btn, /visibilitychange/);
  assert.match(btn, /addEventListener\('focus'/);
  assert.match(btn, /setPhase\('approved'\)/);
  assert.match(btn, /t\('tg_auth_approved'\)/);

  // Seamless TMA auto-auth uses unified v1 webapp endpoint & theme sync
  assert.match(api, /\/api\/v1\/auth\/telegram\/webapp\//);
  assert.match(tma, /syncTelegramTheme/);
  assert.match(authCtx, /themeChanged/);
  assert.match(authCtx, /landingFor\(resolved\)/);
});

test('translations.json keeps 100% uz/ru/en symmetry including tg_auth_approved and FooterCredit', () => {
  const translations = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');

  const uzKeys = Object.keys(translations.uz).sort();
  assert.deepEqual(Object.keys(translations.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(translations.en).sort(), uzKeys);
  assert.equal(translations.uz.tg_auth_approved, 'Tasdiqlandi! Kirilmoqda...');
  assert.ok(translations.ru.tg_auth_approved.trim().length > 0);
  assert.ok(translations.en.tg_auth_approved.trim().length > 0);
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
});
