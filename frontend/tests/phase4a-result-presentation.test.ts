import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CANONICAL_SCORING_STATES,
  resolveScoringPresentation,
} from '../src/lib/resultPresentation.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  'uz' | 'ru' | 'en',
  Record<string, string>
>;

describe('Phase 4A result presentation & 5-state vs English isolation', () => {
  it('maps all 5 canonical scoring_state values with distinct badges and honest disclaimers', () => {
    const badges = new Set<string>();
    const disclaimers = new Set<string>();

    for (const state of CANONICAL_SCORING_STATES) {
      const pres = resolveScoringPresentation({
        test_subject: 'chemistry',
        is_english: false,
        scoring_state: state,
        official_national_equivalence: state === 'OFFICIAL_EQUIVALENT',
        score: 36,
        max_score: 45,
        percentage: 80,
        rash_assessment: {
          score: '68.4',
          level: 'A',
          theta: 1.42,
          person_se: 0.24,
          scoring_state: state,
          official_national_equivalence: state === 'OFFICIAL_EQUIVALENT',
        },
      });

      assert.equal(pres.cardKind, 'rasch_assessment');
      assert.equal(pres.isEnglish, false);
      assert.equal(pres.english, null);
      assert.ok(pres.rasch);
      assert.equal(pres.rasch.scoringState, state);
      assert.equal(pres.rasch.isOfficialEquivalent, state === 'OFFICIAL_EQUIVALENT');
      assert.equal(pres.rasch.theta, 1.42);
      assert.equal(pres.rasch.personSe, 0.24);
      assert.equal(pres.rasch.scaledScore, 68.4);

      badges.add(pres.rasch.badgeKey);
      disclaimers.add(pres.rasch.disclaimerKey);

      for (const lang of ['uz', 'ru', 'en'] as const) {
        assert.ok(translations[lang][pres.rasch.badgeKey], `Missing badge ${pres.rasch.badgeKey} in ${lang}`);
        assert.ok(
          translations[lang][pres.rasch.disclaimerKey],
          `Missing disclaimer ${pres.rasch.disclaimerKey} in ${lang}`,
        );
      }
    }

    assert.equal(badges.size, 5);
    assert.equal(disclaimers.size, 5);
  });

  it('never leaks Official UZBMB status onto CALIBRATED_GRANDEC_MOCK or UNCALIBRATED_RASCH', () => {
    for (const state of ['UNCALIBRATED_RASCH', 'CALIBRATED_GRANDEC_MOCK'] as const) {
      const pres = resolveScoringPresentation({
        test_subject: 'uzbek',
        scoring_state: state,
        score: 40,
        max_score: 45,
      });
      assert.ok(pres.rasch);
      assert.equal(pres.rasch.isOfficialEquivalent, false);
      for (const lang of ['uz', 'ru', 'en'] as const) {
        const badgeText = translations[lang][pres.rasch.badgeKey].toLowerCase();
        assert.equal(badgeText.includes('rasmiy ekvivalent'), false);
        assert.equal(badgeText.includes('official uzbmb'), false);
      }
    }
  });

  it('isolates English (IELTS & CEFR Multilevel) results with zero Rasch scales or terms', () => {
    const englishInputs = [
      {
        is_english: true,
        subject: 'english',
        scoring_state: 'OFFICIAL_EQUIVALENT',
        rash_assessment: { score: '70.0', theta: 2.0 },
        english_skills: {
          band_score: '7.5',
          cefr_level: 'C1',
          section_scores: { listening: 8.0, reading: 7.5, writing: 7.0, speaking: 7.5 },
        },
        score: 35,
        max_score: 40,
        percentage: 87.5,
      },
      {
        test_subject: 'english',
        exam_type: 'cefr_multilevel',
        cefr_summary: {
          overall: { score: 62, level: 'B2' },
          sections: [
            { code: 'LISTENING', name: 'Listening', status: 'scored', score: 65, level: 'B2' },
            { code: 'READING', name: 'Reading', status: 'scored', score: 60, level: 'B2' },
          ],
        },
      },
    ];

    for (const payload of englishInputs) {
      const pres = resolveScoringPresentation(payload);
      assert.equal(pres.cardKind, 'english_skills');
      assert.equal(pres.isEnglish, true);
      assert.equal(pres.rasch, null);
      assert.ok(pres.english);
      assert.ok(pres.english.cefrLevel);
      assert.ok(pres.english.bandScore);
      assert.ok(pres.english.sections.length >= 2);
    }

    const enCardKeys = [
      'en_card_badge',
      'en_card_band_label',
      'en_card_cefr_label',
      'en_card_sections_title',
      'en_card_estimate_note',
    ];
    for (const lang of ['uz', 'ru', 'en'] as const) {
      for (const key of enCardKeys) {
        const text = translations[lang][key];
        assert.ok(text, `Missing ${key} in ${lang}`);
        assert.equal(/rasch|rash|theta|uzbmb|milliy sertifikat/i.test(text), false, `${key} in ${lang} leaked Rasch terms`);
      }
    }
  });

  it('preserves pending written grading status across subjects', () => {
    const pres = resolveScoringPresentation({
      test_subject: 'biology',
      scoring_state: 'UNCALIBRATED_RASCH',
      grading_status: 'pending_grading',
      score: 28,
      max_score: 45,
      percentage: 62,
    });
    assert.equal(pres.isPendingGrading, true);
    assert.ok(pres.rasch);
    assert.equal(pres.rasch.scoringState, 'UNCALIBRATED_RASCH');
  });

  it('isolates historical ielts_academic/ielts_general tests and blocks unverified OFFICIAL_EQUIVALENT', () => {
    for (const examType of ['ielts_academic', 'ielts_general', 'multilevel', 'cefr'] as const) {
      const pres = resolveScoringPresentation({
        test_subject: 'uzbek',
        exam_type: examType,
        scoring_state: 'CALIBRATED_GRANDEC_MOCK',
        rash_assessment: { score: '65.0', theta: 1.2 },
        english_skills: { band_score: '7.0', cefr_level: 'C1' },
      });
      assert.equal(pres.cardKind, 'english_skills', `Expected English card for ${examType}`);
      assert.equal(pres.isEnglish, true);
      assert.equal(pres.rasch, null);
    }

    const unverified = resolveScoringPresentation({
      test_subject: 'uzbek',
      scoring_state: 'OFFICIAL_EQUIVALENT',
      official_national_equivalence: false,
      score: 40,
      max_score: 45,
    });
    assert.ok(unverified.rasch);
    assert.equal(unverified.rasch.scoringState, 'CALIBRATED_GRANDEC_MOCK');
    assert.equal(unverified.rasch.isOfficialEquivalent, false);

    const omittedFlag = resolveScoringPresentation({
      test_subject: 'law',
      scoring_state: 'OFFICIAL_EQUIVALENT',
      score: 40,
      max_score: 45,
    });
    assert.ok(omittedFlag.rasch);
    assert.equal(omittedFlag.rasch.scoringState, 'CALIBRATED_GRANDEC_MOCK');
    assert.equal(omittedFlag.rasch.isOfficialEquivalent, false);
  });

  it('derives A+..C and NC (<46) grades and builds Nima uchun [Daraja]? breakdown for RASH subjects only', () => {
    const cases: Array<[number, string]> = [
      [72.5, 'A+'],
      [65.0, 'A'],
      [60.0, 'B+'],
      [55.0, 'B'],
      [50.0, 'C+'],
      [46.0, 'C'],
      [41.2, 'NC'],
    ];

    for (const [score, expectedGrade] of cases) {
      const pres = resolveScoringPresentation({
        test_subject: 'chemistry',
        scoring_state: 'CALIBRATED_GRANDEC_MOCK',
        rasch_score: score,
        score: 30,
        max_score: 45,
      });
      assert.ok(pres.rasch);
      assert.equal(pres.rasch.level, expectedGrade);
      assert.ok(pres.rasch.whyGrade);
      assert.equal(pres.rasch.whyGrade.title, `Nima uchun ${expectedGrade}?`);
      assert.match(pres.rasch.whyGrade.formula, /T = 50 \+ 10/);
      assert.match(pres.rasch.whyGrade.thresholds, /NC < 46/);
    }
  });
});

