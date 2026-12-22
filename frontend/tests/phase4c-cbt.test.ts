import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  buildBatchSyncPayload,
  classifyReliabilityError,
  computeServerRemainingSeconds,
  countEssayStats,
  createInitialSyncTracker,
  markQuestionPending,
  reconcileServerAck,
  resolveCbtSubjectMeta,
  summarizeSubmitState,
} from '../src/lib/cbtReliability.ts';

describe('Phase 4C Universal CBT 5.0 Subject Isolation & Rasch Guard', () => {
  it('resolves all 5 core subjects and strictly hides Rasch badges on English', () => {
    const uzbek = resolveCbtSubjectMeta({ subject: 'uzbek', exam_type: 'rash' });
    const chem = resolveCbtSubjectMeta({ subject: 'chemistry', exam_type: 'rash' });
    const bio = resolveCbtSubjectMeta({ subject: 'biology', exam_type: 'rash' });
    const law = resolveCbtSubjectMeta({ subject: 'law', exam_type: 'rash' });
    const englishIelts = resolveCbtSubjectMeta({ subject: 'english', exam_type: 'ielts_mock' });
    const englishCefr = resolveCbtSubjectMeta({ subject: 'general', exam_type: 'cefr_multilevel' });
    const englishFlag = resolveCbtSubjectMeta({ subject: 'uzbek', is_english: true });

    assert.equal(uzbek.subject, 'uzbek');
    assert.equal(uzbek.showRaschBadges, true);
    assert.equal(chem.subject, 'chemistry');
    assert.equal(chem.showRaschBadges, true);
    assert.equal(bio.subject, 'biology');
    assert.equal(bio.showRaschBadges, true);
    assert.equal(law.subject, 'law');
    assert.equal(law.showRaschBadges, true);

    for (const en of [englishIelts, englishCefr, englishFlag]) {
      assert.equal(en.subject, 'english');
      assert.equal(en.isEnglish, true);
      assert.equal(en.showRaschBadges, false);
    }
  });
});

describe('Phase 4C Offline Pending Queue vs Server-Confirmed ACK', () => {
  it('separates locally pending edits from server-confirmed ACK (revision, confirmed_blank_keys)', () => {
    let tracker = createInitialSyncTracker([101, 102], [103], 4);
    assert.deepEqual(tracker.confirmedIds, [101, 102]);
    assert.deepEqual(tracker.pendingIds, [103]);
    assert.equal(tracker.state, 'pending');

    // User edits Q104 offline -> moves to pending
    tracker = markQuestionPending(tracker, 104);
    assert.deepEqual(tracker.pendingIds.sort((a, b) => a - b), [103, 104]);
    assert.equal(tracker.confirmedIds.includes(104), false);

    // Server ACKs only Q103 via save-answer with revision=5 and confirmed_blank_keys
    tracker = reconcileServerAck(
      tracker,
      {
        confirmed: true,
        attempt_last_revision: 5,
        confirmed_blank_keys: ['40a', '40b'],
        confirmed_matching_prompt_ids: [901],
        acknowledged_at: '2026-12-07T14:00:00Z',
      },
      [103],
    );
    assert.deepEqual(tracker.pendingIds, [104]);
    assert.equal(tracker.confirmedIds.includes(103), true);
    assert.equal(tracker.serverRevision, 5);
    assert.deepEqual(tracker.confirmedBlankKeys, ['40a', '40b']);
    assert.deepEqual(tracker.confirmedMatchingPromptIds, [901]);
    assert.equal(tracker.state, 'pending');

    // Reconnect save-batch replays Q104 -> transitions to confirmed
    const batchPayload = buildBatchSyncPayload(
      42,
      [{ question_id: 104, text_answer: 'H2SO4' }],
      'tok-web-1',
    );
    assert.equal(batchPayload.attempt_id, 42);
    assert.equal(batchPayload.session_token, 'tok-web-1');
    assert.equal(batchPayload.ignore_stale, false);

    tracker = reconcileServerAck(
      tracker,
      {
        confirmed: true,
        saved_count: 1,
        attempt_last_revision: 6,
        confirmed_question_ids: [104],
      },
      [104],
    );
    assert.deepEqual(tracker.pendingIds, []);
    assert.equal(tracker.confirmedIds.includes(104), true);
    assert.equal(tracker.state, 'confirmed');
    assert.equal(tracker.serverRevision, 6);
  });

  it('does not clear pending answers if server ACK confirmed is false', () => {
    const tracker = createInitialSyncTracker([1], [2], 1);
    const next = reconcileServerAck(tracker, { confirmed: false, saved_count: 0 }, [2]);
    assert.deepEqual(next.pendingIds, [2]);
    assert.equal(next.state, 'pending');
  });
});

describe('Phase 4C Heartbeat, 408 Expiry Redirect & 409 Session Takeover', () => {
  it('classifies 408 ATTEMPT_EXPIRED / DEADLINE_EXCEEDED for graceful redirect', () => {
    const expired = classifyReliabilityError({
      status: 408,
      code: 'ATTEMPT_EXPIRED',
      result_id: 88,
    });
    assert.equal(expired.kind, 'expired');
    assert.equal(expired.shouldRedirect, true);
    assert.equal(expired.redirectPath, '/results/88');

    const deadlineTma = classifyReliabilityError(
      { status: 408, code: 'DEADLINE_EXCEEDED', result_id: 91 },
      { isMiniApp: true },
    );
    assert.equal(deadlineTma.kind, 'expired');
    assert.equal(deadlineTma.shouldRedirect, true);
    assert.equal(deadlineTma.redirectPath, '/tma/results/91');
  });

  it('classifies 409 SESSION_TAKEN_OVER for recovery modal', () => {
    const conflict = classifyReliabilityError({
      status: 409,
      code: 'SESSION_TAKEN_OVER',
      server_revision: 12,
    });
    assert.equal(conflict.kind, 'session_taken_over');
    assert.equal(conflict.shouldRedirect, false);
    assert.equal(conflict.serverRevision, 12);
  });

  it('computes server-authoritative countdown from remaining_seconds or deadline', () => {
    assert.equal(computeServerRemainingSeconds({ remaining_seconds: 125.8 }), 125);
    assert.equal(
      computeServerRemainingSeconds({
        deadline: '2026-12-07T15:05:00Z',
        server_time: '2026-12-07T15:00:00Z',
      }),
      300,
    );
  });
});

describe('Phase 4C Essay Word/Char Counter, Submit Summary & i18n Parity', () => {
  it('counts essay words and characters accurately', () => {
    const sample = '  H₂SO₄ va NaOH  reaksiyasi.\n';
    const stats = countEssayStats(sample);
    assert.equal(stats.words, 4);
    assert.equal(stats.chars, sample.length);
    assert.equal(stats.nonSpaceChars, sample.replace(/\s+/g, '').length);
  });

  it('summarizes answered, unanswered, flagged, and pending counts for submit modal', () => {
    const tracker = createInitialSyncTracker([10], [20], 3);
    const summary = summarizeSubmitState(
      [10, 20, 30, 40],
      new Set([10, 20]),
      new Set([20, 30]),
      tracker,
    );
    assert.equal(summary.total, 4);
    assert.equal(summary.answered, 2);
    assert.equal(summary.unanswered, 2);
    assert.deepEqual(summary.unansweredNumbers, [3, 4]);
    assert.equal(summary.flaggedCount, 2);
    assert.equal(summary.pendingCount, 1);
    assert.equal(summary.confirmedCount, 1);
  });

  it('keeps all Phase 4C CBT translation keys symmetric across uz, ru, and en', () => {
    const trPath = path.resolve(import.meta.dirname, '../src/i18n/translations.json');
    const tr = JSON.parse(fs.readFileSync(trPath, 'utf8')) as Record<string, Record<string, string>>;
    const requiredKeys = [
      'cbt_chars',
      'cbt_sync_confirmed',
      'cbt_sync_pending',
      'cbt_sync_offline',
      'cbt_sync_syncing',
      'cbt_takeover_title',
      'cbt_takeover_body',
      'cbt_takeover_btn',
      'cbt_takeover_back',
      'cbt_expired_notice',
      'cbt_pending_submit_warn',
      'cbt_passage_open',
      'cbt_passage_close',
      'cbt_hotkey_flag',
    ];
    for (const key of requiredKeys) {
      for (const lang of ['uz', 'ru', 'en']) {
        assert.equal(typeof tr[lang][key], 'string', `Missing ${lang}.${key}`);
        assert.ok(tr[lang][key].trim().length > 0, `Empty ${lang}.${key}`);
      }
    }
  });
});
