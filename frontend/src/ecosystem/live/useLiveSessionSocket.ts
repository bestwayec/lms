import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getTokens, type AccessBonusInfo } from '../../lib/api';
import {
  HTTP_POLL_INTERVAL_MS,
  advanceEventSeq,
  nextBackoffMs,
  shouldFallbackToPolling,
  type LiveEventDTO,
  type LiveTransportMode,
} from './socketFallback';

export interface LiveStateDTO {
  session_id: number;
  pin_code: string;
  title: string;
  subject_code: string;
  status: string;
  is_untimed: boolean;
  duration_minutes: number | null;
  remaining_seconds: number | null;
  is_paused: boolean;
  reveal_answers: boolean;
  participant_count: number;
  event_seq: number;
  events: LiveEventDTO[];
  host_teacher_name?: string;
  group_name?: string;
  access_bonus?: AccessBonusInfo | null;
  participant: {
    id: number;
    status: string;
    display_name: string;
    attempt_id: number | null;
  } | null;
  questions: Array<{
    id: number;
    position: number;
    question_type: string;
    text: string;
    passage: string;
    points: number;
    choices: Array<{ id: number; text: string }>;
  }>;
  result: {
    rank?: number;
    raw_score: number;
    max_score: number;
    score_pct: number;
    t_score_75: number;
    grade_label: string;
  } | null;
  review: Record<string, unknown> | null;
}

export function useLiveSessionSocket(pin: string | null) {
  const [state, setState] = useState<LiveStateDTO | null>(null);
  const [mode, setMode] = useState<LiveTransportMode>('connecting');
  const [lastEventId, setLastEventId] = useState(0);
  const lastSeqRef = useRef(0);
  const failureCountRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);

  const pollOnce = useCallback(async (targetPin: string) => {
    try {
      const data = await api<LiveStateDTO>(
        `/api/v1/ecosystem/live/${encodeURIComponent(targetPin)}/state/?after_event_id=${lastSeqRef.current}`,
      );
      lastSeqRef.current = Math.max(
        lastSeqRef.current,
        data.event_seq || 0,
        advanceEventSeq(lastSeqRef.current, data.events || []),
      );
      setLastEventId(lastSeqRef.current);
      setState(data);
    } catch {
      /* keep prior state on transient network glitch */
    }
  }, []);

  useEffect(() => {
    if (!pin) return;
    let disposed = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const startPolling = () => {
      if (disposed || pollTimer) return;
      setMode('polling');
      void pollOnce(pin);
      pollTimer = setInterval(() => {
        void pollOnce(pin);
      }, HTTP_POLL_INTERVAL_MS);
    };

    const connectWs = () => {
      if (disposed || typeof WebSocket === 'undefined') {
        startPolling();
        return;
      }
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const { access } = getTokens();
      const qs = new URLSearchParams({ after_event_id: String(lastSeqRef.current) });
      if (access) qs.set('token', access);
      const url = `${proto}//${window.location.host}/ws/ecosystem/live/${encodeURIComponent(pin)}/?${qs.toString()}`;

      try {
        const ws = new WebSocket(url);
        wsRef.current = ws;

        ws.onopen = () => {
          if (disposed) return;
          failureCountRef.current = 0;
          setMode('ws');
        };

        ws.onmessage = (ev) => {
          if (disposed) return;
          try {
            const msg = JSON.parse(ev.data) as { type: string; data?: LiveStateDTO | LiveEventDTO };
            if (msg.type === 'snapshot' && msg.data) {
              const snap = msg.data as LiveStateDTO;
              lastSeqRef.current = Math.max(lastSeqRef.current, snap.event_seq || 0);
              setLastEventId(lastSeqRef.current);
              setState(snap);
            } else if (msg.type === 'event' && msg.data) {
              const evt = msg.data as LiveEventDTO;
              lastSeqRef.current = Math.max(lastSeqRef.current, evt.seq || 0);
              setLastEventId(lastSeqRef.current);
              void pollOnce(pin);
            }
          } catch {
            /* ignore malformed WS frame */
          }
        };

        ws.onerror = () => {
          ws.close();
        };

        ws.onclose = () => {
          if (disposed) return;
          failureCountRef.current += 1;
          if (shouldFallbackToPolling(failureCountRef.current)) {
            startPolling();
            return;
          }
          const delay = nextBackoffMs(failureCountRef.current);
          retryTimer = setTimeout(connectWs, delay);
        };
      } catch {
        failureCountRef.current += 1;
        if (shouldFallbackToPolling(failureCountRef.current)) startPolling();
        else retryTimer = setTimeout(connectWs, nextBackoffMs(failureCountRef.current));
      }
    };

    void pollOnce(pin);
    connectWs();

    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
      if (pollTimer) clearInterval(pollTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [pin, pollOnce]);

  return { state, mode, lastEventId, refresh: () => pin && void pollOnce(pin) };
}
