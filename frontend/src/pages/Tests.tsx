import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AlertTriangle, BarChart3, Clock, Lock, PlayCircle, Plus, RotateCcw, Search, SlidersHorizontal, Sparkles } from 'lucide-react';
import LimitExceededModal from '../components/LimitExceededModal';
import MockCodeCard from '../components/MockCodeCard';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Billing, DashboardApi, MockTests, type ApiError, type BillingEntitlement } from '../lib/api';
import { listTestsPage, type TestListItem } from '../lib/testing';
import { paywallSubject, type PaywallSubject } from '../lib/paywall';
import { listState } from '../lib/listState';
import { isValidSubject, useSubject } from '../lib/useSubject';
import { useVisualViewport } from '../lib/useVisualViewport';

const PAGE_SIZE = 20;

type Category = 'all' | 'topic_test' | 'attestatsiya' | 'milliy' | 'full_mock' | 'classroom_quiz' | 'adabiyot' | 'ielts' | 'multilevel';

interface MyStatus {
  state: 'none' | 'in_progress' | 'done';
  route?: string;
  result_id?: number;
  percentage?: number;
  correct?: number;
  total?: number;
}

type Item = TestListItem & { section_names?: string[]; my_status?: MyStatus };
const EMPTY_ITEMS: Item[] = [];

const lower = (v: unknown) => String(v ?? '').toLowerCase();
const isEnglishTest = (i: Item) =>
  lower(i.subject) === 'english' || /ielts|multi-level|cefr/.test(lower(i.title) + lower(i.course_title) + lower(i.mock_code));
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

// Paywall rule kept exactly as before this redesign (BMB mock #4 / attestation / "#mock" titles need a plan).
const isMock4 = (i: Item) => lower(i.mock_code) === '#mock-bmb04' || /mock #4|mock 4/.test(lower(i.title));
const isDiagnostic = (i: Item) =>
  ['#mock-bmb-diagnostic', 'mock-bmb-diagnostic', '#mock-shukurov', 'mock-shukurov'].includes(lower(i.mock_code)) ||
  /shukurov|bmb rasmiy mock|diagnostic/.test(lower(i.title));

const CATEGORIES: Record<string, Category[]> = {
  uzbek: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock', 'classroom_quiz', 'adabiyot'],
  english: ['all', 'ielts', 'multilevel', 'topic_test', 'full_mock'],
  biology: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
  chemistry: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
  law: ['all', 'topic_test', 'attestatsiya', 'milliy', 'full_mock'],
};

function cleanTitle(raw: string | undefined): string {
  return String(raw ?? '')
    .replace(/#?MOCK-[A-Z0-9_-]+/gi, '')
    .replace(/^[-–—:() ]+|[-–—:() ]+$/g, '')
    .trim();
}

function SkeletonCard() {
  return (
    <div className="ui-card tl-card" aria-hidden="true">
      <div className="ui-skel ui-skel-line" style={{ width: '70%', height: 16 }} />
      <div className="ui-skel ui-skel-line" style={{ width: '45%' }} />
      <div className="ui-skel" style={{ height: 44, marginTop: 12, borderRadius: 12 }} />
    </div>
  );
}

/** Tests: resume → join with a code → the subject's tests (chips, search, filter sheet). */
export default function Tests() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { user } = useAuth();
  const activeSubject = useSubject();
  const selectedSubject = searchParams.get('subject');
  const subject = isValidSubject(selectedSubject) ? selectedSubject : activeSubject;

  const practiceSkill = searchParams.get('skill') || '';
  const practiceType = searchParams.get('type') || '';
  const practiceMode = searchParams.get('mode') || '';
  const isPracticeActive = Boolean(practiceMode === 'practice' || practiceSkill || practiceType);

  const [entitlement, setEntitlement] = useState<BillingEntitlement | null>(null);
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; tests: Item[]; count: number | null; hasNext: boolean; error: string | null } | null>(null);
  const loadKey = JSON.stringify([page, subject, reload, lang]);
  const current = loaded?.key === loadKey ? loaded : null;
  const tests = current?.tests ?? EMPTY_ITEMS;
  const count = current?.count ?? null;
  const hasNext = current?.hasNext ?? false;
  const loading = !current;
  const err = current?.error ?? null;
  const [resume, setResume] = useState<{ title: string; route: string } | null>(null);
  const [category, setCategory] = useState<Category>('all');
  const [query, setQuery] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [filterOpen, setFilterOpen] = useState(false);
  const [mockBusy, setMockBusy] = useState(false);
  const [mockErr, setMockErr] = useState<string | null>(null);
  const [limitOpen, setLimitOpen] = useState(false);
  const [limitSubject, setLimitSubject] = useState<PaywallSubject | undefined>();
  useVisualViewport(filterOpen);

  const isStudent = user?.role === 'student';
  const isStaff = user?.role === 'admin' || user?.role === 'teacher' || user?.role === 'center_admin';
  const isFreeUser =
    isStudent && (!entitlement || (!entitlement.is_paid && !entitlement.is_sponsored && entitlement.source !== 'override'));

  useEffect(() => {
    Billing.entitlement().then(setEntitlement).catch(() => setEntitlement(null));
  }, []);

  // A new subject starts the list from the top before the new render commits.
  const [previousSubject, setPreviousSubject] = useState(subject);
  if (subject !== previousSubject) {
    setPreviousSubject(subject);
    setCategory('all');
    setPage(1);
  }

  useEffect(() => {
    let alive = true;
    listTestsPage(page, subject)
      .then((p) => {
        if (!alive) return;
        setLoaded({ key: loadKey, tests: (p.results ?? []) as Item[], count: p.count ?? (p.results ?? []).length, hasNext: Boolean(p.next), error: null });
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setLoaded({ key: loadKey, tests: [], count: null, hasNext: false, error: e instanceof Error ? e.message : t('err_retry_js') });
      });
    return () => {
      alive = false;
    };
  }, [page, subject, loadKey, t]);

  // Same source as the dashboard: the one unfinished attempt of this subject.
  useEffect(() => {
    if (!isStudent) return;
    let alive = true;
    DashboardApi.get(subject)
      .then((d) => alive && setResume(d.resume ? { title: d.resume.title, route: d.resume.route } : null))
      .catch(() => alive && setResume(null));
    return () => {
      alive = false;
    };
  }, [subject, isStudent]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = tests.filter((i) => {
      if (q && !(lower(i.title).includes(q) || lower(i.course_title).includes(q))) return false;
      if (difficulty && String(i.difficulty ?? '') !== difficulty) return false;
      if (subject === 'english') {
        if (!isEnglishTest(i)) return false;
      } else if (subject === 'biology') {
        if (lower(i.subject) !== 'biology' && !lower(i.title).includes('biolog') && !lower(i.mock_code).includes('bio')) return false;
      } else if (subject === 'chemistry') {
        if (lower(i.subject) !== 'chemistry' && !lower(i.title).includes('kimyo') && !lower(i.mock_code).includes('chem')) return false;
      } else if (subject === 'law') {
        if (lower(i.subject) !== 'law' && !lower(i.title).includes('huquq') && !lower(i.mock_code).includes('law')) return false;
      } else {
        // uzbek
        if (isEnglishTest(i) || ['biology', 'chemistry', 'law'].includes(lower(i.subject))) return false;
      }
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
  }, [tests, query, difficulty, subject, category, isPracticeActive, practiceSkill, practiceType]);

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
    if (s?.state === 'in_progress') return <span className="tl-status is-progress">{t('tl_status_progress')}</span>;
    if (s?.state === 'done') {
      return (
        <span className="tl-status is-done">
          {t('tl_status_done')}
          {s.total ? ` · ${s.correct}/${s.total}` : ''}
        </span>
      );
    }
    return <span className="tl-status">{t('tl_status_none')}</span>;
  };

  const action = (i: Item) => {
    const isClassroom = Boolean((i as Record<string, unknown>).is_classroom_assigned || (i as Record<string, unknown>).is_assigned);
    const locked = isFreeUser && !isDiagnostic(i) && !isClassroom && (isAttest(i) || isMock4(i) || lower(i.title).includes('#mock'));
    if (locked) {
      return (
        <button
          type="button"
          className="ui-btn ui-btn--block"
          onClick={() => {
            setLimitSubject(paywallSubject(i));
            setLimitOpen(true);
          }}
        >
          <Lock size={16} aria-hidden="true" /> {t('tl_locked')}
        </button>
      );
    }
    const s = i.my_status;
    if (s?.state === 'in_progress' && s.route) {
      return (
        <Link to={s.route} className="ui-btn ui-btn--primary ui-btn--block">
          <PlayCircle size={18} aria-hidden="true" /> {t('tl_resume')}
        </Link>
      );
    }
    if (s?.state === 'done' && s.result_id) {
      return (
        <Link to={`/results/${s.result_id}`} className="ui-btn ui-btn--block">
          <BarChart3 size={18} aria-hidden="true" /> {t('tl_view_result')}
        </Link>
      );
    }
    return (
      <Link to={`/tests/${i.id}`} className="ui-btn ui-btn--primary ui-btn--block">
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
  const filtersOn = (difficulty ? 1 : 0) + (query ? 1 : 0);

  const view = listState({ loading, error: err, total: tests.length, visible: visible.length });

  return (
    <div className="tl" data-state={view}>
      <header className="tl-head gx-page-header">
        <h1>
          {t('tests')}
          {!loading && !err && count != null && <span className="tl-count"> ({count})</span>}
        </h1>
        {isStaff && (
          <Link to="/tests/create" className="ui-btn ui-btn--sm">
            <Plus size={16} aria-hidden="true" /> {t('tl_create')}
          </Link>
        )}
      </header>

      {isPracticeActive && (
        <div
          role="status"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            padding: '14px 18px',
            borderRadius: 16,
            background: 'linear-gradient(135deg, rgba(200, 146, 42, 0.14), rgba(59, 130, 246, 0.12))',
            border: '1.5px solid #C8922A',
            color: 'var(--text-primary, var(--ink))',
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <strong style={{ fontSize: 15, fontWeight: 800 }}>
              🎯 Zaif qism mashqi: {[
                practiceSkill ? t(`omr_section_${practiceSkill}`, practiceSkill) : '',
                practiceType ? t(`rv_type_${practiceType}`, practiceType) : '',
              ]
                .filter(Boolean)
                .join(' — ') || 'Shaxsiy mashq rejimi'}
            </strong>
            <span style={{ fontSize: 12.5, color: 'var(--text-secondary, var(--muted))' }}>
              Zaif mavzularingizni mustahkamlash uchun tavsiya etilgan testlar saralandi
            </span>
          </div>
          <button
            type="button"
            className="ui-btn ui-btn--sm"
            onClick={() => setSearchParams(selectedSubject && isValidSubject(selectedSubject) ? { subject: selectedSubject } : {})}
            style={{
              borderColor: '#C8922A',
              fontWeight: 800,
            }}
          >
            Filtrni tozalash ✕
          </button>
        </div>
      )}

      {resume && (
        <Link to={resume.route} className="ui-card tl-resume">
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
        <MockCodeCard subject={subject} busy={mockBusy} error={mockErr} onJoin={(c) => void join(c)} onEdit={() => mockErr && setMockErr(null)} />
      </details>

      <div className="ui-chip-row" role="group" aria-label={t('catalog_title')}>
        {(CATEGORIES[subject] || ['all']).map((c) => (
          <button key={c} type="button" className={`ui-chip${category === c ? ' is-on' : ''}`} aria-pressed={category === c} onClick={() => setCategory(c)}>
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
          {filtersOn > 0 && difficulty && <b className="fbi-filter-count">1</b>}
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
          <button type="button" className="ui-btn ui-btn--primary" onClick={() => setReload((n) => n + 1)}>
            <RotateCcw size={16} aria-hidden="true" /> {t('error_retry')}
          </button>
        </div>
      )}

      {view === 'empty' && (
        <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl bg-gradient-to-b from-slate-900/60 to-slate-950/80 border border-slate-800/80 shadow-xl my-6">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-amber-500/20 to-amber-300/10 border border-amber-500/30 flex items-center justify-center mb-4 text-3xl shadow-lg shadow-amber-500/10">
            ✨
          </div>
          <h3 className="text-xl font-bold text-slate-100 mb-2">Hozircha testlar mavjud emas</h3>
          <p className="text-sm text-slate-400 max-w-md mb-6 leading-relaxed">
            Yangi va rasmiy sertifikat testlari tayyorlanmoqda. Agar siz ustoz bo'lsangiz, qog'oz yoki PDF testni Vision AI orqali bir soniyada yuklashingiz mumkin!
          </p>
          <Link
            to="/teacher/ai-converter"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl font-bold text-sm bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 shadow-lg shadow-amber-500/25 transition-all active:scale-95"
            style={{ textDecoration: 'none' }}
          >
            <Sparkles size={16} />
            <span>AI Konvertor orqali test qo'shish</span>
          </Link>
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
            className="ui-btn"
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
          {visible.map((i) => (
            <article key={i.id} className="ui-card tl-card">
              <div className="tl-card__top">
                <Link to={`/tests/${i.id}`} className="tl-card__title clamp-2">
                  {cleanTitle(i.title) || t('tl_untitled')}
                </Link>
                {statusChip(i.my_status)}
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '4px 0 8px' }}>
                {i.assessment_category && (
                  <span className="ui-chip is-on" style={{ fontSize: '0.72rem', padding: '2px 8px', borderRadius: 6 }}>
                    {t(`studio_category_${i.assessment_category}`, i.assessment_category)}
                  </span>
                )}
                {Boolean((i as Record<string, unknown>).is_classroom_assigned) && (
                  <span className="ui-chip" style={{ fontSize: '0.72rem', padding: '2px 8px', borderRadius: 6, background: '#10B981', color: '#fff' }}>
                    {t('classroom_assigned_badge', 'Guruh testi (Bepul)')}
                  </span>
                )}
              </div>
              <p className="tl-card__meta">
                {meta(i) && <span className="clamp-1">{meta(i)}</span>}
                {i.time_limit_minutes ? (
                  <span className="tl-card__time">
                    <Clock size={14} aria-hidden="true" /> {t('tl_minutes').replace('{n}', String(i.time_limit_minutes))}
                  </span>
                ) : (
                  <span className="tl-card__time tl-card__time--untimed">
                    <Clock size={14} aria-hidden="true" /> {t('studio_time_untimed', 'Cheklovsiz')}
                  </span>
                )}
              </p>
              <div className="tl-card__actions">
                {action(i)}
                {isStaff && (
                  <Link to={`/tests/${i.id}/gradebook`} className="ui-btn ui-btn--sm" aria-label={t('tl_gradebook')}>
                    <BarChart3 size={16} aria-hidden="true" />
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {!loading && !err && (page > 1 || hasNext) && (
        <div className="tl-pager">
          <button type="button" className="ui-btn" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
            {t('back')}
          </button>
          <span>
            {page} / {totalPages}
          </span>
          <button type="button" className="ui-btn" disabled={!hasNext} onClick={() => setPage((p) => p + 1)}>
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
                  <button key={d || 'any'} type="button" className={`ui-chip${difficulty === d ? ' is-on' : ''}`} aria-pressed={difficulty === d} onClick={() => setDifficulty(d)}>
                    {t(d ? `tl_diff_${d}` : 'tl_diff_any')}
                  </button>
                ))}
              </div>
            </div>
            <div className="sheet__actions">
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => setFilterOpen(false)}>
                {t('fbi_apply')}
              </button>
            </div>
          </div>
        </div>
      )}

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
