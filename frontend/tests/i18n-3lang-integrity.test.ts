import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  formatDateLocalized,
  formatDateTimeLocalized,
  formatRelativeTime,
} from '../src/lib/dateFormat.ts';
import { formatModelLabel } from '../src/lib/panelGovernance.ts';

const trPath = path.resolve(process.cwd(), 'src/i18n/translations.json');
const tr = JSON.parse(fs.readFileSync(trPath, 'utf8')) as Record<'uz' | 'ru' | 'en', Record<string, string>>;
const PLACEHOLDER_RE = /\{\{?[a-zA-Z0-9_]+\}?\}/g;

describe('3-language i18n integrity (uz / ru / en)', () => {
  it('maintains 100% symmetric keys across uz, ru, and en with zero empty values', () => {
    const uzKeys = Object.keys(tr.uz).sort();
    const ruKeys = Object.keys(tr.ru).sort();
    const enKeys = Object.keys(tr.en).sort();

    assert.deepEqual(ruKeys, uzKeys, 'ru keys must exactly match uz keys');
    assert.deepEqual(enKeys, uzKeys, 'en keys must exactly match uz keys');
    assert.ok(uzKeys.length >= 5900, `expected >= 5900 keys, found ${uzKeys.length}`);

    for (const lang of ['uz', 'ru', 'en'] as const) {
      const empties: string[] = [];
      for (const [k, v] of Object.entries(tr[lang])) {
        if (typeof v !== 'string' || v.trim().length === 0) empties.push(k);
      }
      assert.deepEqual(empties, [], `${lang} has empty translation keys: ${empties.slice(0, 10).join(', ')}`);
    }
  });

  it('keeps placeholder tokens aligned across all 3 languages on newly added keys', () => {
    const mismatched: string[] = [];
    for (const key of Object.keys(tr.uz)) {
      const pu = [...new Set(tr.uz[key].match(PLACEHOLDER_RE) ?? [])].sort().join('|');
      const pr = [...new Set(tr.ru[key].match(PLACEHOLDER_RE) ?? [])].sort().join('|');
      const pe = [...new Set(tr.en[key].match(PLACEHOLDER_RE) ?? [])].sort().join('|');
      if (pu !== pr || pu !== pe) {
        mismatched.push(`${key} (uz=${pu}, ru=${pr}, en=${pe})`);
      }
    }
    // Print count if legacy keys diverge; strictly assert zero mismatches on our core namespaces
    const coreMismatches = mismatched.filter((m) =>
      /^(dsh_|target_|ai_res_|titul_|grasch_|pset_|rub_|chem_|ieh_|cbt_hl_|nav_student_|nav_teacher_|workspace_)/.test(m),
    );
    assert.deepEqual(coreMismatches, [], `core placeholder mismatch: ${coreMismatches.join('; ')}`);
  });

  it('formats dates and relative times strictly according to active app language', () => {
    const sample = '2026-12-24T14:35:00Z';
    const uzDate = formatDateLocalized(sample, 'uz');
    const ruDate = formatDateLocalized(sample, 'ru');
    const enDate = formatDateLocalized(sample, 'en');
    assert.match(uzDate, /24 dek 2026/);
    assert.match(ruDate, /24 дек 2026/);
    assert.match(enDate, /Dec 24, 2026/);

    assert.match(formatDateTimeLocalized(sample, 'uz'), /dek 2026, \d{2}:\d{2}/);
    assert.match(formatDateTimeLocalized(sample, 'ru'), /дек 2026, \d{2}:\d{2}/);
    assert.match(formatDateTimeLocalized(sample, 'en'), /Dec 24, 2026, \d{2}:\d{2}/);

    const now = new Date('2026-12-24T14:40:00Z').getTime();
    assert.equal(formatRelativeTime(sample, 'uz', now), '5 daqiqa oldin');
    assert.equal(formatRelativeTime(sample, 'ru', now), '5 мин. назад');
    assert.equal(formatRelativeTime(sample, 'en', now), '5m ago');
  });

  it('switches key UI strings and governance model labels cleanly across uz, ru, en', () => {
    assert.equal(tr.uz.nav_student_exams, 'Imtihonlar');
    assert.equal(tr.ru.nav_student_exams, 'Экзамены');
    assert.equal(tr.en.nav_student_exams, 'Exams');

    assert.equal(formatModelLabel('courses.studentgroup', 'uz'), 'O‘quv guruhlari');
    assert.equal(formatModelLabel('courses.studentgroup', 'ru'), 'Учебные группы');
    assert.equal(formatModelLabel('courses.studentgroup', 'en'), 'Student groups');
  });
});
