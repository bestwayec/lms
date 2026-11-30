import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { useTheme } from '../theme/themeState';
import { canTeach, isPlatformAdmin, TelegramAuth } from '../lib/api';
import { TmaApi } from './tma/api';
import type { TmaProfile } from './tma/api';
import { loadTelegramScript, tg } from './tma/telegram';
import Home from './tma/Home';
import './tma/Tma.css';
import Brand from '../components/Brand';

const TestFlow = lazy(() => import('./tma/TestFlow'));
const TestsTab = lazy(() => import('./tma/TestsTab'));
const ClassroomTab = lazy(() => import('./tma/ClassroomTab'));
const LeaderboardTab = lazy(() => import('./tma/LeaderboardTab'));
const ProfileTab = lazy(() => import('./tma/ProfileTab'));

/** Bot username fallback for the "open in Telegram" link (mirrors settings.TELEGRAM_BOT_NAME default). */
const BOT_USERNAME = 'uz_essaygrader_bot';

type Boot = 'boot' | 'outside' | 'authing' | 'ready' | 'error';
type Tab = 'home' | 'tests' | 'classroom' | 'leaderboard' | 'profile';

/**
 * Dedicated Telegram Mini App (routes /tma + /tma/, public).
 * Old tma/index.html parity: dark mini-app shell, bottom tabs, test player,
 * essay writer — all over /tma/api/* JSON. NOT the full website.
 */
export default function Tma() {
  const { user, loginWithTelegram } = useAuth();
  const { t, setLang } = useLang();
  const { resolvedTheme: appThemeResolved } = useTheme();
  const [tgColorScheme, setTgColorScheme] = useState<'light' | 'dark' | null>(() => tg()?.colorScheme ?? null);
  const [boot, setBoot] = useState<Boot>('boot');
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<TmaProfile | null>(null);
  const [tab, setTab] = useState<Tab>('home');
  const [activeTestId, setActiveTestId] = useState<number | null>(null);
  const backHandlerRef = useRef<(() => void) | null>(null);

  const isDark = (tgColorScheme ?? appThemeResolved) === 'dark';
  const isAdmin = isPlatformAdmin(user) || profile?.user?.role === 'admin' || profile?.user?.role === 'superadmin';
  const isTeacher = !isAdmin && (canTeach(user) || profile?.user?.role === 'teacher');
  const roleKind: 'admin' | 'teacher' | 'student' = isAdmin ? 'admin' : isTeacher ? 'teacher' : 'student';

  const setBackHandler = useCallback((fn: (() => void) | null) => {
    backHandlerRef.current = fn;
  }, []);

  // Sync Telegram BackButton with the registered handler (every render).
  useEffect(() => {
    const bb = tg()?.BackButton;
    if (!bb) return;
    const h = backHandlerRef.current;
    if (!h) {
      bb.hide();
      return;
    }
    bb.show();
    bb.onClick(h);
    return () => {
      bb.offClick(h);
      bb.hide();
    };
  });

  useEffect(() => {
    let cancelled = false;
    const timeoutId = setTimeout(() => {
      if (!cancelled) {
        setError("Telegram Mini App ma'lumotlari yuklanmadi yoki tarmoq javob bermadi.");
        setBoot((current) => (current === 'boot' || current === 'authing' ? 'error' : current));
      }
    }, 5000);

    (async () => {
      await loadTelegramScript();
      if (cancelled) return;
      const wa = tg();
      const rawLang = wa?.initDataUnsafe?.user?.language_code?.toLowerCase();
      if (rawLang) {
        const detected = rawLang.startsWith('ru') ? 'ru' : rawLang.startsWith('en') ? 'en' : 'uz';
        setLang(detected);
      }
      const initData = wa?.initData ?? '';
      if (!wa || !initData) {
        clearTimeout(timeoutId);
        setBoot(user ? 'ready' : 'outside');
        return;
      }
      try {
        wa.ready();
        wa.expand();
        const waScheme = wa.colorScheme;
        setTgColorScheme(waScheme ?? null);
        const darkNow = (waScheme ?? appThemeResolved) === 'dark';
        const tp = wa.themeParams;
        try {
          wa.setHeaderColor(tp?.header_bg_color || (darkNow ? '#0B1220' : '#FFFFFF'));
          wa.setBackgroundColor(tp?.bg_color || (darkNow ? '#0F172A' : '#F8FAFC'));
        } catch {
          /* older clients — ignore */
        }
      } catch {
        /* non-critical */
      }
      setBoot('authing');
      try {
        const data = await TelegramAuth.loginWithInitData(initData);
        if (cancelled) return;
        if (!data.tokens || !data.user) throw new Error('Telegram auth failed');
        loginWithTelegram(data.tokens, data.user);
        clearTimeout(timeoutId);

        // Immediate responsive transition: construct baseline profile so UI renders with 0 delay
        const u = data.user as { id?: number | string; email?: string; full_name?: string; role?: string };
        setProfile((prev) => prev ?? {
          user: {
            id: Number(u.id) || 0,
            email: String(u.email || ''),
            full_name: String(u.full_name || ''),
            role: String(u.role || 'student'),
          },
          stats: {
            tests_taken: 0,
            tests_passed: 0,
            certificates: 0,
            total_xp: 0,
            essays_written: 0,
          },
        });
        setBoot('ready');

        // Clear stale un-scoped or previous-account caches on Telegram session bind
        try {
          const prevUid = localStorage.getItem('tma_cached_uid');
          const nextUid = String(u.id || '');
          if (prevUid && prevUid !== nextUid) {
            localStorage.removeItem('tma_cached_tests');
            localStorage.removeItem('tma_cached_results');
            localStorage.removeItem('tma_cached_topics');
            localStorage.removeItem('tma_cached_profile');
          }
          if (nextUid) localStorage.setItem('tma_cached_uid', nextUid);
        } catch {
          /* ignore storage quota */
        }

        // Refresh stats concurrently in background without blocking screen render
        TmaApi.profile().then((prof) => {
          if (!cancelled && prof) {
            setProfile(prof);
            try {
              localStorage.setItem('tma_cached_profile', JSON.stringify(prof));
            } catch {
              /* ignore storage quota */
            }
          }
        }).catch(() => undefined);
      } catch (e) {
        if (cancelled) return;
        clearTimeout(timeoutId);
        setError(e instanceof Error ? e.message : 'Telegram auth failed');
        setBoot('error');
      }
    })();
    return () => {
      cancelled = true;
      clearTimeout(timeoutId);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const lastProfileRefreshRef = useRef<number>(0);

  // Refresh header stats cleanly (forced after exam exit; throttled >= 30s on tab switches).
  const refreshProfile = useCallback((force = false) => {
    const now = Date.now();
    if (!force && now - lastProfileRefreshRef.current < 30_000) return;
    lastProfileRefreshRef.current = now;
    TmaApi.profile().then(setProfile).catch(() => undefined);
  }, []);

  const openTest = (id: number) => {
    backHandlerRef.current = null;
    setActiveTestId(id);
  };

  const exitFlow = () => {
    backHandlerRef.current = null;
    setActiveTestId(null);
    refreshProfile(true);
  };

  const switchTab = (next: Tab) => {
    backHandlerRef.current = null;
    setActiveTestId(null);
    setTab(next);
    refreshProfile(false);
  };

  if (boot === 'boot' || boot === 'authing') {
    return (
      <div className={`tma-root ${isDark ? 'is-dark' : ''}`} data-theme={isDark ? 'dark' : 'light'}>
        <div className="tma-auth">
          <div>
            <div className="tma-spin" />
            <p className="tma-muted tma-center">{t('tma_checking')}</p>
          </div>
        </div>
      </div>
    );
  }

  if (boot === 'outside') {
    return (
      <div className={`tma-root ${isDark ? 'is-dark' : ''}`} data-theme={isDark ? 'dark' : 'light'}>
        <div className="tma-auth">
          <div className="tma-auth-card" style={{ maxWidth: 360, textAlign: 'center', padding: '24px 20px' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 14 }}><Brand /></div>
            <p className="tma-muted" style={{ marginBottom: 20 }}>{t('tma_open_in_telegram')}</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <a
                className="tma-btn tma-btn-hl"
                href={`https://t.me/${BOT_USERNAME}`}
                target="_blank"
                rel="noreferrer"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  minHeight: 48,
                  textDecoration: 'none',
                  boxSizing: 'border-box',
                }}
              >
                {t('tma_open_in_bot')}
              </a>
              <button
                type="button"
                className="tma-btn tma-btn-card"
                onClick={() => window.open(window.location.origin, '_blank')}
                style={{ width: '100%' }}
              >
                🌐 {t('tma_open_in_browser')}
              </button>
              <button
                type="button"
                className="tma-btn tma-btn-card"
                onClick={() => window.location.reload()}
                style={{ width: '100%' }}
              >
                🔄 {t('tma_retry')}
              </button>
            </div>
            <p className="tma-muted" style={{ marginTop: 16 }}>
              <Link to="/login" style={{ color: 'var(--tma-hl)' }}>{t('login_with_telegram')}</Link>
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (boot === 'error') {
    return (
      <div className={`tma-root ${isDark ? 'is-dark' : ''}`} data-theme={isDark ? 'dark' : 'light'}>
        <div className="tma-auth">
          <div className="tma-auth-card" style={{ maxWidth: 360, textAlign: 'center', padding: '24px 20px' }}>
            <div style={{ fontSize: 36, marginBottom: 8 }}>⚠️</div>
            <h1 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 8px' }}>{t('tma_error_title')}</h1>
            <p style={{ color: 'var(--danger-text)', fontSize: '0.9rem', marginBottom: 20, lineHeight: 1.5 }}>
              {error || t('tma_auth_error_fallback')}
            </p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <button
                type="button"
                className="tma-btn tma-btn-hl"
                onClick={() => window.location.reload()}
                style={{ width: '100%' }}
              >
                🔄 {t('tma_retry')}
              </button>
              <button
                type="button"
                className="tma-btn tma-btn-card"
                onClick={() => window.open(window.location.origin, '_blank')}
                style={{ width: '100%' }}
              >
                🌐 {t('tma_open_in_browser')}
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const firstName = user?.first_name || (user?.full_name ?? '').split(' ')[0] || '';
  const inFlow = activeTestId !== null;

  return (
    <div className={`tma-root ${isDark ? 'is-dark' : ''}`} data-theme={isDark ? 'dark' : 'light'}>
      <div className="tma-wrap">
        <header className="tma-header">
          <div className="tma-header__brand">
            <Brand size="sm" />
          </div>
          <span className="tma-xp">
            {roleKind === 'admin'
              ? '👑 Admin'
              : roleKind === 'teacher'
              ? '👨‍🏫 Ustoz'
              : `⚡ ${profile?.stats.total_xp ?? 0} XP`}
          </span>
        </header>

        <main className="tma-main">
          <Suspense fallback={<div className="tma-spin" style={{ margin: '48px auto' }} />}>
            {inFlow ? (
              <TestFlow testId={activeTestId} onExit={exitFlow} setBackHandler={setBackHandler} />
            ) : tab === 'home' ? (
              <>
              <h1 className="tma-greet">{firstName ? `${t('tma_greeting')}, ${firstName}!` : t('dashboard')}</h1>
              <Home
                profile={profile}
                role={roleKind}
                onProfileLoaded={setProfile}
                onOpenTest={openTest}
                onNavigateClassroom={() => switchTab('classroom')}
              />
              </>
            ) : tab === 'tests' ? (
              <TestsTab onOpenTest={openTest} setBackHandler={setBackHandler} />
            ) : tab === 'classroom' ? (
              <ClassroomTab onOpenTest={openTest} />
            ) : tab === 'leaderboard' ? (
              <LeaderboardTab />
            ) : (
              <ProfileTab profile={profile} />
            )}
          </Suspense>
        </main>

        {!inFlow && (
          <nav className="tma-nav" aria-label="GRANDEC">
            <div className="tma-nav-inner">
              <button className={tab === 'home' ? 'on' : ''} onClick={() => switchTab('home')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" /></svg>
                <span>{t('tma_nav_home')}</span>
              </button>
              <button className={tab === 'tests' ? 'on' : ''} onClick={() => switchTab('tests')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>
                <span>{t('tma_nav_tests')}</span>
              </button>
              <button className={tab === 'classroom' ? 'on' : ''} onClick={() => switchTab('classroom')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" /></svg>
                <span>{t('tma_nav_classroom')}</span>
              </button>
              <button className={tab === 'leaderboard' ? 'on' : ''} onClick={() => switchTab('leaderboard')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6" /></svg>
                <span>{t('tma_nav_rating')}</span>
              </button>
              <button className={tab === 'profile' ? 'on' : ''} onClick={() => switchTab('profile')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" /></svg>
                <span>{t('tma_nav_profile')}</span>
              </button>
            </div>
          </nav>
        )}
      </div>
    </div>
  );
}
