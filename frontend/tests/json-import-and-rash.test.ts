import assert from 'node:assert/strict';
import test from 'node:test';

import {
  parseAndValidateSimpleJson,
  SIMPLE_JSON_TEMPLATE_STRING,
} from '../src/lib/simpleJsonImport.ts';
import { resolveScoringPresentation } from '../src/lib/resultPresentation.ts';

test('parseAndValidateSimpleJson accepts clean template with 0 errors', () => {
  const res = parseAndValidateSimpleJson(SIMPLE_JSON_TEMPLATE_STRING);
  assert.equal(res.valid, true);
  assert.deepEqual(res.errors, []);
  assert.equal(res.validCount, 2);
  assert.equal(res.meta.subject, 'chemistry');
  assert.equal(res.meta.duration_minutes, 45);
  assert.equal(res.meta.enable_rash, true);
  assert.equal(res.blocks.length, 1);
  assert.equal(res.blocks[0].questions.length, 2);
});

test('parseAndValidateSimpleJson catches malformed JSON and invalid correct option on 3rd question', () => {
  const badSyntax = parseAndValidateSimpleJson('{ invalid');
  assert.equal(badSyntax.valid, false);
  assert.match(badSyntax.errors[0], /JSON formati noto'g'ri/);

  const badThird = parseAndValidateSimpleJson(
    JSON.stringify({
      title: 'Test',
      questions: [
        { text: 'Q1', options: { A: '1', B: '2', C: '3', D: '4' }, correct: 'A' },
        { text: 'Q2', options: { A: '1', B: '2', C: '3', D: '4' }, correct: 'B' },
        { text: 'Q3', options: { A: '1', B: '2', C: '3', D: '4' }, correct: 'X' },
      ],
    }),
  );
  assert.equal(badThird.valid, false);
  assert.ok(
    badThird.errors.includes("3-savolda 'correct' maydoni A/B/C/D bo'lishi kerak"),
    `Expected exact message, got: ${JSON.stringify(badThird.errors)}`,
  );
});

test('resolveScoringPresentation attaches rasch only when enable_rash is explicitly true on English test', () => {
  const englishPlain = resolveScoringPresentation({
    is_english: true,
    exam_type: 'cefr_multilevel',
    score: 20,
    max_score: 30,
    percentage: 67,
    rasch_score: 58,
    rasch_grade: 'B+',
  });
  assert.equal(englishPlain.isEnglish, true);
  assert.equal(englishPlain.rasch, null);

  const englishRash = resolveScoringPresentation({
    is_english: true,
    enable_rash: true,
    exam_type: 'cefr_multilevel',
    score: 20,
    max_score: 30,
    percentage: 67,
    rasch_score: 58,
    max_rasch_score: 75,
    rasch_grade: 'B+',
  });
  assert.equal(englishRash.isEnglish, true);
  assert.ok(englishRash.rasch !== null);
  assert.equal(englishRash.rasch?.level, 'B+');
  assert.equal(englishRash.rasch?.scaledScore, 58);
});
