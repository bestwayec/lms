import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';

import {
  DURATION_PRESETS,
  formatCountdownLabel,
  validateDurationInput,
} from '../src/ecosystem/durationHelpers.ts';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

test('duration helpers validate presets, custom 5..360, and untimed mode', () => {
  assert.deepEqual([...DURATION_PRESETS], [30, 45, 60, 90, 120, 150, 180]);
  assert.deepEqual(validateDurationInput(120, false), { ok: true, durationMinutes: 120, isUntimed: false });
  assert.deepEqual(validateDurationInput(5, false), { ok: true, durationMinutes: 5, isUntimed: false });
  assert.deepEqual(validateDurationInput(360, false), { ok: true, durationMinutes: 360, isUntimed: false });
  assert.deepEqual(validateDurationInput(null, true), { ok: true, durationMinutes: null, isUntimed: true });
  assert.equal(validateDurationInput(4, false).ok, false);
  assert.equal(validateDurationInput(361, false).ok, false);

  assert.equal(formatCountdownLabel(null, true), '∞');
  assert.equal(formatCountdownLabel(125, false), '02:05');
  assert.equal(formatCountdownLabel(3661, false), '1:01:01');
});

test('Sprint 2 controls are wired into GroupRaschPanel, PanelSubjectProfilesTab, and TakeTest', () => {
  const grp = read('src/components/teacher/GroupRaschPanel.tsx');
  assert.equal(grp.includes('LiveTimeControlBar'), true);
  assert.equal(grp.includes('broken_key_items'), true);
  assert.equal(grp.includes('regradeExam'), true);
  assert.equal(grp.includes('dtm_scores'), true);

  const panelSubj = read('src/ecosystem/PanelSubjectProfilesTab.tsx');
  assert.equal(panelSubj.includes('ExamDurationPicker'), true);

  const takeTest = read('src/pages/TakeTest.tsx');
  assert.equal(takeTest.includes('getAttemptTimer'), true);
  assert.equal(takeTest.includes('isPausedByProctor'), true);
  assert.equal(takeTest.includes('sendBeacon'), true);
  assert.equal(takeTest.includes('pagehide'), true);
});

test('translations.json preserves 100% uz/ru/en symmetry with Sprint 2 keys', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uz = Object.keys(dict.uz).sort();
  assert.deepEqual(Object.keys(dict.ru).sort(), uz);
  assert.deepEqual(Object.keys(dict.en).sort(), uz);
  for (const key of [
    'eco_dur_picker_label',
    'eco_tc_title',
    'eco_tc_pause',
    'eco_tc_resume',
    'eco_broken_key_title',
    'eco_regrade_btn',
    'eco_dtm_label',
    'eco_attempt_paused_title',
  ]) {
    for (const lang of ['uz', 'ru', 'en']) {
      assert.ok(dict[lang][key]?.trim().length > 0, `Missing ${lang}.${key}`);
    }
  }
});
