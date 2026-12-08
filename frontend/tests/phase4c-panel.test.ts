import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  RASH_CALIBRATION_SUBJECTS,
  REVIEW_TOKEN_TTL_SECONDS,
  assessCohortReadiness,
  classifyCalibrationRecalcError,
  classifyPlanProtectionBadges,
  classifyUserProtectionBadges,
  computeTokenRemainingSeconds,
  extractItemDiagnosticsRows,
  formatCountdown,
  hasActiveExamBlocker,
  isRaschEligibleSubject,
  isReviewTokenStaleError,
  requiresPasswordReauth,
  summarizeImpactBreakdown,
  validateDestructiveConfirmation,
} from '../src/lib/panelGovernance.ts';

describe('Phase 4C-2 Panel Modal Confirmation & Re-auth Validation', () => {
  it('keeps destructive confirmation invalid until reason, phrase, and conditional password are valid', () => {
    const base = {
      reason: 'Short',
      confirmation: 'DELETE tests 42',
      expectedPhrase: 'DELETE tests 42',
      password: 'secret-password',
      passwordRequired: true,
    };

    // Too short reason (< 10 chars)
    const rShort = validateDestructiveConfirmation(base);
    assert.equal(rShort.valid, false);
    assert.equal(rShort.reasonValid, false);

    // Mismatched confirmation phrase
    const rPhrase = validateDestructiveConfirmation({
      ...base,
      reason: 'Duplicate test created during onboarding rehearsal',
      confirmation: 'DELETE tests 41',
    });
    assert.equal(rPhrase.valid, false);
    assert.equal(rPhrase.phraseValid, false);

    // Missing password when passwordRequired=true
    const rNoPw = validateDestructiveConfirmation({
      ...base,
      reason: 'Duplicate test created during onboarding rehearsal',
      password: '',
      passwordRequired: true,
    });
    assert.equal(rNoPw.valid, false);
    assert.equal(rNoPw.passwordValid, false);

    // Recent-auth verified skips password requirement cleanly
    assert.equal(requiresPasswordReauth({ recent_auth_verified: true }), false);
    assert.equal(requiresPasswordReauth({ reauth_required: false }), false);
    assert.equal(requiresPasswordReauth({ requires_password: false }), false);
    assert.equal(requiresPasswordReauth(undefined), true);

    const rRecentAuth = validateDestructiveConfirmation({
      ...base,
      reason: 'Duplicate test created during onboarding rehearsal',
      password: '',
      passwordRequired: false,
    });
    assert.equal(rRecentAuth.valid, true);
  });

  it('enforces reassign target selection and blocks expired review_token', () => {
    const missingTarget = validateDestructiveConfirmation({
      reason: 'Consolidating duplicate branch into main campus',
      confirmation: 'DELETE branches 9',
      expectedPhrase: 'DELETE branches 9',
      password: 'pw',
      passwordRequired: true,
      dependencyMode: 'reassign',
      reassignToId: null,
    });
    assert.equal(missingTarget.valid, false);
    assert.equal(missingTarget.reassignValid, false);

    const withTargetExpired = validateDestructiveConfirmation({
      reason: 'Consolidating duplicate branch into main campus',
      confirmation: 'DELETE branches 9',
      expectedPhrase: 'DELETE branches 9',
      password: 'pw',
      passwordRequired: true,
      dependencyMode: 'reassign',
      reassignToId: 12,
      tokenExpired: true,
    });
    assert.equal(withTargetExpired.valid, false);
    assert.equal(withTargetExpired.tokenValid, false);

    const validReassign = validateDestructiveConfirmation({
      reason: 'Consolidating duplicate branch into main campus',
      confirmation: 'DELETE branches 9',
      expectedPhrase: 'DELETE branches 9',
      password: 'pw',
      passwordRequired: true,
      dependencyMode: 'reassign',
      reassignToId: 12,
      tokenExpired: false,
    });
    assert.equal(validReassign.valid, true);
  });
});

describe('Phase 4C-2 Impact Preview Token TTL, Breakdown, Active Exam Guard & Protected Badges', () => {
  it('tracks signed review_token TTL countdown and classifies 409 stale review errors', () => {
    const issued = 1_700_000_000_000;
    assert.equal(computeTokenRemainingSeconds(issued, issued + 65_000, REVIEW_TOKEN_TTL_SECONDS), 835);
    assert.equal(formatCountdown(835), '13:55');
    assert.equal(computeTokenRemainingSeconds(issued, issued + 950_000, REVIEW_TOKEN_TTL_SECONDS), 0);

    assert.equal(isReviewTokenStaleError({ status: 409, code: 'review_changed' }), true);
    assert.equal(isReviewTokenStaleError({ status: 409, code: 'stale_impact_preview' }), true);
    assert.equal(isReviewTokenStaleError({ status: 400, code: 'invalid_mode' }), false);
  });

  it('summarizes removed, detached, reassigned, and blocked counts accurately', () => {
    const summary = summarizeImpactBreakdown({
      impact_summary: {
        affected_total: 14,
        removed_count: 5,
        detached_count: 3,
        reassigned_count: 4,
        selected_count: 1,
        blocked_count: 1,
        by_model: {},
      },
    });
    assert.deepEqual(summary, {
      removedCount: 6,
      detachedCount: 3,
      reassignedCount: 4,
      blockedCount: 1,
      affectedTotal: 14,
    });

    const fallback = summarizeImpactBreakdown({
      dependencies: [
        { category: 'removed', count: 3 },
        { category: 'detached', count: 2 },
        { category: 'reassigned', count: 5 },
      ],
      blockers: [{ category: 'guard', count: 1 }],
    });
    assert.deepEqual(fallback, {
      removedCount: 3,
      detachedCount: 2,
      reassignedCount: 5,
      blockedCount: 1,
      affectedTotal: 11,
    });
  });

  it('detects active IN_PROGRESS exam blockers and protected record badges', () => {
    assert.equal(hasActiveExamBlocker([{ category: 'guard', name: 'active_attempts' }]), true);
    assert.equal(hasActiveExamBlocker([{ category: 'guard', code: 'active_exam_essay' }]), true);
    assert.equal(hasActiveExamBlocker([{ category: 'guard', name: 'center_groups' }]), false);

    const userBadges = classifyUserProtectionBadges(
      { id: 1, is_superuser: true, is_active: true, is_system_account: true },
      1,
      1,
    );
    assert.deepEqual(
      userBadges.map((b) => b.kind),
      ['system_account', 'self_protected', 'last_superadmin'],
    );

    const planBadges = classifyPlanProtectionBadges({
      retention: ['financial', 'audit'],
      code: 'approved_calibration',
      blockers: [
        { category: 'guard', name: 'last_superadmin' },
        { category: 'guard', name: 'active_attempts' },
      ],
    });
    assert.deepEqual(
      planBadges.map((b) => b.kind),
      ['financial', 'audit', 'last_superadmin', 'active_attempts', 'approved_calibration'],
    );
  });
});

describe('Phase 4C-2 Calibration Governance 2.0 & English Non-Rasch Isolation', () => {
  it('enforces Rasch eligibility strictly for uzbek/chemistry/biology/law and excludes English', () => {
    assert.deepEqual([...RASH_CALIBRATION_SUBJECTS], ['uzbek', 'chemistry', 'biology', 'law']);
    for (const subj of RASH_CALIBRATION_SUBJECTS) {
      assert.equal(isRaschEligibleSubject(subj, false, 'rash'), true);
    }
    assert.equal(isRaschEligibleSubject('english', false, 'rash'), false);
    assert.equal(isRaschEligibleSubject('uzbek', true, 'rash'), false);
    assert.equal(isRaschEligibleSubject('uzbek', false, 'ielts_mock'), false);
    assert.equal(isRaschEligibleSubject('uzbek', false, 'cefr_multilevel'), false);
  });

  it('classifies cohort readiness, item diagnostics flags, and 409 recalculation impact errors', () => {
    assert.equal(assessCohortReadiness(10, false).tier, 'insufficient');
    assert.equal(assessCohortReadiness(45, false).tier, 'moderate');
    assert.equal(assessCohortReadiness(120, false).tier, 'ready');
    assert.equal(assessCohortReadiness(500, true).tier, 'english_excluded');

    const rows = extractItemDiagnosticsRows(
      {
        items: {
          '10': { observed: 100, correct: 52, observed_accuracy: 0.52, infit: 1.02, outfit: 0.98, conditional_standard_error: 0.21 },
          '2': { observed: 100, correct: 100, observed_accuracy: 1.0, infit: 1.0, outfit: 1.0, conditional_standard_error: 1.8 },
          '3': { observed: 100, correct: 40, observed_accuracy: 0.4, infit: 1.75, outfit: 1.82, conditional_standard_error: 0.25 },
        },
      },
      { '2': '-3.5', '3': '0.45', '10': '-0.1' },
    );
    assert.deepEqual(
      rows.map((r) => [r.label, r.flag]),
      [
        ['2', 'no_variance'],
        ['3', 'misfit'],
        ['10', 'ok'],
      ],
    );

    assert.equal(
      classifyCalibrationRecalcError({ status: 409, code: 'impact_preview_required' }).requiresPreviewRefresh,
      true,
    );
    assert.equal(
      classifyCalibrationRecalcError({ status: 409, code: 'stale_impact_preview' }).requiresPreviewRefresh,
      true,
    );
    assert.equal(
      classifyCalibrationRecalcError({ status: 400, code: 'recalculation_failed' }).requiresPreviewRefresh,
      false,
    );
  });
});

describe('Phase 4C-2 Translations Parity & Panel Key Coverage', () => {
  it('ensures symmetric UZ/RU/EN plain-string keys and zero missing panel translation keys', () => {
    const trPath = path.resolve(process.cwd(), 'src/i18n/translations.json');
    const tr = JSON.parse(fs.readFileSync(trPath, 'utf8')) as Record<string, Record<string, unknown>>;

    for (const lang of ['uz', 'ru', 'en']) {
      for (const [k, v] of Object.entries(tr[lang])) {
        assert.equal(typeof v, 'string', `${lang}.${k} must be a plain string`);
        assert.notEqual((v as string).trim(), '', `${lang}.${k} must not be empty`);
      }
    }

    const uzKeys = Object.keys(tr.uz).sort();
    assert.deepEqual(Object.keys(tr.ru).sort(), uzKeys);
    assert.deepEqual(Object.keys(tr.en).sort(), uzKeys);

    const panelFiles = [
      'src/components/panel/ImpactPreviewDeleteModal.tsx',
      'src/components/panel/PanelConfirmationSection.tsx',
      'src/pages/PanelDashboard.tsx',
      'src/pages/PanelUsers.tsx',
      'src/pages/PanelResources.tsx',
      'src/pages/PanelTests.tsx',
      'src/pages/PanelTestAttempts.tsx',
      'src/pages/PanelRashAdmin.tsx',
      'src/pages/PermanentDeletionReview.tsx',
      'src/pages/TestManagementReview.tsx',
      'src/pages/AccountRetentionDialog.tsx',
      'src/pages/KeyCorrection.tsx',
    ];
    const re = /\bt\(\s*'([a-zA-Z0-9_]+)'/g;
    for (const rel of panelFiles) {
      const src = fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8');
      let m: RegExpExecArray | null;
      while ((m = re.exec(src)) !== null) {
        assert.ok(tr.uz[m[1]] && tr.ru[m[1]] && tr.en[m[1]], `Missing translation key ${m[1]} referenced in ${rel}`);
      }
    }
  });
});
