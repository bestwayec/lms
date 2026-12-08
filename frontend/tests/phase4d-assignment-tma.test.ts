import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  DEFAULT_GROUP_PRIVACY_GUARD,
  classifyLiveStudentStatus,
  classifyTmaAssignedItem,
  filterAndSortTmaAssignments,
  filterTrackingRows,
  formatTelegramDeepLinks,
  summarizeTrackingBoard,
  validateAssignmentSchedule,
  type TmaAssignedItem,
  type TrackingRowLike,
} from '../src/lib/assignmentHub.ts';
import {
  classifyReliabilityError,
  computeServerRemainingSeconds,
  resolveCbtSubjectMeta,
} from '../src/lib/cbtReliability.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const translationsPath = path.resolve(__dirname, '../src/i18n/translations.json');
const translations = JSON.parse(fs.readFileSync(translationsPath, 'utf-8')) as Record<
  'uz' | 'ru' | 'en',
  Record<string, unknown>
>;

describe('Phase 4D — Assignment Hub 2.0, Deep Links & Live Tracking', () => {
  it('validates assignment scheduling, targets, attempts, and time limits cleanly', () => {
    const now = Date.UTC(2026, 11, 8, 10, 0, 0);
    const futureDue = new Date(now + 48 * 3_600_000).toISOString();
    const validStart = new Date(now + 2 * 3_600_000).toISOString();
    const pastDue = new Date(now - 3_600_000).toISOString();
    const lateStart = new Date(now + 72 * 3_600_000).toISOString();

    assert.deepEqual(
      validateAssignmentSchedule(
        { availableFrom: validStart, dueAt: futureDue, maxAttempts: 2, timeLimitMinutes: 90, groupIds: [1], studentIds: [] },
        now,
      ),
      { valid: true },
    );

    assert.deepEqual(
      validateAssignmentSchedule(
        { dueAt: futureDue, maxAttempts: 1, timeLimitMinutes: 0, groupIds: [], studentIds: [] },
        now,
      ),
      { valid: false, code: 'recipient_required' },
    );

    assert.deepEqual(
      validateAssignmentSchedule(
        { dueAt: pastDue, maxAttempts: 1, timeLimitMinutes: 30, groupIds: [1], studentIds: [] },
        now,
      ),
      { valid: false, code: 'due_in_past' },
    );

    assert.deepEqual(
      validateAssignmentSchedule(
        { availableFrom: lateStart, dueAt: futureDue, maxAttempts: 1, timeLimitMinutes: 30, groupIds: [1], studentIds: [] },
        now,
      ),
      { valid: false, code: 'bad_schedule' },
    );

    assert.deepEqual(
      validateAssignmentSchedule(
        { dueAt: futureDue, maxAttempts: 25, timeLimitMinutes: 30, groupIds: [], studentIds: [5] },
        now,
      ),
      { valid: false, code: 'bad_attempts' },
    );

    assert.deepEqual(
      validateAssignmentSchedule(
        { dueAt: futureDue, maxAttempts: 1, timeLimitMinutes: 2000, groupIds: [1], studentIds: [] },
        now,
      ),
      { valid: false, code: 'bad_time_limit' },
    );
  });

  it('formats canonical Telegram deep links for test_, exam_, hw_, and essay_', () => {
    const testLinks = formatTelegramDeepLinks('test', 42);
    assert.equal(testLinks.startCommand, '/start test_42');
    assert.equal(testLinks.botUrl, 'https://t.me/uz_essaygrader_bot?start=test_42');
    assert.equal(testLinks.tmaUrl, 'https://t.me/uz_essaygrader_bot?startapp=test_42');

    const examLinks = formatTelegramDeepLinks('exam', 99);
    assert.equal(examLinks.startCommand, '/start exam_99');
    assert.equal(examLinks.botUrl, 'https://t.me/uz_essaygrader_bot?start=exam_99');
    assert.equal(examLinks.tmaUrl, 'https://t.me/uz_essaygrader_bot?startapp=test_99');

    const hwLinks = formatTelegramDeepLinks('hw', 7);
    assert.equal(hwLinks.startCommand, '/start hw_7');
    assert.equal(hwLinks.botUrl, 'https://t.me/uz_essaygrader_bot?start=hw_7');
    assert.equal(hwLinks.tmaUrl, 'https://t.me/uz_essaygrader_bot?startapp=hw_7');

    const essayLinks = formatTelegramDeepLinks('essay', 15);
    assert.equal(essayLinks.startCommand, '/start essay_15');
    assert.equal(essayLinks.botUrl, 'https://t.me/uz_essaygrader_bot?start=essay_15');
    assert.equal(essayLinks.tmaUrl, 'https://t.me/uz_essaygrader_bot?startapp=essay_15');
  });

  it('classifies live tracking board statuses, summarizes progress, and filters cleanly', () => {
    const rows: TrackingRowLike[] = [
      { student_id: 1, student_name: 'Ali Karimov', is_current_member: true, status: 'not_started', answered: 0, remaining_seconds: null, last_activity_at: null, is_late: false },
      { student_id: 2, student_name: 'Bobur Toshov', is_current_member: true, status: 'in_progress', answered: 12, remaining_seconds: 1200, last_activity_at: null, is_late: false },
      { student_id: 3, student_name: 'Dilnoza Saidova', is_current_member: true, status: 'submitted', rash_live_state: 'essay_pending', needs_review: true, answered: 35, remaining_seconds: null, last_activity_at: null, is_late: false },
      { student_id: 4, student_name: 'Zarina Aliyeva', is_current_member: true, status: 'graded', rash_live_state: 'finalized', score: 92, answered: 35, remaining_seconds: null, last_activity_at: null, is_late: false, result_id: 88 },
    ];

    assert.equal(classifyLiveStudentStatus(rows[0]), 'not_started');
    assert.equal(classifyLiveStudentStatus(rows[1]), 'in_progress');
    assert.equal(classifyLiveStudentStatus(rows[2]), 'awaiting_review');
    assert.equal(classifyLiveStudentStatus(rows[3]), 'completed');

    const summary = summarizeTrackingBoard(rows);
    assert.deepEqual(summary, {
      total: 4,
      not_started: 1,
      in_progress: 1,
      awaiting_review: 1,
      completed: 1,
      completionRate: 50,
    });

    assert.equal(filterTrackingRows(rows, 'awaiting_review').length, 1);
    assert.equal(filterTrackingRows(rows, 'all', 'bobur').length, 1);
    assert.equal(filterTrackingRows(rows, 'completed', 'zarina')[0].result_id, 88);
  });

  it('enforces default Telegram group privacy guard payload defaults', () => {
    assert.equal(DEFAULT_GROUP_PRIVACY_GUARD.share_mode, 'aggregate');
    assert.equal(DEFAULT_GROUP_PRIVACY_GUARD.include_individual_grades, false);
    assert.equal(DEFAULT_GROUP_PRIVACY_GUARD.include_mistakes, false);
  });
});

describe('Phase 4D — TMA 2.0 Tayinlanganlar, English Isolation & Web<->TMA Reliability', () => {
  it('classifies TMA assigned deadlines, sorts pending first, and isolates English from Rasch', () => {
    const now = Date.UTC(2026, 11, 8, 12, 0, 0);
    const items: TmaAssignedItem[] = [
      {
        id: 1,
        title: 'Kimyo Nazorat #1',
        content_type: 'test',
        subject: 'chemistry',
        is_english: false,
        test_id: 10,
        due_date: new Date(now + 48 * 3_600_000).toISOString(),
        status: 'graded',
        is_completed: true,
      },
      {
        id: 2,
        title: 'IELTS Reading Mock',
        content_type: 'test',
        subject: 'english',
        is_english: true,
        test_id: 11,
        due_date: new Date(now + 6 * 3_600_000).toISOString(),
        status: 'not_started',
        can_start: true,
      },
      {
        id: 3,
        title: 'Ona tili Esse',
        content_type: 'essay',
        subject: 'uzbek',
        is_english: false,
        essay_topic_id: 20,
        due_date: new Date(now - 2 * 3_600_000).toISOString(),
        status: 'overdue',
      },
      {
        id: 4,
        title: 'Biologiya Ochiladigan Sinov',
        content_type: 'test',
        subject: 'biology',
        is_english: false,
        test_id: 12,
        start_date: new Date(now + 4 * 3_600_000).toISOString(),
        due_date: new Date(now + 72 * 3_600_000).toISOString(),
        status: 'not_started',
      },
    ];

    const sorted = filterAndSortTmaAssignments(items, 'all', now);
    // Pending/overdue items come before completed item (id=1), sorted by due_date
    assert.deepEqual(sorted.map((x) => x.id), [3, 2, 4, 1]);

    const enMeta = classifyTmaAssignedItem(items[1], now);
    assert.equal(enMeta.kind, 'urgent_hours');
    assert.equal(enMeta.countValue, 6);
    assert.equal(enMeta.isEnglishIsolated, true);
    assert.equal(enMeta.showRaschBadge, false);

    const chemMeta = classifyTmaAssignedItem(items[0], now);
    assert.equal(chemMeta.kind, 'completed');
    assert.equal(chemMeta.isEnglishIsolated, false);
    assert.equal(chemMeta.showRaschBadge, true);

    const bioMeta = classifyTmaAssignedItem(items[3], now);
    assert.equal(bioMeta.kind, 'upcoming_window');
    assert.equal(bioMeta.countValue, 4);

    const uzOverdueMeta = classifyTmaAssignedItem(items[2], now);
    assert.equal(uzOverdueMeta.kind, 'overdue');

    const englishOnly = filterAndSortTmaAssignments(items, 'english', now);
    assert.deepEqual(englishOnly.map((x) => x.id), [2]);
  });

  it('handles Web<->TMA 409 SESSION_TAKEN_OVER, 408 ATTEMPT_EXPIRED, and English CBT isolation', () => {
    const takeoverErr = classifyReliabilityError(
      { status: 409, code: 'SESSION_TAKEN_OVER', server_revision: 7 },
      { isMiniApp: true },
    );
    assert.equal(takeoverErr.kind, 'session_taken_over');
    assert.equal(takeoverErr.serverRevision, 7);
    assert.equal(takeoverErr.shouldRedirect, false);

    const expiredErr = classifyReliabilityError(
      { status: 408, code: 'DEADLINE_EXCEEDED', result_id: 305 },
      { isMiniApp: true },
    );
    assert.equal(expiredErr.kind, 'expired');
    assert.equal(expiredErr.shouldRedirect, true);
    assert.equal(expiredErr.redirectPath, '/tma/results/305');

    const rem = computeServerRemainingSeconds({
      deadline: '2026-12-08T12:30:00Z',
      server_time: '2026-12-08T12:00:00Z',
    });
    assert.equal(rem, 1800);

    const enCbt = resolveCbtSubjectMeta({ subject: 'english', exam_type: 'ielts_academic', is_english: true });
    assert.equal(enCbt.isEnglish, true);
    assert.equal(enCbt.showRaschBadges, false);

    const lawCbt = resolveCbtSubjectMeta({ subject: 'law', is_english: false });
    assert.equal(lawCbt.isEnglish, false);
    assert.equal(lawCbt.showRaschBadges, true);
  });
});

describe('Phase 4D — Symmetric Plain-String UZ/RU/EN Translations Parity', () => {
  it('ensures uz, ru, and en contain identical plain-string keys with zero nested dicts', () => {
    const uzKeys = Object.keys(translations.uz).sort();
    const ruKeys = Object.keys(translations.ru).sort();
    const enKeys = Object.keys(translations.en).sort();

    assert.deepEqual(ruKeys, uzKeys);
    assert.deepEqual(enKeys, uzKeys);

    for (const lang of ['uz', 'ru', 'en'] as const) {
      for (const [k, v] of Object.entries(translations[lang])) {
        assert.equal(typeof v, 'string', `${lang}.${k} must be a plain string`);
        assert.ok((v as string).trim().length > 0, `${lang}.${k} must be non-empty`);
      }
    }

    const requiredPhase4dKeys = [
      'assign_hub_badge',
      'assign_tracking_badge',
      'assign_send_tg_reminder',
      'assign_tg_privacy_hint',
      'tgp_privacy_badge',
      'tgp_summary_dispatch_title',
      'tma_assigned_title',
      'tma_deadline_hours_left',
      'rash_outbox_retry_failed',
    ];
    for (const k of requiredPhase4dKeys) {
      assert.ok(k in translations.uz, `Missing key ${k} in uz`);
      assert.ok(k in translations.ru, `Missing key ${k} in ru`);
      assert.ok(k in translations.en, `Missing key ${k} in en`);
    }
  });
});
