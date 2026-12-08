/**
 * Shared governance, validation, confirmation, protection-badge, and
 * Calibration Governance 2.0 helpers for Superadmin /panel workflows.
 *
 * Pure TypeScript (zero DOM/React imports) so unit tests run directly under node --test.
 */

export type DependencyMode = 'default' | 'detach' | 'reassign' | 'cascade';

export interface ReauthMeta {
  recent_auth_verified?: boolean;
  recent_auth?: boolean;
  reauth_required?: boolean;
  requires_password?: boolean;
}

export interface DestructiveValidationInput {
  reason: string;
  confirmation: string;
  expectedPhrase: string;
  password: string;
  passwordRequired: boolean;
  dependencyMode?: DependencyMode;
  reassignToId?: number | null;
  tokenExpired?: boolean;
}

export interface DestructiveValidationResult {
  valid: boolean;
  reasonValid: boolean;
  phraseValid: boolean;
  passwordValid: boolean;
  reassignValid: boolean;
  tokenValid: boolean;
}

export const REVIEW_TOKEN_TTL_SECONDS = 900;

export function requiresPasswordReauth(meta?: ReauthMeta | null): boolean {
  if (!meta) return true;
  if (meta.recent_auth_verified === true || meta.recent_auth === true) return false;
  if (meta.reauth_required === false || meta.requires_password === false) return false;
  return true;
}

export function validateDestructiveConfirmation(
  input: DestructiveValidationInput,
): DestructiveValidationResult {
  const trimmedReason = input.reason.trim();
  const reasonValid = trimmedReason.length >= 10 && trimmedReason.length <= 500;
  const phraseValid = Boolean(input.expectedPhrase) && input.confirmation === input.expectedPhrase;
  const passwordValid = !input.passwordRequired || input.password.length > 0;
  const reassignValid =
    input.dependencyMode !== 'reassign' ||
    (typeof input.reassignToId === 'number' && Number.isInteger(input.reassignToId) && input.reassignToId > 0);
  const tokenValid = !input.tokenExpired;
  return {
    valid: reasonValid && phraseValid && passwordValid && reassignValid && tokenValid,
    reasonValid,
    phraseValid,
    passwordValid,
    reassignValid,
    tokenValid,
  };
}

export function computeTokenRemainingSeconds(
  issuedAtMs: number,
  nowMs: number,
  ttlSeconds = REVIEW_TOKEN_TTL_SECONDS,
): number {
  if (!Number.isFinite(issuedAtMs) || !Number.isFinite(nowMs)) return 0;
  const elapsed = Math.max(0, Math.floor((nowMs - issuedAtMs) / 1000));
  return Math.max(0, ttlSeconds - elapsed);
}

export function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function isReviewTokenStaleError(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false;
  const e = err as { status?: number; code?: string; payload?: { code?: string }; message?: string };
  const code = e.code || e.payload?.code || '';
  if (code === 'review_changed' || code === 'impact_preview_required' || code === 'stale_impact_preview') {
    return true;
  }
  const msg = (e.message || '').toLowerCase();
  return e.status === 409 && (msg.includes('review') || msg.includes('preview') || msg.includes('expired'));
}

export interface DependencyEntryLike {
  category: string;
  model?: string;
  name?: string;
  count: number;
  detail?: string;
}

export interface ImpactBreakdown {
  removedCount: number;
  detachedCount: number;
  reassignedCount: number;
  blockedCount: number;
  affectedTotal: number;
}

export function summarizeImpactBreakdown(plan: {
  dependencies?: DependencyEntryLike[];
  blockers?: DependencyEntryLike[];
  impact_summary?: {
    affected_total?: number;
    removed_count?: number;
    detached_count?: number;
    reassigned_count?: number;
    selected_count?: number;
    blocked_count?: number;
  };
}): ImpactBreakdown {
  if (plan.impact_summary) {
    const s = plan.impact_summary;
    const removedCount = (s.removed_count ?? 0) + (s.selected_count ?? 0);
    const detachedCount = s.detached_count ?? 0;
    const reassignedCount = s.reassigned_count ?? 0;
    const blockedCount = s.blocked_count ?? 0;
    return {
      removedCount,
      detachedCount,
      reassignedCount,
      blockedCount,
      affectedTotal: s.affected_total ?? 1 + removedCount + detachedCount + reassignedCount,
    };
  }
  const deps = plan.dependencies ?? [];
  const blockers = plan.blockers ?? [];
  let removedCount = 0;
  let detachedCount = 0;
  let reassignedCount = 0;
  for (const d of deps) {
    if (d.category === 'removed' || d.category === 'selected') removedCount += d.count;
    else if (d.category === 'detached') detachedCount += d.count;
    else if (d.category === 'reassigned') reassignedCount += d.count;
  }
  const blockedCount = blockers.reduce((sum, b) => sum + (b.count || 0), 0);
  return {
    removedCount,
    detachedCount,
    reassignedCount,
    blockedCount,
    affectedTotal: 1 + removedCount + detachedCount + reassignedCount,
  };
}

export function hasActiveExamBlocker(
  blockers?: Array<{ name?: string; code?: string; category?: string; detail?: string }> | null,
): boolean {
  if (!blockers || blockers.length === 0) return false;
  return blockers.some((b) => {
    const key = `${b.name || ''} ${b.code || ''}`.toLowerCase();
    return (
      key.includes('active_attempts') ||
      key.includes('active_exam_essay') ||
      key.includes('in_progress')
    );
  });
}

export type ProtectionBadgeKind =
  | 'last_superadmin'
  | 'self_protected'
  | 'system_account'
  | 'retained_audit_actor'
  | 'financial'
  | 'audit'
  | 'active_attempts'
  | 'shared_active_media'
  | 'approved_calibration';

export interface ProtectionBadge {
  kind: ProtectionBadgeKind;
  tone: 'warning' | 'danger' | 'info' | 'violet';
  labelKey: string;
  fallbackLabel: string;
}

export function classifyUserProtectionBadges(
  user: {
    id: number;
    is_superuser?: boolean;
    is_active?: boolean;
    is_system_account?: boolean;
    role?: string;
    anonymized_at?: string | null;
  },
  actorId?: number | null,
  activeSuperadminCount?: number,
): ProtectionBadge[] {
  const badges: ProtectionBadge[] = [];
  if (user.is_system_account) {
    badges.push({
      kind: 'system_account',
      tone: 'violet',
      labelKey: 'panel_prot_system_account',
      fallbackLabel: 'Service Account',
    });
  }
  if (actorId && user.id === actorId) {
    badges.push({
      kind: 'self_protected',
      tone: 'info',
      labelKey: 'panel_prot_self',
      fallbackLabel: 'Current Admin',
    });
  }
  if (user.is_superuser && user.is_active && (activeSuperadminCount === undefined || activeSuperadminCount <= 1)) {
    badges.push({
      kind: 'last_superadmin',
      tone: 'warning',
      labelKey: 'panel_prot_last_superadmin',
      fallbackLabel: 'Protected Superadmin',
    });
  }
  return badges;
}

export function classifyPlanProtectionBadges(plan: {
  blockers?: Array<{ category?: string; name?: string; code?: string }>;
  retention?: string[];
  code?: string;
}): ProtectionBadge[] {
  const seen = new Set<ProtectionBadgeKind>();
  const out: ProtectionBadge[] = [];
  const push = (badge: ProtectionBadge) => {
    if (!seen.has(badge.kind)) {
      seen.add(badge.kind);
      out.push(badge);
    }
  };

  const categories = new Set<string>([
    ...(plan.retention ?? []),
    ...(plan.blockers ?? []).map((b) => b.category || ''),
  ]);
  const codes = new Set<string>([
    plan.code || '',
    ...(plan.blockers ?? []).map((b) => b.name || b.code || ''),
  ]);

  if (categories.has('financial')) {
    push({
      kind: 'financial',
      tone: 'warning',
      labelKey: 'panel_prot_financial',
      fallbackLabel: 'Financial Records Retained',
    });
  }
  if (categories.has('audit') || codes.has('retained_audit_actor')) {
    push({
      kind: 'audit',
      tone: 'info',
      labelKey: 'panel_prot_audit',
      fallbackLabel: 'Immutable Audit Trail',
    });
  }
  if (codes.has('last_superadmin')) {
    push({
      kind: 'last_superadmin',
      tone: 'warning',
      labelKey: 'panel_prot_last_superadmin',
      fallbackLabel: 'Last Active Superadmin',
    });
  }
  if (codes.has('system_account')) {
    push({
      kind: 'system_account',
      tone: 'violet',
      labelKey: 'panel_prot_system_account',
      fallbackLabel: 'System Account Protected',
    });
  }
  if (hasActiveExamBlocker(plan.blockers)) {
    push({
      kind: 'active_attempts',
      tone: 'danger',
      labelKey: 'panel_prot_active_attempts',
      fallbackLabel: 'Active IN_PROGRESS Exam',
    });
  }
  if (codes.has('approved_calibration')) {
    push({
      kind: 'approved_calibration',
      tone: 'info',
      labelKey: 'panel_prot_approved_cal',
      fallbackLabel: 'Immutable Approved Calibration',
    });
  }
  return out;
}

/* ── Calibration Governance 2.0 Helpers ────────────────────────────────────── */

export const RASH_CALIBRATION_SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law'] as const;
export type RashCalibrationSubject = (typeof RASH_CALIBRATION_SUBJECTS)[number];

export function isRaschEligibleSubject(
  subject?: string | null,
  isEnglish?: boolean | null,
  examType?: string | null,
): boolean {
  if (isEnglish === true) return false;
  const s = (subject || '').trim().toLowerCase();
  const et = (examType || '').trim().toLowerCase();
  if (s === 'english' || et.includes('ielts') || et.includes('cefr') || et.includes('multilevel')) {
    return false;
  }
  return (RASH_CALIBRATION_SUBJECTS as readonly string[]).includes(s);
}

export type CohortReadinessTier = 'english_excluded' | 'insufficient' | 'moderate' | 'ready';

export function assessCohortReadiness(
  eligibleCount: number,
  isEnglish = false,
): { tier: CohortReadinessTier; minRecommended: number } {
  if (isEnglish) return { tier: 'english_excluded', minRecommended: 0 };
  if (eligibleCount < 30) return { tier: 'insufficient', minRecommended: 100 };
  if (eligibleCount < 100) return { tier: 'moderate', minRecommended: 100 };
  return { tier: 'ready', minRecommended: 100 };
}

export interface ItemDiagnosticRow {
  label: string;
  difficulty: string;
  observed: number;
  correct: number;
  accuracy: number;
  infit: number;
  outfit: number;
  se: number;
  flag: 'ok' | 'misfit' | 'extreme' | 'high_se' | 'no_variance';
}

export function extractItemDiagnosticsRows(
  diagnostics?: Record<string, unknown> | null,
  difficulties?: Record<string, unknown> | null,
): ItemDiagnosticRow[] {
  if (!diagnostics || typeof diagnostics !== 'object') return [];
  const rawItems = diagnostics.items as Record<string, Record<string, unknown>> | undefined;
  if (!rawItems || typeof rawItems !== 'object') return [];
  const labels = Object.keys(rawItems).sort((a, b) => {
    const na = Number.parseInt(a.replace(/\D+/g, ''), 10);
    const nb = Number.parseInt(b.replace(/\D+/g, ''), 10);
    if (!Number.isNaN(na) && !Number.isNaN(nb) && na !== nb) return na - nb;
    return a.localeCompare(b);
  });

  return labels.map((label) => {
    const entry = rawItems[label] || {};
    const observed = Number(entry.observed ?? 0);
    const correct = Number(entry.correct ?? 0);
    const accuracy = Number(entry.observed_accuracy ?? (observed > 0 ? correct / observed : 0));
    const infit = Number(entry.infit ?? 1);
    const outfit = Number(entry.outfit ?? 1);
    const se = Number(entry.conditional_standard_error ?? 0);
    const diffVal = difficulties?.[label];
    const difficulty = Array.isArray(diffVal)
      ? diffVal.map((v) => Number(v).toFixed(2)).join(' / ')
      : diffVal !== undefined && diffVal !== null
        ? Number(diffVal).toFixed(3)
        : '—';

    let flag: ItemDiagnosticRow['flag'] = 'ok';
    if (observed === 0 || correct === 0 || correct === observed) flag = 'no_variance';
    else if (infit < 0.5 || infit > 1.5 || outfit < 0.5 || outfit > 1.5) flag = 'misfit';
    else if (accuracy < 0.05 || accuracy > 0.95) flag = 'extreme';
    else if (se > 0.5) flag = 'high_se';

    return { label, difficulty, observed, correct, accuracy, infit, outfit, se, flag };
  });
}

export function classifyCalibrationRecalcError(err: unknown): {
  requiresPreviewRefresh: boolean;
  code: string;
} {
  if (!err || typeof err !== 'object') return { requiresPreviewRefresh: false, code: '' };
  const e = err as { code?: string; payload?: { code?: string }; status?: number; message?: string };
  const code = e.code || e.payload?.code || '';
  const requiresPreviewRefresh =
    code === 'impact_preview_required' ||
    code === 'stale_impact_preview' ||
    (e.status === 409 && (e.message || '').toLowerCase().includes('impact preview'));
  return { requiresPreviewRefresh, code };
}
