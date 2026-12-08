import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveScoringPresentation } from '../src/lib/resultPresentation.ts';
import { getAnalyticsModePresentation, shouldExposeRaschMetric } from '../src/lib/analyticsPresentation.ts';
import { resolveCbtSubjectMeta } from '../src/lib/cbtReliability.ts';
import { classifyTmaAssignedItem } from '../src/lib/assignmentHub.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  string,
  Record<string, unknown>
>;

describe('Phase 4K i18n parity & zero Rasch leakage in English', () => {
  it('enforces 100% key parity across uz, ru, en with zero empty strings or nested dicts', () => {
    assert.deepEqual(Object.keys(translations).sort(), ['en', 'ru', 'uz']);

    const uzKeys = Object.keys(translations.uz).sort();
    const ruKeys = Object.keys(translations.ru).sort();
    const enKeys = Object.keys(translations.en).sort();

    assert.deepEqual(ruKeys, uzKeys);
    assert.deepEqual(enKeys, uzKeys);

    for (const lang of ['uz', 'ru', 'en'] as const) {
      for (const key of uzKeys) {
        const val = translations[lang][key];
        assert.equal(typeof val, 'string', `${lang}.${key} must be a plain string (not nested dict)`);
        assert.ok((val as string).trim().length > 0, `${lang}.${key} must not be empty`);
      }
    }
  });

  it('prevents Rasch label leakage across English presentation, analytics, CBT, and TMA helpers', () => {
    const englishScoring = resolveScoringPresentation({
      test_subject: 'english',
      is_english: true,
      scoring_state: 'RAW',
      score: 34,
      max_score: 40,
      percentage: 85,
      english_skills: {
        band_score: '7.5',
        cefr_level: 'C1',
        section_scores: { listening: '8.0', reading: '7.5' },
      },
      rash_assessment: {
        score: '65.0',
        level: 'A',
        theta: 1.2,
      },
    });
    assert.equal(englishScoring.cardKind, 'english_skills');
    assert.equal(englishScoring.isEnglish, true);
    assert.equal(englishScoring.rasch, null);
    assert.equal(englishScoring.english?.bandScore, '7.5');
    assert.equal(englishScoring.english?.cefrLevel, 'C1');

    assert.equal(shouldExposeRaschMetric({ is_english: true, subject: 'english' }), false);
    const englishAnalytics = getAnalyticsModePresentation({
      subject: 'english',
      is_english: true,
      scoring_state: 'RAW',
    });
    assert.equal(englishAnalytics.isEnglish, true);
    assert.equal(englishAnalytics.showRasch, false);

    const englishCbtPolicy = resolveCbtSubjectMeta({
      subject: 'english',
      is_english: true,
    });
    assert.equal(englishCbtPolicy.isEnglish, true);
    assert.equal(englishCbtPolicy.showRaschBadges, false);

    const tmaEnglishItem = classifyTmaAssignedItem({
      due_date: new Date(Date.now() + 86_400_000).toISOString(),
      status: 'not_started',
      is_completed: false,
      subject: 'english',
      is_english: true,
    });
    assert.equal(tmaEnglishItem.isEnglishIsolated, true);
    assert.equal(tmaEnglishItem.showRaschBadge, false);
  });
});
