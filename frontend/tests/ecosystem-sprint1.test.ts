import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';

import {
  applySubjectSwitchSideEffects,
  formatContextPillLabel,
  hasEssayModuleForUser,
} from '../src/ecosystem/subjectState.ts';
import { EcosystemQueryClient, ecosystemKeys } from '../src/ecosystem/queryClient.ts';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

test('topbar renders zero interactive SubjectSwitcher controls and links context pill to /profile#subject-choose', () => {
  const navbar = read('src/components/Navbar.tsx');
  const layout = read('src/components/Layout.tsx');
  assert.equal(navbar.includes("from './SubjectSwitcher'"), false, 'Navbar must not import SubjectSwitcher');
  assert.equal(navbar.includes('<SubjectSwitcher'), false, 'Navbar must not render SubjectSwitcher');
  assert.equal(layout.includes("from './SubjectSwitcher'"), false, 'Layout must not import SubjectSwitcher');
  assert.equal(layout.includes('<SubjectSwitcher'), false, 'Layout must not mount SubjectSwitcher rail');
  assert.equal(navbar.includes('/profile#subject-choose'), true, 'Navbar pill must link to /profile#subject-choose');
});

test('essay module enabled ONLY for ona_tili and ingliz_tili across pure helper and all nav shells', () => {
  assert.equal(hasEssayModuleForUser({ active_subject_code: 'ona_tili' }), true);
  assert.equal(hasEssayModuleForUser({ active_subject_code: 'ingliz_tili' }), true);
  for (const subj of ['kimyo', 'biologiya', 'huquq', 'matematika', 'fizika', 'tarix', 'geografiya']) {
    assert.equal(
      hasEssayModuleForUser({ active_subject_code: subj }),
      false,
      `Essay must be disabled for ${subj}`,
    );
  }
  assert.equal(
    hasEssayModuleForUser({
      active_subject_code: 'kimyo',
      subject_capabilities: { subject_code: 'kimyo', has_essay_module: false },
    }),
    false,
  );

  for (const shell of [
    'src/components/Navbar.tsx',
    'src/components/Layout.tsx',
    'src/components/MobileNavDrawer.tsx',
    'src/components/BottomNav.tsx',
  ]) {
    const src = read(shell);
    assert.equal(src.includes('hasEssayModuleForUser'), true, `${shell} must gate AI Esse link`);
  }
});

test('switching active subject triggers full queryClient.clear()', () => {
  const qc = new EcosystemQueryClient();
  qc.setQueryData(ecosystemKeys.resultsSummary('ona_tili'), { total_attempts: 4 });
  qc.setQueryData(ecosystemKeys.resultsHistory('all'), { total: 4 });
  assert.equal(qc.size, 2);

  let emitted = '';
  applySubjectSwitchSideEffects(qc, 'chemistry', (legacy) => {
    emitted = legacy;
  });

  assert.equal(qc.size, 0, 'queryClient.clear() must wipe all cached entries on subject switch');
  assert.equal(emitted, 'chemistry');
});

test('Tests.tsx removes duplicate subject filter bar and core pages mount UnifiedResultStrip', () => {
  const testsPage = read('src/pages/Tests.tsx');
  assert.equal(testsPage.includes('SUBJECT_FILTER_ORDER'), false, 'Tests.tsx must not render duplicate subject switcher');

  for (const page of [
    'src/pages/Dashboard.tsx',
    'src/pages/Tests.tsx',
    'src/pages/TopicsShell.tsx',
    'src/pages/LiveShell.tsx',
    'src/pages/EssayTopics.tsx',
    'src/pages/Profile.tsx',
  ]) {
    assert.equal(read(page).includes('UnifiedResultStrip'), true, `${page} must mount UnifiedResultStrip`);
  }
});

test('FooterCredit preserves Instagram link and @uz_essaygrader_bot', () => {
  const footer = read('src/components/FooterCredit.tsx');
  const drawer = read('src/components/MobileNavDrawer.tsx');
  assert.equal(footer.includes('https://www.instagram.com/rozievkomiljon/'), true);
  assert.equal(drawer.includes('uz_essaygrader_bot') || footer.includes('uz_essaygrader_bot'), true);
});

test('context pill formats localized 3-language labels cleanly', () => {
  const user = { active_subject_code: 'ona_tili', target_exam: 'milliy_sertifikat' };
  assert.equal(formatContextPillLabel(user, 'uz'), 'Ona tili · Milliy sertifikat');
  assert.equal(formatContextPillLabel(user, 'ru'), 'Родной язык · Национальный сертификат');
  assert.equal(formatContextPillLabel(user, 'en'), 'Uzbek · National Certificate');
});

test('translations.json has 100% symmetric uz/ru/en keys with zero empty strings', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uzKeys = Object.keys(dict.uz).sort();
  const ruKeys = Object.keys(dict.ru).sort();
  const enKeys = Object.keys(dict.en).sort();
  assert.deepEqual(ruKeys, uzKeys);
  assert.deepEqual(enKeys, uzKeys);

  for (const lang of ['uz', 'ru', 'en']) {
    for (const k of uzKeys) {
      assert.equal(typeof dict[lang][k], 'string', `${lang}.${k} must be string`);
      assert.ok(dict[lang][k].trim().length > 0, `${lang}.${k} must not be empty`);
    }
  }
});
