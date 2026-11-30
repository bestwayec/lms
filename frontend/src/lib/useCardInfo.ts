import { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../auth/authState';
import { PaymentsApi, type CardInfoResponse } from './api';

export type CardStatus = 'loading' | 'ready' | 'login' | 'error';

export function useCardInfo(enabled = true) {
  const { user } = useAuth();
  const [state, setState] = useState<{ key: string; info: CardInfoResponse | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = enabled && user ? `${user.id}:${attempt}` : null;

  useEffect(() => {
    if (!key) return;
    let cancelled = false;
    PaymentsApi.cardInfo()
      .then((info) => {
        if (!cancelled) setState({ key, info: info.card_number && info.card_holder ? info : null });
      })
      .catch(() => {
        if (!cancelled) setState({ key, info: null });
      });
    return () => { cancelled = true; };
  }, [key]);

  const current = state?.key === key ? state : null;
  const status: CardStatus = !user ? 'login' : !current ? 'loading' : current.info ? 'ready' : 'error';
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { info: current?.info ?? null, status, reload };
}
