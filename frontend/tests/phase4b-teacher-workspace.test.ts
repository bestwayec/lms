import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  buildDiagnosticJumpTarget,
  classifyDiagnosticIssue,
  flattenPreviewCards,
  getCardDiagnosticSummary,
  isFastPasteReady,
  upsertBulkAnswerKeyEntry,
  validateClipboardImageFile,
} from '../src/lib/fastPaster.ts';
import {
  classifyDifficultyTone,
  classifyMatrixCell,
  formatDurationSeconds,
  getAnalyticsModePresentation,
  shouldExposeRaschMetric,
} from '../src/lib/analyticsPresentation.ts';
import { STUDIO_SUBJECTS, TOPICS_BY_SUBJECT } from '../src/lib/studioBuilder.ts';
import type { FastPastePreviewResult, ValidationDiagnosticIssue } from '../src/lib/studio.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  'uz' | 'ru' | 'en',
  Record<string, unknown>
>;

describe('Phase 4B Fast Paster diagnostics, jump mapping & clipboard validation', () => {
  it('maps diagnostic issues to exact cardId and fieldElementId without losing question focus', () => {
    const missingKeyIssue: ValidationDiagnosticIssue = {
      block_index: 0,
      question_index: 2,
      question_number: 3,
      field: 'answer',
      error_code: 'missing_answer',
      severity: 'error',
      message: 'Savolga javob kaliti kiritilmagan',
    };

    const fpTarget = buildDiagnosticJumpTarget(missingKeyIssue, 'fast-paste');
    assert.equal(fpTarget.cardId, 'fp-card-b0-q2');
    assert.equal(fpTarget.fieldElementId, 'fp-card-b0-q2-field-answer');
    assert.equal(fpTarget.issueType, 'missing_key');

    const studioTarget = buildDiagnosticJumpTarget(missingKeyIssue, 'studio');
    assert.equal(studioTarget.cardId, 'studio-q-0-2');
    assert.equal(studioTarget.fieldElementId, 'studio-q-0-2-field-answer');
    assert.equal(classifyDiagnosticIssue(missingKeyIssue), 'missing_key');
  });

  it('distinguishes conflicting answer keys and blocks readiness rather than silently guessing', () => {
    const conflictIssue: ValidationDiagnosticIssue = {
      block_index: 0,
      question_index: 0,
      item_index: 0,
      question_number: 1,
      field: 'answer',
      error_code: 'conflicting_key',
      severity: 'error',
      message: 'Kalit ziddiyati',
    };
    assert.equal(classifyDiagnosticIssue(conflictIssue), 'conflicting_key');

    const preview: FastPastePreviewResult = {
      blocks: [],
      stats: { parsed_blocks: 1, total_questions: 1, by_type: { mcq: 1 }, elapsed_ms: 4 },
      key_reconciliation: {
        provided: true,
        parsed_count: 1,
        matched_count: 0,
        missing_questions: [],
        conflicting_questions: [1],
        invalid_key_options: [],
        unmatched_keys: [],
      },
      diagnostics: {
        valid: false,
        ready_to_publish: false,
        total_questions: 1,
        ready_count: 0,
        issue_count: 1,
        error_count: 1,
        warning_count: 0,
        issues: [conflictIssue],
      },
      ready_count: 0,
      issue_count: 1,
    };

    const summary = getCardDiagnosticSummary(preview.diagnostics, preview.key_reconciliation, 0, 1);
    assert.equal(summary.hasIssue, true);
    assert.equal(summary.hasConflict, true);
    assert.equal(isFastPasteReady(preview), false);
  });

  it('upserts individual answer keys cleanly inside bulk key input without corrupting other entries', () => {
    const initial = '1-A, 2-C, 3-D';
    assert.equal(upsertBulkAnswerKeyEntry(initial, 2, 'B'), '1-A, 2-B, 3-D');
    assert.equal(upsertBulkAnswerKeyEntry(initial, 4, 'A'), '1-A, 2-C, 3-D, 4-A');
    assert.equal(upsertBulkAnswerKeyEntry('1-A, 2-B', 2, ''), '1-A');
  });

  it('validates Ctrl+V clipboard image file MIME types and 5MB cap cleanly', () => {
    const okPng = validateClipboardImageFile({ type: 'image/png', size: 120_000, name: 'diagram.png' });
    assert.deepEqual(okPng, { ok: true });

    const tooBig = validateClipboardImageFile({ type: 'image/jpeg', size: 6 * 1024 * 1024, name: 'huge.jpg' });
    assert.equal(tooBig.ok, false);
    assert.equal(tooBig.errorCode, 'media_too_large');

    const badMime = validateClipboardImageFile({ type: 'application/pdf', size: 1000, name: 'doc.pdf' });
    assert.equal(badMime.ok, false);
    assert.equal(badMime.errorCode, 'bad_media_type');
  });

  it('flattens blocks across mixed question types accurately', () => {
    const cards = flattenPreviewCards([
      {
        type: 'mcq',
        section: 'GENERAL',
        passage: '',
        questions: [
          { number: 1, text: 'H2SO4?', options: ['A', 'B'], answer: 'A' },
          { number: 2, text: 'NaOH?', options: ['A', 'B'], answer: '' },
        ],
      },
      {
        type: 'multipart',
        section: 'GENERAL',
        passage: 'Shared case text',
        questions: [{ number: 3, text: 'Case Q', options: [], answer: 'a | b' }],
      },
    ]);
    assert.equal(cards.length, 3);
    assert.equal(cards[2].block.type, 'multipart');
  });
});

describe('Phase 4B All-5-subject separation, English Rasch isolation & Analytics 3.0 helpers', () => {
  it('covers all 5 core subjects with dedicated topic sets', () => {
    assert.deepEqual([...STUDIO_SUBJECTS], ['uzbek', 'chemistry', 'biology', 'law', 'english']);
    for (const subj of STUDIO_SUBJECTS) {
      assert.ok(TOPICS_BY_SUBJECT[subj].length >= 7, `Expected >=7 topics for ${subj}`);
    }
  });

  it('strictly hides Rasch indicators from English analytics (is_english=true or subject=english)', () => {
    assert.equal(shouldExposeRaschMetric({ subject: 'english', is_english: true }), false);
    assert.equal(shouldExposeRaschMetric({ subject: 'english', is_english: false }), false);
    assert.equal(shouldExposeRaschMetric({ subject: 'chemistry', is_english: false }), true);

    const engMode = getAnalyticsModePresentation({
      subject: 'english',
      is_english: true,
      scoring_mode: 'english_skill',
      scoring_state: null,
    });
    assert.equal(engMode.isEnglish, true);
    assert.equal(engMode.showRasch, false);

    for (const lang of ['uz', 'ru', 'en'] as const) {
      const badge = String(translations[lang][engMode.badgeKey] || '').toLowerCase();
      assert.ok(badge.length > 0);
      assert.ok(!badge.includes('uzbmb'), `Unexpected UZBMB reference in English badge (${lang}): ${badge}`);
    }
  });

  it('preserves honest scoring_state badges across non-English exams including MIXED & UNCALIBRATED_RASCH', () => {
    const uncal = getAnalyticsModePresentation({
      subject: 'biology',
      is_english: false,
      scoring_mode: 'rasch',
      scoring_state: 'UNCALIBRATED_RASCH',
    });
    assert.equal(uncal.isEnglish, false);
    assert.equal(uncal.showRasch, true);
    assert.equal(uncal.badgeKey, 'scoring_state_uncalibrated_rasch');

    const mixed = getAnalyticsModePresentation({
      subject: 'law',
      is_english: false,
      scoring_mode: 'rasch',
      scoring_state: 'MIXED',
    });
    assert.equal(mixed.isMixed, true);
    assert.equal(mixed.badgeKey, 'an3_scoring_mixed');
  });

  it('classifies matrix cells, difficulty tones, and formatted durations consistently', () => {
    assert.equal(classifyMatrixCell('correct').symbol, '✓');
    assert.equal(classifyMatrixCell('partial_multipart').symbol, '◐');
    assert.equal(classifyMatrixCell('incorrect').symbol, '✗');
    assert.equal(classifyMatrixCell('unanswered').symbol, '·');
    assert.equal(classifyDifficultyTone(0.82), 'easy');
    assert.equal(classifyDifficultyTone(0.55), 'medium');
    assert.equal(classifyDifficultyTone(0.28), 'hard');
    assert.equal(formatDurationSeconds(185), '3m 5s');
    assert.equal(formatDurationSeconds(null), '—');
  });
});

describe('Phase 4B translations integrity (UZ / RU / EN parity & plain strings)', () => {
  it('ensures every language has identical plain-string keys without nested objects', () => {
    const uzKeys = Object.keys(translations.uz).sort();
    const ruKeys = Object.keys(translations.ru).sort();
    const enKeys = Object.keys(translations.en).sort();

    assert.deepEqual(uzKeys, ruKeys);
    assert.deepEqual(uzKeys, enKeys);

    for (const lang of ['uz', 'ru', 'en'] as const) {
      for (const key of uzKeys) {
        const val = translations[lang][key];
        assert.equal(typeof val, 'string', `Expected plain string for ${lang}.${key}`);
        assert.ok(String(val).trim().length > 0, `Empty translation for ${lang}.${key}`);
      }
    }
  });
});
