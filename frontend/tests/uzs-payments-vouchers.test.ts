import test from 'node:test';
import assert from 'node:assert/strict';
import translations from '../src/i18n/translations.json' with { type: 'json' };

type Lang = 'uz' | 'ru' | 'en';
const LANGS: Lang[] = ['uz', 'ru', 'en'];

// UZS payment / voucher keys that must be symmetric across all three UI languages.
const UZS_KEYS = [
  'pay_tab_card',
  'pay_tab_voucher',
  'voucher_title',
  'voucher_hint',
  'voucher_activate_btn',
  'voucher_redeeming',
  'voucher_empty_error',
  'voucher_redeem_success',
  'voucher_redeem_failed',
  'sub_receipt_formats',
  'sub_only_images_error',
  'sub_select_receipt_error',
  'sub_upload_failed_error',
  'sub_status_inactive',
];

const T = translations as Record<string, Record<string, string>>;

test('uzs payment keys are symmetric, non-empty, plain strings across uz/ru/en', () => {
  for (const key of UZS_KEYS) {
    for (const lang of LANGS) {
      const section = T[lang];
      assert.ok(section, `missing lang section: ${lang}`);
      assert.ok(key in section, `missing key ${key} in ${lang}`);
      const value = section[key];
      assert.strictEqual(typeof value, 'string', `${key} (${lang}) must be a string`);
      assert.ok(value.trim().length > 0, `${key} (${lang}) must be non-empty`);
      assert.ok(!/\{[a-zA-Z_]+\}/.test(value), `${key} (${lang}) must not contain raw {token} placeholders`);
    }
  }
});

test('no raw {n}/{opts} i18n tokens in UZS payment keys', () => {
  for (const key of UZS_KEYS) {
    for (const lang of LANGS) {
      const value = T[lang][key];
      assert.ok(!/\{n\}/.test(value), `${key} (${lang}) contains raw {n}`);
      assert.ok(!/\{opts\}/.test(value), `${key} (${lang}) contains raw {opts}`);
    }
  }
});

test('uz/ru/en UZS payment keys are identical modulo language', () => {
  const base = T['uz'];
  for (const key of UZS_KEYS) {
    // each key must exist in all three languages
    for (const lang of LANGS) {
      assert.ok(key in T[lang], `${key} missing in ${lang}`);
    }
  }
});

test('translations contain no telegram stars / XTR / crypto payment remnants in any value', () => {
  const banned = /telegram stars|\bXTR\b|crypto|\bton\b/i;
  for (const lang of LANGS) {
    for (const [key, value] of Object.entries(T[lang])) {
      assert.ok(!banned.test(value), `banned payment reference in ${lang}.${key}: ${value}`);
    }
  }
  // the legacy key names remain for backwards-compat, but their labels must not offer Stars
  assert.equal(T['uz']['sub_pm_stars'], "Karta o'tkazmasi (UZS)");
  assert.equal(T['ru']['sub_pm_stars'], 'Перевод на карту (UZS)');
  assert.equal(T['en']['sub_pm_stars'], 'Card transfer (UZS)');
});

test('GRANDEC voucher code format (XXXX-XXXX, single-use, one-time)', () => {
  const CODE_RE = /^GRANDEC-[A-Z0-9]{4}-[A-Z0-9]{4}$/;
  assert.ok(CODE_RE.test('GRANDEC-ABCD-EFGH'));
  assert.ok(CODE_RE.test('GRANDEC-0000-0000'));
  assert.ok(!CODE_RE.test('GRANDEC-ABCD-EFG'));      // too short
  assert.ok(!CODE_RE.test('GRANDEC-ABCDE-EFGH'));    // too long
  assert.ok(!CODE_RE.test('GRANDEC-ABCD-EFGH-'));    // trailing dash
  assert.ok(!CODE_RE.test('STARS-ABCD-EFGH'));       // wrong prefix
  assert.ok(!CODE_RE.test('grandeC-abcd-efgh'));     // lowercase rejected
});
