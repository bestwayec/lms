import test from 'node:test';
import assert from 'node:assert/strict';
import {
  RASH_SUBJECTS,
  SUBJECT_CONFIG,
  areaLabelKey,
  getSubjectConfig,
  isRashSubject,
} from '../src/lib/subjectConfig.ts';

test('the four 1PL RASH subjects are configured as equal hubs', () => {
  assert.deepEqual([...RASH_SUBJECTS], ['uzbek', 'chemistry', 'biology', 'law']);
  for (const subject of RASH_SUBJECTS) {
    const cfg = SUBJECT_CONFIG[subject];
    assert.equal(cfg.key, subject);
    assert.equal(cfg.profileKey, `ms_${subject}`);
    assert.equal(cfg.route, `/${subject}`);
    assert.ok(cfg.titleKey && cfg.titleFallback, `${subject} needs its own title`);
    assert.ok(cfg.subtitleKey && cfg.subtitleFallback, `${subject} needs its own subtitle`);
    assert.ok(cfg.engineKey && cfg.engineFallback.includes('1PL RASH'), `${subject} exposes the RASH engine note`);
    assert.ok(cfg.topics.length >= 8, `${subject} declares its sections`);
    assert.ok(cfg.areas.length >= 6, `${subject} declares its area taxonomy`);
    assert.ok(cfg.areas.includes('other'));
    assert.ok(cfg.tools.length >= 3, `${subject} exposes tools + results/revision/path`);
    assert.ok(cfg.tools.some((tool) => tool.key === 'results'));
    assert.ok(cfg.tools.some((tool) => tool.key === 'revision'));
    for (const tool of cfg.tools) {
      assert.ok(tool.labelKey && tool.fallback);
      if (tool.kind === 'link') assert.ok(tool.to && tool.to.startsWith('/'));
    }
  }
});

test('subject-specific tools: essay only on uzbek, chemistry tables + calculator on chemistry', () => {
  const uzbekTools = SUBJECT_CONFIG.uzbek.tools.map((tool) => tool.key);
  assert.ok(uzbekTools.includes('essay'));
  assert.equal(SUBJECT_CONFIG.uzbek.hasEssay, true);

  for (const subject of ['chemistry', 'biology', 'law'] as const) {
    assert.equal(SUBJECT_CONFIG[subject].hasEssay, false);
    assert.ok(!SUBJECT_CONFIG[subject].tools.some((tool) => tool.key === 'essay'));
  }

  const chemModalTools = SUBJECT_CONFIG.chemistry.tools.filter((tool) => tool.kind === 'modal').map((tool) => tool.key);
  assert.deepEqual(chemModalTools, ['periodic', 'solubility', 'calculator']);
  assert.ok(!SUBJECT_CONFIG.biology.tools.some((tool) => tool.kind === 'modal'));
  assert.ok(!SUBJECT_CONFIG.law.tools.some((tool) => tool.kind === 'modal'));
});

test('area taxonomies mirror backend TOPIC_AREAS buckets per subject', () => {
  assert.ok(SUBJECT_CONFIG.uzbek.areas.includes('spelling'));
  assert.ok(SUBJECT_CONFIG.chemistry.areas.includes('calculation'));
  assert.ok(SUBJECT_CONFIG.biology.areas.includes('genetics'));
  assert.ok(SUBJECT_CONFIG.law.areas.includes('public'));
  assert.equal(areaLabelKey('genetics'), 'uzc_area_genetics');
});

test('getSubjectConfig / isRashSubject guard English and unknown values', () => {
  assert.equal(isRashSubject('chemistry'), true);
  assert.equal(isRashSubject('english'), false);
  assert.equal(isRashSubject('history'), false);
  assert.equal(getSubjectConfig('law').key, 'law');
  // English has its own center; the RASH hub falls back to uzbek for unknown input.
  assert.equal(getSubjectConfig('english').key, 'uzbek');
  assert.equal(getSubjectConfig(undefined).key, 'uzbek');
});
