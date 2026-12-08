import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  RASH_BUILDER_SUBJECTS,
  classifyRashQuestionStatus,
  computeRashReadiness,
  computeStudioStatusCounts,
  filterStudioTestsByStatus,
  findNextIncompleteQuestionNumber,
  getEssayQueueCardPresentation,
  getRashTemplatesForSubject,
  getStudioCardCapabilities,
  isValidRashBuilderSubject,
  mergeFastPasteBlocksIntoManifest,
  shouldShowEssaySection,
  shouldShowPassagesSection,
} from '../src/lib/phase4rHelpers.ts';
import type { RashManifest } from '../src/lib/rash.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  'uz' | 'ru' | 'en',
  Record<string, unknown>
>;

describe('Phase 4R — 3-Step RASH Builder helpers & strict English exclusion', () => {
  it('allows only non-English RASH subjects (uzbek, chemistry, biology, law)', () => {
    assert.deepEqual([...RASH_BUILDER_SUBJECTS], ['uzbek', 'chemistry', 'biology', 'law']);
    assert.equal(isValidRashBuilderSubject('uzbek'), true);
    assert.equal(isValidRashBuilderSubject('chemistry'), true);
    assert.equal(isValidRashBuilderSubject('biology'), true);
    assert.equal(isValidRashBuilderSubject('law'), true);
    assert.equal(isValidRashBuilderSubject('english'), false);
    assert.equal(isValidRashBuilderSubject('ENGLISH'), false);
    assert.equal(isValidRashBuilderSubject(''), false);

    for (const subj of RASH_BUILDER_SUBJECTS) {
      const templates = getRashTemplatesForSubject(subj);
      assert.ok(templates.length >= 2, `Expected >=2 templates for ${subj}`);
      for (const tpl of templates) {
        assert.equal(tpl.subject, subj);
      }
    }
  });

  it('shows essay block and passages accordion only when subject/template requires them', () => {
    assert.equal(shouldShowEssaySection({ subject: 'uzbek', mode: 'practice' }), false);
    assert.equal(shouldShowEssaySection({ subject: 'uzbek', mode: 'full' }), true);
    assert.equal(shouldShowEssaySection({ subject: 'chemistry', mode: 'full' }), false);
    assert.equal(shouldShowEssaySection({ subject: 'biology', mode: 'practice' }), false);
    assert.equal(shouldShowEssaySection({ subject: 'law', mode: 'full', templateHasEssay: true }), true);

    assert.equal(shouldShowPassagesSection({ subject: 'uzbek', passagesCount: 0 }), true);
    assert.equal(shouldShowPassagesSection({ subject: 'chemistry', passagesCount: 0, templateHasPassages: false }), false);
    assert.equal(shouldShowPassagesSection({ subject: 'law', passagesCount: 1 }), true);
  });

  it('classifies question palette statuses, jumps to next incomplete, and computes readiness', () => {
    const questions = [
      { number: 1, text: 'Savol 1', options: ['A', 'B', 'C', 'D'], answers: [['A']] },
      { number: 2, text: 'Savol 2', options: ['A', 'B', 'C', 'D'], answers: [[]] }, // missing key -> issue
      { number: 3, text: '', options: ['A', 'B', 'C', 'D'], answers: [[]] }, // empty
      { number: 40, text: 'Multipart', options: [], subparts: ['a) ...', 'b) ...'], answers: [['x'], ['y']] },
    ];

    assert.equal(classifyRashQuestionStatus(questions[0]), 'ready');
    assert.equal(classifyRashQuestionStatus(questions[1]), 'issue');
    assert.equal(classifyRashQuestionStatus(questions[2]), 'empty');
    assert.equal(classifyRashQuestionStatus(questions[3]), 'ready');

    assert.equal(findNextIncompleteQuestionNumber(questions, 1), 2);
    assert.equal(findNextIncompleteQuestionNumber(questions, 2), 3);
    assert.equal(findNextIncompleteQuestionNumber(questions, 3), 2); // wraps around

    const summary = computeRashReadiness(questions);
    assert.equal(summary.total, 4);
    assert.equal(summary.readyCount, 2);
    assert.equal(summary.issueCount, 1);
    assert.equal(summary.emptyCount, 1);
    assert.equal(summary.readyToPublish, false);
    assert.deepEqual(
      summary.missingItems.map((m) => [m.number, m.reason]),
      [
        [2, 'missing_key'],
        [3, 'empty'],
      ],
    );

    const allReady = questions.map((q) => ({ ...q, text: q.text || 'Filled', answers: [['A']] }));
    assert.equal(findNextIncompleteQuestionNumber(allReady, 1), null);
    assert.equal(computeRashReadiness(allReady).readyToPublish, true);
  });

  it('merges FastPaster blocks into RashManifest question slots cleanly', () => {
    const base: RashManifest = {
      schema_version: 'rash-manifest-1.0',
      identifier: 'uz-test',
      mode: 'practice',
      revision: 'builder-v1',
      attribution: 'Teacher',
      title: 'Test',
      time_limit_minutes: 150,
      essay_title: '',
      essay_prompt: '',
      passages: [],
      questions: [
        { number: 1, page: 1, text: 'Old 1', topic: 'fonetika', options: ['A', 'B', 'C', 'D'], answers: [[]] },
        { number: 2, page: 1, text: 'Old 2', topic: 'imlo', options: ['A', 'B', 'C', 'D'], answers: [[]] },
      ],
    };

    const { nextManifest, updatedCount, skippedNumbers } = mergeFastPasteBlocksIntoManifest(base, [
      {
        type: 'mcq',
        section: 'GENERAL',
        title: '',
        instructions: '',
        passage: '',
        gap_text: '',
        options: [],
        questions: [
          { number: 1, text: 'New 1', options: ['Opt A', 'Opt B', 'Opt C', 'Opt D'], answer: 'C' },
          { number: 99, text: 'Extra', options: ['A', 'B'], answer: 'A' },
        ],
      },
    ]);

    assert.equal(updatedCount, 1);
    assert.deepEqual(skippedNumbers, [99]);
    assert.equal(nextManifest.questions[0].text, 'New 1');
    assert.deepEqual(nextManifest.questions[0].answers, [['C']]);
    assert.equal(nextManifest.questions[1].text, 'Old 2');
  });
});

describe('Phase 4R — TeacherStudio status count parity, archived restore/delete & essay cards', () => {
  it('guarantees published + draft + archived === all and filters accurately', () => {
    const sample = [
      { id: 1, status: 'published' as const },
      { id: 2, status: 'published' as const },
      { id: 3, status: 'draft' as const },
      { id: 4, status: 'archived' as const },
      { id: 5, status: 'archived' as const },
    ];

    const counts = computeStudioStatusCounts(sample);
    assert.equal(counts.published, 2);
    assert.equal(counts.draft, 1);
    assert.equal(counts.archived, 2);
    assert.equal(counts.published + counts.draft + counts.archived, counts.all);
    assert.equal(counts.all, 5);

    assert.deepEqual(filterStudioTestsByStatus(sample, 'archived').map((t) => t.id), [4, 5]);
    assert.deepEqual(filterStudioTestsByStatus(sample, 'published').map((t) => t.id), [1, 2]);
    assert.deepEqual(filterStudioTestsByStatus(sample, 'draft').map((t) => t.id), [3]);
    assert.equal(filterStudioTestsByStatus(sample, 'all').length, 5);
  });

  it('enables restore and ImpactPreview permanent delete on archived tests according to role', () => {
    const archivedWithAttempts = { status: 'archived' as const, attempts: 4, is_studio: true };
    const archivedUnused = { status: 'archived' as const, attempts: 0, is_studio: true };

    const adminCaps = getStudioCardCapabilities(archivedWithAttempts, { isAdmin: true });
    assert.equal(adminCaps.canRestore, true);
    assert.equal(adminCaps.canImpactDelete, true);
    assert.equal(adminCaps.canEdit, false);

    const teacherUnusedCaps = getStudioCardCapabilities(archivedUnused, { isAdmin: false });
    assert.equal(teacherUnusedCaps.canRestore, true);
    assert.equal(teacherUnusedCaps.canImpactDelete, false);
    assert.equal(teacherUnusedCaps.canDirectDelete, true);

    const teacherUsedCaps = getStudioCardCapabilities(archivedWithAttempts, { isAdmin: false });
    assert.equal(teacherUsedCaps.canRestore, true);
    assert.equal(teacherUsedCaps.canDirectDelete, false);
  });

  it('prevents bare dash titles and false 0/20 AI grades on Essay Review Queue cards', () => {
    const ungradedExamEssay = getEssayQueueCardPresentation({
      topic: null,
      test_title: null,
      total_score: 0,
      max_score: 24,
      status: 'pending_teacher',
      ai_graded: false,
      ai_status: 'not_graded',
    });
    assert.equal(ungradedExamEssay.title, null);
    assert.equal(ungradedExamEssay.hasFallbackTitle, true);
    assert.equal(ungradedExamEssay.hasAiScore, false);
    assert.equal(ungradedExamEssay.scoreText, null);
    assert.equal(ungradedExamEssay.pendingPillKey, 'essay_ai_not_graded');

    const pendingEssayNull = getEssayQueueCardPresentation({
      topic: null,
      test_title: 'Ona tili RASH #1',
      total_score: null,
      max_score: 20,
      status: 'pending',
    });
    assert.equal(pendingEssayNull.title, 'Ona tili RASH #1');
    assert.equal(pendingEssayNull.hasFallbackTitle, false);
    assert.equal(pendingEssayNull.hasAiScore, false);
    assert.equal(pendingEssayNull.pendingPillKey, 'essay_awaiting_review');

    const legacyZeroPending = getEssayQueueCardPresentation({
      topic: 'Mavzu 1',
      total_score: 0,
      max_score: 20,
      status: 'pending_teacher',
    });
    assert.equal(legacyZeroPending.hasAiScore, false);

    const realAiScored = getEssayQueueCardPresentation({
      topic: 'Kitob va ilm',
      total_score: 17.5,
      max_score: 24,
      status: 'pending_teacher',
      ai_graded: true,
    });
    assert.equal(realAiScored.hasAiScore, true);
    assert.equal(realAiScored.scoreText, '17.5/24');
  });
});

describe('Phase 4R — Symmetric UZ/RU/EN plain-string i18n parity & non-official copy', () => {
  it('keeps UZ, RU, and EN keys identical, plain-string, and non-empty', () => {
    const uzKeys = Object.keys(translations.uz).sort();
    const ruKeys = Object.keys(translations.ru).sort();
    const enKeys = Object.keys(translations.en).sort();
    assert.deepEqual(uzKeys, ruKeys);
    assert.deepEqual(uzKeys, enKeys);

    const requiredKeys = [
      'r4_step1_title',
      'r4_step2_title',
      'r4_step3_title',
      'r4_apply_to_builder',
      'r4_jump_next_incomplete',
      'rash_builder_essay_title',
      'studio_restore_btn',
      'studio_permanent_delete_btn',
      'studio_essay_fallback_title',
      'essay_ai_not_graded',
      'essay_awaiting_review',
    ];
    for (const key of requiredKeys) {
      for (const lang of ['uz', 'ru', 'en'] as const) {
        const val = translations[lang][key];
        assert.equal(typeof val, 'string', `Expected string for ${lang}.${key}`);
        assert.ok((val as string).trim().length > 0, `Empty translation for ${lang}.${key}`);
      }
    }

    assert.ok(!String(translations.uz.rash_builder_subtitle).toLowerCase().includes('milliy sertifikat'));
    assert.ok(!String(translations.uz.rash_builder_subtitle).toLowerCase().includes('uzbmb'));
  });
});
