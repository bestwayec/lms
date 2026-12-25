import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { api, getTokens } from '../lib/api';
import { Ctx, ensureLocaleLoaded, readStoredLang, storeLang, translate, type AppLang } from './LangContext';

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<AppLang>(readStoredLang);
  const [localeTick, setLocaleTick] = useState(0);

  useEffect(() => {
    let alive = true;
    void ensureLocaleLoaded(lang).then((loaded) => {
      if (alive && loaded) setLocaleTick((v) => v + 1);
    });
    return () => {
      alive = false;
    };
  }, [lang]);

  const t = useCallback(
    (key: string, fallback?: string) => translate(key, lang, fallback),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [lang, localeTick],
  );

  // Update document.documentElement.lang when language changes
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  // Listen for server profile language adoption on fresh devices / Telegram Mini App login
  useEffect(() => {
    const onSync = (e: Event) => {
      const next = (e as CustomEvent<string>).detail;
      if (next === 'uz' || next === 'ru' || next === 'en') {
        setLangState(next);
      }
    };
    window.addEventListener('grandec-lang-sync', onSync);
    return () => window.removeEventListener('grandec-lang-sync', onSync);
  }, []);

  const setLang = useCallback(
    (next: AppLang) => {
      setLangState(next);
      storeLang(next);
      // Sync to profile so backend emails / locale views honor the choice.
      if (!getTokens().access && !getTokens().refresh) return;
      void api('/api/auth/me/', {
        method: 'PATCH',
        body: JSON.stringify({ language: next }),
      }).catch(() => undefined);
    },
    [],
  );

  return <Ctx.Provider value={{ t, lang, setLang }}>{children}</Ctx.Provider>;
}

