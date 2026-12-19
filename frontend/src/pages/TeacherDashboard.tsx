import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  ClassroomApi,
  MockTests,
  type MockLeaderboardResponse,
  type MockTestCreateResponse,
  School,
  type TeacherPendingJoinRequest,
  type WeeklyReportRow,
} from '../lib/api';
import AnalyticsChart from '../components/AnalyticsChart';
import AttendancePanel from '../components/AttendancePanel';
import { UsersIcon } from '../components/icons';
import {
  Send,
  PlusCircle,
  QrCode,
  Download,
  Sparkles,
  Radio,
  ChevronRight,
  Clock,
  Calendar,
  CheckSquare,
  Trash2,
  BookOpen,
  Copy,
  Check,
  RefreshCw,
  Bell,
} from 'lucide-react';
import ClassroomQrModal from '../components/ClassroomQrModal';
import TeacherHomeworkWizard from '../components/TeacherHomeworkWizard';
import HomeworkLiveBoard from '../components/HomeworkLiveBoard';
import EssayReviewDrawer from '../components/studio/EssayReviewDrawer';
import AssignDialog from '../components/studio/AssignDialog';
import { StudioApi, type RashLibraryEntry, type StudioListItem } from '../lib/studio';
import { formatTelegramDeepLinks } from '../lib/assignmentHub';
import type {
  AnalyticsData,
  EssayBoard,
  GroupMember,
  RecentResult,
  SchoolGroup,
  TeacherOverview,
} from '../lib/school';
import { HomeworkAPI, errMessage } from '../lib/school';

const EMPTY_GROUPS: SchoolGroup[] = [];
const EMPTY_RECENT_RESULTS: RecentResult[] = [];

export default function TeacherDashboard() {
  const { t } = useLang();
  const [liveHomeworkId, setLiveHomeworkId] = useState<number | null>(null);
  const [data, setData] = useState<TeacherOverview | null>(null);
  const [activity, setActivity] = useState<AnalyticsData | null>(null);
  const [board, setBoard] = useState<EssayBoard | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [weeklyReports, setWeeklyReports] = useState<WeeklyReportRow[]>([]);
  const [rebuildingReportId, setRebuildingReportId] = useState<number | null>(null);
  const [copiedGroupId, setCopiedGroupId] = useState<number | null>(null);
  const [drawerEssayId, setDrawerEssayId] = useState<number | null>(null);
  const [copiedHwDeepId, setCopiedHwDeepId] = useState<number | null>(null);
  const [remindedHwIds, setRemindedHwIds] = useState<number[]>([]);
  const [remindingHwId, setRemindingHwId] = useState<number | null>(null);
  const [hwRemindToast, setHwRemindToast] = useState<string | null>(null);
  const [quickAssignTests, setQuickAssignTests] = useState<StudioListItem[] | null>(null);
  const [quickAssignPickerOpen, setQuickAssignPickerOpen] = useState(false);
  const [assignFor, setAssignFor] = useState<RashLibraryEntry | null>(null);

  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('tab');
  const activeMode = tabParam === 'live' || tabParam === 'vedomost' ? tabParam : 'converter';

  const setTab = (mode: 'converter' | 'live' | 'vedomost') => {
    setSearchParams({ tab: mode });
  };

  const openClassroomModal = (mock: MockTestCreateResponse) => {
    setQrModalData({
      isOpen: true,
      title: mock.title,
      code: mock.mock_code,
      webUrl: `${window.location.origin}/tests/${mock.test_id}`,
      subtitle: t('teacher_live_ready'),
    });
  };

  // Quick Mock Creator state
  const [mockTitle, setMockTitle] = useState('');
  const [mockKeys, setMockKeys] = useState('');
  const [mockTime, setMockTime] = useState(60);
  const [mockBusy, setMockBusy] = useState(false);
  const [mockCreated, setMockCreated] = useState<MockTestCreateResponse | null>(null);
  const [mockErr, setMockErr] = useState<string | null>(null);
  const [copiedMock, setCopiedMock] = useState(false);

  // Quick Mock Leaderboard View
  const [activeMockId, setActiveMockId] = useState<number | null>(null);
  const [leaderboardData, setLeaderboardData] = useState<MockLeaderboardResponse | null>(null);
  const [leaderboardLoading, setLeaderboardLoading] = useState(false);
  const [leaderboardErr, setLeaderboardErr] = useState<string | null>(null);

  // Classroom QR Modal state
  const [qrModalData, setQrModalData] = useState<{
    isOpen: boolean;
    title: string;
    code?: string;
    webUrl: string;
    tmaUrl?: string;
    subtitle?: string;
  } | null>(null);

  const createQuickMock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mockKeys.trim()) return;
    setMockBusy(true);
    setMockErr(null);
    setMockCreated(null);
    try {
      const res = await MockTests.create({
        title: mockTitle.trim() || undefined,
        keys: mockKeys.trim(),
        time_limit: mockTime,
      });
      setMockCreated(res);
      setMockKeys('');
      setMockTitle('');
    } catch (e2) {
      setMockErr(e2 instanceof Error ? e2.message : 'Mock test yaratishda xatolik yuz berdi.');
    } finally {
      setMockBusy(false);
    }
  };

  const viewMockLeaderboard = async (testId: number) => {
    setActiveMockId(testId);
    setLeaderboardLoading(true);
    setLeaderboardErr(null);
    try {
      const res = await MockTests.leaderboard(testId);
      setLeaderboardData(res);
    } catch (e2) {
      setLeaderboardErr(e2 instanceof Error ? e2.message : 'Reytingni yuklab bo‘lmadi.');
    } finally {
      setLeaderboardLoading(false);
    }
  };

  const copyMockCode = (code: string) => {
    void navigator.clipboard.writeText(code);
    setCopiedMock(true);
    setTimeout(() => setCopiedMock(false), 2500);
  };

  // Stage 4: Teacher Workspace 3.0 — Homework Wizard Modal state
  const [hwModalOpen, setHwModalOpen] = useState(false);
  const [hwGroupId, setHwGroupId] = useState<number | null>(null);

  // Classroom 6.0: Pending Join Requests state
  const [pendingRequests, setPendingRequests] = useState<TeacherPendingJoinRequest[]>([]);
  const [reviewingId, setReviewingId] = useState<number | null>(null);

  const loadJoinRequests = useCallback(() => {
    ClassroomApi.listJoinRequests()
      .then((res) => setPendingRequests(res.pending_requests || []))
      .catch(() => {});
  }, []);

  const refreshOverview = useCallback(() => {
    School.teacher()
      .then((r) => {
        setData(r as unknown as TeacherOverview);
      })
      .catch((e: unknown) => {
        setErr(errMessage(e));
      });
    loadJoinRequests();
  }, [loadJoinRequests]);

  const handleReviewJoin = async (requestId: number, approved: boolean) => {
    setReviewingId(requestId);
    try {
      const res = await ClassroomApi.reviewJoinRequest(requestId, approved);
      setPendingRequests((prev) => prev.filter((r) => r.id !== requestId));
      if (approved) {
        refreshOverview();
      }
      alert(res.message || (approved ? "So'rov muvaffaqiyatli tasdiqlandi" : "So'rov rad etildi"));
    } catch (e2) {
      alert(e2 instanceof Error ? e2.message : 'Xatolik yuz berdi');
    } finally {
      setReviewingId(null);
    }
  };

  const handleDeleteHomework = async (homeworkId: number) => {
    if (!window.confirm(t('td_delete_hw_confirm'))) return;
    try {
      await School.deleteHomework(homeworkId);
      refreshOverview();
    } catch (e2) {
      alert(e2 instanceof Error ? e2.message : 'Vazifani o‘chirishda xatolik yuz berdi.');
    }
  };

  useEffect(() => {
    let alive = true;
    loadJoinRequests();
    School.weeklyReports().then(({ results }) => {
      if (alive) setWeeklyReports(results);
    }).catch(() => { /* report archive is supplementary */ });
    // GET /api/v1/school/teacher/ — groups, student_count,
    // published_tests, active_topics, recent_results.
    School.teacher()
      .then((r) => {
        if (alive) { setData(r as unknown as TeacherOverview); setLoading(false); }
      })
      .catch((e: unknown) => {
        if (alive) { setErr(errMessage(e)); setLoading(false); }
      });
    // GET /api/v1/school/analytics/?days=14 — activity strip for the dashboard.
    School.analytics(14)
      .then((r) => {
        if (alive) setActivity(r as unknown as AnalyticsData);
      })
      .catch(() => {
        /* activity is supplementary — dashboard works without it */
      });
    // GET /api/v1/school/essay-leaderboard/ — essay totals + top writers.
    School.essayLeaderboard()
      .then((r) => {
        if (alive) setBoard(r as unknown as EssayBoard);
      })
      .catch(() => {
        /* supplementary */
      });
    return () => {
      alive = false;
    };
  }, [loadJoinRequests]);

  const groups = data?.groups ?? EMPTY_GROUPS;
  const recent = data?.recent_results ?? EMPTY_RECENT_RESULTS;

  const todayCount = data?.today_result_count;
  const todayAverage = data?.today_result_average;
  // Aggregate unique students across the teacher's groups (students lists).
  const students: GroupMember[] = useMemo(() => {
    const seen = new Map<number, GroupMember>();
    for (const g of groups) {
      for (const s of g.students ?? []) seen.set(s.id, s);
    }
    return [...seen.values()].sort((a, b) => a.full_name.localeCompare(b.full_name));
  }, [groups]);

  const exportVedomostCsv = () => {
    const headers = ['FIO', 'Email', 'Tarif', 'Testlar soni', 'Esselar soni', 'Guruhlar'];
    const rows = students.map((s) => [
      `"${s.full_name}"`,
      `"${s.email}"`,
      `"${s.pro_status_label ?? 'PRO'}"`,
      s.tests_count ?? 0,
      s.essays_count ?? 0,
      `"${groups.filter((g) => (g.students ?? []).some((m) => m.id === s.id)).map((g) => g.name).join(', ')}"`,
    ]);
    const csvContent = 'data:text/csv;charset=utf-8,\uFEFF' + [headers.join(','), ...rows.map((e) => e.join(','))].join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `grandec-vedomost-${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const copyGroupCode = (groupId: number, rawCode: string) => {
    const clean = rawCode.startsWith('#') ? rawCode : `#${rawCode}`;
    void navigator.clipboard.writeText(clean);
    setCopiedGroupId(groupId);
    window.setTimeout(() => {
      setCopiedGroupId((prev) => (prev === groupId ? null : prev));
    }, 2000);
  };

  const handleRebuildWeeklyReport = async (reportId: number) => {
    setRebuildingReportId(reportId);
    try {
      const fresh = await School.weeklyReportDetail(reportId, true);
      setWeeklyReports((prev) => prev.map((r) => (r.id === reportId ? { ...r, ...fresh } : r)));
    } catch (e2) {
      setErr(errMessage(e2));
    } finally {
      setRebuildingReportId(null);
    }
  };

  if (loading && !err) return <p className="muted" role="status" aria-live="polite">{t('loading')}</p>;

  return (
    <div className="gx-teacher-page st-teacher-page">
      <header className="gx-page-header st-card" style={{ padding: '16px 20px', marginBottom: 16 }}>
        <div>
          <span className="st-pill st-pill--indigo" style={{ marginBottom: 6 }}>
            {t('td_workspace_badge', 'Ustoz Ishchi Maydoni')}
          </span>
          <h1 style={{ margin: 0 }}>{t('teacher_dashboard')}</h1>
        </div>
        <div className="gx-page-actions">
          <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to="/groups"><UsersIcon size={16} /> {t('my_classrooms')}</Link>
          <Link className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm" to="/tests/create">⚡ {t('fp_quick_nav_btn')}</Link>
          <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to="/teacher/studio/new"><PlusCircle size={16} /> {t('create_smart_test')}</Link>
        </div>
      </header>
      {err && <p className="error" role="alert">{err}</p>}

      <nav className="gx-mode-nav st-chip-row" aria-label={t('teacher_dashboard')} style={{ marginBottom: 18 }}>
        <button type="button" className={`st-chip ${activeMode === 'converter' ? 'is-active' : ''}`} aria-pressed={activeMode === 'converter'} onClick={() => setTab('converter')}>
          <Sparkles size={15} /> {t('next92_teacher_tools')}
        </button>
        <button type="button" className={`st-chip ${activeMode === 'live' ? 'is-active' : ''}`} aria-pressed={activeMode === 'live'} onClick={() => setTab('live')}>
          <Radio size={15} /> {t('next92_live_board')}
        </button>
        <button type="button" className={`st-chip ${activeMode === 'vedomost' ? 'is-active' : ''}`} aria-pressed={activeMode === 'vedomost'} onClick={() => setTab('vedomost')}>
          <BookOpen size={15} /> {t('next92_gradebook')}
        </button>
      </nav>

      {/* 🔔 Kutilayotgan O'quvchilar So'rovlari (Pending Join Requests) */}
      {pendingRequests.length > 0 && (
        <div
          className="card"
          style={{
            margin: '0 0 24px',
            background: 'linear-gradient(135deg, rgba(245, 158, 11, 0.12) 0%, rgba(217, 119, 6, 0.08) 100%)',
            border: '1.5px solid rgba(245, 158, 11, 0.45)',
            borderRadius: 18,
            padding: '20px 24px',
            boxShadow: '0 8px 24px rgba(245, 158, 11, 0.12)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 22, background: 'rgba(245, 158, 11, 0.2)', padding: '6px 10px', borderRadius: 12 }}>
                🔔
              </span>
              <div>
                <h3 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 900, color: 'var(--warning-text)' }}>
                  {pendingRequests.length} ta o&apos;quvchi guruhga qo&apos;shilish so&apos;rovini yuborgan
                </h3>
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  O&apos;quvchi sinfxonaga qo&apos;shilishi uchun so&apos;rovni tasdiqlang.
                </p>
              </div>
            </div>
            <span
              style={{
                fontSize: 12,
                fontWeight: 800,
                padding: '4px 10px',
                borderRadius: 8,
                background: 'rgba(245, 158, 11, 0.2)',
                color: 'var(--warning-text)',
              }}
            >
              Kutilmoqda
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {pendingRequests.map((req) => (
              <div
                key={req.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  background: 'var(--bg-surface, rgba(15, 23, 42, 0.6))',
                  border: '1px solid var(--border-subtle, rgba(255, 255, 255, 0.08))',
                  borderRadius: 14,
                  padding: '12px 18px',
                  flexWrap: 'wrap',
                  gap: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 800, fontSize: '0.98rem' }}>
                    {req.student_name} <span className="muted small font-normal">({req.student_email})</span>
                  </div>
                  <div className="muted small" style={{ marginTop: 2 }}>
                    Guruh: <strong style={{ color: 'var(--info-text)' }}>{req.group_name}</strong> · Sana: {req.created_at ? new Date(req.created_at).toLocaleDateString() : 'Yaqinda'}
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <button
                    type="button"
                    className="btn primary sm"
                    disabled={reviewingId === req.id}
                    onClick={() => void handleReviewJoin(req.id, true)}
                    style={{
                      background: 'linear-gradient(135deg, #10B981 0%, #059669 100%)',
                      borderColor: '#10B981',
                      fontWeight: 800,
                      padding: '6px 16px',
                      borderRadius: 10,
                    }}
                  >
                    {reviewingId === req.id ? '...' : 'Tasdiqlash ✓'}
                  </button>
                  <button
                    type="button"
                    className="btn sm"
                    disabled={reviewingId === req.id}
                    onClick={() => void handleReviewJoin(req.id, false)}
                    style={{
                      background: 'rgba(239, 68, 68, 0.15)',
                      color: 'var(--danger-text)',
                      borderColor: 'rgba(239, 68, 68, 0.3)',
                      fontWeight: 800,
                      padding: '6px 14px',
                      borderRadius: 10,
                    }}
                  >
                    Rad etish
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <section className="gx-teacher-actions" aria-label={t('panel_quick_actions')}>
        <a href="#attendance-workspace" className="gx-teacher-action">
          <CheckSquare size={19} aria-hidden="true" />
          <span>
            <strong>{t('td_action_attendance')}</strong>
            {data?.attendance_today_summary && <small>
              {data.attendance_today_summary.finalized_count}/{data.attendance_today_summary.total_groups} {t('groups')}
            </small>}
          </span>
          <ChevronRight size={16} aria-hidden="true" />
        </a>
        <button type="button" className="gx-teacher-action" onClick={() => {
          if (groups.length > 0 && !hwGroupId) setHwGroupId(groups[0].id);
          setHwModalOpen(true);
        }}>
          <Calendar size={19} aria-hidden="true" />
          <span>
            <strong>{t('td_action_homework')}</strong>
            {data?.assignments && <small>{data.assignments.length} {t('my_homework_title')}</small>}
          </span>
          <ChevronRight size={16} aria-hidden="true" />
        </button>
        <a href="#groups-workspace" className="gx-teacher-action">
          <UsersIcon size={19} className="ico" />
          <span>
            <strong>{t('td_action_groups')}</strong>
            <small>{groups.length} {t('groups')}</small>
          </span>
          <ChevronRight size={16} aria-hidden="true" />
        </a>
        <a href="#results-workspace" className="gx-teacher-action">
          <BookOpen size={19} aria-hidden="true" />
          <span>
            <strong>{t('td_action_results')}</strong>
            {todayCount != null && <small>{t('td_today_result_count').replace('{n}', String(todayCount))}</small>}
          </span>
          <ChevronRight size={16} aria-hidden="true" />
        </a>
        <Link to="/teacher/studio" className="gx-teacher-action">
          <Sparkles size={19} aria-hidden="true" />
          <span>
            <strong>{t('studio_title')}</strong>
            {data?.published_tests != null && <small>{data.published_tests} {t('tests')}</small>}
          </span>
          <ChevronRight size={16} aria-hidden="true" />
        </Link>
      </section>

      {/* 📅 BUGUNGI DARSLAR (Today's Lessons Schedule) */}
      {data?.today_lessons && data.today_lessons.length > 0 && (
        <section style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
            <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8, fontSize: '1.25rem', fontWeight: 800 }}>
              <Calendar size={20} className="ico" />
              <span>{t('td_today_lessons')} ({data.today_lessons.length})</span>
            </h2>
            <span className="muted small">
              {data.today_lessons[0].lesson_date} · {data.attendance_today_summary?.finalized_count ?? 0} yakunlandi, {data.attendance_today_summary?.not_started_count ?? 0} kutilmoqda
            </span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
            {data.today_lessons.map((lesson) => {
              const isFinal = lesson.status === 'finalized';
              const isDraft = lesson.status === 'draft';
              const statusBg = isFinal
                ? 'rgba(16, 185, 129, 0.15)'
                : isDraft
                  ? 'rgba(245, 158, 11, 0.15)'
                  : 'rgba(99, 102, 241, 0.12)';
              const statusColor = isFinal ? 'var(--success-text)' : isDraft ? 'var(--warning-text)' : 'var(--info-text)';
              const statusLabel = isFinal
                ? `${t('td_lesson_finalized')} (${lesson.present_count} keldi, ${lesson.absent_count} kelmadi)`
                : isDraft
                  ? `${t('td_lesson_continue_att')} (${lesson.present_count} belgilandi)`
                  : t('td_lesson_start_att');

              return (
                <div
                  key={`${lesson.group_id}-${lesson.session_id ?? 'new'}`}
                  className="card"
                  style={{
                    margin: 0,
                    padding: '16px',
                    borderRadius: 14,
                    border: `1px solid ${isFinal ? 'rgba(16, 185, 129, 0.3)' : 'var(--border)'}`,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    gap: 12,
                  }}
                >
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                      <strong style={{ fontSize: 16 }}>{lesson.group_name}</strong>
                      <span
                        style={{
                          fontSize: 11,
                          fontWeight: 700,
                          padding: '2px 8px',
                          borderRadius: 6,
                          background: statusBg,
                          color: statusColor,
                        }}
                      >
                        {isFinal ? 'Yakunlangan' : isDraft ? 'Qoralama' : 'Olinmagan'}
                      </span>
                    </div>
                    <p className="muted small" style={{ margin: 0 }}>
                      {lesson.student_count} ta talaba · {lesson.start_time ? `${lesson.start_time} - ${lesson.end_time || ''}` : 'Bugungi dars'}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      const attElem = document.getElementById('attendance-workspace');
                      if (attElem) attElem.scrollIntoView({ behavior: 'smooth' });
                    }}
                    className={`btn sm ${isFinal ? '' : 'primary'}`}
                    style={{ width: '100%', justifyContent: 'center', fontWeight: 700 }}
                  >
                    <CheckSquare size={14} />
                    <span>{statusLabel}</span>
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 🕒 YAQINLASHAYOTGAN MUDDATLAR VA VAZIFALAR (Assignments & Upcoming Deadlines) */}
      <section id="homework-workspace" style={{ marginBottom: 26 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8, fontSize: '1.25rem', fontWeight: 800 }}>
            <Clock size={20} className="ico" />
            <span>{t('td_assignments_title')} ({data?.assignments?.length ?? 0})</span>
          </h2>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              onClick={() => {
                setQuickAssignPickerOpen((v) => !v);
                if (quickAssignTests === null) {
                  void StudioApi.list({ status: 'published' }).then(setQuickAssignTests).catch(() => setQuickAssignTests([]));
                }
              }}
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            >
              <Send size={14} aria-hidden="true" />
              <span>{t('studio_assign')}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                if (groups.length > 0 && !hwGroupId) setHwGroupId(groups[0].id);
                setHwModalOpen(true);
              }}
              className="btn primary sm"
              style={{ fontWeight: 800, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              <PlusCircle size={15} />
              <span>+ {t('td_action_homework')}</span>
            </button>
          </div>
        </div>

        {quickAssignPickerOpen && (
          <div className="st-card" style={{ padding: 14, marginBottom: 14, display: 'grid', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <strong style={{ fontSize: 13.5 }}>{t('assign_pick_published_test')}</strong>
              <button type="button" className="btn sm" onClick={() => setQuickAssignPickerOpen(false)}>✕</button>
            </div>
            {quickAssignTests === null ? (
              <p className="muted small" style={{ margin: 0 }}>{t('loading')}</p>
            ) : quickAssignTests.length === 0 ? (
              <p className="muted small" style={{ margin: 0 }}>{t('studio_no_tests')}</p>
            ) : (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {quickAssignTests.slice(0, 12).map((tst) => (
                  <button
                    key={tst.id}
                    type="button"
                    className="st-chip"
                    onClick={() => {
                      void StudioApi.detail(tst.id).then((d) => {
                        setAssignFor({ id: d.test.id, title: d.test.title, links: d.links, assignments: d.assignments });
                        setQuickAssignPickerOpen(false);
                      });
                    }}
                  >
                    <span>{tst.title}</span>
                    <span className="st-pill">{t(`subject_${tst.subject}`, tst.subject)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {hwRemindToast && (
          <div className="st-card" role="status" style={{ padding: '10px 14px', marginBottom: 12, borderColor: 'var(--st-emerald-border)' }}>
            <span className="small" style={{ color: 'var(--st-emerald)', fontWeight: 700 }}>✓ {hwRemindToast}</span>
          </div>
        )}

        {(!data?.assignments || data.assignments.length === 0) ? (
          <div className="card" style={{ padding: 20, textAlign: 'center' }}>
            <p className="muted" style={{ margin: '0 0 12px' }}>{t('td_no_assignments')}</p>
            <button
              type="button"
              onClick={() => {
                if (groups.length > 0 && !hwGroupId) setHwGroupId(groups[0].id);
                setHwModalOpen(true);
              }}
              className="btn primary sm"
            >
              + {t('td_action_homework')}
            </button>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
            {data.assignments.slice(0, 8).map((hw) => {
              const due = new Date(hw.due_date);
              const isOverdue = hw.is_overdue;
              const dueLabel = due.toLocaleDateString(undefined, {
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              });
              const deepCmd = hw.test_id
                ? formatTelegramDeepLinks('test', hw.test_id)
                : hw.essay_topic_id
                  ? formatTelegramDeepLinks('essay', hw.essay_topic_id)
                  : formatTelegramDeepLinks('hw', hw.id);
              const hasPending = hw.submissions_count < hw.total_students;
              const isReminded = remindedHwIds.includes(hw.id);

              return (
                <div
                  key={hw.id}
                  className="st-card st-card--interactive"
                  style={{
                    margin: 0,
                    padding: 16,
                    borderColor: isOverdue ? 'var(--st-danger-border)' : undefined,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    gap: 12,
                  }}
                >
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8, marginBottom: 4 }}>
                      <strong style={{ fontSize: 15 }}>{hw.title}</strong>
                      <span className={`st-pill ${isOverdue ? 'st-pill--danger' : 'st-pill--indigo'}`}>
                        {isOverdue ? t('td_overdue_badge') : hw.type.toUpperCase()}
                      </span>
                    </div>
                    <p className="muted small" style={{ margin: '0 0 8px' }}>
                      {hw.group_name} · Muddat: {dueLabel}
                    </p>
                    {hw.description ? (
                      <p className="small" style={{ margin: '0 0 10px', color: 'var(--ink-soft)', lineHeight: 1.4 }}>
                        {hw.description}
                      </p>
                    ) : null}
                  </div>

                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12, marginBottom: 4 }}>
                      <span className="muted">Topshirildi:</span>
                      <strong>
                        {hw.submissions_count} / {hw.total_students} {t('td_completed_badge')}
                      </strong>
                    </div>
                    <div
                      style={{
                        height: 6,
                        background: 'var(--st-border-subtle)',
                        borderRadius: 3,
                        overflow: 'hidden',
                        marginBottom: 10,
                      }}
                    >
                      <div
                        style={{
                          height: '100%',
                          width: `${hw.total_students > 0 ? Math.min(100, Math.round((hw.submissions_count / hw.total_students) * 100)) : 0}%`,
                          background: isOverdue ? 'var(--st-danger)' : 'var(--st-emerald)',
                          borderRadius: 3,
                        }}
                      />
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        onClick={() => {
                          void navigator.clipboard.writeText(deepCmd.startCommand);
                          setCopiedHwDeepId(hw.id);
                          window.setTimeout(() => setCopiedHwDeepId((p) => (p === hw.id ? null : p)), 2000);
                        }}
                        className="btn sm"
                        style={{ padding: '4px 8px', fontSize: 11, minHeight: 32 }}
                        title={deepCmd.startCommand}
                      >
                        {copiedHwDeepId === hw.id ? <Check size={12} /> : <Copy size={12} />}
                        <span className="st-font-mono">{copiedHwDeepId === hw.id ? t('studio_copied') : deepCmd.startCommand}</span>
                      </button>
                      {hasPending && !isOverdue && (
                        <button
                          type="button"
                          disabled={remindingHwId === hw.id || isReminded}
                          onClick={() => {
                            setRemindingHwId(hw.id);
                            void HomeworkAPI.remindPending(hw.id)
                              .then((r) => {
                                setRemindedHwIds((p) => [...p, hw.id]);
                                setHwRemindToast(
                                  t('assign_remind_sent_summary')
                                    .replace('{queued}', String(r.queued_count))
                                    .replace('{pending}', String(r.pending_count)),
                                );
                              })
                              .finally(() => setRemindingHwId(null));
                          }}
                          className="btn sm"
                          style={{ padding: '4px 8px', fontSize: 11, minHeight: 32 }}
                        >
                          <Bell size={12} />
                          <span>{isReminded ? t('assign_reminded') : t('assign_send_tg_reminder')}</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setLiveHomeworkId(hw.id)}
                        className="btn sm"
                        style={{ padding: '4px 10px', fontSize: 11, minHeight: 32 }}
                      >
                        {t('hw_live_open', 'Kuzatish')}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteHomework(hw.id)}
                        className="btn sm"
                        style={{
                          padding: '4px 8px',
                          fontSize: 11,
                          color: 'var(--danger-text)',
                          border: '1px solid rgba(239, 68, 68, 0.25)',
                          background: 'transparent',
                        }}
                        title="Vazifani bekor qilish"
                      >
                        <Trash2 size={12} />
                        <span>O&apos;chirish</span>
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {liveHomeworkId !== null && (
        <HomeworkLiveBoard homeworkId={liveHomeworkId} onClose={() => setLiveHomeworkId(null)} />
      )}

      {assignFor && (
        <AssignDialog
          testId={assignFor.id}
          testTitle={assignFor.title}
          links={assignFor.links}
          assignments={assignFor.assignments}
          onClose={() => setAssignFor(null)}
          onAssigned={() => refreshOverview()}
        />
      )}

      {/* 📬 TEKSHIRISH NAVBATI (Review Queue: Essays & Submissions) */}
      {data?.review_queue && data.review_queue.length > 0 && (
        <section className="st-card" style={{ marginBottom: 24, padding: 18 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
            <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8, fontSize: '1.15rem', fontWeight: 800 }}>
              <BookOpen size={20} className="ico" />
              <span>{t('td_review_queue')}</span>
              <span className="st-pill st-pill--amber">{data.review_queue_count ?? data.review_queue.length}</span>
            </h2>
            <Link to="/teacher/essays" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              {t('view_all')} ({data.review_queue_count ?? data.review_queue.length}) →
            </Link>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>{t('th_student')}</th>
                  <th>{t('th_topic')}</th>
                  <th>{t('td_word_count_col', 'So‘zlar')}</th>
                  <th>{t('date')}</th>
                  <th style={{ textAlign: 'right' }}>{t('actions', 'Amal')}</th>
                </tr>
              </thead>
              <tbody>
                {data.review_queue.map((item) => (
                  <tr key={item.id}>
                    <td><strong>{item.student_name}</strong></td>
                    <td>{item.topic_title}</td>
                    <td>{item.word_count} {t('essay_words')}</td>
                    <td className="muted small">{item.submitted_at ? item.submitted_at.slice(0, 16).replace('T', ' ') : '—'}</td>
                    <td style={{ textAlign: 'right', display: 'flex', justifyContent: 'flex-end', gap: 6, flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                        onClick={() => setDrawerEssayId(item.id)}
                      >
                        {t('td_review_now')} →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 🌟 USTOZ BOSHQARUV PANELINING ASOSIY 2 TA FOKUSI */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(300px, 100%), 1fr))', gap: '16px', marginBottom: '20px', marginTop: '16px' }}>
        {/* FOKUS 1: YANGI TEST YARATISH */}
        <div className="st-card st-focus-card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', padding: 20 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
              <span className="st-pill st-pill--gold">✨ {t('sb_badge_fast', 'Smart Authoring')}</span>
              <h2 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800 }}>{t('td_focus_create_title', 'Yangi Test Yaratish')}</h2>
            </div>
            <p className="muted small" style={{ margin: '0 0 16px', lineHeight: 1.5 }}>
              {t('td_focus_create_desc', 'Qog‘oz/PDF dan AI bilan tez o‘tkazing, Word/Telegram matnini joylang yoki Smart Builder 3.0 da tuzing.')}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Link to="/tests/create" className="st-btn-3d st-btn-3d--amber st-btn-3d--sm">
              ⚡ {t('fp_quick_nav_btn')}
            </Link>
            <Link to="/teacher/ai-converter" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
              ✨ {t('studio_ai_btn')}
            </Link>
            <Link to="/teacher/studio/new" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
              🛠 {t('studio_new_test')}
            </Link>
          </div>
        </div>

        {/* FOKUS 2: GURUHLARIM NATIJASI (VEDOMOST) */}
        <div className="st-card st-focus-card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', padding: 20 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
              <span className="st-pill st-pill--emerald">📊 {t('an3_badge', 'Analytics 3.0')}</span>
              <h2 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800 }}>{t('td_focus_results_title', 'Guruhlarim Natijasi (Vedomost)')}</h2>
            </div>
            <p className="muted small" style={{ margin: '0 0 16px', lineHeight: 1.5 }}>
              {t('td_focus_results_desc', 'O‘quvchilar natijalari, savol matritsasi va interaktiv davomat jurnali.')}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Link to="/groups" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
              📊 {t('my_classrooms')}
            </Link>
            <Link to="/teacher/studio" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              📑 {t('studio_my_tests')}
            </Link>
          </div>
        </div>
      </div>

      {/* Stat cards — parity with teacher_dashboard.html stat cards that the
          /teacher/ endpoint exposes (students, published tests, essay topics). */}
      <div className="grid">
        <div className="card stat stat-gradient-blue">
          <span className="stat-label">{t('students_count')}</span>
          <span className="stat-value">{data?.active_student_count ?? data?.student_count ?? '…'}</span>
          <span className="muted small">{t('active_students_hint')}</span>
        </div>
        <div className="card stat stat-gradient-green">
          <span className="stat-label">{t('groups')}</span>
          <span className="stat-value">{data?.active_classroom_count ?? '…'}</span>
          <Link to="/groups">{t('view_all')} →</Link>
        </div>
        <div className="card stat stat-gradient-amber">
          <span className="stat-label">{t('stat_tests_created')}</span>
          <span className="stat-value">{data ? data.published_tests : '…'}</span>
          <span className="muted small">{t('active_status')}</span>
        </div>
        <div className="card stat stat-gradient-purple">
          <span className="stat-label">{t('essay_topics')}</span>
          <span className="stat-value">{data ? data.active_topics : '…'}</span>
          <Link to="/essays">{t('view_all')} →</Link>
        </div>
        <div className="card stat" style={{ background: 'linear-gradient(135deg, rgba(245, 158, 11, 0.12) 0%, rgba(217, 119, 6, 0.08) 100%)', border: '1px solid rgba(245, 158, 11, 0.3)' }}>
          <span className="stat-label">{t('td_results_today')}</span>
          <span className="stat-value">{todayCount ?? '…'}</span>
          {todayAverage != null && (
            <span className="muted small">{t('td_today_result_average').replace('{n}', String(todayAverage))}</span>
          )}
        </div>
        <div className="card stat">
          <span className="stat-label">{t('td_active_assignments')}</span>
          <span className="stat-value">{data?.active_assignment_count ?? '…'}</span>
        </div>
        <div className="card stat">
          <span className="stat-label">{t('td_pending_exams')}</span>
          <span className="stat-value">{data?.pending_exam_count ?? '…'}</span>
        </div>
      </div>

      {/* 📡 Jonli Tablo & Classroom QR Proyektor (Stage 5) */}
      {(activeMode === 'live' || activeMode === 'converter') && (
        <div
          className="card bento-card"
          style={{
            marginTop: 18,
            background: 'linear-gradient(135deg, rgba(245, 158, 11, 0.08) 0%, rgba(99, 102, 241, 0.08) 100%)',
            border: '1.5px solid rgba(245, 158, 11, 0.35)',
            borderRadius: '20px',
            padding: '24px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 16,
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
              <span style={{ fontSize: 28 }}>📡</span>
              <h2 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 900 }}>
                Jonli Tablo & Sinfxona Proyektori
              </h2>
            </div>
            <p className="muted" style={{ margin: 0, fontSize: '0.92rem', maxWidth: 540 }}>
              {t('teacher_live_hint')}
            </p>
          </div>

          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <button
              type="button"
              onClick={() => mockCreated && openClassroomModal(mockCreated)}
              disabled={!mockCreated}
              className="bento-btn bento-btn-gold"
              style={{ fontWeight: 800, padding: '0 22px', height: 46 }}
            >
              <QrCode size={18} />
              <span>{t('teacher_live_qr')}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                if (mockCreated) {
                  viewMockLeaderboard(mockCreated.test_id);
                }
              }}
              disabled={!mockCreated}
              className="bento-btn bento-btn-indigo"
              style={{ fontWeight: 800, padding: '0 20px', height: 46 }}
            >
              <Radio size={18} />
              <span>Jonli Natijalar Tablosi</span>
            </button>
          </div>
        </div>
      )}

      {/* 🚀 Tezkor Mock Test Yaratish & BMB Reyting */}
      <div
        className="card"
        style={{
          marginTop: 18,
          background: 'linear-gradient(135deg, rgba(59, 130, 246, 0.05) 0%, rgba(16, 185, 129, 0.05) 100%)',
          border: '1px solid rgba(59, 130, 246, 0.25)',
          borderRadius: '14px',
          padding: '20px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
              <span>🚀</span> Tezkor Mock Test & Vision AI Konvertor
            </h2>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              Qog‘ozdagi yoki PDF test kalitlarini kiritishingiz yoki fotosurat/PDF yuklab AI orqali 1-soniyada test yasashingiz mumkin!
            </p>
          </div>
          <Link
            to="/teacher/ai-converter"
            className="btn primary sm"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700 }}
          >
            <span>✨</span> Qog'oz/PDF dan AI Konvertor
          </Link>
        </div>

        <form onSubmit={createQuickMock} style={{ marginTop: 16 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(240px, 100%), 1fr))', gap: 12 }}>
            <label className="small">
              Mock Test Nomi (ixtiyoriy):
              <input
                value={mockTitle}
                onChange={(e) => setMockTitle(e.target.value)}
                placeholder="Milliy Sertifikat Mock Test #1"
              />
            </label>
            <label className="small">
              Vaqt chegarasi (daqiqa):
              <input
                type="number"
                min="5"
                max="300"
                value={mockTime}
                onChange={(e) => setMockTime(Number(e.target.value))}
              />
            </label>
          </div>

          <label className="small" style={{ marginTop: 10, display: 'block' }}>
            To‘g‘ri javoblar kaliti:
            <textarea
              rows={2}
              value={mockKeys}
              onChange={(e) => setMockKeys(e.target.value)}
              placeholder="Masalan: 1a2b3c4d5a...40b yoki 1:A, 2:B, 3:C... yoki ABCDABCD..."
              required
              style={{ fontFamily: 'monospace', fontSize: '0.9rem', marginTop: 4 }}
            />
          </label>

          <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 12, flexWrap: 'wrap' }}>
            <button className="btn primary sm" disabled={mockBusy}>
              {mockBusy ? 'Yaratilmoqda…' : '⚡ 1-soniyada Mock Test Yaratish'}
            </button>
            {mockErr && <span className="error small">{mockErr}</span>}
          </div>
        </form>

        {/* Mock Created Success Banner */}
        {mockCreated && (
          <div
            style={{
              marginTop: 16,
              background: 'rgba(16, 185, 129, 0.08)',
              border: '1px solid rgba(16, 185, 129, 0.3)',
              borderRadius: '10px',
              padding: '14px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <div>
                <strong style={{ color: 'var(--success-text)', display: 'block', fontSize: '1rem' }}>
                  🎉 Mock Test Muvaffaqiyatli Yaratildi!
                </strong>
                <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>
                  {mockCreated.title} · {mockCreated.questions_count} ta savol · {mockCreated.time_limit} daqiqa
                </p>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span
                  style={{
                    padding: '4px 12px',
                    borderRadius: '6px',
                    background: 'rgba(16, 185, 129, 0.2)',
                    color: 'var(--success-text)',
                    fontWeight: 800,
                    fontSize: '1.05rem',
                    letterSpacing: '0.5px',
                  }}
                >
                  {mockCreated.mock_code}
                </span>
                <button
                  type="button"
                  className="btn sm"
                  onClick={() => copyMockCode(mockCreated.mock_code)}
                >
                  {copiedMock ? '✓ Nusxalandi' : '📋 Kodni nusxalash'}
                </button>
                <button
                  type="button"
                  className="btn sm"
                  style={{
                    background: 'rgba(245, 158, 11, 0.15)',
                    border: '1px solid rgba(245, 158, 11, 0.4)',
                    color: 'var(--warning-text)',
                    fontWeight: 800,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 5,
                  }}
                  onClick={() => openClassroomModal(mockCreated)}
                >
                  <QrCode size={14} />
                  <span>📱 Katta QR-Kod</span>
                </button>
                <button
                  type="button"
                  className="btn sm ghost"
                  onClick={() => viewMockLeaderboard(mockCreated.test_id)}
                >
                  🏆 Reytingni ko‘rish
                </button>
              </div>
            </div>
            <p className="muted small" style={{ margin: '8px 0 0' }}>
              💡 O‘quvchilaringiz ushbu kodni saytda yoki Telegram botda (@uz_essaygrader_bot) kiritib, 1 bosishda testni boshlashlari mumkin!
            </p>
          </div>
        )}

        {/* Mock Leaderboard Modal/Panel */}
        {activeMockId && (
          <div style={{ marginTop: 18, borderTop: '1px solid rgba(255, 255, 255, 0.08)', paddingTop: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
              <h3 style={{ margin: 0 }}>
                🏆 Guruh Mock Reytingi & BMB Darajalari
              </h3>
              <button
                type="button"
                className="btn sm ghost"
                onClick={() => {
                  setActiveMockId(null);
                  setLeaderboardData(null);
                }}
              >
                ✕ Yopish
              </button>
            </div>

            {leaderboardLoading && <p className="muted small">Reyting hisoblanmoqda…</p>}
            {leaderboardErr && <p className="error small">{leaderboardErr}</p>}
            {leaderboardData && (
              <div>
                <p className="muted small" style={{ marginBottom: 10 }}>
                  <strong>{leaderboardData.title}</strong> ({leaderboardData.mock_code}) · Jami qatnashchilar: {leaderboardData.total_participants} ta
                </p>

                {/* BMB Grade summary pill strip */}
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
                  {Object.entries(leaderboardData.bmb_summary).map(([gr, count]) => (
                    <span
                      key={gr}
                      style={{
                        padding: '3px 8px',
                        borderRadius: '4px',
                        fontSize: '0.8rem',
                        fontWeight: 700,
                        background: gr.startsWith('A') ? 'rgba(16, 185, 129, 0.15)' : gr.startsWith('B') ? 'rgba(59, 130, 246, 0.15)' : gr.startsWith('C') ? 'rgba(245, 158, 11, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                        color: gr.startsWith('A') ? '#10b981' : gr.startsWith('B') ? '#3b82f6' : gr.startsWith('C') ? '#f59e0b' : '#ef4444',
                      }}
                    >
                      {gr}: {count} ta
                    </span>
                  ))}
                </div>

                {leaderboardData.leaderboard.length === 0 ? (
                  <p className="muted small">Hozircha hech kim ushbu mock testni yakunlamadi.</p>
                ) : (
                  <div style={{ overflowX: 'auto' }}>
                    <table className="data" style={{ fontSize: '0.84rem' }}>
                      <thead>
                        <tr>
                          <th>O‘rin</th>
                          <th>O‘quvchi</th>
                          <th>Ball</th>
                          <th>Foiz</th>
                          <th>BMB Daraja</th>
                          <th>Vaqt</th>
                        </tr>
                      </thead>
                      <tbody>
                        {leaderboardData.leaderboard.map((item) => (
                          <tr key={item.rank}>
                            <td><strong>#{item.rank}</strong></td>
                            <td>{item.student_name}</td>
                            <td>{item.score} / {item.max_score}</td>
                            <td><strong>{item.percentage}%</strong></td>
                            <td>
                              <span className={`badge ${item.bmb_grade.startsWith('A') ? 'green' : item.bmb_grade.startsWith('B') ? 'blue' : 'rose'}`}>
                                {item.bmb_grade} ({item.bmb_title})
                              </span>
                            </td>
                            <td className="muted small">{item.date ? new Date(item.date).toLocaleDateString() : '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Analytics quick link — mirrors the legacy detailed-analytics banner. */}
      <Link to="/analytics" className="card" style={{ display: 'block', marginTop: 16 }}>
        <strong><UsersIcon size={14} className="ico" /> {t('detailed_analytics')}</strong>
        <p className="muted small">{t('detailed_analytics_hint')}</p>
      </Link>

      {/* Recent activity (last 14 days) from /analytics/. */}
      {activity && activity.labels.length > 0 && (
        <>
          <h2>{t('td_activity')}</h2>
          <div className="card">
            <AnalyticsChart
              data={activity.labels.map((label, i) => ({
                date: label,
                attempts: activity.attempts[i] ?? 0,
                avg: activity.avg_percentage[i] ?? 0,
              }))}
            />
          </div>
        </>
      )}

      {weeklyReports.length > 0 && (
        <section className="st-card" aria-label="Weekly reports" style={{ marginBottom: 20 }}>
          <h2>📊 {t('weekly_group_reports_title')}</h2>
          <div style={{ display: 'grid', gap: 10 }}>
            {weeklyReports.map((report) => (
              <article key={report.id} className="st-card" style={{ padding: '12px 14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <strong>{report.group_name} · {report.period_label} · v{report.version}</strong>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    {report.is_stale && (
                      <>
                        <span className="st-pill st-pill--amber" title={report.stale_reason || undefined}>
                          {t('td_report_stale', 'Yangilanish talab qiladi')}
                        </span>
                        <button
                          type="button"
                          className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                          disabled={rebuildingReportId === report.id}
                          onClick={() => void handleRebuildWeeklyReport(report.id)}
                        >
                          <RefreshCw size={13} aria-hidden="true" />{' '}
                          {rebuildingReportId === report.id ? t('studio_saving') : t('td_rebuild_report', 'Qayta qurish')}
                        </button>
                      </>
                    )}
                  </div>
                </div>
                <p className="muted small" style={{ marginTop: 6, marginBottom: 0 }}>{report.text.replace(/\*/g, '')}</p>
              </article>
            ))}
          </div>
        </section>
      )}

      {/* Attendance workspace — group roster, 4-way marking, finalization. */}
      <div id="attendance-workspace" style={{ scrollMarginTop: 24, marginBottom: 28 }}>
        <h2>{t('attendance_title')}</h2>
        <AttendancePanel />
      </div>

      {/* Groups Command Center — parity with group_list.html cards with 3 quick teacher action buttons */}
      <div id="groups-workspace" style={{ scrollMarginTop: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '24px 0 14px', flexWrap: 'wrap', gap: 10 }}>
        <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <UsersIcon size={20} className="ico" />
          <span>{t('groups')} ({groups.length})</span>
        </h2>
        <Link
          to="/tests/create"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '8px 16px',
            borderRadius: 10,
            background: 'linear-gradient(135deg, #F59E0B 0%, #D97706 100%)',
            color: '#0F172A',
            fontWeight: 800,
            fontSize: 13,
            textDecoration: 'none',
            boxShadow: '0 4px 12px rgba(245, 158, 11, 0.25)',
          }}
        >
          <PlusCircle size={15} />
          <span>+ Yangi Test Yaratish</span>
        </Link>
      </div>

      {groups.length === 0 ? (
        <div className="card" style={{ padding: 24, textAlign: 'center' }}>
          <p className="muted">{t('td_no_groups_hint')}</p>
          <Link className="btn primary sm" to="/groups">
            {t('gf_new_short')}
          </Link>
        </div>
      ) : (
        <div className="grid">
          {groups.map((g) => {
            const memberCount = g.student_count ?? (g.students ?? []).length;
            const inviteRaw = g.invite_code || g.group_code || `GR-${g.id}`;
            const invitePillText = inviteRaw.startsWith('#') ? inviteRaw : `#${inviteRaw}`;
            const isCopied = copiedGroupId === g.id;
            const isTgLinked = Boolean(g.telegram_chat_id);
            const tgShareText = `📢 Hurmatli "${g.name}" guruhi o'quvchilari! Yangi topshiriq va testlar yuklandi. O'z natijangizni tekshirish uchun guruh sahifasiga kiring:`;
            const tgShareUrl = `https://t.me/share/url?url=${encodeURIComponent(`https://grandec.uz/groups/${g.id}`)}&text=${encodeURIComponent(tgShareText)}`;

            return (
              <div
                key={g.id}
                className="st-card st-card--interactive"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: 18,
                }}
              >
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8, marginBottom: 8 }}>
                    <strong style={{ fontSize: 16 }}>{g.name}</strong>
                    <span className="st-pill st-pill--indigo">
                      {memberCount} {t('an_talaba_full')}
                    </span>
                  </div>

                  {/* Copyable #GR-XXX invite pill + Telegram status badge */}
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
                    <button
                      type="button"
                      className={`st-pill ${isCopied ? 'st-pill--emerald' : 'st-pill--gold'} st-copy-pill`}
                      onClick={() => copyGroupCode(g.id, invitePillText)}
                      title={t('td_copy_invite_hint', 'Taklif kodini nusxalash')}
                    >
                      {isCopied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                      <span>{isCopied ? t('td_copied_pill', 'Nusxalandi!') : invitePillText}</span>
                    </button>
                    <Link
                      to={`/groups/manage/${g.id}`}
                      className={`st-pill ${isTgLinked ? 'st-pill--emerald' : 'st-pill--amber'}`}
                      style={{ textDecoration: 'none' }}
                    >
                      <span>
                        {isTgLinked
                          ? `Telegram: ${g.telegram_chat_title || t('td_tg_linked', 'Ulangan')}`
                          : t('td_tg_not_linked', 'Telegram ulanmagan')}
                      </span>
                    </Link>
                  </div>

                  {g.description ? <p className="muted small" style={{ margin: '0 0 10px' }}>{g.description}</p> : null}

                  {/* Student preview */}
                  {(g.students ?? []).length > 0 && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
                      {(g.students ?? []).slice(0, 4).map((s) => (
                        <span
                          key={s.id}
                          style={{
                            fontSize: 11,
                            padding: '2px 8px',
                            borderRadius: 6,
                            background: 'rgba(255, 255, 255, 0.06)',
                            color: 'var(--ink-soft)',
                            border: '1px solid var(--border)',
                          }}
                        >
                          {s.full_name.split(' ')[0]}
                        </span>
                      ))}
                      {(g.students ?? []).length > 4 && (
                        <span style={{ fontSize: 11, color: 'var(--muted)' }}>
                          +{(g.students ?? []).length - 4} yana
                        </span>
                      )}
                    </div>
                  )}
                </div>

                {/* 3 Essential Teacher Quick Actions */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: 8,
                    paddingTop: 10,
                    borderTop: '1px solid var(--border)',
                  }}
                >
                  {/* 1. Vazifa Yuklash */}
                  <Link
                    to={`/tests/create?groupId=${g.id}`}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                      padding: '8px 10px',
                      borderRadius: 10,
                      background: 'linear-gradient(135deg, rgba(245, 158, 11, 0.2) 0%, rgba(217, 119, 6, 0.15) 100%)',
                      border: '1px solid rgba(245, 158, 11, 0.4)',
                      color: 'var(--warning-text)',
                      fontSize: 12,
                      fontWeight: 800,
                      textDecoration: 'none',
                    }}
                    title="Ushbu guruhga yangi test yoki vazifa biriktirish"
                  >
                    <span>📢 Vazifa yuklash</span>
                  </Link>

                  {/* 2. Natijalar / Vedomost */}
                  <Link
                    to={`/groups/${g.id}`}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                      padding: '8px 10px',
                      borderRadius: 10,
                      background: 'rgba(16, 185, 129, 0.12)',
                      border: '1px solid rgba(16, 185, 129, 0.35)',
                      color: 'var(--success-text)',
                      fontSize: 12,
                      fontWeight: 800,
                      textDecoration: 'none',
                    }}
                    title="Guruh jonli reytingi va o'quvchilar natijalarini ko'rish"
                  >
                    <span>📊 Vedomost</span>
                  </Link>

                  {/* 3. Katta QR-Kod */}
                  <button
                    type="button"
                    onClick={() => {
                      const webUrl = `${window.location.origin}/groups/${g.id}`;
                      const tmaUrl = `https://t.me/uz_essaygrader_bot/app?startapp=group_${g.id}`;
                      setQrModalData({
                        isOpen: true,
                        title: g.name,
                        code: g.invite_code || g.group_code || `GRP-${g.id}`,
                        webUrl,
                        tmaUrl,
                        subtitle: `"${g.name}" guruhi dars xonasiga qo'shilish va vazifalarni ochish uchun QR-kod`,
                      });
                    }}
                    style={{
                      gridColumn: '1 / -1',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                      padding: '8px 12px',
                      borderRadius: 10,
                      background: 'rgba(99, 102, 241, 0.12)',
                      border: '1px solid rgba(99, 102, 241, 0.35)',
                      color: 'var(--info-text)',
                      fontSize: 12,
                      fontWeight: 800,
                      cursor: 'pointer',
                    }}
                    title="Sinfxonada proyektor yoki telefonda ko'rsatish"
                  >
                    <QrCode size={14} />
                    <span>📱 Sinfxona QR-Kodi</span>
                  </button>

                  {/* 4. Telegram Guruhga Xabar (Full width) */}
                  <a
                    href={tgShareUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      gridColumn: '1 / -1',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                      padding: '8px 12px',
                      borderRadius: 10,
                      background: 'linear-gradient(135deg, #0284c7 0%, #0369a1 100%)',
                      color: '#FFFFFF',
                      fontSize: 12,
                      fontWeight: 800,
                      textDecoration: 'none',
                      boxShadow: '0 2px 8px rgba(2, 132, 199, 0.25)',
                    }}
                  >
                    <Send size={13} />
                    <span>✈️ Telegram guruhga xabar yuborish</span>
                  </a>
                </div>
              </div>
            );
          })}
        </div>
      )}
      </div>

      {/* Full students list across groups (Vedomost & Results) */}
      <div id="results-workspace" style={{ scrollMarginTop: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 32, marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
        <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <span>📊</span>
          <span>{t('td_students_list')} — Guruhlar Vedomosti ({students.length})</span>
        </h2>
        <button
          type="button"
          onClick={exportVedomostCsv}
          className="btn primary sm"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            fontWeight: 800,
            background: 'linear-gradient(135deg, #0ea5e9, #0284c7)',
            borderColor: '#0284c7',
            padding: '8px 16px',
            borderRadius: 10,
            cursor: 'pointer',
          }}
          title="Barcha o'quvchilar ballari va guruhlarini CSV/Excel faylga yuklash"
        >
          <Download size={15} />
          <span>📥 CSV / Excel Yuklab Olish (Export Vedomost)</span>
        </button>
      </div>
      {students.length === 0 ? (
        <p className="muted">{t('gf_no_students')}</p>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('th_student')}</th>
                <th>{t('th_email')}</th>
                <th>Tarif</th>
                <th>Testlar</th>
                <th>Esselar</th>
                <th>{t('groups')}</th>
              </tr>
            </thead>
            <tbody>
              {students.map((s) => {
                const studentGroups = groups.filter((g) => (g.students ?? []).some((m) => m.id === s.id));
                return (
                <tr key={s.id}>
                  <td><strong>{s.full_name}</strong></td>
                  <td>{s.email}</td>
                  <td>
                    <span className={`badge ${s.has_pro ? 'green' : ''}`} style={{ fontWeight: 600 }}>
                      {s.has_pro ? `⭐ ${(s.subscription_plan || s.pro_status_label || 'PRO').toUpperCase()}` : (s.pro_status_label || 'Free')}
                    </span>
                  </td>
                  <td>{s.tests_count ?? 0} ta</td>
                  <td>{s.essays_count ?? 0} ta</td>
                  <td>
                    {studentGroups.map((g, idx) => (
                      <span key={g.id}>
                        {idx > 0 && ', '}
                        <Link to={`/groups/manage/${g.id}`}>{g.name}</Link>
                      </span>
                    ))}
                  </td>
                </tr>
              );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Submissions — recent_results from /teacher/. */}
      <h2>{t('recent_student_results')}</h2>
      <p className="muted small">{t('latest_submissions_hint')}</p>
      {recent.length === 0 ? (
        <p className="muted">{t('no_student_results_hint')}</p>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('th_student')}</th>
                <th>{t('th_test_name')}</th>
                <th>{t('score')}</th>
                <th>{t('status')}</th>
                <th>{t('date')}</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((r) => (
                <tr key={`${r.student}-${r.test}-${r.date}`}>
                  <td>{r.student}</td>
                  <td>{r.test}</td>
                  <td>{r.percentage}%</td>
                  <td>
                    <span className={`badge ${r.is_passed ? 'green' : 'rose'}`}>
                      {r.is_passed ? t('status_passed') : t('status_failed')}
                    </span>
                  </td>
                  <td className="muted small">{r.date ? r.date.slice(0, 16).replace('T', ' ') : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Essay queue links — essay UI lives in other streams; link out. */}      <h2>{t('teacher_queue')}</h2>
      <div className="grid">
        <div className="card">
          <strong>{t('essay_topics')}</strong>
          <p className="muted small">{t('td_queue_hint')}</p>
          <Link className="btn primary sm" to="/teacher/essays">
            {t('td_open_queue')} →
          </Link>
        </div>
        <div className="card">
          <strong>{t('lb_essay_title')}</strong>
          <p className="muted small">
            {board ? `${board.total_essays} ${t('lb_total_essays')} · ${board.total_students} ${t('lb_graded_students')}` : t('loading')}
          </p>
          <Link className="btn sm" to="/essay-leaderboard">
            {t('view_all')} →
          </Link>
        </div>
      </div>
      {board && board.podium.length > 0 && (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('lb_rank')}</th>
                <th>{t('lb_student')}</th>
                <th>{t('lb_best_score')}</th>
                <th>{t('lb_essays_col')}</th>
              </tr>
            </thead>
            <tbody>
              {board.podium.map((e) => (
                <tr key={e.student_id}>
                  <td>{e.rank}</td>
                  <td>{e.name}</td>
                  <td>
                    {e.best_score} <span className="muted small">({e.converted_score} / 75)</span>
                  </td>
                  <td>{e.essay_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Classroom Projector QR Modal */}
      {qrModalData && (
        <ClassroomQrModal
          isOpen={qrModalData.isOpen}
          onClose={() => setQrModalData(null)}
          title={qrModalData.title}
          code={qrModalData.code}
          webUrl={qrModalData.webUrl}
          tmaUrl={qrModalData.tmaUrl}
          subtitle={qrModalData.subtitle}
        />
      )}
      </div>

      {/* 📝 Teacher Homework 3-Step Wizard (Stage 4) */}
      <TeacherHomeworkWizard
        isOpen={hwModalOpen}
        onClose={() => setHwModalOpen(false)}
        onSuccess={() => {
          refreshOverview();
        }}
        groups={groups}
        initialGroupId={hwGroupId}
      />

      {drawerEssayId !== null && (
        <EssayReviewDrawer
          submissionId={drawerEssayId}
          onClose={() => setDrawerEssayId(null)}
          onSaved={() => {
            refreshOverview();
          }}
        />
      )}
    </div>
  );
}
