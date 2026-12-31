import {
  detectEnglishResult,
  resolveScoringPresentation,
  type ScoringBadgeTone,
  type ScoringState,
} from './resultPresentation.ts';

export type MatrixCellState = 'correct' | 'incorrect' | 'unanswered' | 'partial_multipart';
export type CompletionState = 'completed' | 'pending_grading' | 'expired' | 'in_progress' | 'not_started';

export interface MatrixColumn {
  number: string;
  is_multipart: boolean;
  topic: string;
  section: string;
  question_ids: number[];
}

export interface MatrixRowRash {
  raw?: number;
  essay_raw?: string;
  calibrated_score?: string;
  level?: string;
  state?: string;
  scoring_state?: string | null;
  is_official?: boolean;
}

export interface MatrixRow {
  student_id: number;
  student: string;
  attempt_id: number;
  correct: number;
  incorrect: number;
  unanswered: number;
  partial: number;
  total: number;
  accuracy: number;
  raw_score?: number | null;
  max_score?: number | null;
  time_spent_seconds?: number | null;
  scoring_state?: string | null;
  rash: MatrixRowRash | null;
  english_skills?: {
    band_score?: number | string | null;
    cefr_level?: string | null;
    section_scores?: Record<string, unknown> | null;
  } | null;
  cells: Record<string, MatrixCellState>;
}

export interface ExamItemStat {
  question_id: number;
  number: number | string;
  text: string;
  topic?: string;
  question_type?: string;
  total: number;
  correct: number;
  accuracy: number | null;
  flagged?: boolean;
  difficulty_p?: number | null;
  difficulty_label?: string | null;
  difficulty_logit?: number;
}

export interface ExamOptionBar {
  question_id: number;
  number: number | string;
  text: string;
  blank: number;
  total: number;
  options: { letter: string; text: string; is_correct: boolean; count: number }[];
}

export interface SupportStudentRow {
  student_id: number;
  student: string;
  attempt_id: number;
  accuracy: number;
  correct: number;
  total: number;
}

export interface PendingGradingQueueItem {
  attempt_id: number;
  student_id: number;
  student: string;
  submitted_at: string | null;
  essay_submission_ids: number[];
}

export interface EnglishGroupSummary {
  scale: string;
  average_band_score: number | null;
  cefr_distribution: Record<string, number>;
  skill_averages: Record<string, number>;
  scored_count: number;
}

export interface RashGroupSummary {
  participation_rate: number;
  completion_rate: number;
  average_raw_score: number | null;
  average_calibrated_score: number | null;
  calibrated_count: number;
  official_count: number;
  scoring_state_counts: Record<string, number>;
  grade_distribution: Record<string, number>;
}

export interface ExamReportFull {
  test_id: number;
  title: string;
  subject: string;
  is_english: boolean;
  scoring_mode: 'english_skill' | 'rasch' | 'standard' | string;
  scoring_state: ScoringState | 'MIXED' | null;
  students: number;
  total_assigned?: number;
  submitted_count?: number;
  unsubmitted_count?: number;
  pending_review_count?: number;
  average: number | null;
  median: number | null;
  average_time_seconds: number | null;
  items?: ExamItemStat[];
  most_missed: { question_id: number; number: number | string; text: string; missed: number; total: number; topic: string; accuracy?: number | null }[];
  options: ExamOptionBar[];
  pending_grading_queue?: PendingGradingQueueItem[];
  essay_criterion_averages?: { criterion: number | string; average: number; count: number }[];
  historical_progress?: { date: string; average_raw_percentage: number; count: number }[];
  completion: {
    counts: Record<CompletionState, number>;
    total: number;
    students: {
      student_id: number;
      student: string;
      state: CompletionState;
      attempt_id: number | null;
      percentage: number | null;
      raw_score?: number | null;
      max_score?: number | null;
      time_spent_seconds?: number | null;
      scoring_state?: string | null;
      rash?: MatrixRowRash | null;
      english_skills?: MatrixRow['english_skills'];
      integrity_score?: number | null;
      trust_level?: 'high' | 'medium' | 'low' | null;
      tab_switch_count?: number;
      copy_attempt_count?: number;
      auto_submitted_for_integrity?: boolean;
    }[];
  };
  english_summary?: EnglishGroupSummary;
  rash_summary?: RashGroupSummary;
  student_question_matrix?: {
    columns: MatrixColumn[];
    rows: MatrixRow[];
  };
  students_needing_support?: SupportStudentRow[];
}

export interface AnalyticsModePresentation {
  isEnglish: boolean;
  showRasch: boolean;
  badgeKey: string;
  disclaimerKey: string;
  tone: ScoringBadgeTone;
  isMixed: boolean;
}

export function shouldExposeRaschMetric(report: { is_english?: boolean | null; subject?: string | null }): boolean {
  if (report.is_english === true) return false;
  if (String(report.subject || '').trim().toLowerCase() === 'english') return false;
  return true;
}

export function getAnalyticsModePresentation(report: {
  subject?: string | null;
  is_english?: boolean | null;
  scoring_mode?: string | null;
  scoring_state?: string | null;
}): AnalyticsModePresentation {
  const isEnglish =
    !shouldExposeRaschMetric(report) ||
    detectEnglishResult({ subject: report.subject, is_english: report.is_english });

  if (isEnglish) {
    return {
      isEnglish: true,
      showRasch: false,
      badgeKey: 'an3_mode_english',
      disclaimerKey: 'an3_english_isolated_note',
      tone: 'indigo',
      isMixed: false,
    };
  }

  const rawState = String(report.scoring_state || '').trim().toUpperCase();
  if (rawState === 'MIXED') {
    return {
      isEnglish: false,
      showRasch: report.scoring_mode === 'rasch',
      badgeKey: 'an3_scoring_mixed',
      disclaimerKey: 'an3_scoring_mixed_note',
      tone: 'amber',
      isMixed: true,
    };
  }

  const resolved = resolveScoringPresentation({
    subject: report.subject,
    is_english: false,
    scoring_state: rawState || (report.scoring_mode === 'rasch' ? 'UNCALIBRATED_RASCH' : 'RAW'),
  });

  return {
    isEnglish: false,
    showRasch: report.scoring_mode === 'rasch',
    badgeKey: resolved.rasch?.badgeKey ?? 'scoring_state_raw',
    disclaimerKey: resolved.rasch?.disclaimerKey ?? 'scoring_disclaimer_raw',
    tone: resolved.rasch?.tone ?? 'neutral',
    isMixed: false,
  };
}

export function classifyMatrixCell(state: string | null | undefined): {
  state: MatrixCellState;
  symbol: string;
  toneClass: string;
} {
  if (state === 'correct') {
    return { state: 'correct', symbol: '✓', toneClass: 'is-correct' };
  }
  if (state === 'partial_multipart') {
    return { state: 'partial_multipart', symbol: '◐', toneClass: 'is-partial' };
  }
  if (state === 'incorrect') {
    return { state: 'incorrect', symbol: '✗', toneClass: 'is-incorrect' };
  }
  return { state: 'unanswered', symbol: '·', toneClass: 'is-unanswered' };
}

export function classifyDifficultyTone(
  p: number | null | undefined,
  label?: string | null,
): 'easy' | 'medium' | 'hard' | 'unknown' {
  const norm = String(label || '').trim().toLowerCase();
  if (norm === 'easy') return 'easy';
  if (norm === 'medium') return 'medium';
  if (norm === 'hard') return 'hard';
  if (typeof p === 'number' && Number.isFinite(p)) {
    if (p >= 0.75) return 'easy';
    if (p >= 0.45) return 'medium';
    return 'hard';
  }
  return 'unknown';
}

export function formatDurationSeconds(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds <= 0) {
    return '—';
  }
  const rounded = Math.round(seconds);
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  if (mins === 0) return `${secs}s`;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}
