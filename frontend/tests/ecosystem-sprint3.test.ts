import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';

import {
  advanceEventSeq,
  nextBackoffMs,
  shouldFallbackToPolling,
} from '../src/ecosystem/live/socketFallback.ts';
import {
  cbtDraftStorageKey,
  clearCbtFullDraft,
  loadCbtFullDraft,
  saveCbtFullDraft,
  shouldUseSplitScreen,
} from '../src/ecosystem/cbt/cbtDraftStorage.ts';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

function memoryStorage() {
  const map = new Map<string, string>();
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
  };
}

test('WebSocket fallback switches to HTTP polling after 3 consecutive failures and tracks lastEventId', () => {
  assert.equal(shouldFallbackToPolling(0), false);
  assert.equal(shouldFallbackToPolling(2), false);
  assert.equal(shouldFallbackToPolling(3), true);
  assert.ok(nextBackoffMs(1) >= 300);
  assert.ok(nextBackoffMs(10) <= 18000);
  assert.equal(
    advanceEventSeq(2, [
      { seq: 1, event_type: 'LOBBY_UPDATE', payload: {}, created_at: '' },
      { seq: 5, event_type: 'SESSION_STARTED', payload: {}, created_at: '' },
      { seq: 3, event_type: 'SESSION_PAUSED', payload: {}, created_at: '' },
    ]),
    5,
  );
});

test('CBT full-answer draft auto-save/resume/cleanup and split-screen passage detection work cleanly', () => {
  const store = memoryStorage();
  saveCbtFullDraft(store, 42, {
    answers: { 1: { choices: [10], text: '' }, 36: { choices: [], text: '0,5|O‘zbekiston' } },
    flags: [36],
    eliminated: { 1: [11] },
    currentQIndex: 5,
    updatedAt: 12345,
  });
  assert.equal(cbtDraftStorageKey(42), 'cbt_attempt_draft_42');
  const loaded = loadCbtFullDraft(store, 42);
  assert.ok(loaded);
  assert.equal(loaded.currentQIndex, 5);
  assert.deepEqual(loaded.flags, [36]);
  assert.equal(loaded.answers[36].text, '0,5|O‘zbekiston');
  clearCbtFullDraft(store, 42);
  assert.equal(loadCbtFullDraft(store, 42), null);

  assert.equal(shouldUseSplitScreen('ona_tili', 'Long passage text '.repeat(10), 'Q?'), true);
  assert.equal(shouldUseSplitScreen('huquq', '', 'Very long legal case '.repeat(20)), true);
  assert.equal(shouldUseSplitScreen('kimyo', 'Long text '.repeat(20), 'Q?'), false);
});

test('ChemistryReferenceModal, LiveShell, LiveHostConsole, and TakeTest are wired cleanly', () => {
  const chemModal = read('src/ecosystem/cbt/ChemistryReferenceModal.tsx');
  assert.equal(chemModal.includes('PERIODIC_ELEMENTS'), true);
  assert.equal(chemModal.includes('SOLUBILITY_MATRIX'), true);

  const liveShell = read('src/pages/LiveShell.tsx');
  assert.equal(liveShell.includes('useLiveSessionSocket'), true);
  assert.equal(liveShell.includes('/api/v1/ecosystem/live/join/'), true);

  const hostConsole = read('src/pages/LiveHostConsole.tsx');
  assert.equal(hostConsole.includes('ExamDurationPicker'), true);
  assert.equal(hostConsole.includes('QRCode'), true);
  assert.equal(hostConsole.includes('export-excel'), true);

  const takeTest = read('src/pages/TakeTest.tsx');
  assert.equal(takeTest.includes('ChemistryReferenceModal'), true);
  assert.equal(takeTest.includes('saveCbtFullDraft'), true);
  assert.equal(takeTest.includes('clearCbtFullDraft'), true);

  const app = read('src/App.tsx');
  assert.equal(app.includes('/live/:pin'), true);
  assert.equal(app.includes('/teacher/live'), true);
});

test('translations.json preserves 100% uz/ru/en symmetry with Sprint 3 keys', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uz = Object.keys(dict.uz).sort();
  assert.deepEqual(Object.keys(dict.ru).sort(), uz);
  assert.deepEqual(Object.keys(dict.en).sort(), uz);
  for (const k of [
    'eco_live_join_btn',
    'eco_live_conn_ws',
    'eco_live_conn_poll',
    'eco_live_host_title',
    'eco_live_calibrate_btn',
    'eco_chem_modal_title',
    'eco_chem_tab_periodic',
    'eco_chem_tab_solubility',
  ]) {
    for (const lang of ['uz', 'ru', 'en']) {
      assert.ok(dict[lang][k]?.trim().length > 0, `Missing ${lang}.${k}`);
    }
  }
});
