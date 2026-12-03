/**
 * GRANDEC RASH Complete 1.0 typed API client.
 * Covers Smart RASH Builder 2.0, Universal Import, Revision Control,
 * Calibration Administration, Release Readiness, Teacher Workspace,
 * Live Classroom (6 states), Mistake Notebook, and Certificate Center.
 */
import { api, getTokens } from './api';

export type RashMode = 'practice' | 'full';

export interface RashPassage {
  identifier: string;
  title: string;
  kind?: 'informational' | 'literary' | 'ghazal';
  text: string;
}

export interface RashQuestionRow {
  number: number;
  page: number;
  text: string;
  topic: string;
  options: string[];
  subparts?: string[];
  answers: string[][];
  passage?: string;
  fragment?: string;
  explanation?: string;
  rich_content?: string[];
}

export interface RashManifest {
  schema_version: string;
  identifier: string;
  mode: RashMode;
  revision: string;
  source_sha256?: string;
  source_pages?: number;
  attribution: string;
  title: string;
  time_limit_minutes: number;
  editorial_issues?: string[];
  rights_confirmed?: boolean;
  classroom_rights_confirmed?: boolean;
  review_confirmed?: boolean;
  essay_title: string;
  essay_prompt: string;
  passages: RashPassage[];
  questions: RashQuestionRow[];
}

export interface RashValidationReport {
  valid: boolean;
  blocking_errors: string[];
  editorial_issues: string[];
  duplicates: {
    kind: string;
    package_id: number;
    test_id: number;
    identifier: string;
    revision: string;
    exact_manifest_match?: boolean;
  }[];
  manifest_digest: string;
  source_digest: string;
  summary: {
    questions: number;
    objective_fields: number;
    passages: number;
    missing_keys: number;
    editorial_issues_count: number;
    time_limit_minutes: number;
    has_essay: boolean;
  };
}

export interface RashImportRecord {
  id: number;
  actor_email: string;
  source_format: string;
  filename: string;
  mode: RashMode;
  dry_run: boolean;
  status: 'previewed' | 'imported' | 'rolled_back' | 'failed';
  package_id: number | null;
  test_id: number | null;
  summary: Record<string, unknown>;
  issues: string[];
  created_at: string;
  rolled_back_at: string | null;
}

export interface RashRevisionRow {
  package_id: number;
  test_id: number;
  identifier: string;
  mode: RashMode;
  revision: string;
  source_origin: string;
  status: string;
  is_current: boolean;
  published_at: string | null;
  superseded_at: string | null;
  attempts_count: number;
  editorial_issues_count: number;
}

export interface RashTeacherWorkspace {
  my_exams: {
    id: number;
    title: string;
    status: string;
    mode: string | null;
    revision: string | null;
    questions_count: number;
    updated_at: string | null;
  }[];
  assigned_exams: {
    assignment_id: number;
    test_id: number;
    title: string;
    group_id: number | null;
    group_name: string;
    due_date: string | null;
    live_url: string;
    report_url: string | null;
  }[];
  my_groups: {
    id: number;
    name: string;
    subject: string;
    student_count: number;
    telegram_connected: boolean;
  }[];
  counts: {
    my_exams: number;
    assigned_exams: number;
    my_groups: number;
    active_attempts: number;
    completed_attempts: number;
    pending_online_essays: number;
    pending_external_claims: number;
    certificates: number;
  };
  pending_online_essays: {
    submission_id: number;
    attempt_id: number;
    student_name: string;
    test_title: string;
    word_count: number;
    submitted_at: string | null;
    review_url: string;
  }[];
  pending_external_claims: {
    attempt_id: number;
    student_name: string;
    test_title: string;
    claim: string | null;
    has_evidence: boolean;
    revision: number;
    updated_at: string;
  }[];
}

export type LiveState =
  | 'not_started'
  | 'in_progress'
  | 'submitted'
  | 'essay_pending'
  | 'awaiting_score_verification'
  | 'finalized';

export interface LiveClassroomBoard {
  homework_id: number;
  title: string;
  is_rash: boolean;
  rash_mode: string | null;
  total_questions: number | null;
  revision: string;
  server_now: string;
  rash_live_counts: Record<LiveState, number>;
  students: {
    student_id: number;
    student_name?: string;
    name?: string;
    status: string;
    rash_live_state: LiveState;
    answered: number;
    progress_percent: number;
    last_activity_at: string | null;
    remaining_seconds: number | null;
  }[];
}

export interface MistakeItem {
  question_id: number;
  question_number: string | number;
  rash_label: string;
  question_text: string;
  topic: string;
  test_id: number;
  test_title: string;
  attempt_id: number;
  is_unanswered: boolean;
  student_answer: string;
  correct_answer: string;
  explanation: string;
  passage_title: string;
  passage_excerpt: string;
  fragment: string;
  teacher_feedback: string;
  is_bookmarked: boolean;
  is_resolved: boolean;
  resolved_at: string | null;
  note: string;
  date: string | null;
}

export interface MistakeVaultData {
  unresolved_count: number;
  resolved_count: number;
  bookmarked_count: number;
  mastered_count: number;
  weak_topics: { topic: string; error_count: number }[];
  available_exams: { test_id: number; title: string }[];
  mistakes: MistakeItem[];
}

export interface RashCertificateRow {
  id: number;
  certificate_number: string;
  kind: 'grandec_mock';
  is_government_certificate: boolean;
  student_id: number;
  student_name: string;
  test_id: number;
  test_title: string;
  result_id: number;
  score: string | null;
  level: string;
  status: string;
  is_current: boolean;
  issued_at: string | null;
  download_url: string | null;
  verify_url: string;
}

export interface RashReadinessData {
  engineering_readiness: Record<string, unknown>;
  content_readiness: {
    total_active_packages: number;
    released_packages: number;
    packages_with_unresolved_issues: number;
    packages_with_approved_calibration: number;
    packages_with_approved_rubric: number;
    mock_certificates_enabled: boolean;
    packages: {
      package_id: number;
      test_id: number;
      identifier: string;
      title: string;
      mode: RashMode;
      source_origin: string;
      revision: string;
      test_status: string;
      content_validation_passed: boolean;
      unresolved_editorial_issues: string[];
      unresolved_issues_count: number;
      review_confirmed: boolean;
      distribution_confirmed: boolean;
      classroom_distribution_confirmed: boolean;
      is_released: boolean;
      calibration_status: string;
      approved_calibration_version: string | null;
      rubric_status: string;
      rubric_approval_reference: string;
      scoring_policy_version: string;
    }[];
  };
  telegram_readiness: {
    connected_groups: number;
    rash_outbox_by_status: Record<string, number>;
  };
  import_history: {
    id: number;
    filename: string;
    source_format: string;
    mode: string;
    status: string;
    dry_run: boolean;
    issues_count: number;
    created_at: string;
  }[];
}

export interface CalibrationDetail {
  id: number;
  package_id: number;
  version: string;
  dataset_digest: string;
  reference: string;
  mean: string;
  standard_deviation: string;
  eligible_count: number;
  synthetic: boolean;
  warnings_count: number;
  is_approved: boolean;
  approved_at: string | null;
  approved_by: string | null;
  created_at: string;
  scale_kind: string;
  official_national_equivalence: boolean;
}

export interface CalibrationImpactPreview {
  calibration_id: number;
  version: string;
  synthetic: boolean;
  eligible_results: number;
  changed_count: number;
  pending_essay_count: number;
  invalid_scale_count: number;
  before_band_distribution: Record<string, number>;
  after_band_distribution: Record<string, number>;
}

async function multipartPost<T>(url: string, form: FormData): Promise<T> {
  const token = getTokens().access;
  const res = await fetch(url, {
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    body: form,
    credentials: 'include',
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((data as { detail?: string; code?: string }).detail || (data as { code?: string }).code || `HTTP ${res.status}`);
  }
  return data as T;
}

export const RashApi = {
  builderScaffold: (mode: RashMode = 'practice', title = 'Yangi RASH imtihoni') =>
    api<RashManifest>(`/api/v1/rash/builder/scaffold/?mode=${encodeURIComponent(mode)}&title=${encodeURIComponent(title)}`),

  builderSave: (manifest: RashManifest & { create_revision?: boolean; revision_reason?: string }, testId?: number) =>
    api<{ test_id: number; package_id: number; status: string; manifest: RashManifest; validation: RashValidationReport }>(
      testId ? `/api/v1/rash/builder/${testId}/save/` : '/api/v1/rash/builder/save/',
      { method: testId ? 'PUT' : 'POST', body: JSON.stringify(manifest) },
    ),

  builderPublish: (testId: number) =>
    api<{ published: boolean; test_id: number; package_id: number; revision: string }>(
      `/api/v1/rash/builder/${testId}/publish/`,
      { method: 'POST', body: '{}' },
    ),

  builderExport: (testId: number) =>
    api<RashManifest>(`/api/v1/rash/builder/${testId}/export/`),

  listRevisions: (testId: number) =>
    api<{ revisions: RashRevisionRow[] }>(`/api/v1/teacher/studio/tests/${testId}/revisions/`),

  createRevision: (testId: number, reason: string) =>
    api<{ test_id: number; package_id: number; revision: string; revisions: RashRevisionRow[] }>(
      `/api/v1/teacher/studio/tests/${testId}/revisions/`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    ),

  convertLegacyToRash: (testId: number, mode: RashMode, dryRun = true) =>
    api<{ dry_run: boolean; created: boolean; new_test_id?: number; objective_fields: number; issues: string[] }>(
      `/api/v1/teacher/studio/tests/${testId}/convert-to-rash/`,
      { method: 'POST', body: JSON.stringify({ mode, dry_run: dryRun }) },
    ),

  importPreview: (form: FormData) =>
    multipartPost<{
      import_record_id: number;
      source_format: string;
      ocr_required: boolean;
      pages_preview: { page: number; chars: number; excerpt: string }[];
      manifest: RashManifest;
      validation: RashValidationReport;
    }>('/api/v1/rash/imports/preview/', form),

  importCommit: (body: { manifest: RashManifest; mode: RashMode; dry_run?: boolean; filename?: string; source_format?: string; supersede_unreleased?: boolean }) =>
    api<{ dry_run: boolean; created: boolean; reused?: boolean; test_id?: number; package_id?: number; import_record_id: number; validation: RashValidationReport }>(
      '/api/v1/rash/imports/commit/',
      { method: 'POST', body: JSON.stringify(body) },
    ),

  importHistory: () => api<{ results: RashImportRecord[] }>('/api/v1/rash/imports/'),

  importRollback: (recordId: number, reason = '') =>
    api<{ rolled_back: boolean }>(`/api/v1/rash/imports/${recordId}/rollback/`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  teacherWorkspace: () => api<RashTeacherWorkspace>('/api/v1/rash/teacher/workspace/'),

  liveClassroom: (homeworkId: number) =>
    api<LiveClassroomBoard>(`/api/v1/school/teacher/homeworks/${homeworkId}/live/`),

  queueGroupSummary: (assignmentId: number, includeTopics = true, includePending = true) =>
    api<{ queued: boolean }>(`/api/tests/rash/assignments/${assignmentId}/telegram-summary/`, {
      method: 'POST',
      body: JSON.stringify({ include_topics: includeTopics, include_pending: includePending }),
    }),

  certificates: () =>
    api<{ results: RashCertificateRow[]; mock_certificates_enabled: boolean }>('/api/v1/rash/certificates/'),

  mistakeVault: (params?: { subject?: string; topic?: string; test_id?: number | string; status?: string }) => {
    const q = new URLSearchParams();
    if (params?.subject) q.set('subject', params.subject);
    if (params?.topic) q.set('topic', params.topic);
    if (params?.test_id) q.set('test_id', String(params.test_id));
    if (params?.status && params.status !== 'all') q.set('status', params.status);
    const qs = q.toString();
    return api<MistakeVaultData>(`/api/v1/tests/mistake-vault/${qs ? `?${qs}` : ''}`);
  },

  mistakeAction: (questionId: number, patch: { is_bookmarked?: boolean; is_resolved?: boolean; note?: string }) =>
    api<{ question_id: number; is_bookmarked: boolean; is_resolved: boolean; note: string }>(
      `/api/v1/tests/mistake-vault/${questionId}/`,
      { method: 'PATCH', body: JSON.stringify(patch) },
    ),

  retryMistakes: (body: { subject?: string; topic?: string; test_id?: number; bookmarked_only?: boolean }) =>
    api<{ has_mistakes: boolean; attempt_id?: number; total_questions?: number; message?: string }>(
      '/api/v1/tests/mistake-vault/retry/',
      { method: 'POST', body: JSON.stringify(body) },
    ),

  uploadExternalEvidence: (attemptId: number | string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return multipartPost<{ has_evidence: boolean; evidence_url: string | null }>(
      `/api/tests/attempts/${attemptId}/rash-external-essay/evidence/`,
      fd,
    );
  },

  readiness: () => api<RashReadinessData>('/api/v1/panel/rash/readiness/'),

  packageCalibrations: (packageId: number) =>
    api<{
      package_id: number;
      identifier: string;
      mode: RashMode;
      revision: string;
      eligible_learners_count: number;
      readiness_status: string;
      active_calibration_id: number | null;
      rubric_approved: boolean;
      rubric_approval_reference: string;
      calibrations: CalibrationDetail[];
    }>(`/api/v1/panel/rash/packages/${packageId}/calibrations/`),

  exportCohort: (packageId: number) =>
    api<{ eligible_count: number; manifest_sha256: string; observations: unknown[]; privacy_notice: string }>(
      `/api/v1/panel/rash/packages/${packageId}/calibrations/export-cohort/`,
      { method: 'POST', body: '{}' },
    ),

  importCalibration: (packageId: number, payload: Record<string, unknown>) =>
    api<CalibrationDetail>(`/api/v1/panel/rash/packages/${packageId}/calibrations/import/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  calibrationImpact: (calibrationId: number) =>
    api<CalibrationImpactPreview>(`/api/v1/panel/rash/calibrations/${calibrationId}/impact/`),

  approveCalibration: (calibrationId: number, reason: string) =>
    api<CalibrationDetail>(`/api/v1/panel/rash/calibrations/${calibrationId}/approve/`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  recalculatePackage: (packageId: number, reason: string, dryRun = true, calibrationId?: number) =>
    api<CalibrationImpactPreview & { dry_run: boolean; recalculated: number }>(
      `/api/v1/panel/rash/packages/${packageId}/recalculate/`,
      { method: 'POST', body: JSON.stringify({ reason, dry_run: dryRun, calibration_id: calibrationId }) },
    ),

  revokeCertificate: (certNumber: string, reason: string) =>
    api<{ certificate_number: string; status: string }>(
      `/api/v1/panel/rash/certificates/${encodeURIComponent(certNumber)}/revoke/`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    ),
};
