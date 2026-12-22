import type { StudioBlock, StudioQuestion } from './studio';

let jsonKeySeq = 0;
const nextBlockKey = () => `jb_${Date.now().toString(36)}_${(jsonKeySeq++).toString(36)}`;

export interface SimpleJsonQuestionInput {
  text?: unknown;
  options?: unknown;
  correct?: unknown;
  explanation?: unknown;
  points?: unknown;
}

export interface SimpleJsonPayloadInput {
  title?: unknown;
  subject?: unknown;
  duration_minutes?: unknown;
  time_limit_minutes?: unknown;
  enable_rash?: unknown;
  questions?: unknown;
}

export interface NormalizedSimpleQuestion {
  number: number;
  text: string;
  optionsMap: Record<string, string>;
  optionsList: string[];
  correct: string;
  studioAnswer: string;
  explanation: string;
  points: number;
}

export interface SimpleJsonValidationResult {
  valid: boolean;
  errors: string[];
  validCount: number;
  totalCount: number;
  meta: {
    title?: string;
    subject?: string;
    duration_minutes?: number;
    enable_rash?: boolean;
  };
  questions: NormalizedSimpleQuestion[];
  blocks: StudioBlock[];
}

export const SIMPLE_JSON_TEMPLATE = {
  title: 'Kimyo — 1-nazorat ishi',
  subject: 'chemistry',
  duration_minutes: 45,
  enable_rash: true,
  questions: [
    {
      text: "Suvning kimyoviy formulasi qaysi?",
      options: {
        A: 'H2O',
        B: 'CO2',
        C: 'NaCl',
        D: 'O2',
      },
      correct: 'A',
      explanation: 'Suv molekulasi 2 ta vodorod va 1 ta kislorod atomidan tashkil topgan.',
      points: 1,
    },
    {
      text: "Kislorodning nisbiy atom massasi nechaga teng?",
      options: {
        A: '12',
        B: '14',
        C: '16',
        D: '32',
      },
      correct: 'C',
      points: 1,
    },
  ],
};

export const SIMPLE_JSON_TEMPLATE_STRING = JSON.stringify(SIMPLE_JSON_TEMPLATE, null, 2);

export const STARTER_UZBEK_RASH_TEMPLATE = {
  title: 'Ona tili va adabiyot — Milliy sertifikat namunasi',
  subject: 'uzbek',
  duration_minutes: 60,
  enable_rash: true,
  questions: [
    {
      text: 'Qaysi qatorda imlo xatosi mavjud?',
      options: {
        A: 'tasavvur',
        B: 'mas’uliyat',
        C: 'taasurot',
        D: 'muvaffaqiyat',
      },
      correct: 'C',
      explanation: 'To‘g‘ri yozilishi: “taassurot”.',
      points: 1,
    },
    {
      text: '“O‘tkan kunlar” romani muallifi kim?',
      options: {
        A: 'Abdulla Qodiriy',
        B: 'Cho‘lpon',
        C: 'Oybek',
        D: 'G‘afur G‘ulom',
      },
      correct: 'A',
      explanation: '“O‘tkan kunlar” — o‘zbek adabiyotidagi ilk roman (A. Qodiriy).',
      points: 1,
    },
    {
      text: 'Qaysi gapda sifatdosh qatnashgan?',
      options: {
        A: 'Kitobni tez o‘qib chiqdim.',
        B: 'O‘qigan bola ko‘p narsani biladi.',
        C: 'Dars soat to‘qqizda boshlanadi.',
        D: 'Ular kutubxonaga borishdi.',
      },
      correct: 'B',
      explanation: '“O‘qigan” so‘zi -gan qo‘shimchali sifatdosh.',
      points: 1,
    },
  ],
};

export const STARTER_ENGLISH_RASH_TEMPLATE = {
  title: 'English Multilevel — Practice Sample',
  subject: 'english',
  duration_minutes: 45,
  enable_rash: true,
  questions: [
    {
      text: 'Choose the best option: She ___ in Tashkent since 2021.',
      options: {
        A: 'lives',
        B: 'lived',
        C: 'has lived',
        D: 'is living',
      },
      correct: 'C',
      explanation: 'Present Perfect is used with “since” for actions continuing into the present.',
      points: 1,
    },
    {
      text: 'If I ___ more time, I would learn another language.',
      options: {
        A: 'have',
        B: 'had',
        C: 'will have',
        D: 'am having',
      },
      correct: 'B',
      explanation: 'Second conditional structure: If + Past Simple, would + base verb.',
      points: 1,
    },
    {
      text: 'The synonym of “crucial” is:',
      options: {
        A: 'optional',
        B: 'essential',
        C: 'ordinary',
        D: 'unclear',
      },
      correct: 'B',
      explanation: '“Crucial” means extremely important or essential.',
      points: 1,
    },
  ],
};

export const STARTER_UZBEK_RASH_TEMPLATE_STRING = JSON.stringify(STARTER_UZBEK_RASH_TEMPLATE, null, 2);
export const STARTER_ENGLISH_RASH_TEMPLATE_STRING = JSON.stringify(STARTER_ENGLISH_RASH_TEMPLATE, null, 2);

const ALLOWED_SUBJECTS = new Set(['uzbek', 'chemistry', 'biology', 'law', 'english']);

export function parseAndValidateSimpleJson(raw: string): SimpleJsonValidationResult {
  const trimmed = raw.replace(/^\uFEFF/, '').trim();
  const emptyResult: SimpleJsonValidationResult = {
    valid: false,
    errors: [],
    validCount: 0,
    totalCount: 0,
    meta: {},
    questions: [],
    blocks: [],
  };
  if (!trimmed) {
    return emptyResult;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch (err) {
    const detail = err instanceof Error ? err.message : 'SyntaxError';
    return {
      ...emptyResult,
      errors: [`JSON formati noto'g'ri: ${detail}`],
    };
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return {
      ...emptyResult,
      errors: ["JSON ildiz elementi obyekt ({ ... }) bo'lishi kerak"],
    };
  }

  const obj = parsed as SimpleJsonPayloadInput;
  const errors: string[] = [];
  const meta: SimpleJsonValidationResult['meta'] = {};

  if (typeof obj.title === 'string' && obj.title.trim()) {
    meta.title = obj.title.trim();
  }
  if (typeof obj.subject === 'string' && obj.subject.trim()) {
    const normalizedSubj = obj.subject.trim().toLowerCase();
    if (!ALLOWED_SUBJECTS.has(normalizedSubj)) {
      errors.push(
        `'subject' maydoni quyidagilardan biri bo'lishi kerak: uzbek, chemistry, biology, law, english`,
      );
    } else {
      meta.subject = normalizedSubj;
    }
  }
  const rawDuration = obj.duration_minutes ?? obj.time_limit_minutes;
  if (rawDuration !== undefined && rawDuration !== null && rawDuration !== '') {
    const durNum = typeof rawDuration === 'boolean' ? NaN : Number(rawDuration);
    if (!Number.isFinite(durNum) || !Number.isInteger(durNum) || durNum < 0 || durNum > 600) {
      errors.push("'duration_minutes' maydoni 0 dan 600 gacha butun son bo'lishi kerak");
    } else {
      meta.duration_minutes = durNum;
    }
  }
  if (typeof obj.enable_rash === 'boolean') {
    meta.enable_rash = obj.enable_rash;
  } else if (typeof obj.enable_rash === 'string') {
    const normalizedBool = obj.enable_rash.trim().toLowerCase();
    if (normalizedBool === 'true') {
      meta.enable_rash = true;
    } else if (normalizedBool === 'false') {
      meta.enable_rash = false;
    } else if (normalizedBool !== '') {
      errors.push("'enable_rash' maydoni true yoki false (boolean) bo'lishi kerak");
    }
  } else if (obj.enable_rash !== undefined && obj.enable_rash !== null) {
    errors.push("'enable_rash' maydoni true yoki false (boolean) bo'lishi kerak");
  }

  if (!Array.isArray(obj.questions) || obj.questions.length === 0) {
    return {
      ...emptyResult,
      meta,
      errors: [...errors, "'questions' maydoni bo'sh bo'lmagan massiv (array) bo'lishi kerak"],
    };
  }

  const normalizedQuestions: NormalizedSimpleQuestion[] = [];

  obj.questions.forEach((rawQ, idx) => {
    const qNum = idx + 1;
    if (!rawQ || typeof rawQ !== 'object' || Array.isArray(rawQ)) {
      errors.push(`${qNum}-savol obyekt ko'rinishida bo'lishi kerak`);
      return;
    }
    const q = rawQ as SimpleJsonQuestionInput;
    const qText = typeof q.text === 'string' ? q.text.trim() : '';
    let qHasError = false;

    if (!qText) {
      errors.push(`${qNum}-savolda 'text' maydoni bo'lishi shart`);
      qHasError = true;
    }

    const optionsMap: Record<string, string> = {};
    const optionsList: string[] = [];
    const expectedLetters: string[] = [];

    const formatOptionValue = (v: unknown): string | null => {
      if (v === null || v === undefined) return '';
      if (typeof v === 'string') return v.trim();
      if (typeof v === 'number' || typeof v === 'boolean') return String(v).trim();
      return null;
    };

    if (Array.isArray(q.options)) {
      q.options.forEach((item, optIdx) => {
        const letter = String.fromCharCode(65 + optIdx);
        const val = formatOptionValue(item);
        if (val === null) {
          errors.push(`${qNum}-savolda '${letter}' varianti matn yoki son bo'lishi kerak`);
          qHasError = true;
          return;
        }
        if (val) {
          optionsMap[letter] = val;
          optionsList.push(val);
          expectedLetters.push(letter);
        }
      });
    } else if (q.options && typeof q.options === 'object') {
      const entries = Object.entries(q.options as Record<string, unknown>);
      const seenKeys = new Set<string>();
      for (const [k, v] of entries) {
        const letter = String(k).trim().replace(/[).:\s]+$/g, '').toUpperCase();
        if (!letter) continue;
        if (seenKeys.has(letter)) {
          errors.push(`${qNum}-savolda '${letter}' varianti takrorlangan`);
          qHasError = true;
          continue;
        }
        seenKeys.add(letter);
        const val = formatOptionValue(v);
        if (val === null) {
          errors.push(`${qNum}-savolda '${letter}' varianti matn yoki son bo'lishi kerak`);
          qHasError = true;
          continue;
        }
        if (val) {
          optionsMap[letter] = val;
          optionsList.push(val);
          expectedLetters.push(letter);
        }
      }
    }

    if (optionsList.length < 2) {
      errors.push(`${qNum}-savolda kamida 2 ta variant ('options') bo'lishi kerak`);
      qHasError = true;
    }

    const rawCorrect =
      typeof q.correct === 'string'
        ? q.correct.trim().replace(/[).:\s]+$/g, '').toUpperCase()
        : '';
    const allowedLabel = expectedLetters.length >= 2 ? expectedLetters.join('/') : 'A/B/C/D';
    const matchedIdx = rawCorrect ? expectedLetters.indexOf(rawCorrect) : -1;
    if (!rawCorrect || (expectedLetters.length > 0 && matchedIdx < 0)) {
      errors.push(`${qNum}-savolda 'correct' maydoni ${allowedLabel} bo'lishi kerak`);
      qHasError = true;
    }
    const studioAnswer = matchedIdx >= 0 ? String.fromCharCode(65 + matchedIdx) : rawCorrect;

    let pts = 1;
    if (q.points !== undefined && q.points !== null && q.points !== '') {
      const parsedPts = typeof q.points === 'boolean' ? NaN : Number(q.points);
      if (!Number.isFinite(parsedPts) || parsedPts <= 0) {
        errors.push(`${qNum}-savolda 'points' musbat son bo'lishi kerak`);
        qHasError = true;
      } else {
        pts = parsedPts;
      }
    }

    const explanation = typeof q.explanation === 'string' ? q.explanation.trim() : '';

    if (!qHasError) {
      normalizedQuestions.push({
        number: qNum,
        text: qText,
        optionsMap,
        optionsList,
        correct: rawCorrect,
        studioAnswer,
        explanation,
        points: pts,
      });
    }
  });

  const studioQuestions: StudioQuestion[] = normalizedQuestions.map((nq) => ({
    number: nq.number,
    text: nq.text,
    options: nq.optionsList,
    answer: nq.studioAnswer,
    explanation: nq.explanation,
    points: nq.points,
    multiple_answers: false,
  }));

  const blocks: StudioBlock[] =
    studioQuestions.length > 0
      ? [
          {
            key: nextBlockKey(),
            type: 'mcq',
            title: '',
            section: meta.subject === 'english' ? 'READING' : 'GENERAL',
            passage: '',
            instructions: '',
            gap_text: '',
            options: [],
            questions: studioQuestions,
          },
        ]
      : [];

  return {
    valid: errors.length === 0 && normalizedQuestions.length > 0,
    errors,
    validCount: normalizedQuestions.length,
    totalCount: obj.questions.length,
    meta,
    questions: normalizedQuestions,
    blocks,
  };
}
