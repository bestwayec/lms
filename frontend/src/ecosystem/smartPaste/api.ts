import { api } from '../../lib/api';
import type {
  SmartPasteExam,
  SmartPasteGroupOption,
  SmartPastePublishResponse,
  SmartPasteTemplateItem,
  SmartPasteValidationResult,
} from './types';

export interface SmartPasteValidateRequest {
  raw_text?: string;
  normalized_exam?: SmartPasteExam;
  subject?: string;
  title?: string;
  exam_type?: string;
  topic_slug?: string;
  is_free?: boolean;
  difficulty?: string;
  enable_rasch?: boolean;
  duration_minutes?: number | null;
  is_untimed?: boolean;
}

export interface SmartPastePublishRequest extends SmartPasteValidateRequest {
  publish_status: 'draft' | 'published';
  group_id?: number | null;
  launch_pin_live?: boolean;
  exam_id?: number | null;
  idempotency_key: string;
}

export const SmartPasteApi = {
  validate: (payload: SmartPasteValidateRequest) =>
    api<SmartPasteValidationResult>('/api/v1/ecosystem/smart-paste/validate/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  publish: (payload: SmartPastePublishRequest) =>
    api<SmartPastePublishResponse>('/api/v1/ecosystem/smart-paste/publish/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  exportTest: (testId: number) =>
    api<SmartPasteExam>(`/api/v1/ecosystem/smart-paste/export/${testId}/`),

  templates: (subject?: string) => {
    const qs = subject ? `?subject=${encodeURIComponent(subject)}` : '';
    return api<{ schema: string; count: number; templates: SmartPasteTemplateItem[] }>(
      `/api/v1/ecosystem/smart-paste/templates/${qs}`,
    );
  },

  listGroups: async (adminMode = false): Promise<SmartPasteGroupOption[]> => {
    try {
      if (adminMode) {
        const res = await api<{ results?: SmartPasteGroupOption[]; groups?: SmartPasteGroupOption[] }>(
          '/api/v1/panel/groups/',
        );
        return res.results ?? res.groups ?? [];
      }
      const res = await api<{ results?: SmartPasteGroupOption[]; groups?: SmartPasteGroupOption[] }>(
        '/api/v1/school/groups/',
      );
      return res.results ?? res.groups ?? [];
    } catch {
      return [];
    }
  },
};
