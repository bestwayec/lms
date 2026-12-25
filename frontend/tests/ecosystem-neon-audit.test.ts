import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { ALL_PANEL_NAV_ITEMS } from '../src/components/panel/panelNav.ts';
import { applySubjectSwitchSideEffects } from '../src/ecosystem/subjectState.ts';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

test('PanelEssayRubricsTab CRUD + presets + Failed AI Retry Queue are wired into /panel/essays', () => {
  const tab = read('src/ecosystem/PanelEssayRubricsTab.tsx');
  assert.equal(tab.includes('PanelEssayRubricsCard'), true);
  assert.equal(tab.includes('panelListFailedEssays'), true);
  assert.equal(tab.includes('panelRetryFailedEssay'), true);
  assert.equal(tab.includes('rub_retry_ai_btn'), true);

  const card = read('src/components/panel/PanelEssayRubricsCard.tsx');
  assert.equal(card.includes('/api/v1/panel/essay-rubrics/'), true);
  assert.equal(card.includes('ONA_TILI_12_CRITERIA'), true);
  assert.equal(card.includes('MULTILEVEL_CRITERIA'), true);

  const panelTopics = read('src/pages/PanelTopics.tsx');
  assert.equal(panelTopics.includes('PanelEssayRubricsTab'), true);
  assert.equal(panelTopics.includes('/panel/essays'), true);
});

test('PanelTests mounts LiveTimeControlBar, Broken-Key Inline Regrade, and Superadmin LiveHostConsole without sidebar bloat', () => {
  assert.ok(ALL_PANEL_NAV_ITEMS.length <= 9, `Admin sidebar exceeded 9 items: ${ALL_PANEL_NAV_ITEMS.length}`);

  const panelTests = read('src/pages/PanelTests.tsx');
  assert.equal(panelTests.includes('PanelExamControlTab'), true);
  assert.equal(panelTests.includes('<LiveHostConsole superadminMode'), true);
  assert.equal(panelTests.includes('eco_pt_tab_control'), true);
  assert.equal(panelTests.includes('eco_pt_tab_live_pin'), true);

  const ctrl = read('src/ecosystem/PanelExamControlTab.tsx');
  assert.equal(ctrl.includes('LiveTimeControlBar'), true);
  assert.equal(ctrl.includes('getExamDiagnostics'), true);
  assert.equal(ctrl.includes('regradeExam'), true);
  assert.equal(ctrl.includes('infit_mnsq'), true);
  assert.equal(ctrl.includes('outfit_mnsq'), true);
  assert.equal(ctrl.includes('r_pb'), true);

  const bar = read('src/ecosystem/LiveTimeControlBar.tsx');
  assert.equal(bar.includes('set_remaining_minutes'), true);
  assert.equal(bar.includes('attemptTimeControl'), true);
});

test('LiveHostConsole mounts PostExamInsightsCard after ENDED/CALIBRATED and supports Superadmin mode', () => {
  const host = read('src/pages/LiveHostConsole.tsx');
  assert.equal(host.includes('PostExamInsightsCard'), true);
  assert.equal(host.includes('superadminMode'), true);
  assert.equal(host.includes("snapshot.status === 'ENDED' || snapshot.status === 'CALIBRATED'"), true);
  assert.equal(host.includes('snapshot.group_id'), true);
  assert.equal(host.includes("'Accept-Language': lang"), true);
});

test('PanelSettings mounts Audit Trail tab and PanelTeachers supports center_id + Titul expiry with autofill-safe modals', () => {
  const settings = read('src/pages/PanelSettings.tsx');
  assert.equal(settings.includes('PanelAuditTrailTab'), true);
  assert.equal(settings.includes('eco_audit_tab_title'), true);

  const auditTab = read('src/ecosystem/PanelAuditTrailTab.tsx');
  assert.equal(auditTab.includes('panelListAuditEvents'), true);
  assert.equal(auditTab.includes('formatDateTimeLocalized'), true);

  const teachers = read('src/pages/PanelTeachers.tsx');
  assert.equal(teachers.includes('name="center_id"'), true);
  assert.equal(teachers.includes('PanelTeacherTitulToggle'), true);

  const titul = read('src/components/panel/PanelTeacherTitulToggle.tsx');
  assert.equal(titul.includes('expires_at'), true);
  assert.equal(titul.includes('monthly_scan_limit'), true);

  // Zero Chrome autofill regressions in confirmation modals
  for (const modalPath of [
    'src/components/panel/PanelConfirmationSection.tsx',
    'src/components/panel/ImpactPreviewDeleteModal.tsx',
  ]) {
    const src = read(modalPath);
    assert.equal(src.includes('name="confirm_phrase_token"'), true, `${modalPath} missing confirm_phrase_token`);
    assert.equal(src.includes('data-lpignore="true"'), true, `${modalPath} missing data-lpignore`);
    assert.equal(src.includes('autoComplete="off"'), true, `${modalPath} missing autoComplete="off"`);
  }
});

test('Subject switch wipes queryClient AND subject-scoped sessionStorage keys without leaking stale page state', () => {
  let cleared = false;
  let dispatched = '';
  const fakeStore = new Map<string, string>([
    ['eco_topics_cache', 'stale'],
    ['grandec_subj_prev', 'stale'],
    ['unrelated_key', 'keep'],
  ]);
  const storageShim = {
    get length() {
      return fakeStore.size;
    },
    key(index: number) {
      return Array.from(fakeStore.keys())[index] ?? null;
    },
    removeItem(k: string) {
      fakeStore.delete(k);
    },
  };

  applySubjectSwitchSideEffects(
    { clear: () => { cleared = true; } },
    'chemistry',
    (subj) => { dispatched = subj; },
    storageShim,
  );

  assert.equal(cleared, true);
  assert.equal(dispatched, 'chemistry');
  assert.equal(fakeStore.has('eco_topics_cache'), false);
  assert.equal(fakeStore.has('grandec_subj_prev'), false);
  assert.equal(fakeStore.get('unrelated_key'), 'keep');
});

test('translations.json has 100% symmetric uz/ru/en keys, zero empty values, and identical placeholders', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uzKeys = Object.keys(dict.uz).sort();
  assert.deepEqual(Object.keys(dict.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(dict.en).sort(), uzKeys);

  const phRe = /\{[a-zA-Z0-9_]+\}/g;
  for (const k of uzKeys) {
    const uzVal = dict.uz[k];
    const ruVal = dict.ru[k];
    const enVal = dict.en[k];
    assert.ok(typeof uzVal === 'string' && uzVal.trim().length > 0, `Empty uz.${k}`);
    assert.ok(typeof ruVal === 'string' && ruVal.trim().length > 0, `Empty ru.${k}`);
    assert.ok(typeof enVal === 'string' && enVal.trim().length > 0, `Empty en.${k}`);
    const uzPh = Array.from(new Set(uzVal.match(phRe) ?? [])).sort();
    const ruPh = Array.from(new Set(ruVal.match(phRe) ?? [])).sort();
    const enPh = Array.from(new Set(enVal.match(phRe) ?? [])).sort();
    assert.deepEqual(ruPh, uzPh, `Placeholder mismatch in ru.${k}`);
    assert.deepEqual(enPh, uzPh, `Placeholder mismatch in en.${k}`);
  }
});

test('FooterCredit Instagram link and @uz_essaygrader_bot remain intact', () => {
  assert.equal(
    read('src/components/FooterCredit.tsx').includes('https://www.instagram.com/rozievkomiljon/'),
    true,
  );
  assert.equal(read('src/lib/assignmentHub.ts').includes('uz_essaygrader_bot'), true);
});
