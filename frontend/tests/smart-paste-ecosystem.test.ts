import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { repairAndParseJson } from '../src/ecosystem/smartPaste/jsonRepair.ts';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

test('jsonRepair handles BOM, markdown fences, commentary, trailing commas, and smart quotes without eval', () => {
  const src = read('src/ecosystem/smartPaste/jsonRepair.ts')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/[^\n]*/g, '');
  assert.equal(/\beval\s*\(/.test(src), false);
  assert.equal(/\bnew\s+Function\b/.test(src), false);

  const noisy = [
    '\ufeffHere is your exam JSON:',
    '```json',
    '{',
    '  "title": "Math Rasch",',
    '  "questions": [',
    '    {"text": "1+1=?", "options": ["A) 1", "B) 2",], "correct_answer": "B",},',
    '  ],',
    '}',
    '```',
    'Hope this helps!',
  ].join('\n');

  const res = repairAndParseJson(noisy);
  assert.equal(res.ok, true);
  assert.equal(res.repairs.includes('stripped_bom'), true);
  assert.equal(res.repairs.includes('extracted_markdown_fence'), true);
  assert.equal(res.repairs.includes('removed_trailing_commas'), true);
  const parsed = res.parsed as { title: string; questions: unknown[] };
  assert.equal(parsed.title, 'Math Rasch');
  assert.equal(parsed.questions.length, 1);

  // Smart quotes recovery
  const sq = repairAndParseJson('{\u201ctitle\u201d: \u201cSmart Quotes\u201d, \u201cquestions\u201d: []}');
  assert.equal(sq.ok, true);
  assert.equal(sq.repairs.includes('normalized_smart_quotes'), true);

  // Trailing comma inside string literal must NOT be corrupted
  const commaInString = repairAndParseJson('{"title": "a, }", "questions": []}');
  assert.equal(commaInString.ok, true);
  assert.equal((commaInString.parsed as { title: string }).title, 'a, }');
});

test('SmartPasteStudio is unified into Admin /panel/tests, Teacher /teacher/studio (/teacher/tests), and SmartTestCreate', () => {
  const studio = read('src/ecosystem/smartPaste/SmartPasteStudio.tsx');
  assert.equal(studio.includes('ExamDurationPicker'), true);
  assert.equal(studio.includes('QuestionPreviewCard'), true);
  assert.equal(studio.includes('SmartPasteApi.validate'), true);
  assert.equal(studio.includes('SmartPasteApi.publish'), true);
  assert.equal(studio.includes('SmartPasteApi.exportTest'), true);
  assert.equal(studio.includes('idempotency_key'), true);
  assert.equal(studio.includes('enable_rasch'), true);
  assert.equal(studio.includes('launch_pin_live'), true);

  const panelTests = read('src/pages/PanelTests.tsx');
  assert.equal(panelTests.includes('SmartPasteStudio'), true);
  assert.equal(panelTests.includes('sp_edit_json_btn'), true);
  assert.equal(panelTests.includes('initialPin={initialLivePin}'), true);

  const teacherStudio = read('src/pages/TeacherStudio.tsx');
  assert.equal(teacherStudio.includes('SmartPasteStudio'), true);
  assert.equal(teacherStudio.includes('sp_edit_json_btn'), true);
  assert.equal(teacherStudio.includes('/teacher/live?pin='), true);

  const appTsx = read('src/App.tsx');
  assert.equal(appTsx.includes('path="/teacher/tests"'), true);

  // Legacy JSON importer in SmartTestCreate is unified onto canonical SmartPasteStudio
  const smartCreate = read('src/pages/SmartTestCreate.tsx');
  assert.equal(smartCreate.includes('SmartPasteStudio'), true);
  assert.equal(smartCreate.includes('parseAndValidateSimpleJson'), false);

  // LiveHostConsole accepts initialPin and ?pin=
  const liveHost = read('src/pages/LiveHostConsole.tsx');
  assert.equal(liveHost.includes('initialPin'), true);
  assert.equal(liveHost.includes("get('pin')"), true);
});

test('Sidebar budgets preserved (Admin <= 8, Teacher <= 5) and FooterCredit/bot intact', () => {
  // Admin nav count in panelNav.ts
  const panelNav = read('src/components/panel/panelNav.ts');
  const mainGroupsSection = panelNav.slice(
    panelNav.indexOf('export const PANEL_NAV_GROUPS'),
    panelNav.indexOf('export const ENTERPRISE_PANEL_NAV_ITEMS'),
  );
  const adminNavCount = (mainGroupsSection.match(/\bto:\s*'/g) || []).length;
  assert.ok(adminNavCount <= 8, `Admin sidebar has ${adminNavCount} items (> 8)`);

  // Teacher nav count in Layout.tsx (excluding optional gated titul_omr)
  const layout = read('src/components/Layout.tsx');
  const teacherBlock = layout.slice(
    layout.indexOf("workspace === 'teacher'"),
    layout.indexOf("workspace === 'student'"),
  );
  const teacherAlwaysBlock = teacherBlock.slice(0, teacherBlock.indexOf('can_use_titul_omr'));
  const teacherNavCount = (teacherAlwaysBlock.match(/<NavLink\b/g) || []).length;
  assert.ok(teacherNavCount <= 5, `Teacher sidebar has ${teacherNavCount} items (> 5)`);

  // FooterCredit Instagram + Telegram bot preserved
  assert.equal(
    read('src/components/FooterCredit.tsx').includes('https://www.instagram.com/rozievkomiljon/'),
    true,
  );
  assert.equal(read('src/components/MobileNavDrawer.tsx').includes('useTelegramBotUsername'), true);
});

test('translations.json has 100% uz/ru/en key symmetry, non-empty values, and matching placeholders for all sp_* keys', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uzKeys = Object.keys(dict.uz).sort();
  assert.deepEqual(Object.keys(dict.ru).sort(), uzKeys);
  assert.deepEqual(Object.keys(dict.en).sort(), uzKeys);

  const spKeys = uzKeys.filter((k) => k.startsWith('sp_'));
  assert.ok(spKeys.length >= 75, `Expected >= 75 sp_* keys, got ${spKeys.length}`);

  const phRe = /\{[a-zA-Z0-9_]+\}/g;
  for (const key of spKeys) {
    const uzVal = dict.uz[key];
    const ruVal = dict.ru[key];
    const enVal = dict.en[key];
    assert.ok(uzVal && uzVal.trim().length > 0, `Empty uz.${key}`);
    assert.ok(ruVal && ruVal.trim().length > 0, `Empty ru.${key}`);
    assert.ok(enVal && enVal.trim().length > 0, `Empty en.${key}`);
    const uzPh = (uzVal.match(phRe) || []).sort();
    const ruPh = (ruVal.match(phRe) || []).sort();
    const enPh = (enVal.match(phRe) || []).sort();
    assert.deepEqual(ruPh, uzPh, `Placeholder mismatch ru.${key}`);
    assert.deepEqual(enPh, uzPh, `Placeholder mismatch en.${key}`);
  }
});
