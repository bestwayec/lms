/**
 * TMA JSON client — mirrors apps/telegram_app (views.py + test_api.py).
 * Auth: JWT Bearer via the shared api() (auto refresh). All responses are
 * raw shapes (JsonResponse / DRF Response without envelope).
 */
import { api, apiErrorBody } from '../../lib/api';
import type { StudentInsightsResponse } from '../../lib/api';
import type { TmaAssignedItem } from '../../lib/assignmentHub';

export interface TmaTestSummary {
  id: number;
  title: string;
  description?: string;
  course?: string;
  time_limit_minutes: number;
  is_timed?: boolean;
  assessment_category?: string;
  subject?: string;
  exam_type?: string;
  is_english?: boolean;
  scoring_mode?: string;
  audience_mode?: string;
  total_questions: number;
  difficulty: string;
}

export interface TmaChoice {
  id: number;
  text: string;
}

export interface TmaQuestion {
  id: number;
  text: string;
  question_type: string;
  points?: number;
  position?: number;
  choices: TmaChoice[];
  selected_choice_ids: number[];
  text_answer: string;
  revision?: number;
}

export interface TmaTestStart {
  attempt_id: number;
  attempt_status?: string;
  structured_exam?: boolean;
  result_id?: number | null;
  session_token?: string;
  attempt_last_revision?: number;
  confirmed_question_ids?: number[];
  test_title: string;
  test_description?: string;
  subject?: string;
  is_english?: boolean;
  exam_type?: string;
  time_limit_minutes: number;
  is_timed?: boolean;
  total_questions: number;
  started_at?: string | null;
  remaining_seconds: number | null;
  deadline?: string | null;
  server_time?: string | null;
  questions: TmaQuestion[];
}

export type TmaAnswerValue = number[] | { choice_ids: number[]; text_answer: string };

export interface TmaSubmitResult {
  success?: boolean;
  result_id?: number;
  percentage?: number;
  is_passed?: boolean;
  correct_answers?: number;
  total_questions?: number;
  score?: string;
  max_score?: string;
  error?: string;
  time_expired?: boolean;
}

export interface TmaAttemptQuestionDetail {
  id?: number;
  order?: number;
  question_text: string;
  is_correct: boolean;
  is_unanswered?: boolean;
  student_answer?: string;
  correct_answer?: string;
  explanation?: string;
}

export interface TmaAttemptResult extends TmaSubmitResult {
  test_title?: string;
  time_taken_seconds?: number;
  subject?: string;
  is_english?: boolean;
  is_rash?: boolean;
  result_card_type?: 'english_skills' | 'rasch_assessment' | string;
  grading_status?: string;
  scoring_state?: string;
  rash_assessment?: {
    score?: number | string | null;
    level?: string | null;
    theta?: number | string | null;
    person_se?: number | string | null;
    scoring_state?: string | null;
    scoring_tier?: string | null;
    official_national_equivalence?: boolean | null;
    objective_standardized?: number | string | null;
    essay_standardized?: number | string | null;
  } | null;
  english_skills?: {
    band_score?: string | number | null;
    cefr_level?: string | null;
    section_scores?: Record<string, unknown> | null;
  } | null;
  question_details?: TmaAttemptQuestionDetail[];
}

export interface TmaResultItem {
  id?: number;
  attempt_id?: number | null;
  subject?: string;
  is_english?: boolean;
  is_rash?: boolean;
  result_card_type?: 'english_skills' | 'rasch_assessment' | string;
  grading_status?: string;
  scoring_state?: string;
  rash_assessment?: TmaAttemptResult['rash_assessment'];
  english_skills?: TmaAttemptResult['english_skills'];
  test_title: string;
  course_title?: string;
  percentage: number;
  is_passed: boolean;
  correct_answers: number;
  total_questions: number;
  calculated_at?: string | null;
}

export interface TmaProfile {
  user: { id: number; email: string; full_name: string; role: string };
  stats: {
    tests_taken: number;
    tests_passed: number;
    certificates: number;
    total_xp: number;
    essays_written: number;
    current_streak?: number;
    weekly_xp?: number;
    weekly_league?: string;
    leaderboard_opt_in?: boolean;
    leaderboard_pseudonym?: string;
    streak_opt_in?: boolean;
  };
  current_streak?: number;
  weekly_xp?: number;
  weekly_league?: string;
}

export interface TmaEssayTopic {
  id: number;
  title: string;
  description?: string;
  word_limit_min: number;
  word_limit_max: number;
  time_limit_minutes: number;
  has_password: boolean;
  user_status: { submission_id: number; status: string; total_score: number | null } | null;
}

export interface TmaEssayStart {
  submission_id: number;
  topic: {
    id: number;
    title: string;
    description?: string;
    word_limit_min: number;
    word_limit_max: number;
    time_limit_minutes: number;
  };
  remaining_seconds: number;
  essay_text: string;
  word_count: number;
  has_password: boolean;
}

export interface TmaEssayCriterion {
  id: number;
  name: string;
  score: number;
  max_score?: number;
  reason?: string;
  errors?: string[];
}

export interface TmaEssayResult {
  id: number;
  topic_title: string;
  status: string;
  total_score: number | null;
  max_score?: number;
  converted_score?: number | null;
  score_percentage?: number | null;
  summary?: string;
  error?: string | null;
  word_count?: number;
  is_off_topic?: boolean;
  graded_at?: string | null;
  final_score?: number | null;
  teacher_final_score?: number | null;
  appeal_status?: string;
  appeal_reason?: string;
  teacher_comments?: string;
  has_voice_feedback?: boolean;
  criteria: TmaEssayCriterion[];
  poll_after?: number;
}

/** Extract a human message from api() failures ({error} or {detail} bodies). */
export function tmaErrorMessage(err: unknown, fallback: string): string {
  // Prefer the server's human-readable message over machine codes such as LIMIT_EXCEEDED.
  const body = apiErrorBody(err);
  if (body) {
    for (const key of ['message', 'error'] as const) {
      const value = body[key];
      if (typeof value === 'string' && value && !/^[A-Z_]+$/.test(value)) return value;
    }
  }
  if (err instanceof Error && err.message && !/^[A-Z_]+$/.test(err.message)) {
    const msg = err.message;
    if (msg.startsWith('{')) {
      try {
        const body = JSON.parse(msg) as { error?: unknown; detail?: unknown };
        if (typeof body.error === 'string' && body.error) return body.error;
        if (typeof body.detail === 'string' && body.detail) return body.detail;
      } catch {
        /* fall through to fallback */
      }
    } else if (!msg.startsWith('Request failed')) {
      return msg;
    }
  }
  return fallback;
}

export const TmaApi = {
  profile: () => api<TmaProfile>('/tma/api/profile/'),
  tests: (subject?: string) =>
    api<{ tests: TmaTestSummary[] }>(
      `/tma/api/tests/${subject && subject !== 'all' ? `?subject=${encodeURIComponent(subject)}` : ''}`,
    ),
  results: (subject?: string) =>
    api<{ results: TmaResultItem[] }>(
      `/tma/api/results/${subject && subject !== 'all' ? `?subject=${encodeURIComponent(subject)}` : ''}`,
    ),
  startTest: (testId: number, opts?: { takeover?: boolean }) =>
    api<TmaTestStart>(`/tma/api/tests/${testId}/start/?runner=structured`, {
      method: 'POST',
      body: JSON.stringify(opts?.takeover ? { takeover: true } : {}),
    }),
  saveAnswer: (testId: number, attempt: TmaTestStart, questionId: number, answer: TmaAnswerValue, revision: number) =>
    api<{
      saved: boolean;
      confirmed?: boolean;
      revision: number;
      attempt_last_revision?: number;
      confirmed_question_ids?: number[];
      acknowledged_at?: string;
      server_time?: string;
      remaining_seconds?: number | null;
      deadline?: string | null;
    }>(`/tma/api/tests/${testId}/answer/`, {
      method: 'POST',
      body: JSON.stringify({
        attempt_id: attempt.attempt_id,
        question_id: questionId,
        expected_revision: revision,
        session_token: attempt.session_token,
        ...(Array.isArray(answer) ? { choice_ids: answer } : answer),
      }),
    }),
  submitTest: (
    testId: number,
    attemptId: number,
    answers: Record<number, TmaAnswerValue>,
    opts?: { session_token?: string; idempotency_key?: string },
  ) =>
    api<TmaSubmitResult>(`/tma/api/tests/${testId}/submit/`, {
      method: 'POST',
      headers: opts?.idempotency_key ? { 'Idempotency-Key': opts.idempotency_key } : undefined,
      body: JSON.stringify({
        attempt_id: attemptId,
        answers,
        ...(opts?.session_token ? { session_token: opts.session_token } : {}),
        ...(opts?.idempotency_key ? { idempotency_key: opts.idempotency_key } : {}),
      }),
    }),
  assignedItems: (status = 'all') =>
    api<{ results: TmaAssignedItem[]; count: number }>(
      `/api/v1/school/student/homeworks/${status && status !== 'all' ? `?status=${encodeURIComponent(status)}` : ''}`,
    ),
  attemptResult: (attemptId: number) =>
    api<TmaAttemptResult>(`/tma/api/attempts/${attemptId}/result/`),
  essayTopics: () => api<{ topics: TmaEssayTopic[] }>('/tma/api/essays/topics/'),
  essayStart: (topicId: number, password?: string) =>
    api<TmaEssayStart>(`/tma/api/essays/${topicId}/start/`, {
      method: 'POST',
      body: JSON.stringify(password ? { password } : {}),
    }),
  essaySubmit: (submissionId: number, essayText: string) =>
    api<{ status: string; submission_id: number; poll_after?: number; result_url?: string }>(
      `/tma/api/essays/${submissionId}/submit/`,
      { method: 'POST', body: JSON.stringify({ essay_text: essayText }) },
    ),
  essayResult: (submissionId: number) =>
    api<TmaEssayResult>(`/tma/api/essays/${submissionId}/result/`),

  // -- Smart Classroom & Review Center 8.0 ----------------------------------
  myGroups: () => api<{ groups: any[]; total_groups: number }>('/api/classroom/student/my-groups/'),
  joinGroup: (code?: string, token?: string) =>
    api<{ status: string; message: string; group_id?: number; group_name?: string }>(
      '/api/classroom/student/join/',
      { method: 'POST', body: JSON.stringify({ code, token }) },
    ),
  groupLeaderboard: (groupId: number) =>
    api<{ group_id: number; group_name: string; leaderboard: any[]; total_students: number }>(
      `/api/classroom/groups/${groupId}/leaderboard/`,
    ),
  platformLeaderboard: (period: 'weekly' | 'all_time' = 'weekly') =>
    api<{
      period: string;
      items: any[];
      user_rank: number | null;
      opted_in?: boolean;
      pseudonym?: string;
    }>(
      `/api/classroom/leaderboard/platform/?period=${period}`,
    ),
  gamificationSettings: () =>
    api<{ leaderboard_opt_in: boolean; leaderboard_pseudonym: string; streak_opt_in: boolean }>(
      '/api/classroom/profile/gamification-settings/',
    ),
  updateGamificationSettings: (payload: {
    leaderboard_opt_in?: boolean;
    leaderboard_pseudonym?: string;
    streak_opt_in?: boolean;
  }) =>
    api<{ leaderboard_opt_in: boolean; leaderboard_pseudonym: string; streak_opt_in: boolean }>(
      '/api/classroom/profile/gamification-settings/',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  requestEssayAppeal: (submissionId: number, reason: string, criteria: string[] = []) =>
    api<{ status: string; submission_id: number; appeal_status: string; message: string }>(
      `/api/classroom/essays/${submissionId}/appeal/`,
      { method: 'POST', body: JSON.stringify({ reason, criteria }) },
    ),
  withdrawEssayAppeal: (submissionId: number) =>
    api<{ status: string; appeal_status: string; message: string }>(
      `/api/classroom/essays/${submissionId}/withdraw-appeal/`,
      { method: 'POST' },
    ),
  voiceFeedbackUrl: (submissionId: number) => `/api/classroom/essays/${submissionId}/voice/`,
  insights: () => api<StudentInsightsResponse>('/tma/api/insights/'),
  englishHub: () =>
    api<{
      role: 'student' | 'teacher';
      track?: string;
      due_vocab?: number;
      grammar_topics?: number;
      pending_writing?: number;
      pending_speaking?: number;
      full_mock_web_only?: boolean;
      workspace_url?: string;
    }>('/tma/api/english/'),
};
