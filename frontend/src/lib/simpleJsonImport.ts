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

const ALLOWED_SUBJECTS = new Set(['uzbek', 'chemistry', 'biology', 'law', 'english']);

export function parseAndValidateSimpleJson(raw: string): SimpleJsonValidationResult {
  const trimmed = raw.trim();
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
    const durNum = Number(rawDuration);
    if (!Number.isFinite(durNum) || durNum < 0 || durNum > 600) {
      errors.push("'duration_minutes' maydoni 0 dan 600 gacha butun son bo'lishi kerak");
    } else {
      meta.duration_minutes = Math.round(durNum);
    }
  }
  if (typeof obj.enable_rash === 'boolean') {
    meta.enable_rash = obj.enable_rash;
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

    if (Array.isArray(q.options)) {
      q.options.forEach((item, optIdx) => {
        const letter = String.fromCharCode(65 + optIdx);
        const val = typeof item === 'string' ? item.trim() : String(item ?? '').trim();
        if (val) {
          optionsMap[letter] = val;
          optionsList.push(val);
          expectedLetters.push(letter);
        }
      });
    } else if (q.options && typeof q.options === 'object') {
      const entries = Object.entries(q.options as Record<string, unknown>);
      for (const [k, v] of entries) {
        const letter = String(k).trim().toUpperCase();
        const val = typeof v === 'string' ? v.trim() : String(v ?? '').trim();
        if (letter && val) {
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

    const rawCorrect = typeof q.correct === 'string' ? q.correct.trim().toUpperCase() : '';
    const allowedLabel = expectedLetters.length >= 2 ? expectedLetters.join('/') : 'A/B/C/D';
    if (!rawCorrect || (expectedLetters.length > 0 && !expectedLetters.includes(rawCorrect))) {
      errors.push(`${qNum}-savolda 'correct' maydoni ${allowedLabel} bo'lishi kerak`);
      qHasError = true;
    }

    let pts = 1;
    if (q.points !== undefined && q.points !== null && q.points !== '') {
      const parsedPts = Number(q.points);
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
        explanation,
        points: pts,
      });
    }
  });

  const studioQuestions: StudioQuestion[] = normalizedQuestions.map((nq) => ({
    number: nq.number,
    text: nq.text,
    options: nq.optionsList,
    answer: nq.correct,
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
