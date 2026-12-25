/** Canonical TypeScript types for GRANDEC Test Ecosystem 2.0 (Sprint 1). */

export interface CbtToolsConfig {
  split_screen?: boolean;
  periodic_table?: boolean;
  solubility_table?: boolean;
  audio_player?: boolean;
  katex_math?: boolean;
  diagram_zoom?: boolean;
  essay_editor?: boolean;
}

export interface ExamStructureConfig {
  y1_closed?: number;
  y2_matching?: number;
  o1_open_short?: number;
  o2_essay?: number;
  scale_type?: string;
}

export interface SubjectExamProfileDTO {
  subject_code: string;
  legacy_subject: string;
  title: string;
  title_uz: string;
  title_ru: string;
  title_en: string;
  has_essay_module: boolean;
  badge_label: string;
  default_rasch_duration_minutes: number;
  allowed_duration_presets: number[];
  allow_custom_duration: boolean;
  allow_unlimited_practice: boolean;
  exam_structure_json: ExamStructureConfig;
  cbt_tools_json: CbtToolsConfig;
  scale_type: string;
  is_active: boolean;
  sort_order: number;
  updated_at: string | null;
}

export interface SubjectCapabilitiesDTO {
  subject_code: string;
  legacy_subject: string;
  title: string;
  has_essay_module: boolean;
  default_rasch_duration_minutes: number;
  allowed_duration_presets: number[];
  allow_custom_duration: boolean;
  allow_unlimited_practice: boolean;
  exam_structure: ExamStructureConfig;
  cbt_tools: CbtToolsConfig;
  scale_type: string;
  badge_label: string;
}

export interface SelectOptionDTO {
  value: string;
  label: string;
}

export interface ActiveSubjectPayload {
  subject_code: string;
  legacy_subject: string;
  exam_type: string;
  exam_type_label: string;
  target_grade: string;
  subject_capabilities: SubjectCapabilitiesDTO;
  available_subjects: SubjectExamProfileDTO[];
  has_active_attempt: boolean;
  active_attempt_id: number | null;
  exam_type_options: SelectOptionDTO[];
  target_grade_options: string[];
  message?: string;
}

export interface UnifiedExamResultDTO {
  id: number;
  source_key: string;
  subject_code: string;
  source_mode: 'rasch_mock' | 'pin_live' | 'topic_drill' | 'essay' | string;
  status: string;
  title: string;
  exam_id: number | null;
  attempt_id: number | null;
  essay_submission_id: number | null;
  raw_score: number;
  max_score: number;
  score_pct: number;
  accuracy_pct: number;
  rasch_theta: number | null;
  rasch_se: number | null;
  t_score_75: number | null;
  grade_label: string;
  calibration_mode: string;
  completed_at: string | null;
  why_this_grade: string;
  explanation?: Record<string, unknown>;
  missed_item_ids?: number[];
  weak_topic_ids?: string[];
}

export interface ResultsSummaryDTO {
  subject_code: string;
  total_attempts: number;
  avg_score_pct: number;
  avg_accuracy_pct: number;
  latest_grade: string;
  latest_result: UnifiedExamResultDTO | null;
  recent_results: UnifiedExamResultDTO[];
  weak_topics: string[];
}

export interface ResultsHistoryDTO {
  results: UnifiedExamResultDTO[];
  subject_counts: Record<string, number>;
  total: number;
}

export interface AttemptTimerDTO {
  attempt_id: number;
  status: string;
  is_untimed: boolean;
  is_paused: boolean;
  paused_at: string | null;
  deadline_at: string | null;
  total_paused_seconds: number;
  extra_seconds: number;
  remaining_seconds: number | null;
  server_time: string;
}

export interface ActiveAttemptRow {
  attempt_id: number;
  user_id: number;
  full_name: string;
  started_at: string | null;
  deadline_at: string | null;
  remaining_seconds: number | null;
  is_paused: boolean;
  is_untimed: boolean;
  extra_seconds: number;
  answered_count: number;
  total_questions: number;
}

export interface ItemDiagnosticDTO {
  item_index: number;
  question_id?: number;
  position?: number;
  label: string;
  question_type?: string;
  text?: string;
  current_correct_answer?: string;
  has_choices?: boolean;
  choices?: Array<{ id: number; letter: string; text: string; is_correct: boolean }>;
  max_score: number;
  difficulty_b: number;
  thresholds: number[];
  infit_mnsq: number;
  outfit_mnsq: number;
  r_pb: number;
  broken_key_suspected: boolean;
  diagnostic_reason: string;
}

export interface ExamDiagnosticsDTO {
  test_id: number;
  title: string;
  subject: string;
  attempts_count: number;
  calibration_mode: string;
  item_diagnostics: ItemDiagnosticDTO[];
  broken_key_items: ItemDiagnosticDTO[];
}

export interface RegradeResultDTO {
  test_id: number;
  group_id: number | null;
  regraded_count: number;
  updated_keys: Array<{ question_id: number; correct_answer: string }>;
  calibration_mode: string;
  item_diagnostics: ItemDiagnosticDTO[];
  broken_key_items: ItemDiagnosticDTO[];
}

export interface AuditEventDTO {
  id: number;
  action: string;
  actor_id: number;
  actor_name: string;
  actor_email: string;
  subject_id: number;
  reason: string;
  details: Record<string, unknown>;
  created_at: string | null;
}

export interface FailedEssaySubmissionDTO {
  id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  topic_id: number | null;
  topic_title: string;
  subject: string;
  status: string;
  raw_status: string;
  error_message: string;
  word_count: number;
  updated_at: string | null;
}
