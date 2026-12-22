/** Pure Smart Builder helpers (no API imports) for templates and the question bank. */
import type { BlockType, SectionCode, StudioBlock, StudioQuestion } from './studio';

export const STUDIO_SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law', 'english'] as const;
export type StudioSubject = (typeof STUDIO_SUBJECTS)[number];

/** Subject topic codes matching apps.tests.studio_service.TOPICS_BY_SUBJECT across all 5 subjects. */
export const TOPICS_BY_SUBJECT: Record<string, readonly string[]> = {
  uzbek: [
    'fonetika',
    'leksikologiya',
    'morfologiya',
    'sintaksis',
    'imlo',
    'punktuatsiya',
    'uslubiyat',
    'matn_tahlili',
    'adabiyot',
    'sheriy_tahlil',
    'grammatika',
    'yozma_nutq',
    'milliy_sertifikat',
    'aralash',
  ],
  chemistry: [
    'umumiy_kimyo',
    'anorganik_kimyo',
    'organik_kimyo',
    'stexiometriya',
    'eritmalar',
    'kimyoviy_muvozanat',
    'elektrokimyo',
    'termokimyo',
    'aralash',
  ],
  biology: [
    'sitologiya',
    'genetika',
    'botanika',
    'zoologiya',
    'anatomiya',
    'ekologiya',
    'evolyutsiya',
    'biokimyo',
    'aralash',
  ],
  law: [
    'konstitutsiyaviy_huquq',
    'fuqarolik_huquqi',
    'jinoyat_huquqi',
    'mehnat_huquqi',
    'mamuriy_huquq',
    'oila_huquqi',
    'davlat_nazariyasi',
    'xalqaro_huquq',
    'aralash',
  ],
  english: [
    'reading',
    'listening',
    'writing',
    'speaking',
    'grammar',
    'vocabulary',
    'use_of_english',
    'aralash',
  ],
};

let seq = 0;
const key = () => `t${Date.now().toString(36)}${(seq++).toString(36)}`;

function freshBlock(type: BlockType, start: number, section: SectionCode = 'GENERAL'): StudioBlock {
  return {
    key: key(),
    type,
    section,
    title: '',
    instructions: '',
    passage: '',
    gap_text: '',
    options: type === 'matching' ? ['', '', ''] : type === 'tfng' ? ['TRUE', 'FALSE', 'NOT GIVEN'] : [],
    questions: [{ number: start, text: '', options: type === 'mcq' ? ['', '', ''] : [], answer: '' }],
  };
}

export interface BankItem {
  id: string;
  test_id: number;
  test_title: string;
  subject: string;
  type: BlockType;
  section: SectionCode;
  topic: string;
  block_options: string[];
  passage: string;
  question: Pick<StudioQuestion, 'text' | 'options' | 'answer' | 'multiple_answers' | 'points' | 'explanation'>;
}

/** Insert bank questions as new blocks, numbered after the existing ones. Shared
 * context (type, options, passage) stays together; nothing is re-keyed. */
export function blocksFromBank(items: BankItem[], start: number): StudioBlock[] {
  const groups = new Map<string, BankItem[]>();
  for (const item of items) {
    const key = [item.type, item.section, item.passage, item.block_options.join('\u0001')].join('\u0002');
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  let n = start;
  return [...groups.values()].map((group) => {
    const first = group[0];
    const block = freshBlock(first.type, n, first.section);
    block.topic = first.topic;
    block.passage = first.passage;
    if (first.block_options.length) block.options = [...first.block_options];
    block.questions = group.map((item) => ({
      number: n++,
      text: item.question.text ?? '',
      options: [...(item.question.options ?? [])],
      answer: item.question.answer ?? '',
      ...(item.question.multiple_answers ? { multiple_answers: true } : {}),
      ...(item.question.points ? { points: item.question.points } : {}),
      ...(item.question.explanation ? { explanation: item.question.explanation } : {}),
    }));
    return block;
  });
}

export interface SubjectTemplate {
  id: string;
  parts: { type: BlockType; count: number; section?: SectionCode }[];
}

/** Empty structures only: no questions or answers are invented. */
/* Layouts follow the versioned exam profiles in apps/tests/exam_profiles.py
   (official UZBMB specifications; attestation is a labelled practice approximation). */
const ATTESTATION_50 = { id: 'att50', parts: [{ type: 'mcq' as BlockType, count: 35 }, { type: 'mcq' as BlockType, count: 5 }, { type: 'mcq' as BlockType, count: 10 }] };
const SCIENCE_43 = { id: 'ms43', parts: [{ type: 'mcq' as BlockType, count: 32 }, { type: 'matching' as BlockType, count: 3 }, { type: 'short' as BlockType, count: 5 }, { type: 'short' as BlockType, count: 3 }] };
export const SUBJECT_TEMPLATES: Record<string, SubjectTemplate[]> = {
  uzbek: [{ id: 'ms_uzbek45', parts: [{ type: 'mcq', count: 32 }, { type: 'matching', count: 3 }, { type: 'short', count: 9 }, { type: 'written', count: 1 }] },
    ATTESTATION_50,
    { id: 'quiz20', parts: [{ type: 'mcq', count: 20 }] }],
  chemistry: [SCIENCE_43, ATTESTATION_50, { id: 'quiz20', parts: [{ type: 'mcq', count: 20 }] }],
  biology: [SCIENCE_43, ATTESTATION_50, { id: 'quiz20', parts: [{ type: 'mcq', count: 20 }] }],
  law: [{ id: 'ms_law45', parts: [{ type: 'mcq', count: 32 }, { type: 'mcq', count: 3 }, { type: 'short', count: 10 }] },
    ATTESTATION_50,
    { id: 'quiz20', parts: [{ type: 'mcq', count: 20 }, { type: 'tfng', count: 10 }] }],
  english: [
    { id: 'ielts_reading', parts: [{ type: 'tfng', count: 13, section: 'READING' }, { type: 'mcq', count: 13, section: 'READING' }, { type: 'short', count: 14, section: 'READING' }] },
    { id: 'ielts_listening', parts: [1, 2, 3, 4].map(() => ({ type: 'short' as BlockType, count: 10, section: 'LISTENING' as SectionCode })) },
    ATTESTATION_50,
  ],
};

export function blocksFromTemplate(template: SubjectTemplate, start: number): StudioBlock[] {
  let n = start;
  return template.parts.map((part) => {
    const block = freshBlock(part.type, n, part.section);
    block.questions = Array.from({ length: part.count }, (_, i) => ({
      number: n + i, text: '', options: part.type === 'mcq' ? ['', '', '', ''] : [], answer: '',
    }));
    n += part.count;
    return block;
  });
}
