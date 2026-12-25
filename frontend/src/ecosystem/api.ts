import { api } from '../lib/api';
import type {
  ActiveSubjectPayload,
  ResultsHistoryDTO,
  ResultsSummaryDTO,
  SubjectExamProfileDTO,
  UnifiedExamResultDTO,
} from './types';

export const EcosystemApi = {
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
};
