/** Pure WebSocket reconnect & HTTP polling fallback state machine helpers. */

export const MAX_WS_FAILURES_BEFORE_POLL = 3;
export const HTTP_POLL_INTERVAL_MS = 8000;

export type LiveTransportMode = 'connecting' | 'ws' | 'polling';

export interface LiveEventDTO {
  seq: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export function shouldFallbackToPolling(consecutiveFailures: number): boolean {
  return consecutiveFailures >= MAX_WS_FAILURES_BEFORE_POLL;
}

export function nextBackoffMs(attempt: number, jitterRatio = 0.2, randomValue = 0.5): number {
  const base = Math.min(15000, 500 * Math.pow(2, Math.max(0, attempt)));
  const jitter = base * jitterRatio * (randomValue * 2 - 1);
  return Math.max(300, Math.round(base + jitter));
}

export function advanceEventSeq(currentSeq: number, events: LiveEventDTO[]): number {
  let maxSeq = currentSeq;
  for (const evt of events) {
    if (typeof evt.seq === 'number' && evt.seq > maxSeq) {
      maxSeq = evt.seq;
    }
  }
  return maxSeq;
}
