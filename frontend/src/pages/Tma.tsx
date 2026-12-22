import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { useTheme } from '../theme/themeState';
import { canTeach, isPlatformAdmin } from '../lib/api';
import LanguageSwitcher from '../components/LanguageSwitcher';
import { Sun, Moon } from 'lucide-react';
import { TmaApi } from './tma/api';
import type { TmaProfile } from './tma/api';
import { hasTelegramLaunch, tg } from './tma/telegram';
import FooterCredit from '../components/FooterCredit';
import { useKeyboardOpen, useVisualViewport } from '../lib/useVisualViewport';
import { isValidSubject, type Subject } from '../lib/useSubject';
import Home from './tma/Home';

import './tma/Tma.css';
import Brand from '../components/Brand';

const TestFlow = lazy(() => import('./tma/TestFlow'));
const UzbekPanel = lazy(() => import('./tma/UzbekPanel'));
const TestsTab = lazy(() => import('./tma/TestsTab'));
const ClassroomTab = lazy(() => import('./tma/ClassroomTab'));
const ResultsTab = lazy(() => import('./tma/ResultsTab'));
const ProfileTab = lazy(() => import('./tma/ProfileTab'));

/** Bot username fallback for the "open in Telegram" link (mirrors settings.TELEGRAM_BOT_NAME default). */
const BOT_USERNAME = 'uz_essaygrader_bot';

type Tab = 'home' | 'tests' | 'classroom' | 'results' | 'profile';

/**
 * Dedicated Telegram Mini App (routes /tma + /tma/, public).
 * Old tma/index.html parity: dark mini-app shell, bottom tabs, test player,
 * essay writer — all over /tma/api/* JSON. NOT the full website.
 */
export default function Tma() {
  const { user, loading, error } = useAuth();
  const { hash, search } = useLocation();
  const { t } = useLang();
  const { resolvedTheme: appThemeResolved, setTheme } = useTheme();
  const [tgColorScheme, setTgColorScheme] = useState<'light' | 'dark' | null>(() => tg()?.colorScheme ?? null);
  const [profile, setProfile] = useState<TmaProfile | null>(null);
  const params = new URLSearchParams(search);
  const legacyRoute = hash.match(/^#\/([a-z]+)(?:\/(\d+))?/);
  const startParam = params.get('tgWebAppStartParam') || tg()?.initDataUnsafe?.start_param || '';
  const destination = params.get('tab') || legacyRoute?.[1];
  const [tab, setTab] = useState<Tab>(() => {
    if (destination === 'classroom' || destination === 'homework') return 'classroom';
    if (destination === 'tests' || params.has('essay')) return 'tests';
    if (destination === 'results' || destination === 'profile') return destination;
    return 'home';
  });
  const [testsInitialMode, setTestsInitialMode] = useState<'all' | 'essays'>(() =>
    params.has('essay') ? 'essays' : 'all',
  );
  const [joinCode, setJoinCode] = useState('');
  const [subjectCenter, setSubjectCenter] = useState<Exclude<Subject, 'english'> | null>(() => (
    isValidSubject(destination) && destination !== 'english' ? destination : null
  ));
  const closeSubjectCenter = useCallback(() => setSubjectCenter(null), []);
  const [activeTestId, setActiveTestId] = useState<number | null>(() => {
    const id = Number(params.get('test') || (legacyRoute?.[1] === 'tests' && legacyRoute[2]));
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  });
  const initialStartParam = useRef(startParam);
  useEffect(() => {
    const value = initialStartParam.current || startParam;
    const group = value.match(/^group_([A-Za-z0-9_-]{1,80})$/);
    if (group && !destination) {
      setJoinCode(group[1]);
      setTab('classroom');
    }
    const test = value.match(/^(?:test|exam)_(\d+)$/);
    if (test && !params.has('test') && !legacyRoute?.[2]) {
      const id = Number(test[1]);
      if (Number.isSafeInteger(id) && id > 0) setActiveTestId(id);
    }
    if (/^(?:hw|homework)_\d+$/.test(value) && !destination) {
      setTab('tests');
      setTestsInitialMode('all');
    }
    if (/^essay_\d+$/.test(value) && !destination) {
      setTab('tests');
      setTestsInitialMode('essays');
    }
  // The SDK may populate the initial launch destination after the first render.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startParam]);
  const [backHandler, registerBackHandler] = useState<(() => void) | null>(null);
  const keyboardOpen = useKeyboardOpen();
  useVisualViewport(true);

  const isDark = (tgColorScheme ?? appThemeResolved) === 'dark';
  const isAdmin = isPlatformAdmin(user) || profile?.user?.role === 'admin' || profile?.user?.role === 'superadmin';
  const isTeacher = !isAdmin && (canTeach(user) || profile?.user?.role === 'teacher');
  const roleKind: 'admin' | 'teacher' | 'student' = isAdmin ? 'admin' : isTeacher ? 'teacher' : 'student';

  const setBackHandler = useCallback((handler: (() => void) | null) => {
    registerBackHandler(() => handler);
  }, []);

  useEffect(() => {
    if (loading) return;
    const app = tg();
    const updateTheme = () => setTgColorScheme(app?.colorScheme ?? null);
    updateTheme();
    app?.onEvent?.('themeChanged', updateTheme);
    return () => app?.offEvent?.('themeChanged', updateTheme);
  }, [loading]);

  const lastProfileRefreshRef = useRef<number>(0);
  const [sessionExpired, setSessionExpired] = useState(false);

  useEffect(() => {
    const onExpired = () => setSessionExpired(true);
    window.addEventListener('grandec:auth-expired', onExpired);
    return () => window.removeEventListener('grandec:auth-expired', onExpired);
  }, []);

  // Refresh header stats cleanly (forced after exam exit; throttled >= 30s on tab switches).
  const refreshProfile = useCallback((force = false) => {
    const now = Date.now();
    if (!force && now - lastProfileRefreshRef.current < 30_000) return;
    lastProfileRefreshRef.current = now;
    TmaApi.profile().then(setProfile).catch(() => undefined);
  }, []);

  const openTest = useCallback((id: number) => setActiveTestId(id), []);

  const exitFlow = useCallback(() => {
    setActiveTestId(null);
    refreshProfile(true);
  }, [refreshProfile]);

  const switchTab = useCallback((next: Tab) => {
    setActiveTestId(null);
    setSubjectCenter(null);
    setTab(next);
    window.scrollTo({ top: 0 });
    refreshProfile(false);
  }, [refreshProfile]);

  useEffect(() => {
    const button = tg()?.BackButton;
    if (!button || loading || !user) return;
    const handler = backHandler ?? (activeTestId ? exitFlow : tab !== 'home' ? () => switchTab('home') : null);
    if (!handler) return;
    button.show();
    button.onClick(handler);
    return () => {
      button.offClick(handler);
      button.hide();
    };
  }, [activeTestId, backHandler, exitFlow, loading, switchTab, tab, user]);

  if (loading) {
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

  if (!user && !hasTelegramLaunch()) {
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
              <a href="/login" target={window.self !== window.top ? "_blank" : undefined} rel="noopener noreferrer" style={{ color: 'var(--tma-hl)' }}>{t('login_with_telegram')}</a>
            </p>
            <FooterCredit compact />
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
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
            <FooterCredit compact />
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
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
            <LanguageSwitcher />
            <button
              type="button"
              className="tma-icon-pill"
              aria-label={t('lp2_theme')}
              onClick={() => setTheme(isDark ? 'light' : 'dark')}
            >
              {isDark ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
            </button>
            {(roleKind !== 'student' || profile) && <span className="tma-xp">
              {roleKind === 'admin'
                ? 'Admin'
                : roleKind === 'teacher'
                ? 'Ustoz'
                : `${profile?.stats.total_xp ?? 0} XP`}
            </span>}
          </div>
        </header>

        <main className="tma-main" id="main-content" tabIndex={-1}>
          <Suspense fallback={<div className="tma-spin" style={{ margin: '48px auto' }} />}>
            {inFlow ? (
              <TestFlow testId={activeTestId} onExit={exitFlow} setBackHandler={setBackHandler} />
            ) : tab === 'home' && subjectCenter ? (
              <UzbekPanel key={subjectCenter} subject={subjectCenter} onPickSubject={setSubjectCenter}
                onOpenTest={openTest} onOpenClassroom={() => switchTab('classroom')}
                onOpenResults={() => switchTab('results')} setBackHandler={setBackHandler} onBack={closeSubjectCenter} />
            ) : tab === 'home' ? (
              <>
              <h1 className="tma-greet">{firstName ? `${t('tma_greeting')}, ${firstName}!` : t('dashboard')}</h1>
              <Home
                profile={profile}
                role={roleKind}
                onProfileLoaded={setProfile}
                onOpenTest={openTest}
                onNavigateClassroom={() => switchTab('classroom')}
                onNavigateSubjects={roleKind === 'student' ? () => setSubjectCenter('uzbek') : undefined}
                onOpenResultsTab={() => switchTab('results')}
                onOpenEssay={() => {
                  setTestsInitialMode('essays');
                  switchTab('tests');
                }}
              />
              </>
            ) : tab === 'tests' ? (
              <TestsTab onOpenTest={openTest} setBackHandler={setBackHandler} initialMode={testsInitialMode} />
            ) : tab === 'classroom' ? (
              <ClassroomTab onOpenTest={openTest} initialCode={joinCode} />
            ) : tab === 'results' ? (
              <ResultsTab />
            ) : (
              <ProfileTab profile={profile} />
            )}
          </Suspense>
          {!inFlow && <FooterCredit compact />}
        </main>

        {!inFlow && !keyboardOpen && (
          <nav className="tma-nav" aria-label="GRANDEC">
            <div className="tma-nav-inner">
              <button className={tab === 'home' ? 'on' : ''} aria-current={tab === 'home' ? 'page' : undefined} onClick={() => switchTab('home')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" /></svg>
                <span>{t('tma_nav_home')}</span>
              </button>
              <button className={tab === 'tests' ? 'on' : ''} aria-current={tab === 'tests' ? 'page' : undefined} onClick={() => switchTab('tests')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>
                <span>{t('tma_nav_tests')}</span>
              </button>
              <button className={tab === 'classroom' ? 'on' : ''} aria-current={tab === 'classroom' ? 'page' : undefined} onClick={() => switchTab('classroom')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" /></svg>
                <span>{t('tma_nav_classroom')}</span>
              </button>
              <button className={tab === 'results' ? 'on' : ''} aria-current={tab === 'results' ? 'page' : undefined} onClick={() => switchTab('results')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6" /></svg>
                <span>{t('tma_nav_results')}</span>
              </button>
              <button className={tab === 'profile' ? 'on' : ''} aria-current={tab === 'profile' ? 'page' : undefined} onClick={() => switchTab('profile')}>
                <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" /></svg>
                <span>{t('tma_nav_profile')}</span>
              </button>
            </div>
          </nav>
        )}
        {sessionExpired && (
          <div
            role="alertdialog"
            aria-modal="true"
            aria-label={t('tma_session_expired_title', 'Sessiya muddati tugadi')}
            style={{
              position: 'fixed',
              inset: 0,
              zIndex: 9999,
              background: 'rgba(10, 15, 28, 0.86)',
              backdropFilter: 'blur(8px)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              padding: 20,
            }}
          >
            <div className="tma-auth-card" style={{ maxWidth: 360, width: '100%', textAlign: 'center', padding: '24px 20px' }}>
              <div style={{ fontSize: 36, marginBottom: 8 }}>🔒</div>
              <h2 style={{ fontSize: 19, fontWeight: 800, margin: '0 0 8px' }}>
                {t('tma_session_expired_title', 'Sessiya muddati tugadi')}
              </h2>
              <p className="tma-muted" style={{ fontSize: '0.9rem', marginBottom: 18, lineHeight: 1.5 }}>
                {t('tma_session_expired_body', 'Xavfsizlik uchun kirish muddati yakunlandi. Davom etish uchun ilovani qayta yuklang.')}
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <button
                  type="button"
                  className="tma-btn tma-btn-hl"
                  onClick={() => window.location.reload()}
                  style={{ width: '100%' }}
                >
                  🔄 {t('tma_retry', 'Qayta yuklash')}
                </button>
                <a
                  className="tma-btn tma-btn-card"
                  href={`https://t.me/${BOT_USERNAME}`}
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    minHeight: 44,
                    textDecoration: 'none',
                    boxSizing: 'border-box',
                  }}
                >
                  {t('tma_open_in_bot', 'Telegram botga o‘tish')}
                </a>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
