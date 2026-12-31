import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  BarChart3,
  BookOpenCheck,
  Clock,
  Lock,
  PlayCircle,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Trophy,
} from 'lucide-react';
import LimitExceededModal from '../components/LimitExceededModal';
import QuickCodeRedeemCard from '../components/QuickCodeRedeemCard';
import TeacherCodeUnlockModal from '../components/TeacherCodeUnlockModal';
import ErrorNotebookPanel from '../components/ErrorNotebookPanel';
import NationalMockPanel from '../components/NationalMockPanel';
import MockCodeCard from '../components/MockCodeCard';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';
import { formatContextPillLabel } from '../ecosystem/subjectState';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Billing, DashboardApi, ErrorNotebookApi, MockTests, type ApiError, type BillingEntitlement } from '../lib/api';
import { listTestsPage, type TestListItem } from '../lib/testing';
import { paywallSubject, type PaywallSubject } from '../lib/paywall';
import { listState } from '../lib/listState';
import { isValidSubject, useSubject, type Subject } from '../lib/useSubject';
import { useVisualViewport } from '../lib/useVisualViewport';

const PAGE_SIZE = 20;

type SubjectFilter = 'all' | Subject;
type Category =
  | 'all'
  | 'topic_test'
  | 'attestatsiya'
  | 'milliy'
  | 'full_mock'
  | 'classroom_quiz'
  | 'adabiyot'
  | 'ielts'
  | 'multilevel';

interface MyStatus {
  state: 'none' | 'in_progress' | 'done';
  route?: string;
  result_id?: number;
  percentage?: number;
  correct?: number;
  total?: number;
}

type Item = TestListItem & {
  section_names?: string[];
  my_status?: MyStatus;
  has_access?: boolean;
  access_reason?: string;
  subscription_price_uzs?: number;
  can_redeem_teacher_code?: boolean;
};
const EMPTY_ITEMS: Item[] = [];

const lower = (v: unknown) => String(v ?? '').toLowerCase();
const isEnglishTest = (i: Item) =>
  lower(i.subject) === 'english' ||
  ['ielts', 'ielts_mock', 'cefr_multilevel', 'english_diagnostic'].includes(lower(i.exam_type)) ||
  /ielts|multi-level|cefr/.test(lower(i.title) + lower(i.course_title) + lower(i.mock_code));
const isIelts = (i: Item) => /ielts/.test(lower(i.title) + lower(i.course_title) + lower(i.mock_code) + lower(i.exam_type));
const isMultiLevel = (i: Item) => lower(i.exam_type) === 'cefr_multilevel' || /multi-level|cefr/.test(lower(i.title) + lower(i.course_title));
const isAttest = (i: Item) =>
  i.assessment_category === 'attestation' ||
  ['#mock-attest2026', 'mock-attest2026'].includes(lower(i.mock_code)) ||
  i.category_slug === 'attestatsiya' ||
  lower(i.title).includes('attestatsiya');
const isAdabiyot = (i: Item) => /adabiyot|mumtoz/.test(lower(i.title) + lower(i.course_title));
const isMilliy = (i: Item) =>
  i.assessment_category === 'national_cert' ||
  i.assessment_category === 'full_mock' ||
  i.category_slug === 'milliy-sertifikat' ||
  /milliy|bmb/.test(lower(i.title) + lower(i.course_title));
const isTopicTest = (i: Item) =>
  i.assessment_category === 'topic_test' || /mavzu|topic/.test(lower(i.title) + lower(i.course_title));
const isFullMock = (i: Item) =>
  i.assessment_category === 'full_mock' || /full mock|full-mock/.test(lower(i.title) + lower(i.course_title));
const isClassroomQuiz = (i: Item) =>
  i.assessment_category === 'classroom_quiz' || Boolean((i as Record<string, unknown>).is_classroom_assigned);

const isMock4 = (i: Item) => lower(i.mock_code) === '#mock-bmb04' || /mock #4|mock 4/.test(lower(i.title));
const isDiagnostic = (i: Item) =>
  ['#mock-bmb-diagnostic', 'mock-shukurov', 'mock-bmb-diagnostic', '#mock-shukurov'].includes(lower(i.mock_code)) ||
  /shukurov|bmb rasmiy mock|diagnostic/.test(lower(i.title));

const CATEGORIES: Record<SubjectFilter, Category[]> = {
  all: ['all', 'topic_test', 'full_mock', 'milliy', 'attestatsiya', 'ielts', 'multilevel', 'classroom_quiz'],
  uzbek: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock', 'classroom_quiz', 'adabiyot'],
  english: ['all', 'ielts', 'multilevel', 'topic_test', 'full_mock'],
  biology: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
  chemistry: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
  law: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
};

function resolveItemSubject(i: Item): Subject {
  const s = lower(i.subject);
  if (s === 'english' || isEnglishTest(i)) return 'english';
  if (s === 'chemistry') return 'chemistry';
  if (s === 'biology') return 'biology';
  if (s === 'law') return 'law';
  if (lower(i.title).includes('kimyo') || lower(i.mock_code).includes('chem')) return 'chemistry';
  if (lower(i.title).includes('biolog') || lower(i.mock_code).includes('bio')) return 'biology';
  if (lower(i.title).includes('huquq') || lower(i.mock_code).includes('law')) return 'law';
  return 'uzbek';
}

function cleanTitle(raw: string | undefined): string {
  return String(raw ?? '')
    .replace(/#?MOCK-[A-Z0-9_-]+/gi, '')
    .replace(/^[-–—:() ]+|[-–—:() ]+$/g, '')
    .trim();
}

function SkeletonCard() {
  return (
    <div className="st-card tl-card" aria-hidden="true">
      <div className="ui-skel ui-skel-line" style={{ width: '70%', height: 16 }} />
      <div className="ui-skel ui-skel-line" style={{ width: '45%' }} />
      <div className="ui-skel" style={{ height: 44, marginTop: 12, borderRadius: 12 }} />
    </div>
  );
}

export default function Tests() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { user } = useAuth();
  const activeSubject = useSubject();
  const selectedParam = searchParams.get('subject');
  const subjectFilter: SubjectFilter = isValidSubject(selectedParam) ? selectedParam : activeSubject;

  const dashboardSubject: Subject = subjectFilter;

  const practiceSkill = searchParams.get('skill') || '';
  const practiceType = searchParams.get('type') || '';
  const practiceMode = searchParams.get('mode') || '';
  const isPracticeActive = Boolean(practiceMode === 'practice' || practiceSkill || practiceType);

  const [entitlement, setEntitlement] = useState<BillingEntitlement | null>(null);
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [loaded, setLoaded] = useState<{
    key: string;
    tests: Item[];
    count: number | null;
    hasNext: boolean;
    error: string | null;
  } | null>(null);
  const loadKey = JSON.stringify([page, subjectFilter, reload, lang]);
  const current = loaded?.key === loadKey ? loaded : null;
  const tests = current?.tests ?? EMPTY_ITEMS;
  const count = current?.count ?? null;
  const hasNext = current?.hasNext ?? false;
  const loading = !current;
  const err = current?.error ?? null;
  const [resume, setResume] = useState<{ title: string; route: string } | null>(null);
  // Deep links from BottomNav/Navbar (e.g. /tests?category=full_mock for "Mock") preselect the category filter.
  const categoryParam = searchParams.get('category');
  const [category, setCategory] = useState<Category>(() =>
    categoryParam && (CATEGORIES[subjectFilter] as readonly string[]).includes(categoryParam)
      ? (categoryParam as Category)
      : 'all',
  );
  const [query, setQuery] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [filterOpen, setFilterOpen] = useState(false);
  const [mockBusy, setMockBusy] = useState(false);
  const [mockErr, setMockErr] = useState<string | null>(null);
  const [limitOpen, setLimitOpen] = useState(false);
  const [limitSubject, setLimitSubject] = useState<PaywallSubject | undefined>();
  const [unlockTarget, setUnlockTarget] = useState<Item | null>(null);
  const [dueErrorsCount, setDueErrorsCount] = useState<number>(0);
  const activeTab: 'catalog' | 'mocks' | 'errors' =
    searchParams.get('tab') === 'errors'
      ? 'errors'
      : searchParams.get('tab') === 'mocks'
        ? 'mocks'
        : 'catalog';
  useVisualViewport(filterOpen);

  const isStudent = user?.role === 'student';
  const isStaff = user?.role === 'admin' || user?.role === 'teacher' || user?.role === 'center_admin';
  const isFreeUser =
    isStudent && (!entitlement || (!entitlement.is_paid && !entitlement.is_sponsored && entitlement.source !== 'override'));

  useEffect(() => {
    Billing.entitlement()
      .then(setEntitlement)
      .catch(() => setEntitlement(null));
  }, []);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    ErrorNotebookApi.list({ subject: subjectFilter })
      .then((res) => {
        if (alive) setDueErrorsCount(Number(res.due_count || 0));
      })
      .catch(() => {
        if (alive) setDueErrorsCount(0);
      });
    return () => {
      alive = false;
    };
  }, [user, subjectFilter]);

  const setActiveTab = (next: 'catalog' | 'mocks' | 'errors') => {
    const nextParams = new URLSearchParams(searchParams);
    if (next === 'errors') nextParams.set('tab', 'errors');
    else if (next === 'mocks') nextParams.set('tab', 'mocks');
    else nextParams.delete('tab');
    setSearchParams(nextParams);
  };

  const [previousFilter, setPreviousFilter] = useState<SubjectFilter>(subjectFilter);
  if (subjectFilter !== previousFilter) {
    setPreviousFilter(subjectFilter);
    setCategory('all');
    setQuery('');
    setDifficulty('');
    setResume(null);
    setPage(1);
  }

  useEffect(() => {
    let alive = true;
    const apiSubject = subjectFilter;
    listTestsPage(page, apiSubject)
      .then((p) => {
        if (!alive) return;
        setLoaded({
          key: loadKey,
          tests: (p.results ?? []) as Item[],
          count: p.count ?? (p.results ?? []).length,
          hasNext: Boolean(p.next),
          error: null,
        });
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setLoaded({
          key: loadKey,
          tests: [],
          count: null,
          hasNext: false,
          error: e instanceof Error ? e.message : t('err_retry_js'),
        });
      });
    return () => {
      alive = false;
    };
  }, [page, subjectFilter, loadKey, t]);

  useEffect(() => {
    if (!isStudent) return;
    let alive = true;
    DashboardApi.get(dashboardSubject)
      .then((d) => alive && setResume(d.resume ? { title: d.resume.title, route: d.resume.route } : null))
      .catch(() => alive && setResume(null));
    return () => {
      alive = false;
    };
  }, [dashboardSubject, isStudent]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = tests.filter((i) => {
      if (q && !(lower(i.title).includes(q) || lower(i.course_title).includes(q))) return false;
      if (difficulty && String(i.difficulty ?? '') !== difficulty) return false;
      const resolved = resolveItemSubject(i);
      if (resolved !== subjectFilter) return false;
      switch (category) {
        case 'topic_test':
          return isTopicTest(i);
        case 'full_mock':
          return isFullMock(i);
        case 'classroom_quiz':
          return isClassroomQuiz(i);
        case 'ielts':
          return isIelts(i);
        case 'multilevel':
          return isMultiLevel(i);
        case 'adabiyot':
          return isAdabiyot(i);
        case 'attestatsiya':
          return isAttest(i);
        case 'milliy':
          return isMilliy(i) || isMock4(i) || isDiagnostic(i);
        default:
          return true;
      }
    });

    if (!isPracticeActive) return filtered;

    const sk = practiceSkill.trim().toLowerCase();
    const tp = practiceType.trim().toLowerCase();
    const scoreItem = (i: Item): number => {
      const hay = `${lower(i.title)} ${lower(i.course_title)} ${(i.section_names || []).map(lower).join(' ')} ${lower(i.category_slug)}`;
      let pts = 0;
      if (sk && hay.includes(sk)) pts += 2;
      if (tp && hay.includes(tp)) pts += 2;
      if (i.my_status?.state !== 'done') pts += 1;
      return pts;
    };
    const exactMatches = filtered.filter((i) => scoreItem(i) >= 2);
    if (exactMatches.length > 0) {
      return [...exactMatches].sort((a, b) => scoreItem(b) - scoreItem(a));
    }
    return [...filtered].sort((a, b) => scoreItem(b) - scoreItem(a));
  }, [tests, query, difficulty, subjectFilter, category, isPracticeActive, practiceSkill, practiceType]);

  const join = useCallback(
    async (code: string) => {
      const raw = code.trim();
      if (!raw) {
        setMockErr(t('mockcode_empty'));
        return;
      }
      setMockBusy(true);
      setMockErr(null);
      try {
        const res = await MockTests.join(raw);
        if (res?.attempt_id) navigate(`/take/${res.attempt_id}`);
        else if (res?.test_id) navigate(`/tests/${res.test_id}`);
      } catch (e) {
        const detail = (e as ApiError)?.detail;
        setMockErr(typeof detail === 'string' && detail ? detail : t('mockcode_not_found'));
      } finally {
        setMockBusy(false);
      }
    },
    [navigate, t],
  );

  const statusChip = (s: MyStatus | undefined) => {
    if (s?.state === 'in_progress') {
      return <span className="st-pill st-pill--amber">{t('tl_status_progress')}</span>;
    }
    if (s?.state === 'done') {
      return (
        <span className="st-pill st-pill--emerald">
          {t('tl_status_done')}
          {s.total ? ` · ${s.correct}/${s.total}` : ''}
        </span>
      );
    }
    return <span className="st-pill">{t('tl_status_none')}</span>;
  };

  const action = (i: Item) => {
    const isClassroom = Boolean((i as Record<string, unknown>).is_classroom_assigned || (i as Record<string, unknown>).is_assigned);
    const unlockedByCodeOrSub =
      i.access_reason === 'ALLOWED_TEACHER_ACCESS_CODE' ||
      i.access_reason === 'ALLOWED_SUBSCRIBER' ||
      i.access_reason === 'ALLOWED_CLASSROOM_ASSIGNMENT';
    const backendLocked = i.has_access === false && i.access_reason === 'DENIED_SUBSCRIPTION_REQUIRED';
    const locked =
      backendLocked ||
      (!unlockedByCodeOrSub &&
        isFreeUser &&
        !isDiagnostic(i) &&
        !isClassroom &&
        (isAttest(i) || isMock4(i) || lower(i.title).includes('#mock')));
    if (locked) {
      return (
        <button
          type="button"
          className="st-btn-3d st-btn-3d--amber"
          style={{ width: '100%' }}
          onClick={() => {
            if (i.can_redeem_teacher_code !== false) {
              setUnlockTarget(i);
            } else {
              setLimitSubject(paywallSubject(i));
              setLimitOpen(true);
            }
          }}
        >
          <Lock size={16} aria-hidden="true" /> {t('tac_unlock_cta')}
        </button>
      );
    }
    const s = i.my_status;
    if (s?.state === 'in_progress' && s.route) {
      return (
        <Link to={s.route} className="st-btn-3d st-btn-3d--amber" style={{ width: '100%' }}>
          <PlayCircle size={18} aria-hidden="true" /> {t('tl_resume')}
        </Link>
      );
    }
    if (s?.state === 'done' && s.result_id) {
      return (
        <Link to={`/results/${s.result_id}`} className="st-btn-3d st-btn-3d--neutral" style={{ width: '100%' }}>
          <BarChart3 size={18} aria-hidden="true" /> {t('tl_view_result')}
        </Link>
      );
    }
    return (
      <Link to={`/tests/${i.id}`} className="st-btn-3d st-btn-3d--emerald" style={{ width: '100%' }}>
        {t('tl_start')}
      </Link>
    );
  };

  const meta = (i: Item) => {
    const parts: string[] = [];
    if (i.section_names?.length) parts.push(i.section_names.join(' · '));
    else if (i.total_questions) parts.push(t('tl_questions').replace('{n}', String(i.total_questions)));
    return parts.join(' · ');
  };

  const totalPages = count != null ? Math.max(1, Math.ceil(count / PAGE_SIZE)) : 1;
  const filtersOn = difficulty ? 1 : 0;
  const view = listState({ loading, error: err, total: tests.length, visible: visible.length });

  return (
    <div className="tl" data-state={view}>
      <header className="tl-head gx-page-header">
        <div>
          <h1 className="st-font-display" style={{ fontSize: 'clamp(1.65rem, 3vw, 2.25rem)', margin: 0 }}>
            {t('tests')}
            {!loading && !err && count != null && (
              <span className="tl-count st-font-mono" style={{ fontSize: '1rem' }}> ({count})</span>
            )}
          </h1>
          <p style={{ margin: '4px 0 0', fontSize: 13.5, color: 'var(--st-text-secondary)' }}>
            {t('cat_practice_banner_desc')}
          </p>
        </div>
        {isStaff && (
          <Link to="/tests/create" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
            <Plus size={16} aria-hidden="true" /> {t('tl_create')}
          </Link>
        )}
      </header>

      <UnifiedResultStrip />

      {/* Read-only active subject indicator linking to Profile chooser */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Link
          to="/profile#subject-choose"
          style={{ textDecoration: 'none' }}
          className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-bold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20 transition-colors"
        >
          <span>{formatContextPillLabel(user, lang)}</span>
          <span className="opacity-70">· {t('eco_change_in_profile', 'Profilda o‘zgartirish')}</span>
        </Link>
      </div>

      {user && (
        <div role="tablist" aria-label={t('catalog_title')} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'catalog'}
            onClick={() => setActiveTab('catalog')}
            className={`st-btn-3d st-btn-3d--sm ${activeTab === 'catalog' ? 'st-btn-3d--emerald' : 'st-btn-3d--neutral'}`}
            style={{ minHeight: 44 }}
          >
            {t('errnb_tab_tests')}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'mocks'}
            onClick={() => setActiveTab('mocks')}
            className={`st-btn-3d st-btn-3d--sm ${activeTab === 'mocks' ? 'st-btn-3d--emerald' : 'st-btn-3d--neutral'}`}
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
          >
            <Trophy size={15} aria-hidden="true" />
            <span>{t('nm_tab_label')}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'errors'}
            onClick={() => setActiveTab('errors')}
            className={`st-btn-3d st-btn-3d--sm ${activeTab === 'errors' ? 'st-btn-3d--amber' : 'st-btn-3d--neutral'}`}
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
          >
            <BookOpenCheck size={15} aria-hidden />
            <span>{t('errnb_tab_label')}</span>
            {dueErrorsCount > 0 && (
              <span
                style={{
                  minWidth: 22,
                  height: 22,
                  padding: '0 6px',
                  borderRadius: 999,
                  background: 'var(--danger-bg)',
                  color: 'var(--danger-text)',
                  border: '1px solid var(--danger-border)',
                  fontSize: 12,
                  fontWeight: 800,
                  display: 'inline-grid',
                  placeItems: 'center',
                }}
              >
                {dueErrorsCount}
              </span>
            )}
          </button>
        </div>
      )}

      {activeTab === 'mocks' && (
        <NationalMockPanel subject={subjectFilter} />
      )}

      {activeTab === 'errors' && (
        <ErrorNotebookPanel subject={subjectFilter} onDueCountChange={setDueErrorsCount} />
      )}

      {activeTab === 'catalog' && isPracticeActive && (
        <div
          role="status"
          className="st-card"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            borderColor: 'var(--st-streak-border)',
            background: 'var(--st-streak-soft)',
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <strong style={{ fontSize: 14.5, fontWeight: 800 }}>
              {t('cat_practice_banner_title')}
              {practiceSkill ? ` · ${practiceSkill}` : ''}
              {practiceType ? ` · ${practiceType}` : ''}
            </strong>
            <span style={{ fontSize: 12.5, color: 'var(--st-text-secondary)' }}>
              {t('cat_practice_banner_desc')}
            </span>
          </div>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            onClick={() => setSearchParams({ subject: subjectFilter })}
          >
            {t('tl_clear_filters')}
          </button>
        </div>
      )}

      {resume && (
        <Link to={resume.route} className="st-card st-card--interactive tl-resume">
          <span className="ic-chip">
            <PlayCircle size={18} aria-hidden="true" />
          </span>
          <span className="tl-resume__text">
            <b>{t('tl_resume')}</b>
            <span className="clamp-1">{resume.title}</span>
          </span>
        </Link>
      )}

      <details className="tl-code-entry" open={Boolean(mockErr) || undefined}>
        <summary>{t('mockcode_title')}</summary>
        <MockCodeCard
          subject={dashboardSubject}
          busy={mockBusy}
          error={mockErr}
          onJoin={(c) => void join(c)}
          onEdit={() => mockErr && setMockErr(null)}
        />
      </details>

      <QuickCodeRedeemCard
        showGoToTestsCta={false}
        onUnlocked={() => {
          setReload((n) => n + 1);
        }}
      />

      {/* Assessment Category Chips */}
      <div className="ui-chip-row" role="group" aria-label={t('catalog_title')}>
        {(CATEGORIES[subjectFilter] || ['all']).map((c) => (
          <button
            key={c}
            type="button"
            className={`ui-chip${category === c ? ' is-on' : ''}`}
            aria-pressed={category === c}
            onClick={() => setCategory(c)}
          >
            {t(`tl_cat_${c}`)}
          </button>
        ))}
      </div>

      <div className="tl-tools">
        <label className="ui-search">
          <Search size={18} aria-hidden="true" />
          <input
            type="search"
            className="ui-input"
            placeholder={t('test_search_ph')}
            aria-label={t('search')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            enterKeyHint="search"
          />
        </label>
        <button type="button" className="ui-btn tl-filter-btn" onClick={() => setFilterOpen(true)} aria-label={t('tl_filters')}>
          <SlidersHorizontal size={18} aria-hidden="true" />
          {filtersOn > 0 && <b className="fbi-filter-count">1</b>}
        </button>
      </div>

      {view === 'loading' && (
        <div className="tl-grid" aria-busy="true" aria-label={t('loading')}>
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      )}

      {view === 'error' && (
        <div className="ui-state ui-state--error" role="alert">
          <span className="ic-chip ic-chip--danger">
            <AlertTriangle size={24} aria-hidden="true" />
          </span>
          <h3>{t('tl_error_title')}</h3>
          <p>{err}</p>
          <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => setReload((n) => n + 1)}>
            <RotateCcw size={16} aria-hidden="true" /> {t('error_retry')}
          </button>
        </div>
      )}

      {view === 'empty' && (
        <div className="st-card" style={{ textAlign: 'center', padding: '40px 20px', display: 'grid', justifyItems: 'center', gap: 12 }}>
          <span className="ic-chip">
            <Sparkles size={20} aria-hidden="true" />
          </span>
          <h3 style={{ margin: 0 }}>{t('tl_empty_title')}</h3>
          <p style={{ margin: 0, maxWidth: 420, fontSize: 14, color: 'var(--st-text-secondary)' }}>
            {subjectFilter === 'english' ? t('tl_empty_english') : t('cat_no_tests_subject')}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, justifyContent: 'center' }}>
            <Link to="/profile#subject-choose" className="st-btn-3d st-btn-3d--emerald">
              {t('eco_change_in_profile', 'Profilda o‘zgartirish')}
            </Link>
            {isStaff && (
              <Link to="/teacher/ai-converter" className="st-btn-3d st-btn-3d--neutral">
                <Sparkles size={16} aria-hidden="true" /> {t('tl_create')}
              </Link>
            )}
          </div>
        </div>
      )}

      {view === 'no_match' && (
        <div className="ui-state">
          <span className="ic-chip ic-chip--muted">
            <Search size={24} aria-hidden="true" />
          </span>
          <h3>{t('tl_nomatch_title')}</h3>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral"
            onClick={() => {
              setQuery('');
              setDifficulty('');
              setCategory('all');
            }}
          >
            {t('tl_clear_filters')}
          </button>
        </div>
      )}

      {view === 'list' && (
        <div className="tl-grid">
          {visible.map((i) => {
            const itemSubj = resolveItemSubject(i);
            const isEn = isEnglishTest(i);
            return (
              <article key={i.id} className="st-card st-card--interactive tl-card">
                <div className="tl-card__top">
                  <Link to={`/tests/${i.id}`} className="tl-card__title clamp-2">
                    {cleanTitle(i.title) || t('tl_untitled')}
                  </Link>
                  {statusChip(i.my_status)}
                </div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '4px 0 8px' }}>
                  <span className={`st-pill ${isEn ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                    {t(`subject_${itemSubj}`)}
                  </span>
                  <span className={`st-pill ${isEn ? 'st-pill--indigo' : 'st-pill--neutral'}`}>
                    {isEn ? t('cat_badge_english') : t('cat_badge_rasch')}
                  </span>
                  {i.assessment_category &&
                    !(i.assessment_category === 'classroom_quiz' && (isMilliy(i) || isFullMock(i) || isDiagnostic(i) || isAttest(i) || isIelts(i) || isMultiLevel(i))) && (
                    <span className="st-pill">
                      {t(`studio_category_${i.assessment_category}`, i.assessment_category)}
                    </span>
                  )}
                  {Boolean((i as Record<string, unknown>).is_classroom_assigned) && (
                    <span className="st-pill st-pill--emerald">
                      {t('classroom_assigned_badge')}
                    </span>
                  )}
                  {i.access_reason === 'ALLOWED_TEACHER_ACCESS_CODE' && (
                    <span className="st-pill st-pill--emerald">
                      {t('tac_badge_unlocked_code')}
                    </span>
                  )}
                  {i.access_reason === 'ALLOWED_SUBSCRIBER' && (
                    <span className="st-pill st-pill--emerald">
                      {t('tac_badge_unlocked_sub')}
                    </span>
                  )}
                  {i.has_access === false && i.access_reason === 'DENIED_SUBSCRIPTION_REQUIRED' && (
                    <span className="st-pill st-pill--amber">
                      {t('tac_badge_locked_price').replace(
                        '{price}',
                        (i.subscription_price_uzs || 27000).toLocaleString('ru-RU').replace(/,/g, ' '),
                      )}
                    </span>
                  )}
                </div>
                <p className="tl-card__meta">
                  {meta(i) ? <span className="clamp-1">{meta(i)}</span> : <span className="clamp-1">{t('cat_test_fallback_desc')}</span>}
                  {i.time_limit_minutes ? (
                    <span className="tl-card__time st-font-mono">
                      <Clock size={14} aria-hidden="true" /> {t('tl_minutes').replace('{n}', String(i.time_limit_minutes))}
                    </span>
                  ) : (
                    <span className="tl-card__time tl-card__time--untimed">
                      <Clock size={14} aria-hidden="true" /> {t('studio_time_untimed')}
                    </span>
                  )}
                </p>
                <div className="tl-card__actions">
                  {action(i)}
                  {isStaff && (
                    <Link to={`/tests/${i.id}/gradebook`} className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" aria-label={t('tl_gradebook')}>
                      <BarChart3 size={16} aria-hidden="true" />
                    </Link>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {!loading && !err && (page > 1 || hasNext) && (
        <div className="tl-pager">
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
            {t('back')}
          </button>
          <span className="st-font-mono">
            {page} / {totalPages}
          </span>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={!hasNext} onClick={() => setPage((p) => p + 1)}>
            {t('next')}
          </button>
        </div>
      )}

      {filterOpen && (
        <div className="sheet-backdrop" onMouseDown={(e) => e.target === e.currentTarget && setFilterOpen(false)}>
          <div className="sheet" role="dialog" aria-modal="true" aria-label={t('tl_filters')}>
            <div className="sheet__grip" aria-hidden="true" />
            <h2 className="sheet__title">{t('tl_filters')}</h2>
            <div className="sheet__body">
              <span className="sheet__label">{t('difficulty')}</span>
              <div className="ui-chip-row" role="group" aria-label={t('difficulty')}>
                {['', 'easy', 'medium', 'hard'].map((d) => (
                  <button
                    key={d || 'any'}
                    type="button"
                    className={`ui-chip${difficulty === d ? ' is-on' : ''}`}
                    aria-pressed={difficulty === d}
                    onClick={() => setDifficulty(d)}
                  >
                    {t(d ? `tl_diff_${d}` : 'tl_diff_any')}
                  </button>
                ))}
              </div>
            </div>
            <div className="sheet__actions">
              <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => setFilterOpen(false)}>
                {t('fbi_apply')}
              </button>
            </div>
          </div>
        </div>
      )}

      <TeacherCodeUnlockModal
        isOpen={Boolean(unlockTarget)}
        testTitle={unlockTarget ? cleanTitle(unlockTarget.title) : undefined}
        subscriptionPriceUzs={unlockTarget?.subscription_price_uzs || 27000}
        onClose={() => setUnlockTarget(null)}
        onUnlocked={() => {
          setUnlockTarget(null);
          setReload((n) => n + 1);
        }}
      />

      <LimitExceededModal
        isOpen={limitOpen}
        onClose={() => setLimitOpen(false)}
        message={t('paywall_reason_mock_locked')}
        feature="test"
        subject={limitSubject}
      />
    </div>
  );
}
