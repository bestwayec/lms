export type ScoringState =
  | 'RAW'
  | 'EXPERIMENTAL_DYNAMIC_WEIGHTED'
  | 'UNCALIBRATED_RASCH'
  | 'CALIBRATED_GRANDEC_MOCK'
  | 'OFFICIAL_EQUIVALENT';

export type ScoringBadgeTone = 'neutral' | 'violet' | 'amber' | 'indigo' | 'gold';

export interface EnglishSkillsPayload {
  band_score?: string | number | null;
  cefr_level?: string | null;
  section_scores?: Record<string, unknown> | null;
}

export interface RaschAssessmentPayload {
  score?: number | string | null;
  level?: string | null;
  theta?: number | string | null;
  person_se?: number | string | null;
  scoring_state?: string | null;
  scoring_tier?: string | null;
  official_national_equivalence?: boolean | null;
  objective_standardized?: number | string | null;
  essay_standardized?: number | string | null;
  calibration_version?: string | null;
  state?: string | null;
}

export interface ResultPresentationInput {
  is_english?: boolean | null;
  is_rash?: boolean | null;
  enable_rash?: boolean | null;
  result_card_type?: string | null;
  test_subject?: string | null;
  subject?: string | null;
  exam_type?: string | null;
  scoring_state?: string | null;
  scoring_version?: string | null;
  official_national_equivalence?: boolean | null;
  grading_status?: string | null;
  score?: number | string | null;
  max_score?: number | string | null;
  percentage?: number | string | null;
  correct_answers?: number | null;
  wrong_answers?: number | null;
  unanswered?: number | null;
  total_questions?: number | null;
  rasch_score?: number | string | null;
  max_rasch_score?: number | string | null;
  rasch_grade?: string | null;
  rasch_explanation?: string | null;
  rash_assessment?: RaschAssessmentPayload | null;
  english_skills?: EnglishSkillsPayload | null;
  question_details?: Array<{
    is_correct?: boolean | null;
    status?: string;
    difficulty_level?: string | null;
    accuracy_pct?: number | null;
  }> | null;
  cefr_summary?: {
    overall?: number | string | { score?: number | string; level?: string } | null;
    level?: string | null;
    sections?:
      | Record<string, { score?: number | string; band?: number | string; level?: string }>
      | Array<{
          code?: string;
          name?: string;
          status?: string;
          score?: number | null;
          level?: string | null;
          earned?: number;
          maximum?: number;
        }>
      | null;
  } | null;
  section_scores?: Array<{
    section_code?: string;
    section_name?: string;
    earned?: number | string;
    maximum?: number | string;
  }> | null;
}

export interface EnglishSectionEntry {
  key: string;
  label: string;
  scoreText: string;
  subText: string | null;
}

export interface EnglishSkillsPresentation {
  bandScore: string | null;
  cefrLevel: string | null;
  sections: EnglishSectionEntry[];
}

export interface RaschWhyGradeInfo {
  title: string;
  summary: string;
  formula: string;
  nextGradeHint: string | null;
  thresholds: string;
}

export interface RaschMetricsPresentation {
  scoringState: ScoringState;
  badgeKey: string;
  disclaimerKey: string;
  tone: ScoringBadgeTone;
  isOfficialEquivalent: boolean;
  scaledScore: number | null;
  maxScaledScore: number | null;
  level: string | null;
  theta: number | null;
  personSe: number | null;
  objectiveStd: number | null;
  essayStd: number | null;
  whyGrade: RaschWhyGradeInfo | null;
}

export interface ResultPresentation {
  cardKind: 'english_skills' | 'rasch_assessment';
  isEnglish: boolean;
  isPendingGrading: boolean;
  rawScore: number | null;
  rawMaxScore: number | null;
  percentage: number | null;
  english: EnglishSkillsPresentation | null;
  rasch: RaschMetricsPresentation | null;
}

export const CANONICAL_SCORING_STATES: ScoringState[] = [
  'RAW',
  'EXPERIMENTAL_DYNAMIC_WEIGHTED',
  'UNCALIBRATED_RASCH',
  'CALIBRATED_GRANDEC_MOCK',
  'OFFICIAL_EQUIVALENT',
];

const ENGLISH_EXAM_TYPES = new Set([
  'english',
  'ielts',
  'ielts_academic',
  'ielts_general',
  'ielts_mock',
  'cefr',
  'multilevel',
  'cefr_multilevel',
  'english_diagnostic',
  'english_reading',
  'english_listening',
  'english_writing',
  'english_speaking',
]);

const SECTION_LABELS: Record<string, string> = {
  listening: 'Listening',
  reading: 'Reading',
  writing: 'Writing',
  speaking: 'Speaking',
  grammar: 'Grammar & Vocab',
};

function finiteNum(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

export function detectEnglishResult(input: ResultPresentationInput): boolean {
  if (input.is_english === true) return true;
  // Backend emits the singular 'english_skill' (telegram_app/views.py, test_api.py).
  if (input.result_card_type === 'english_skill') return true;
  const subj = String(input.test_subject || input.subject || '').trim().toLowerCase();
  if (subj === 'english' || subj.startsWith('english_') || ENGLISH_EXAM_TYPES.has(subj)) return true;
  const examType = String(input.exam_type || '').trim().toLowerCase();
  if (ENGLISH_EXAM_TYPES.has(examType) || examType.startsWith('english_')) return true;
  return false;
}

function hasExplicitOfficialEquivalence(input: ResultPresentationInput): boolean {
  return (
    input.official_national_equivalence === true ||
    input.rash_assessment?.official_national_equivalence === true
  );
}

export function normalizeScoringState(input: ResultPresentationInput): ScoringState {
  const rawState = String(
    input.scoring_state || input.rash_assessment?.scoring_state || '',
  )
    .trim()
    .toUpperCase();

  if (rawState === 'OFFICIAL_EQUIVALENT') {
    return hasExplicitOfficialEquivalence(input) ? 'OFFICIAL_EQUIVALENT' : 'CALIBRATED_GRANDEC_MOCK';
  }
  if (rawState === 'CALIBRATED_GRANDEC_MOCK') {
    return 'CALIBRATED_GRANDEC_MOCK';
  }
  if (rawState === 'UNCALIBRATED_RASCH') {
    return 'UNCALIBRATED_RASCH';
  }
  if (rawState === 'EXPERIMENTAL_DYNAMIC_WEIGHTED') {
    return 'EXPERIMENTAL_DYNAMIC_WEIGHTED';
  }
  if (rawState === 'RAW') {
    return 'RAW';
  }

  const tier = String(input.rash_assessment?.scoring_tier || '').trim().toUpperCase();
  if (tier === 'OFFICIAL_EQUIVALENT' && hasExplicitOfficialEquivalence(input)) {
    return 'OFFICIAL_EQUIVALENT';
  }
  if (tier === 'CALIBRATED_GRANDEC_MOCK' || tier === 'CALIBRATED_GRANDEC_PCM_MOCK') {
    return 'CALIBRATED_GRANDEC_MOCK';
  }
  if (tier === 'UNCALIBRATED_RASCH') return 'UNCALIBRATED_RASCH';
  if (tier === 'EXPERIMENTAL_DYNAMIC_WEIGHTED' || tier === 'EXPERIMENTAL_DYNAMIC_WEIGHTED_PRACTICE') {
    return 'EXPERIMENTAL_DYNAMIC_WEIGHTED';
  }

  const scaled = finiteNum(input.rash_assessment?.score ?? input.rasch_score);
  if (scaled !== null && finiteNum(input.max_rasch_score) && Number(input.max_rasch_score) > 0) {
    return 'UNCALIBRATED_RASCH';
  }
  return 'RAW';
}

const SCORING_STATE_META: Record<
  ScoringState,
  { badgeKey: string; disclaimerKey: string; tone: ScoringBadgeTone }
> = {
  RAW: {
    badgeKey: 'scoring_state_raw',
    disclaimerKey: 'scoring_disclaimer_raw',
    tone: 'neutral',
  },
  EXPERIMENTAL_DYNAMIC_WEIGHTED: {
    badgeKey: 'scoring_state_experimental_weighted',
    disclaimerKey: 'scoring_disclaimer_experimental_weighted',
    tone: 'violet',
  },
  UNCALIBRATED_RASCH: {
    badgeKey: 'scoring_state_uncalibrated_rasch',
    disclaimerKey: 'scoring_disclaimer_uncalibrated_rasch',
    tone: 'amber',
  },
  CALIBRATED_GRANDEC_MOCK: {
    badgeKey: 'scoring_state_calibrated_mock',
    disclaimerKey: 'scoring_disclaimer_calibrated_mock',
    tone: 'indigo',
  },
  OFFICIAL_EQUIVALENT: {
    badgeKey: 'scoring_state_official_equivalent',
    disclaimerKey: 'scoring_disclaimer_official_equivalent',
    tone: 'gold',
  },
};

function formatEnglishSectionValue(raw: unknown): { scoreText: string; subText: string | null } {
  if (raw === null || raw === undefined) {
    return { scoreText: '—', subText: null };
  }
  if (typeof raw === 'number' || typeof raw === 'string') {
    return { scoreText: String(raw), subText: null };
  }
  if (typeof raw === 'object') {
    const rec = raw as Record<string, unknown>;
    if (rec.band !== undefined && rec.band !== null) {
      const cefr = rec.cefr || rec.level;
      return {
        scoreText: String(rec.band),
        subText: cefr ? String(cefr) : null,
      };
    }
    if (rec.score !== undefined && rec.score !== null) {
      const cefr = rec.cefr || rec.level;
      return {
        scoreText: String(rec.score),
        subText: cefr ? String(cefr) : null,
      };
    }
    if (rec.correct !== undefined && rec.total !== undefined) {
      const pct = rec.percentage !== undefined ? `${rec.percentage}%` : null;
      return {
        scoreText: `${rec.correct}/${rec.total}`,
        subText: pct,
      };
    }
    if (rec.earned !== undefined && rec.maximum !== undefined) {
      return { scoreText: `${rec.earned}/${rec.maximum}`, subText: null };
    }
  }
  return { scoreText: '—', subText: null };
}

function buildEnglishSkills(input: ResultPresentationInput): EnglishSkillsPresentation {
  const skills = input.english_skills || {};
  const cefrSummary = input.cefr_summary || null;

  const bandNum = finiteNum(skills.band_score);
  const cefrOverallObj =
    cefrSummary?.overall && typeof cefrSummary.overall === 'object'
      ? cefrSummary.overall
      : null;
  const overallCefr = finiteNum(cefrOverallObj ? cefrOverallObj.score : cefrSummary?.overall);
  const bandScore =
    bandNum !== null
      ? bandNum.toFixed(1).replace(/\.0$/, '')
      : overallCefr !== null
        ? `${Math.round(overallCefr)} / 75`
        : null;

  const cefrRaw = skills.cefr_level || cefrSummary?.level || cefrOverallObj?.level || null;
  const cefrLevel = cefrRaw ? String(cefrRaw).trim() : null;

  const sections: EnglishSectionEntry[] = [];
  const hasSkillsSections = Boolean(skills.section_scores && Object.keys(skills.section_scores).length > 0);

  if (hasSkillsSections && skills.section_scores) {
    for (const [k, val] of Object.entries(skills.section_scores)) {
      const lower = k.trim().toLowerCase();
      const { scoreText, subText } = formatEnglishSectionValue(val);
      sections.push({
        key: lower,
        label: SECTION_LABELS[lower] || k,
        scoreText,
        subText,
      });
    }
  } else if (Array.isArray(cefrSummary?.sections)) {
    for (const sec of cefrSummary.sections) {
      const code = String(sec.code || sec.name || '').trim().toLowerCase();
      if (!code) continue;
      const scoreText =
        sec.score !== null && sec.score !== undefined
          ? String(sec.score)
          : sec.earned !== undefined && sec.maximum !== undefined
            ? `${sec.earned}/${sec.maximum}`
            : '—';
      sections.push({
        key: code,
        label: sec.name || SECTION_LABELS[code] || code,
        scoreText,
        subText: sec.level ? String(sec.level) : null,
      });
    }
  } else if (cefrSummary?.sections && typeof cefrSummary.sections === 'object') {
    for (const [k, val] of Object.entries(cefrSummary.sections)) {
      const lower = k.trim().toLowerCase();
      const { scoreText, subText } = formatEnglishSectionValue(val);
      sections.push({
        key: lower,
        label: SECTION_LABELS[lower] || k,
        scoreText,
        subText,
      });
    }
  } else if (Array.isArray(input.section_scores)) {
    for (const s of input.section_scores) {
      const code = String(s.section_code || s.section_name || '').trim().toLowerCase();
      if (!code) continue;
      const earned = s.earned ?? '0';
      const maximum = s.maximum ?? '0';
      sections.push({
        key: code,
        label: s.section_name || SECTION_LABELS[code] || code,
        scoreText: `${earned}/${maximum}`,
        subText: null,
      });
    }
  }

  return { bandScore, cefrLevel, sections };
}

const RASCH_GRADE_TIERS: Array<{ grade: string; min: number }> = [
  { grade: 'A+', min: 70 },
  { grade: 'A', min: 65 },
  { grade: 'B+', min: 60 },
  { grade: 'B', min: 55 },
  { grade: 'C+', min: 50 },
  { grade: 'C', min: 46 },
];

export function deriveRaschGrade(scaledScore: number | null): string | null {
  if (scaledScore === null || !Number.isFinite(scaledScore)) return null;
  for (const tier of RASCH_GRADE_TIERS) {
    if (scaledScore >= tier.min) return tier.grade;
  }
  return 'NC';
}

function buildWhyGradeBreakdown(
  level: string | null,
  scaledScore: number | null,
  theta: number | null,
  customExplanation?: string | null,
): RaschWhyGradeInfo | null {
  if (!level && scaledScore === null) return null;
  const resolvedLevel = (level || deriveRaschGrade(scaledScore) || 'NC').trim();
  const scoreLabel = scaledScore !== null ? scaledScore.toFixed(1) : '—';
  const thetaLabel =
    theta !== null ? `${theta >= 0 ? '+' : ''}${theta.toFixed(2)}` : null;

  let nextGradeHint: string | null = null;
  if (scaledScore !== null) {
    const higher = [...RASCH_GRADE_TIERS].reverse().find((tier) => tier.min > scaledScore);
    if (higher) {
      const gap = Math.max(0.1, higher.min - scaledScore);
      nextGradeHint = `Keyingi ${higher.grade} darajasiga (${higher.min}+ ball) yana ${gap.toFixed(1)} ball qoldi.`;
    } else {
      nextGradeHint = 'Eng yuqori A+ (70+ ball) darajasiga erishildi!';
    }
  }

  const defaultSummary =
    resolvedLevel === 'NC'
      ? `1PL Rasch shkalasi bo‘yicha natijangiz ${scoreLabel} ball (< 46 ball) bo‘lgani sababli sertifikat darajasi (NC) berilmadi.`
      : `1PL Rasch modeli asosida savollarning qiyinlik darajasi hisobga olinib, natijangiz ${scoreLabel} ball${thetaLabel ? ` (θ = ${thetaLabel})` : ''} deb baholandi va ${resolvedLevel} darajasiga mos keldi.`;

  return {
    title: `Nima uchun ${resolvedLevel}?`,
    summary: (customExplanation && customExplanation.trim()) || defaultSummary,
    formula: 'T = 50 + 10 · Z (1PL Rasch JMLE)',
    nextGradeHint,
    thresholds: 'A+ ≥ 70 · A ≥ 65 · B+ ≥ 60 · B ≥ 55 · C+ ≥ 50 · C ≥ 46 · NC < 46',
  };
}

function buildRaschMetrics(input: ResultPresentationInput): RaschMetricsPresentation {
  const scoringState = normalizeScoringState(input);
  const meta = SCORING_STATE_META[scoringState];
  const isOfficialEquivalent =
    scoringState === 'OFFICIAL_EQUIVALENT' && hasExplicitOfficialEquivalence(input);

  const scaledScore = finiteNum(input.rash_assessment?.score ?? input.rasch_score);
  const maxScaledRaw = finiteNum(input.max_rasch_score);
  const maxScaledScore = maxScaledRaw && maxScaledRaw > 0 ? maxScaledRaw : scaledScore !== null ? 75 : null;
  const levelRaw = input.rash_assessment?.level || input.rasch_grade || deriveRaschGrade(scaledScore);
  const level = levelRaw ? String(levelRaw) : null;
  const theta = finiteNum(input.rash_assessment?.theta);

  return {
    scoringState,
    badgeKey: meta.badgeKey,
    disclaimerKey: meta.disclaimerKey,
    tone: meta.tone,
    isOfficialEquivalent,
    scaledScore,
    maxScaledScore,
    level,
    theta,
    personSe: finiteNum(input.rash_assessment?.person_se),
    objectiveStd: finiteNum(input.rash_assessment?.objective_standardized),
    essayStd: finiteNum(input.rash_assessment?.essay_standardized),
    whyGrade: buildWhyGradeBreakdown(level, scaledScore, theta, input.rasch_explanation),
  };
}

export function resolveScoringPresentation(input: ResultPresentationInput): ResultPresentation {
  const isEnglish = detectEnglishResult(input);
  const enableRash = input.enable_rash === true;
  const isPendingGrading = String(input.grading_status || '').trim() === 'pending_grading';
  const rawScore = finiteNum(input.score);
  const rawMaxScore = finiteNum(input.max_score);
  const percentage = finiteNum(input.percentage);

  if (isEnglish) {
    return {
      cardKind: 'english_skills',
      isEnglish: true,
      isPendingGrading,
      rawScore,
      rawMaxScore,
      percentage,
      english: buildEnglishSkills(input),
      rasch: enableRash ? buildRaschMetrics(input) : null,
    };
  }

  return {
    cardKind: 'rasch_assessment',
    isEnglish: false,
    isPendingGrading,
    rawScore,
    rawMaxScore,
    percentage,
    english: null,
    rasch: buildRaschMetrics(input),
  };
}
