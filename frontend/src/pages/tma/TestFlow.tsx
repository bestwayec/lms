import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Navigate } from 'react-router-dom';
import TmaSiteLink from './TmaSiteLink';
import ScoringSummaryCard from '../../components/ScoringSummaryCard';
import { useLang } from '../../i18n/LangContext';
import { Tests as TestsApi } from '../../lib/api';
import {
  classifyReliabilityError,
  computeServerRemainingSeconds,
  resolveCbtSubjectMeta,
} from '../../lib/cbtReliability';
import { TmaApi, tmaErrorMessage } from './api';
import type { TmaAnswerValue, TmaAttemptResult, TmaQuestion, TmaSubmitResult, TmaTestStart } from './api';
import { formatClock, hapticImpact, hapticNotify, tg } from './telegram';

type Phase = 'info' | 'play' | 'result';
type Answers = Record<number, TmaAnswerValue>;

const sameAnswer = (a?: TmaAnswerValue, b?: TmaAnswerValue) =>
  a === b || JSON.stringify(a) === JSON.stringify(b);

function changedAnswers(answers: Answers, saved: Answers): Answers {
  return Object.fromEntries(Object.entries(answers).filter(([id, value]) => !sameAnswer(value, saved[Number(id)])));
}

// One start request per test at a time: a double mount (React StrictMode) or a
// double tap shares the same request instead of racing the server.
const inFlightStarts = new Map<number, ReturnType<typeof TmaApi.startTest>>();
function startOnce(testId: number, takeover = false) {
  let pending = inFlightStarts.get(testId);
  if (!pending) {
    pending = TmaApi.startTest(testId, takeover ? { takeover: true } : undefined).finally(() =>
      inFlightStarts.delete(testId),
    );
    inFlightStarts.set(testId, pending);
  }
  return pending;
}

export default function TestFlow({
  testId,
  onExit,
  setBackHandler,
}: {
  testId: number;
  onExit: () => void;
  setBackHandler: (fn: (() => void) | null) => void;
}) {
  const { t } = useLang();
  const [phase, setPhase] = useState<Phase>('info');
  const [start, setStart] = useState<TmaTestStart | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [needsWebExam, setNeedsWebExam] = useState(false);
  const [answers, setAnswers] = useState<Record<number, TmaAnswerValue>>({});
  const [index, setIndex] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [flagged, setFlagged] = useState<Set<number>>(new Set());
  const [submitting, setSubmitting] = useState(false);
  const [submitErr, setSubmitErr] = useState<string | null>(null);
  const [exitConfirm, setExitConfirm] = useState(false);
  const [submitConfirm, setSubmitConfirm] = useState(false);
  const [result, setResult] = useState<(TmaSubmitResult & Partial<TmaAttemptResult>) | null>(null);
  const [resultTitle, setResultTitle] = useState('');
  const [attemptNonce, setAttemptNonce] = useState(0);

  // Phase 2C/4D CBT reliability state
  const [takeoverOpen, setTakeoverOpen] = useState(false);
  const [takeoverBusy, setTakeoverBusy] = useState(false);
  const [expiredNotice, setExpiredNotice] = useState<string | null>(null);
  const [confirmedCount, setConfirmedCount] = useState(0);

  const timerRef = useRef<number | null>(null);
  const autoSubmittedRef = useRef(false);
  const deadlineRef = useRef(0);
  const savedAnswers = useRef<Answers>({});
  const revisions = useRef<Record<number, number>>({});
  const saveQueue = useRef<Promise<boolean>>(Promise.resolve(true));
  const submitIdemKeyRef = useRef<string>('');
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'unsaved' | 'conflict'>('idle');

  const subjectMeta = useMemo(
    () =>
      resolveCbtSubjectMeta({
        subject: start?.subject,
        exam_type: start?.exam_type,
        is_english: start?.is_english,
      }),
    [start?.subject, start?.exam_type, start?.is_english],
  );

  const stopTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  useEffect(() => stopTimer, []);

  const handleReliabilityError = useCallback(
    async (err: unknown, attemptId?: number, testTitle?: string): Promise<boolean> => {
      const info = classifyReliabilityError(err, { isMiniApp: true });
      if (info.kind === 'session_taken_over') {
        setTakeoverOpen(true);
        setSaveState('conflict');
        return true;
      }
      if (info.kind === 'expired' || info.kind === 'closed') {
        stopTimer();
        setExpiredNotice(info.message || t('cbt_expired_notice'));
        if (attemptId) {
          try {
            sessionStorage.removeItem(`tma_pending_${attemptId}`);
          } catch {
            /* ignore */
          }
          try {
            const finalRes = await TmaApi.attemptResult(attemptId);
            setResult(finalRes);
            setResultTitle(finalRes.test_title || testTitle || '');
            setPhase('result');
            return true;
          } catch {
            /* fall through */
          }
        }
        return true;
      }
      return false;
    },
    [t],
  );

  const persistPending = useCallback((attempt: TmaTestStart, desired: Answers) => {
    try {
      sessionStorage.setItem(
        `tma_pending_${attempt.attempt_id}`,
        JSON.stringify({
          token: attempt.session_token,
          answers: changedAnswers(desired, savedAnswers.current),
          revisions: revisions.current,
        }),
      );
    } catch {
      // A restricted browser may disable sessionStorage.
    }
  }, []);

  const flushAnswers = useCallback(
    (attempt: TmaTestStart, desired: Answers) => {
      const flush = async () => {
        const changes = Object.entries(changedAnswers(desired, savedAnswers.current));
        if (!changes.length) return true;
        setSaveState('saving');
        try {
          for (const [id, value] of changes) {
            const questionId = Number(id);
            const res = await TmaApi.saveAnswer(
              testId,
              attempt,
              questionId,
              value,
              revisions.current[questionId] ?? 0,
            );
            savedAnswers.current[questionId] = value;
            revisions.current[questionId] = res.revision;
            if (Array.isArray(res.confirmed_question_ids)) {
              setConfirmedCount(res.confirmed_question_ids.length);
            } else {
              setConfirmedCount(Object.keys(savedAnswers.current).length);
            }
          }
          setSaveState('saved');
          return true;
        } catch (error) {
          const handled = await handleReliabilityError(error, attempt.attempt_id, attempt.test_title);
          if (!handled) {
            const status = (error as { status?: number }).status;
            setSaveState(status === 409 ? 'conflict' : 'unsaved');
          }
          return false;
        }
      };
      const queued = saveQueue.current.then(flush);
      saveQueue.current = queued;
      return queued;
    },
    [testId, handleReliabilityError],
  );

  // Load (creates or resumes the attempt seamlessly across Web <-> TMA)
  useEffect(() => {
    let alive = true;
    autoSubmittedRef.current = false;
    submitIdemKeyRef.current = `tma_submit_${testId}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    (async () => {
      try {
        const data = await startOnce(testId);
        if (!alive) return;
        if (data.structured_exam) {
          setStart(data);
          return;
        }
        if (data.attempt_status && data.attempt_status !== 'in_progress') {
          const finalResult = await TmaApi.attemptResult(data.attempt_id);
          if (!alive) return;
          setStart(data);
          setResult(finalResult);
          setResultTitle(data.test_title);
          setPhase('result');
          return;
        }
        const serverAnswers: Answers = {};
        const serverRevisions: Record<number, number> = {};
        for (const q of data.questions ?? []) {
          serverRevisions[q.id] = q.revision ?? 0;
          if (q.question_type === 'text' && q.text_answer) {
            serverAnswers[q.id] = { choice_ids: [], text_answer: q.text_answer };
          } else if (q.selected_choice_ids?.length) {
            serverAnswers[q.id] = [...q.selected_choice_ids];
          }
        }
        savedAnswers.current = serverAnswers;
        revisions.current = serverRevisions;
        setConfirmedCount(
          Array.isArray(data.confirmed_question_ids)
            ? data.confirmed_question_ids.length
            : Object.keys(serverAnswers).length,
        );
        const restored = { ...serverAnswers };
        try {
          const cached = sessionStorage.getItem(`tma_pending_${data.attempt_id}`);
          if (cached) {
            const draft = JSON.parse(cached) as {
              token?: string;
              answers: Answers;
              revisions: Record<number, number>;
            };
            if (draft.token === data.session_token) {
              for (const q of data.questions) {
                if (draft.answers[q.id] !== undefined && (draft.revisions[q.id] ?? 0) === serverRevisions[q.id]) {
                  restored[q.id] = draft.answers[q.id];
                }
              }
            }
          }
        } catch {
          // The server snapshot is the baseline after malformed or unavailable local storage.
        }
        setSaveState(Object.keys(changedAnswers(restored, serverAnswers)).length ? 'unsaved' : 'idle');
        setAnswers(restored);
        setStart(data);
        const isTestTimed = !!(
          data.is_timed ?? ((data.time_limit_minutes ?? 0) > 0 && data.remaining_seconds !== null)
        );
        if (isTestTimed) {
          const serverRem = computeServerRemainingSeconds({
            remaining_seconds: data.remaining_seconds,
            deadline: data.deadline,
            server_time: data.server_time,
          });
          const seconds = serverRem ?? data.time_limit_minutes * 60;
          deadlineRef.current = Date.now() + seconds * 1000;
          setRemaining(seconds);
        } else {
          setRemaining(0);
        }
      } catch (e) {
        if (alive) {
          setLoadError(tmaErrorMessage(e, t('tma_loading_error')));
          setNeedsWebExam((e as { code?: string }).code === 'unsupported_question_type');
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [testId, attemptNonce, t]);

  const doSubmit = useCallback(
    async (attemptId: number, finalAnswers: Answers, timedOut = false) => {
      if (!start) return;
      setSubmitting(true);
      setSubmitErr(null);
      setSubmitConfirm(false);
      try {
        if (!timedOut && !(await flushAnswers(start, finalAnswers))) {
          setSubmitErr(t('essay_js_not_saved'));
          return;
        }
        const data = await TmaApi.submitTest(testId, attemptId, {}, {
          session_token: start.session_token,
          idempotency_key: submitIdemKeyRef.current || undefined,
        });
        try {
          sessionStorage.removeItem(`tma_pending_${attemptId}`);
        } catch {
          /* ignore */
        }
        hapticNotify(data.is_passed ? 'success' : 'error');
        setResult(data);
        setResultTitle(start.test_title);
        setPhase('result');
      } catch (e) {
        const handled = await handleReliabilityError(e, attemptId, start.test_title);
        if (handled) return;
        setSubmitErr(tmaErrorMessage(e, t('tma_loading_error')));
      } finally {
        setSubmitting(false);
      }
    },
    [flushAnswers, handleReliabilityError, start, testId, t],
  );

  const isTimed = !!(
    start &&
    (start.is_timed ?? ((start.time_limit_minutes ?? 0) > 0 && start.remaining_seconds !== null))
  );

  // Countdown during play (auto-submit at zero only for timed tests).
  const answersRef = useRef(answers);
  useEffect(() => {
    answersRef.current = answers;
  }, [answers]);

  useEffect(() => {
    if (phase === 'result' || !start || !isTimed) return;
    stopTimer();
    timerRef.current = window.setInterval(() => {
      setRemaining(Math.max(0, Math.ceil((deadlineRef.current - Date.now()) / 1000)));
    }, 1000);
    return stopTimer;
  }, [phase, start, isTimed]);

  // 25s server-authoritative Heartbeat loop + tab focus check (Web <-> TMA continuity)
  useEffect(() => {
    if (phase !== 'play' || !start || takeoverOpen || expiredNotice) return;
    let active = true;

    const beat = async () => {
      if (!active || !start.attempt_id) return;
      try {
        const hb = await TestsApi.heartbeat(String(start.attempt_id), {
          session_token: start.session_token,
          channel: 'tma',
        });
        if (!active) return;
        const serverRem = computeServerRemainingSeconds(hb);
        if (serverRem !== null && isTimed) {
          deadlineRef.current = Date.now() + serverRem * 1000;
          setRemaining(serverRem);
        }
        if (Array.isArray(hb.confirmed_question_ids)) {
          setConfirmedCount(hb.confirmed_question_ids.length);
        }
        if (hb.status === 'timeout') {
          await handleReliabilityError({ status: 408, code: 'ATTEMPT_EXPIRED' }, start.attempt_id, start.test_title);
        }
      } catch (e) {
        if (active) await handleReliabilityError(e, start.attempt_id, start.test_title);
      }
    };

    const interval = window.setInterval(() => void beat(), 25_000);
    const onFocus = () => void beat();
    window.addEventListener('focus', onFocus);
    return () => {
      active = false;
      window.clearInterval(interval);
      window.removeEventListener('focus', onFocus);
    };
  }, [phase, start, takeoverOpen, expiredNotice, isTimed, handleReliabilityError]);

  const handleTakeoverSession = async () => {
    if (!start) return;
    setTakeoverBusy(true);
    try {
      const res = await TestsApi.takeoverSession(String(start.attempt_id), 'tma');
      const nextStart: TmaTestStart = {
        ...start,
        session_token: res.session_token,
        attempt_last_revision: res.last_revision ?? start.attempt_last_revision,
        confirmed_question_ids: res.confirmed_question_ids ?? start.confirmed_question_ids,
      };
      setStart(nextStart);
      if (isTimed) {
        const serverRem = computeServerRemainingSeconds(res);
        if (serverRem !== null) {
          deadlineRef.current = Date.now() + serverRem * 1000;
          setRemaining(serverRem);
        }
      }
      if (Array.isArray(res.confirmed_question_ids)) {
        setConfirmedCount(res.confirmed_question_ids.length);
      }
      setTakeoverOpen(false);
      setSaveState('idle');
      await flushAnswers(nextStart, answersRef.current);
    } catch (e) {
      await handleReliabilityError(e, start.attempt_id, start.test_title);
    } finally {
      setTakeoverBusy(false);
    }
  };

  // Trigger timed auto-submit outside the state updater so StrictMode never double-submits.
  useEffect(() => {
    if (phase === 'result' || !start || !isTimed || remaining > 0 || submitting || takeoverOpen) return;
    if (autoSubmittedRef.current) return;
    autoSubmittedRef.current = true;
    stopTimer();
    hapticNotify('warning');
    void doSubmit(start.attempt_id, answersRef.current, true);
  }, [phase, start, isTimed, remaining, submitting, takeoverOpen, doSubmit]);

  // BackButton: inline confirmation mid-test, plain back otherwise.
  useEffect(() => {
    if (phase === 'play') {
      setBackHandler(() => setExitConfirm(true));
    } else {
      setBackHandler(() => onExit());
    }
    return () => setBackHandler(null);
  }, [phase, onExit, setBackHandler]);

  // Telegram WebApp MainButton on 'info' and last question of 'play'
  useEffect(() => {
    const mainBtn = tg()?.MainButton;
    if (!mainBtn || !start || start.structured_exam) return;
    if (phase === 'info') {
      const onStart = () => {
        setIndex(0);
        setPhase('play');
      };
      mainBtn.setText(t('tma_begin'));
      mainBtn.show();
      mainBtn.onClick(onStart);
      return () => {
        mainBtn.offClick(onStart);
        mainBtn.hide();
      };
    }
    if (phase === 'play' && index === (start.questions?.length ?? 0) - 1 && !takeoverOpen) {
      const onFinish = () => {
        hapticImpact('heavy');
        void doSubmit(start.attempt_id, answersRef.current);
      };
      mainBtn.setText(t('tma_submit'));
      mainBtn.show();
      mainBtn.onClick(onFinish);
      return () => {
        mainBtn.offClick(onFinish);
        mainBtn.hide();
      };
    }
    mainBtn.hide();
    return undefined;
  }, [phase, start, index, takeoverOpen, doSubmit, t]);

  useEffect(() => {
    if (!start || phase !== 'play' || takeoverOpen) return;
    persistPending(start, answers);
    if (!Object.keys(changedAnswers(answers, savedAnswers.current)).length) return;
    const timer = window.setTimeout(() => {
      void flushAnswers(start, answers).then(() => persistPending(start, answersRef.current));
    }, 400);
    return () => window.clearTimeout(timer);
  }, [answers, start, phase, takeoverOpen, flushAnswers, persistPending]);

  useEffect(() => {
    if (!start || phase !== 'play' || saveState === 'conflict' || takeoverOpen) return;
    const retry = () => {
      void flushAnswers(start, answersRef.current).then(() => persistPending(start, answersRef.current));
    };
    window.addEventListener('online', retry);
    return () => window.removeEventListener('online', retry);
  }, [start, phase, saveState, takeoverOpen, flushAnswers, persistPending]);

  if (loadError) {
    return (
      <div>
        <div className="tma-err">{loadError}</div>
        <div className="tma-btn-row">
          {needsWebExam && (
            <TmaSiteLink className="tma-btn tma-btn-hl" to={`/tests/${testId}`}>{t('tma_open_web_exam')}</TmaSiteLink>
          )}
          <button className="tma-btn tma-btn-card" onClick={onExit}>
            {t('tma_back_home')}
          </button>
        </div>
      </div>
    );
  }

  if (!start) {
    return (
      <div className="tma-list">
        <div className="tma-skel" />
      </div>
    );
  }

  if (start.structured_exam) {
    const destination = start.result_id ? `/tma/results/${start.result_id}` : `/tma/exam/${start.attempt_id}`;
    return <Navigate to={destination} replace />;
  }

  if (phase === 'result' && result) {
    const passed = !!result.is_passed;
    const pct = Math.round(result.percentage ?? 0);
    return (
      <div className="tma-slide" style={{ display: 'grid', gap: 12 }}>
        {expiredNotice && (
          <div className="tma-err" role="status">
            {expiredNotice}
          </div>
        )}
        <div className="tma-center">
          <div
            className={`tma-result-ico ${passed ? 'tma-ok' : 'tma-bad'}`}
            style={{ background: passed ? 'rgba(34,197,94,0.2)' : 'rgba(239,68,68,0.2)' }}
          >
            {passed ? '🎉' : '😔'}
          </div>
          <h2 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 6px', color: passed ? '#16a34a' : '#dc2626' }}>
            {passed ? `${t('em_greeting_congrats')}!` : `${t('em_greeting_sorry')}...`}
          </h2>
          <p className="tma-muted" style={{ margin: '0 0 8px' }}>
            {resultTitle} · {pct}% ({result.correct_answers ?? 0}/{result.total_questions ?? 0})
          </p>
        </div>

        <ScoringSummaryCard
          data={{
            ...result,
            test_subject: result.subject ?? start.subject,
            is_english: result.is_english ?? subjectMeta.isEnglish,
            max_score: result.max_score ?? result.total_questions,
          }}
        />

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <TmaSiteLink
            to={`/learning?subject=${encodeURIComponent(subjectMeta.subject)}#mistakes`}
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
          >
            {t('tma_open_web_mistakes')}
          </TmaSiteLink>
          <TmaSiteLink
            to={`/learning?subject=${encodeURIComponent(subjectMeta.subject)}`}
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
          >
            {t('tma_open_web_revision')}
          </TmaSiteLink>
        </div>

        <div className="tma-btn-row">
          <button className="tma-btn tma-btn-card" onClick={onExit}>
            {t('tma_back_home')}
          </button>
          <button
            className="tma-btn tma-btn-hl"
            onClick={() => {
              setLoadError(null);
              setResult(null);
              setStart(null);
              setAnswers({});
              setFlagged(new Set());
              setSubmitErr(null);
              setExpiredNotice(null);
              setIndex(0);
              setPhase('info');
              setAttemptNonce((n) => n + 1);
            }}
          >
            {t('tma_retry')}
          </button>
        </div>
      </div>
    );
  }

  if (phase === 'info') {
    const secs = isTimed ? remaining : 0;
    return (
      <div className="tma-slide">
        <div className="tma-card tma-center" style={{ padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
            <span className={`st-pill st-pill--${subjectMeta.pillTone}`}>{t(subjectMeta.labelKey)}</span>
            <span className={`st-pill ${subjectMeta.isEnglish ? 'st-pill--indigo' : 'st-pill--neutral'}`}>
              {subjectMeta.isEnglish ? t('cat_badge_english') : t('cat_badge_rasch')}
            </span>
          </div>
          <h2 style={{ fontSize: 19, fontWeight: 800, margin: '0 0 8px' }}>{start.test_title}</h2>
          {!!start.test_description && <p className="tma-muted">{start.test_description}</p>}
          {confirmedCount > 0 && (
            <p className="st-pill st-pill--emerald" style={{ margin: '8px auto' }}>
              {t('tma_resumed_confirmed').replace('{n}', String(confirmedCount))}
            </p>
          )}
          <div className="tma-grid2" style={{ margin: '18px 0' }}>
            <div className="tma-stat" style={{ background: 'var(--tma-elevated)' }}>
              <b>{start.total_questions}</b>
              <p>{t('tma_info_questions')}</p>
            </div>
            <div className="tma-stat" style={{ background: 'var(--tma-elevated)' }}>
              <b>{isTimed ? start.time_limit_minutes : '∞'}</b>
              <p>{isTimed ? t('tma_info_minutes') : (t('tma_untimed') || 'Vaqt chegarasiz')}</p>
            </div>
          </div>
          <div className="tma-card" style={{ background: 'var(--tma-bg)', marginBottom: 18 }}>
            <p className="tma-sub">⏱ {isTimed ? t('tma_remaining') : (t('tma_time_policy') || 'Vaqt tartibi')}:</p>
            <p
              style={{
                fontSize: 24,
                fontFamily: 'ui-monospace,monospace',
                fontWeight: 800,
                margin: '4px 0 0',
                color: isTimed && secs < 300 ? '#dc2626' : 'var(--tma-ink)',
              }}
            >
              {isTimed ? formatClock(secs) : (t('tma_untimed') || 'Vaqt chegarasiz')}
            </p>
          </div>
          <button
            className="st-btn-3d st-btn-3d--emerald"
            style={{ width: '100%' }}
            onClick={() => {
              setIndex(0);
              setPhase('play');
            }}
          >
            🚀 {t('tma_begin')}
          </button>
        </div>
      </div>
    );
  }

  // Player.
  const questions = start.questions ?? [];
  const q: TmaQuestion | undefined = questions[index];
  if (!q) return <div className="tma-empty">{t('tma_loading_error')}</div>;
  const total = questions.length;
  const raw = answers[q.id];
  const selected: number[] = Array.isArray(raw) ? raw : [];
  const textVal = !Array.isArray(raw) && raw ? raw.text_answer : q.text_answer || '';

  const toggleChoice = (choiceId: number) => {
    hapticImpact('light');
    setAnswers((prev) => {
      const cur = Array.isArray(prev[q.id]) ? [...(prev[q.id] as number[])] : [];
      if (q.question_type === 'multiple' || q.question_type === 'MULTIPLE_CHOICE') {
        const i = cur.indexOf(choiceId);
        if (i > -1) cur.splice(i, 1);
        else cur.push(choiceId);
        return { ...prev, [q.id]: cur };
      }
      return { ...prev, [q.id]: [choiceId] };
    });
  };

  const setText = (value: string) => {
    setAnswers((prev) => ({ ...prev, [q.id]: { choice_ids: [], text_answer: value } }));
  };

  const toggleFlag = (qid: number) => {
    hapticImpact('light');
    setFlagged((prev) => {
      const next = new Set(prev);
      if (next.has(qid)) next.delete(qid);
      else next.add(qid);
      return next;
    });
  };

  const unanswered = questions.filter((item) => {
    const v = answers[item.id];
    return !v || (Array.isArray(v) ? v.length === 0 : !v.text_answer.trim());
  }).length;

  const submit = () => {
    if (unanswered > 0 && !submitConfirm) {
      setSubmitConfirm(true);
      return;
    }
    hapticImpact('heavy');
    void doSubmit(start.attempt_id, answers);
  };

  const isLast = index === total - 1;
  const timerClass = isTimed && remaining <= 60 ? 'danger' : isTimed && remaining <= 300 ? 'warn' : '';

  return (
    <div>
      {/* 409 SESSION_TAKEN_OVER Recovery Modal */}
      {takeoverOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="tma-takeover-title"
          className="st-card"
          style={{
            marginBottom: 14,
            borderColor: 'var(--st-streak-border)',
            background: 'var(--tma-card)',
            display: 'grid',
            gap: 10,
          }}
        >
          <strong id="tma-takeover-title" style={{ fontSize: 15, color: 'var(--st-streak)' }}>
            ⚠️ {t('cbt_takeover_title')}
          </strong>
          <p className="tma-sub" style={{ margin: 0, fontSize: 12.5, lineHeight: 1.45 }}>
            {t('cbt_takeover_body')}
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              disabled={takeoverBusy}
              onClick={onExit}
            >
              {t('cbt_takeover_back')}
            </button>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              disabled={takeoverBusy}
              onClick={() => void handleTakeoverSession()}
            >
              {takeoverBusy ? t('loading') : t('cbt_takeover_btn')}
            </button>
          </div>
        </div>
      )}

      {exitConfirm && (
        <div className="tma-err" style={{ marginBottom: 14, textAlign: 'left' }}>
          <p style={{ margin: '0 0 10px' }}>{t('tma_exit_test')}</p>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="tma-btn tma-btn-card" onClick={() => setExitConfirm(false)}>
              {t('continue')}
            </button>
            <button
              type="button"
              className="tma-btn tma-btn-hl"
              onClick={() => {
                stopTimer();
                onExit();
              }}
            >
              {t('exit')}
            </button>
          </div>
        </div>
      )}

      {submitConfirm && (
        <div
          className="tma-err"
          style={{
            marginBottom: 14,
            textAlign: 'left',
            background: 'var(--tma-accent-light)',
            borderColor: 'var(--tma-streak-border)',
            color: 'var(--tma-streak-title)',
          }}
        >
          <p style={{ margin: '0 0 10px' }}>
            {unanswered} {t('tma_unanswered_suffix')}
          </p>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="tma-btn tma-btn-card" onClick={() => setSubmitConfirm(false)}>
              {t('cancel')}
            </button>
            <button
              type="button"
              className="tma-btn tma-btn-green"
              onClick={() => {
                hapticImpact('heavy');
                void doSubmit(start.attempt_id, answers);
              }}
            >
              {t('tma_submit')}
            </button>
          </div>
        </div>
      )}

      {submitErr && (
        <div className="tma-err" style={{ marginBottom: 14, textAlign: 'left' }}>
          <p style={{ margin: '0 0 10px' }}>⚠️ {submitErr}</p>
          <button
            type="button"
            className="tma-btn tma-btn-green"
            disabled={submitting}
            onClick={() => void doSubmit(start.attempt_id, answers)}
          >
            🔄 {t('retry')}
          </button>
        </div>
      )}

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10, gap: 6, flexWrap: 'wrap' }}>
        <span className={`st-pill st-pill--${subjectMeta.pillTone}`}>{t(subjectMeta.labelKey)}</span>
        <span className={`st-pill ${saveState === 'saved' || saveState === 'idle' ? 'st-pill--emerald' : saveState === 'conflict' ? 'st-pill--danger' : 'st-pill--amber'}`}>
          {saveState === 'saving'
            ? t('cd_saving')
            : saveState === 'saved' || saveState === 'idle'
              ? `${t('cd_saved')} (${confirmedCount})`
              : t('essay_js_not_saved')}
        </span>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div className={`tma-timer ${isTimed ? timerClass : ''}`}>
          ⏱ {isTimed ? formatClock(remaining) : (t('tma_untimed') || 'Chegarasiz')}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            type="button"
            className={`tma-flag-btn ${flagged.has(q.id) ? 'flagged' : ''}`}
            onClick={() => toggleFlag(q.id)}
          >
            {flagged.has(q.id) ? '🚩' : '🏳️'}
          </button>
          <div className="tma-timer">
            {index + 1}/{total}
          </div>
        </div>
      </div>

      {saveState === 'unsaved' && (
        <div role="status" className="tma-muted" style={{ marginBottom: 8 }}>
          <button
            type="button"
            className="tma-btn tma-btn-card"
            onClick={() => void flushAnswers(start, answers).then(() => persistPending(start, answersRef.current))}
          >
            {t('retry')}
          </button>
        </div>
      )}

      <div className="tma-bar">
        <div style={{ width: `${((index + 1) / total) * 100}%` }} />
      </div>

      {submitting ? (
        <div className="tma-center" style={{ padding: '48px 0' }}>
          <div className="tma-spin" />
          <p className="tma-muted">{t('tma_grading')}</p>
        </div>
      ) : (
        <div style={{ marginBottom: 24 }}>
          <p className="tma-q">
            {index + 1}. {q.text}
          </p>
          {q.question_type === 'text' ? (
            <textarea
              className="tma-textarea"
              rows={3}
              placeholder={t('cbt_short_answer_ph')}
              value={textVal}
              onChange={(e) => setText(e.target.value)}
            />
          ) : (
            <div className="tma-list" style={{ marginBottom: 0 }}>
              {q.choices.map((c) => (
                <button
                  key={c.id}
                  onClick={() => toggleChoice(c.id)}
                  className={`tma-choice${selected.includes(c.id) ? ' sel' : ''}`}
                >
                  {c.text}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="tma-btn-row" style={{ marginTop: 0 }}>
        {index > 0 && (
          <button className="tma-btn tma-btn-card" onClick={() => setIndex(index - 1)}>
            {t('tma_prev')}
          </button>
        )}
        {!isLast && (
          <button
            className="tma-btn tma-btn-card"
            style={{ background: 'var(--tma-accent)', color: '#fff', border: 'none' }}
            onClick={() => setIndex(index + 1)}
          >
            {t('tma_next')}
          </button>
        )}
        {isLast && (
          <button className="tma-btn tma-btn-green" disabled={submitting} onClick={submit}>
            {t('tma_submit')}
          </button>
        )}
      </div>

      <div className="tma-dots">
        {questions.map((item, i) => {
          const v = answers[item.id];
          const done = Array.isArray(v) ? v.length > 0 : !!(v && v.text_answer.trim());
          const isFl = flagged.has(item.id);
          return (
            <button
              key={item.id}
              aria-label={`q${i + 1}`}
              className={`${i === index ? 'on' : done ? 'done' : ''} ${isFl ? 'flagged' : ''}`}
              onClick={() => setIndex(i)}
            />
          );
        })}
      </div>
    </div>
  );
}
