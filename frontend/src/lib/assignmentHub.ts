/**
 * Phase 4D — Assignment Hub 2.0, Telegram Deep Links, Tracking Board & TMA Assigned Helpers.
 *
 * Pure TypeScript helpers shared across AssignDialog, AssignmentTrackingBoard,
 * Groups, TeacherDashboard, PanelRashAdmin, TMA Home/TestsTab, and unit tests.
 */

export const BOT_USERNAME = 'uz_essaygrader_bot';

export type DeepLinkKind = 'test' | 'exam' | 'hw' | 'essay';

export interface TelegramDeepLinks {
  kind: DeepLinkKind;
  id: number;
  startCommand: string;
  botUrl: string;
  tmaUrl: string;
}

/**
 * Format canonical Telegram deep links (`/start test_...`, `exam_...`, `hw_...`, `essay_...`)
 * matching `apps/notifications/bot/handlers.py` and `studio_service.share_links`.
 */
export function formatTelegramDeepLinks(
  kind: DeepLinkKind,
  id: number,
  botUsername = BOT_USERNAME,
): TelegramDeepLinks {
  const safeId = Math.max(1, Math.floor(Number(id) || 0));
  const param = `${kind}_${safeId}`;
  const startAppParam = kind === 'essay' ? `essay_${safeId}` : kind === 'hw' ? `hw_${safeId}` : `test_${safeId}`;
  return {
    kind,
    id: safeId,
    startCommand: `/start ${param}`,
    botUrl: `https://t.me/${botUsername}?start=${encodeURIComponent(param)}`,
    tmaUrl: `https://t.me/${botUsername}?startapp=${encodeURIComponent(startAppParam)}`,
  };
}

export interface AssignmentScheduleInput {
  availableFrom?: string | null;
  dueAt: string;
  maxAttempts: number;
  timeLimitMinutes: number;
  groupIds: number[];
  studentIds: number[];
}

export type AssignmentScheduleErrorCode =
  | 'recipient_required'
  | 'due_required'
  | 'bad_due'
  | 'due_in_past'
  | 'bad_schedule'
  | 'bad_attempts'
  | 'bad_time_limit';

export function validateAssignmentSchedule(
  input: AssignmentScheduleInput,
  nowMs = Date.now(),
): { valid: true } | { valid: false; code: AssignmentScheduleErrorCode } {
  if (input.groupIds.length === 0 && input.studentIds.length === 0) {
    return { valid: false, code: 'recipient_required' };
  }
  if (!input.dueAt || !input.dueAt.trim()) {
    return { valid: false, code: 'due_required' };
  }
  const dueMs = Date.parse(input.dueAt);
  if (!Number.isFinite(dueMs)) {
    return { valid: false, code: 'bad_due' };
  }
  if (dueMs <= nowMs) {
    return { valid: false, code: 'due_in_past' };
  }
  if (input.availableFrom && input.availableFrom.trim()) {
    const startMs = Date.parse(input.availableFrom);
    if (!Number.isFinite(startMs) || startMs >= dueMs) {
      return { valid: false, code: 'bad_schedule' };
    }
  }
  if (!Number.isInteger(input.maxAttempts) || input.maxAttempts < 1 || input.maxAttempts > 20) {
    return { valid: false, code: 'bad_attempts' };
  }
  if (!Number.isInteger(input.timeLimitMinutes) || input.timeLimitMinutes < 0 || input.timeLimitMinutes > 1440) {
    return { valid: false, code: 'bad_time_limit' };
  }
  return { valid: true };
}

export type TrackingFilterStatus = 'all' | 'not_started' | 'in_progress' | 'awaiting_review' | 'completed';

export interface TrackingRowLike {
  student_id: number;
  student_name: string;
  is_current_member: boolean;
  status: string;
  rash_live_state?: string;
  score: number | null;
  answered: number;
  remaining_seconds: number | null;
  last_activity_at: string | null;
  is_late: boolean;
  needs_review?: boolean;
  grading_failed?: boolean;
  attempt_id?: number | null;
  result_id?: number | null;
}

/**
 * Map authoritative backend HomeworkSubmission / rash_live_state into the 4 clean
 * Assignment Hub tracking pills: not_started, in_progress, awaiting_review, completed.
 */
export function classifyLiveStudentStatus(row: Pick<TrackingRowLike, 'status' | 'rash_live_state' | 'needs_review' | 'grading_failed'>): Exclude<TrackingFilterStatus, 'all'> {
  const live = (row.rash_live_state || '').toLowerCase();
  const status = (row.status || '').toLowerCase();

  if (
    row.needs_review ||
    row.grading_failed ||
    status === 'awaiting_review' ||
    status === 'grading_failed' ||
    live === 'essay_pending' ||
    live === 'awaiting_score_verification'
  ) {
    return 'awaiting_review';
  }
  if (status === 'in_progress' || live === 'in_progress') {
    return 'in_progress';
  }
  if (
    status === 'submitted' ||
    status === 'graded' ||
    live === 'submitted' ||
    live === 'finalized'
  ) {
    return 'completed';
  }
  return 'not_started';
}

export function summarizeTrackingBoard(rows: TrackingRowLike[]): {
  total: number;
  not_started: number;
  in_progress: number;
  awaiting_review: number;
  completed: number;
  completionRate: number;
} {
  let not_started = 0;
  let in_progress = 0;
  let awaiting_review = 0;
  let completed = 0;

  for (const r of rows) {
    const bucket = classifyLiveStudentStatus(r);
    if (bucket === 'not_started') not_started += 1;
    else if (bucket === 'in_progress') in_progress += 1;
    else if (bucket === 'awaiting_review') awaiting_review += 1;
    else completed += 1;
  }

  const total = rows.length;
  const doneCount = completed + awaiting_review;
  const completionRate = total > 0 ? Math.round((doneCount / total) * 100) : 0;
  return { total, not_started, in_progress, awaiting_review, completed, completionRate };
}

export function filterTrackingRows<T extends TrackingRowLike>(
  rows: T[],
  filter: TrackingFilterStatus,
  searchQuery = '',
): T[] {
  const q = searchQuery.trim().toLowerCase();
  return rows.filter((row) => {
    if (filter !== 'all' && classifyLiveStudentStatus(row) !== filter) return false;
    if (q && !row.student_name.toLowerCase().includes(q)) return false;
    return true;
  });
}

/**
 * Default Telegram group summary privacy guard:
 * Never send individual scores or per-question mistakes to a public/linked group chat.
 */
export const DEFAULT_GROUP_PRIVACY_GUARD = {
  share_mode: 'aggregate' as const,
  include_individual_grades: false,
  include_mistakes: false,
  allow_all_subjects: true,
};

export interface TmaAssignedItem {
  id: number;
  title: string;
  description?: string;
  content_type: 'test' | 'essay' | 'vocabulary' | 'lesson' | 'custom' | string;
  subject?: string;
  is_english?: boolean;
  test_id?: number | null;
  essay_topic_id?: number | null;
  group_id?: number | null;
  group_name?: string;
  is_individual?: boolean;
  teacher_name?: string;
  start_date?: string | null;
  due_date: string;
  time_limit?: number;
  max_attempts?: number;
  attempts_used?: number;
  can_start?: boolean;
  status: string;
  is_completed?: boolean;
  is_late?: boolean;
  score?: number | null;
  max_score?: number | null;
  percentage?: number | null;
  score_display?: string;
  action_url?: string;
  action_id?: number | null;
  attempt_id?: number | null;
  result_id?: number | null;
}

export type TmaDeadlineStateKind = 'completed' | 'upcoming_window' | 'urgent_hours' | 'days_left' | 'overdue';

export interface TmaDeadlinePresentation {
  kind: TmaDeadlineStateKind;
  tone: 'emerald' | 'amber' | 'danger' | 'indigo' | 'neutral';
  countValue: number | null;
  isEnglishIsolated: boolean;
  showRaschBadge: boolean;
  statusKey: string;
}

export function classifyTmaAssignedItem(
  item: Pick<TmaAssignedItem, 'start_date' | 'due_date' | 'status' | 'is_completed' | 'subject' | 'is_english'>,
  nowMs = Date.now(),
): TmaDeadlinePresentation {
  const subj = (item.subject || '').trim().toLowerCase();
  const isEnglishIsolated = Boolean(item.is_english || subj === 'english');
  const showRaschBadge = !isEnglishIsolated;
  const st = (item.status || 'not_started').toLowerCase();

  const statusKey =
    st === 'graded'
      ? 'assign_status_completed'
      : st === 'submitted'
        ? 'assign_status_completed'
        : st === 'awaiting_review'
          ? 'assign_status_awaiting_review'
          : st === 'in_progress'
            ? 'assign_status_in_progress'
            : st === 'overdue'
              ? 'tma_deadline_overdue'
              : 'assign_status_not_started';

  if (st === 'graded' || st === 'submitted' || st === 'awaiting_review' || item.is_completed) {
    return {
      kind: 'completed',
      tone: st === 'awaiting_review' ? 'amber' : 'emerald',
      countValue: null,
      isEnglishIsolated,
      showRaschBadge,
      statusKey,
    };
  }

  const startMs = item.start_date ? Date.parse(item.start_date) : NaN;
  if (Number.isFinite(startMs) && startMs > nowMs) {
    const hoursUntilOpen = Math.max(1, Math.ceil((startMs - nowMs) / 3_600_000));
    return {
      kind: 'upcoming_window',
      tone: 'indigo',
      countValue: hoursUntilOpen,
      isEnglishIsolated,
      showRaschBadge,
      statusKey,
    };
  }

  const dueMs = Date.parse(item.due_date);
  if (!Number.isFinite(dueMs) || dueMs <= nowMs || st === 'overdue') {
    return {
      kind: 'overdue',
      tone: 'danger',
      countValue: 0,
      isEnglishIsolated,
      showRaschBadge,
      statusKey,
    };
  }

  const diffMs = dueMs - nowMs;
  const hoursLeft = Math.max(1, Math.ceil(diffMs / 3_600_000));
  if (hoursLeft <= 24) {
    return {
      kind: 'urgent_hours',
      tone: 'amber',
      countValue: hoursLeft,
      isEnglishIsolated,
      showRaschBadge,
      statusKey,
    };
  }

  const daysLeft = Math.max(1, Math.ceil(diffMs / 86_400_000));
  return {
    kind: 'days_left',
    tone: 'neutral',
    countValue: daysLeft,
    isEnglishIsolated,
    showRaschBadge,
    statusKey,
  };
}

export function filterAndSortTmaAssignments(
  items: TmaAssignedItem[],
  subjectFilter: 'all' | 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english',
  nowMs = Date.now(),
): TmaAssignedItem[] {
  const filtered = items.filter((item) => {
    if (subjectFilter === 'all') return true;
    const isEn = Boolean(item.is_english || (item.subject || '').toLowerCase() === 'english');
    if (subjectFilter === 'english') return isEn;
    if (isEn) return false;
    return (item.subject || 'uzbek').toLowerCase() === subjectFilter;
  });

  // Actionable pending items first (sorted by earliest due date), then completed items
  return [...filtered].sort((a, b) => {
    const aPres = classifyTmaAssignedItem(a, nowMs);
    const bPres = classifyTmaAssignedItem(b, nowMs);
    const aDone = aPres.kind === 'completed' ? 1 : 0;
    const bDone = bPres.kind === 'completed' ? 1 : 0;
    if (aDone !== bDone) return aDone - bDone;
    return Date.parse(a.due_date) - Date.parse(b.due_date);
  });
}
