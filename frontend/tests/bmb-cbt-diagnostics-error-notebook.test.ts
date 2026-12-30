import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

import {
  buildOfflineSyncAnswers,
  mergeOfflineAndServerAnswers,
  recordAnswerTelemetry,
  type OfflineCbtSnapshot,
} from '../src/lib/offlineCbtStore.ts';
import { getVisiblePanelNavGroups } from '../src/components/panel/panelNav.ts';

const ROOT = path.resolve(import.meta.dirname, '..');

test('translations.json maintains 100% uz/ru/en symmetry and placeholder parity for Wave A keys', () => {
  const data = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'src/i18n/translations.json'), 'utf8'),
  ) as Record<'uz' | 'ru' | 'en', Record<string, string>>;

  const uzKeys = Object.keys(data.uz).sort();
  assert.deepEqual(Object.keys(data.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(data.en).sort(), uzKeys);

  const extractPlaceholders = (s: string) =>
    [...s.matchAll(/\{\{?[a-zA-Z0-9_]+\}?\}/g)].map((m) => m[0]).sort().join('|');

  const prefixes = ['cbt_sync_', 'cbt_strike_', 'bmb_', 'cog_', 'ia_', 'errnb_'];
  const waveAKeys = uzKeys.filter((k) => prefixes.some((p) => k.startsWith(p)));
  assert.ok(waveAKeys.length >= 50, `Expected >= 50 Wave A i18n keys, found ${waveAKeys.length}`);

  for (const key of waveAKeys) {
    for (const lang of ['uz', 'ru', 'en'] as const) {
      assert.ok(data[lang][key]?.trim().length > 0, `${lang}.${key} must not be empty`);
    }
    const ph = extractPlaceholders(data.uz[key]);
    assert.equal(extractPlaceholders(data.ru[key]), ph, `Placeholder mismatch in ru.${key}`);
    assert.equal(extractPlaceholders(data.en[key]), ph, `Placeholder mismatch in en.${key}`);
  }
});

test('offlineCbtStore merges dirty local crash-recovery answers, tracks telemetry, and builds batch payloads', () => {
  const serverAnswers = {
    10: { choices: [101], text: '' },
    20: { choices: [], text: '' },
  };
  const localSnap: OfflineCbtSnapshot = {
    attemptId: '77',
    answers: {
      10: { choices: [102], text: '' },
      20: { choices: [], text: '3,50' },
    },
    flags: [20],
    eliminated: { 10: [103] },
    timeSpentMs: { 10: 14500, 20: 22000 },
    answerChanges: { 10: 1, 20: 0 },
    dirtyQuestionIds: [10, 20],
    updatedAt: Date.now(),
  };

  const { merged, pendingQuestionIds } = mergeOfflineAndServerAnswers(serverAnswers, localSnap);
  assert.deepEqual(merged[10].choices, [102]);
  assert.equal(merged[20].text, '3,50');
  assert.deepEqual(pendingQuestionIds.sort((a, b) => a - b), [10, 20]);

  const t1 = recordAnswerTelemetry({
    prevTimeMs: 10000,
    prevChanges: 0,
    hadPriorAnswer: true,
    deltaMs: 4500,
    answerChanged: true,
  });
  assert.equal(t1.timeSpentMs, 14500);
  assert.equal(t1.answerChanges, 1);

  const clamped = recordAnswerTelemetry({
    prevTimeMs: 7_199_000,
    prevChanges: 500,
    hadPriorAnswer: true,
    deltaMs: 50_000,
    answerChanged: true,
  });
  assert.equal(clamped.timeSpentMs, 7_200_000);
  assert.equal(clamped.answerChanges, 500);

  const batch = buildOfflineSyncAnswers(
    [10, 20],
    merged,
    { 10: 14500, 20: 22000 },
    { 10: 1, 20: 0 },
    '2026-12-30T06:00:00Z',
  );
  assert.equal(batch.length, 2);
  assert.deepEqual(batch[0].answer_payload.choice_ids, [102]);
  assert.equal(batch[0].time_spent_ms, 14500);
  assert.equal(batch[0].answer_changes, 1);
  assert.equal(batch[1].answer_payload.text_answer, '3,50');
});

test('Wave A CBT, Diagnostics, Item Analysis, Error Notebook, FooterCredit, bot handle, and sidebar invariants hold', () => {
  const takeTest = fs.readFileSync(path.join(ROOT, 'src/pages/TakeTest.tsx'), 'utf8');
  const examQuestions = fs.readFileSync(path.join(ROOT, 'src/components/ExamQuestions.tsx'), 'utf8');
  const results = fs.readFileSync(path.join(ROOT, 'src/pages/Results.tsx'), 'utf8');
  const testsPage = fs.readFileSync(path.join(ROOT, 'src/pages/Tests.tsx'), 'utf8');
  const studioResults = fs.readFileSync(path.join(ROOT, 'src/pages/TeacherStudioResults.tsx'), 'utf8');
  const footer = fs.readFileSync(path.join(ROOT, 'src/components/FooterCredit.tsx'), 'utf8');
  const layout = fs.readFileSync(path.join(ROOT, 'src/components/Layout.tsx'), 'utf8');
  const tgBot = fs.readFileSync(path.join(ROOT, 'src/lib/telegramBot.ts'), 'utf8');

  // Feature #1: Offline sync, 5s flush, keepalive, right-click & 44px strikethrough, split-screen, XSS-safe highlighter
  assert.match(takeTest, /\/api\/v1\/attempts\/\$\{attemptId\}\/sync-answers\//);
  assert.match(takeTest, /persistOfflineCbtSnapshot/);
  assert.match(takeTest, /loadOfflineCbtSnapshot/);
  assert.match(takeTest, /cbt_sync_offline/);
  assert.match(takeTest, /onContextMenu/);
  assert.match(takeTest, /minWidth: 44/);
  assert.match(takeTest, /single-q-split has-passage/);
  assert.doesNotMatch(examQuestions, /dangerouslySetInnerHTML/);

  // Feature #3: Cognitive diagnostics, Teacher Item Analysis, Smart Error Notebook drill
  assert.match(results, /CognitiveDiagnosticsCard/);
  assert.match(studioResults, /TeacherItemAnalysisPanel/);
  assert.match(testsPage, /ErrorNotebookPanel/);
  assert.match(testsPage, /searchParams\.get\('tab'\) === 'errors'/);

  // Invariants: FooterCredit, grandec_uz_bot, zero uz_essaygrader_bot, sidebar budgets
  assert.match(footer, /https:\/\/www\.instagram\.com\/rozievkomiljon\//);
  assert.match(tgBot, /grandec_uz_bot/);

  const adminItems = getVisiblePanelNavGroups().flatMap((g) => g.items);
  assert.ok(adminItems.length <= 8, `Admin sidebar exceeded budget: ${adminItems.length} > 8`);

  const teacherSectionMatch = layout.match(/workspace === 'teacher'[\s\S]*?<\/Section>/);
  assert.ok(teacherSectionMatch, 'Teacher sidebar section missing in Layout.tsx');
  const teacherBaseOnly = teacherSectionMatch[0].replace(/\{caps\?\.can_use_titul_omr === true && \([\s\S]*?\)\}/, '');
  const teacherNavLinks = teacherBaseOnly.match(/<NavLink\b/g) || [];
  assert.ok(teacherNavLinks.length <= 5, `Teacher sidebar exceeded budget: ${teacherNavLinks.length} > 5`);
});
