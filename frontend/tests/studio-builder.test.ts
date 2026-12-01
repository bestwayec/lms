import test from 'node:test';
import assert from 'node:assert/strict';
import { blocksFromBank, blocksFromTemplate, SUBJECT_TEMPLATES, type BankItem } from '../src/lib/studioBuilder.ts';

const item = (id: string, type: BankItem['type'], text: string, answer: string, extra: Partial<BankItem> = {}): BankItem => ({
  id, test_id: 1, test_title: 'Source', subject: 'chemistry', type, section: 'GENERAL', topic: '',
  block_options: [], passage: '', question: { text, options: type === 'mcq' ? ['A1', 'B1'] : [], answer }, ...extra,
});

test('subject templates build empty numbered structures without answers', () => {
  const blocks = blocksFromTemplate(SUBJECT_TEMPLATES.chemistry[0], 5);
  // Official UZBMB chemistry layout (apps/tests/exam_profiles.py): Y-1 32, Y-2 3, O-1 5, O-2 3.
  assert.deepEqual(blocks.map((b) => [b.type, b.questions.length]), [['mcq', 32], ['matching', 3], ['short', 5], ['short', 3]]);
  const numbers = blocks.flatMap((b) => b.questions.map((q) => q.number));
  assert.equal(numbers[0], 5);
  assert.equal(numbers.at(-1), 47);
  assert.equal(new Set(numbers).size, 43);
  assert.ok(blocks.every((b) => b.questions.every((q) => q.answer === '')));
});

test('every subject offers the attestation practice template with 50 tasks', () => {
  for (const subject of ['uzbek', 'chemistry', 'biology', 'law', 'english']) {
    const tpl = SUBJECT_TEMPLATES[subject].find((t) => t.id === 'att50');
    assert.ok(tpl, subject);
    assert.equal(tpl.parts.reduce((n, p) => n + p.count, 0), 50);
  }
  const uzbek = SUBJECT_TEMPLATES.uzbek[0];
  assert.equal(uzbek.parts.reduce((n, p) => n + p.count, 0), 45);
  assert.equal(uzbek.parts.at(-1)?.type, 'written'); // task 45: written literacy
});

test('bank insertion keeps answer keys and shared context, renumbering after existing questions', () => {
  const opts = ['Nucleus', 'Ribosome'];
  const blocks = blocksFromBank([
    item('1:1', 'mcq', 'Q1', 'A'),
    item('1:2', 'matching', 'DNA', 'A', { block_options: opts }),
    item('2:7', 'mcq', 'Q2', 'B,C', { question: { text: 'Q2', options: ['a', 'b', 'c'], answer: 'B,C', multiple_answers: true } }),
    item('1:3', 'matching', 'Protein', 'B', { block_options: opts }),
  ], 11);
  assert.equal(blocks.length, 2);
  assert.deepEqual(blocks[0].questions.map((q) => [q.number, q.text, q.answer]), [[11, 'Q1', 'A'], [12, 'Q2', 'B,C']]);
  assert.equal(blocks[0].questions[1].multiple_answers, true);
  assert.deepEqual(blocks[1].options, opts);
  assert.deepEqual(blocks[1].questions.map((q) => q.number), [13, 14]);
});
