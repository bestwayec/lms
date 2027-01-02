export type SmartPasteQuestionType =
  | 'single_choice'
  | 'matching'
  | 'open_dual'
  | 'open_short'
  | 'open_multistep'
  | 'essay';

export interface SmartPasteOption {
  key: string;
  text: string;
}

export interface SmartPastePrompt {
  key: string;
  text: string;
}

export interface SmartPasteDualPart {
  prompt: string;
  accepted: string[];
}

export interface SmartPastePassage {
  id: string;
  title: string;
  content: string;
  source?: string;
  audio_url?: string;
}

export interface SmartPasteQuestion {
  number: number;
  type: SmartPasteQuestionType;
  text: string;
  points: number;
  topic_slug?: string;
  section?: string;
  passage_ref?: string;
  passage?: string;
  explanation?: string;
  answer_format?: string;
  difficulty?: 'easy' | 'medium' | 'hard' | string;
  // single_choice
  options?: SmartPasteOption[];
  correct_answer?: string;
  // matching
  prompts?: SmartPastePrompt[];
  matching_options?: SmartPasteOption[];
  correct_pairs?: Record<string, string>;
  // open_dual
  parts?: {
    a: SmartPasteDualPart;
    b: SmartPasteDualPart;
  };
  // open_short | open_multistep
  accepted_answers?: string[];
  // essay
  min_words?: number;
  max_words?: number;
}

export interface SmartPasteExam {
  schema: string;
  exam_id?: number;
  title: string;
  description: string;
  subject: string;
  exam_type: string;
  topic_slug?: string;
  is_free?: boolean;
  difficulty?: 'easy' | 'medium' | 'hard' | string;
  enable_rasch: boolean;
  duration_minutes: number | null;
  is_untimed: boolean;
  status?: string;
  group_id?: number | null;
  passages: SmartPastePassage[];
  questions: SmartPasteQuestion[];
}

export interface SmartPasteDiagnostic {
  question_number: number | null;
  field: string;
  code: string;
  message: string;
}

export interface SmartPasteRaschSummary {
  enable_rasch: boolean;
  total_questions: number;
  binary_count: number;
  polytomous_count: number;
  essay_count: number;
  total_raw_points: number;
  pcm_ready: boolean;
  estimated_duration_minutes: number | null;
  is_untimed: boolean;
  passage_count: number;
  topic_coverage_pct: number;
}

export interface SmartPasteValidationResult {
  valid: boolean;
  repairs_applied: string[];
  normalized_exam: SmartPasteExam;
  errors: SmartPasteDiagnostic[];
  warnings: SmartPasteDiagnostic[];
  rasch_summary: SmartPasteRaschSummary;
}

export interface SmartPastePublishResponse {
  test_id: number;
  title: string;
  subject: string;
  exam_type?: string;
  topic_slug?: string;
  is_free?: boolean;
  difficulty?: string;
  status: string;
  enable_rasch: boolean;
  duration_minutes: number | null;
  is_untimed: boolean;
  question_count: number;
  group_id: number | null;
  live_session: {
    session_id: number;
    pin_code: string;
    status: string;
    title: string;
  } | null;
  rasch_summary: SmartPasteRaschSummary;
  idempotent_replay: boolean;
}

export interface SmartPasteTopicOption {
  slug: string;
  title: string;
  section: string;
}

export interface SmartPasteTemplateItem {
  subject_code: string;
  title: string;
  title_uz: string;
  title_ru: string;
  title_en: string;
  has_essay_module: boolean;
  default_duration_minutes: number;
  topics: SmartPasteTopicOption[];
  template: SmartPasteExam;
  topic_practice_template?: SmartPasteExam;
  ai_prompts: {
    uz: string;
    ru: string;
    en: string;
  };
}

export interface SmartPasteGroupOption {
  id: number;
  name: string;
  subject?: string;
}
