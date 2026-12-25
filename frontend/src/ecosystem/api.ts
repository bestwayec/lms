import { api } from '../lib/api';
import type {
  ActiveAttemptRow,
  ActiveSubjectPayload,
  AttemptTimerDTO,
  AuditEventDTO,
  ExamDiagnosticsDTO,
  FailedEssaySubmissionDTO,
  RegradeResultDTO,
  ResultsHistoryDTO,
  ResultsSummaryDTO,
  SubjectExamProfileDTO,
  UnifiedExamResultDTO,
} from './types';

export const EcosystemApi = {
  getAttemptTimer: (attemptId: number) =>
    api<AttemptTimerDTO>(`/api/v1/ecosystem/attempts/${attemptId}/timer/`),

  attemptTimeControl: (
    attemptId: number,
    payload: {
      action: 'pause' | 'resume' | 'add_minutes' | 'set_remaining_minutes' | 'force_finish';
      minutes?: number;
      reason?: string;
    },
  ) =>
    api<AttemptTimerDTO>(`/api/v1/ecosystem/attempts/${attemptId}/time-control/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  examBulkTimeControl: (
    testId: number,
    payload: {
      action: 'pause' | 'resume' | 'add_minutes' | 'set_remaining_minutes' | 'force_finish';
      minutes?: number;
      group_id?: number;
      reason?: string;
    },
  ) =>
    api<{ action: string; test_id: number; affected_count: number }>(
      `/api/v1/ecosystem/exams/${testId}/bulk-time-control/`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),

  getExamActiveAttempts: (testId: number, groupId?: number) => {
    const qs = groupId ? `?group_id=${groupId}` : '';
    return api<{ test_id: number; active_count: number; attempts: ActiveAttemptRow[] }>(
      `/api/v1/ecosystem/exams/${testId}/active-attempts/${qs}`,
    );
  },

  getExamDiagnostics: (testId: number, groupId?: number) => {
    const qs = groupId ? `?group_id=${groupId}` : '';
    return api<ExamDiagnosticsDTO>(`/api/v1/ecosystem/exams/${testId}/diagnostics/${qs}`);
  },

  regradeExam: (
    testId: number,
    payload: {
      group_id?: number;
      key_updates?: Array<{ question_id: number; correct_answer: string }>;
    },
  ) =>
    api<RegradeResultDTO>(`/api/v1/ecosystem/exams/${testId}/regrade/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getActiveSubject: () => api<ActiveSubjectPayload>('/api/v1/profile/active-subject/'),

  updateActiveSubject: (payload: {
    subject_code: string;
    exam_type?: string;
    target_grade?: string;
  }) =>
    api<ActiveSubjectPayload>('/api/v1/profile/active-subject/', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  getResultsSummary: (subjectCode?: string) => {
    const qs = subjectCode ? `?subject=${encodeURIComponent(subjectCode)}` : '';
    return api<ResultsSummaryDTO>(`/api/v1/ecosystem/results/summary/${qs}`);
  },

  getResultsHistory: (subjectCode = 'all', limit = 50) => {
    const qs = new URLSearchParams();
    if (subjectCode && subjectCode !== 'all') qs.set('subject', subjectCode);
    qs.set('limit', String(limit));
    return api<ResultsHistoryDTO>(`/api/v1/ecosystem/results/history/?${qs.toString()}`);
  },

  getResultDetail: (resultId: number) =>
    api<UnifiedExamResultDTO>(`/api/v1/ecosystem/results/${resultId}/`),

  panelListSubjectProfiles: () =>
    api<{ results: SubjectExamProfileDTO[] }>('/api/v1/panel/ecosystem/subject-profiles/'),

  panelUpdateSubjectProfile: (
    subjectCode: string,
    payload: Partial<
      Pick<
        SubjectExamProfileDTO,
        | 'default_rasch_duration_minutes'
        | 'allowed_duration_presets'
        | 'allow_custom_duration'
        | 'allow_unlimited_practice'
        | 'has_essay_module'
        | 'is_active'
        | 'cbt_tools_json'
      >
    >,
  ) =>
    api<SubjectExamProfileDTO>(`/api/v1/panel/ecosystem/subject-profiles/${encodeURIComponent(subjectCode)}/`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  panelListAuditEvents: (action = '', limit = 100) => {
    const qs = new URLSearchParams();
    if (action) qs.set('action', action);
    qs.set('limit', String(limit));
    return api<{ count: number; available_actions: string[]; results: AuditEventDTO[] }>(
      `/api/v1/panel/ecosystem/audit-events/?${qs.toString()}`,
    );
  },

  panelListFailedEssays: () =>
    api<{ count: number; results: FailedEssaySubmissionDTO[] }>('/api/v1/panel/essay-rubrics/failed-submissions/'),

  panelRetryFailedEssay: (submissionId: number) =>
    api<{ id: number; status: string; mode: string; enqueued: boolean }>(
      `/api/v1/panel/essay-rubrics/submissions/${submissionId}/retry-ai/`,
      { method: 'POST' },
    ),
};
