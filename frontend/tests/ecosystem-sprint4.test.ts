import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';

const read = (rel: string) => readFileSync(resolve(process.cwd(), rel), 'utf8');

test('TopicsShell, PostExamInsightsCard, PanelCenterAnalyticsTab, and TakeTest loose ends are wired', () => {
  const topics = read('src/pages/TopicsShell.tsx');
  assert.equal(topics.includes('UnifiedResultStrip'), true);
  assert.equal(topics.includes('/api/v1/ecosystem/topics/start-drill/'), true);
  assert.equal(topics.includes('assigned_homework'), true);
  assert.equal(topics.includes('weakest_topics'), true);

  const grp = read('src/components/teacher/GroupRaschPanel.tsx');
  assert.equal(grp.includes('PostExamInsightsCard'), true);

  const settings = read('src/pages/PanelSettings.tsx');
  assert.equal(settings.includes('PanelCenterAnalyticsTab'), true);
  assert.equal(settings.includes('PanelSubjectProfilesTab'), true);

  const panelTopics = read('src/pages/PanelTopics.tsx');
  assert.equal(panelTopics.includes('PanelEssayRubricsTab'), true);
  assert.equal(read('src/ecosystem/PanelEssayRubricsTab.tsx').includes('PanelEssayRubricsCard'), true);

  const takeTest = read('src/pages/TakeTest.tsx');
  assert.equal(takeTest.includes('loadCbtFullDraft'), true);
  assert.equal(takeTest.includes('shouldUseSplitScreen'), true);
});

test('FooterCredit Instagram link and uz_essaygrader_bot are preserved', () => {
  assert.equal(read('src/components/FooterCredit.tsx').includes('https://www.instagram.com/rozievkomiljon/'), true);
  assert.equal(read('src/components/MobileNavDrawer.tsx').includes('uz_essaygrader_bot'), true);
});

test('translations.json preserves 100% uz/ru/en key symmetry, non-empty strings, and Sprint 4 keys', () => {
  const dict = JSON.parse(read('src/i18n/translations.json')) as Record<string, Record<string, string>>;
  const uz = Object.keys(dict.uz).sort();
  assert.deepEqual(Object.keys(dict.ru).sort(), uz);
  assert.deepEqual(Object.keys(dict.en).sort(), uz);
  for (const k of [
    'eco_topics_subtitle',
    'eco_hw_banner_title',
    'eco_weak3_title',
    'eco_rec_drill_btn',
    'eco_mastery_label',
    'eco_post_exam_title',
    'eco_assign_weak_hw_btn',
    'eco_center_tab_title',
    'eco_growth_delta',
  ]) {
    for (const lang of ['uz', 'ru', 'en']) {
      assert.ok(dict[lang][k]?.trim().length > 0, `Missing ${lang}.${k}`);
    }
  }
});
