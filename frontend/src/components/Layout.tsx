import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  GamificationApi,
  isPlatformAdmin,
  type StreakInfoResponse,
} from '../lib/api';
import PlanBadge from './PlanBadge';
import { useCapabilities } from '../lib/entitlements';
import { resolveStudentAllowedSubjects, useSubject } from '../lib/useSubject';
import { formatDisplayName, initialsOf } from '../lib/displayName';
import {
  getAvailableWorkspaces,
  getDefaultWorkspace,
  shouldShowSubjectSwitcher,
  workspaceLanding,
  type WorkspaceMode,
} from '../lib/routeTitle';
import BottomNav from './BottomNav';
import Navbar from './Navbar';
import FooterCredit from './FooterCredit';
import MobileNavDrawer from './MobileNavDrawer';
import MobileProfileDrawer from './MobileProfileDrawer';
import SubjectSwitcher from './SubjectSwitcher';
import {
  BarChartIcon,
  CameraIcon,
  CreditCardIcon,
  FileTextIcon,
  FolderOpenIcon,
  HomeIcon,
  LayoutDashboardIcon,
  LogOutIcon,
  MailIcon,
  MicIcon,
  PenLineIcon,
  ScrollTextIcon,
  ShieldCheckIcon,
  SparklesIcon,
  SwordsIcon,
  TargetIcon,
  TrophyIcon,
  UserIcon,
  UserPlusIcon,
  UsersIcon,
} from './icons';
import Brand from './Brand';

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `nav-link side-link${isActive ? ' active' : ''}`;

const OWN_TEST_ITEMS = ['/tests/create', '/tests/scan-omr'];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="side-group">
      <p className="side-section">{title}</p>
      {children}
    </div>
  );
}

const PAGE_TITLES: [string, string][] = [
  ['/panel/tests', 'panel_test_control_center'],
  ['/panel/users', 'users'],
  ['/panel/teachers', 'manage_teachers'],
  ['/panel/branches', 'branches'],
  ['/panel/resources', 'rc_title'],
  ['/uzbek', 'uzc_nav'],
  ['/chemistry', 'studio_subject_chemistry'],
  ['/biology', 'studio_subject_biology'],
  ['/law', 'studio_subject_law'],
  ['/panel/topics', 'essay_topics'],
  ['/panel/tuition', 'tuition_title'],
  ['/panel/billing', 'bl_title'],
  ['/panel/subscriptions', 'nav_panel_subscriptions'],
  ['/panel/results', 'nav_panel_results'],
  ['/panel/feedback', 'fbi_title'],
  ['/panel/groups', 'groups'],
  ['/panel', 'tb_admin_panel'],
  ['/enterprise', 'enterprise_title'],
  ['/dashboard', 'tb_title_home'],
  ['/tests/create', 'create_smart_test'],
  ['/tests/scan-omr', 'titul_scanner'],
  ['/tests', 'tests'],
  ['/take', 'tests'],
  ['/essays', 'tb_title_essays'],
  ['/results', 'results_analysis'],
  ['/arena', 'arena'],
  ['/profile', 'tb_title_profile'],
  ['/groups', 'groups'],
  ['/my-homework', 'my_homework_title'],
  ['/speaking', 'tb_title_speaking'],
  ['/english', 'english_center_title'],
  ['/subscribe', 'pay_plans_title'],
  ['/plans', 'pay_plans_title'],
  ['/checkout', 'pay_plans_title'],
  ['/my-subscription', 'pay_current_sub'],
  ['/certificates', 'certificates'],
  ['/games', 'games'],
  ['/teacher/rash-builder', 'rash_builder_simple_title'],
  ['/teacher/studio', 'studio_title'],
  ['/teacher/titul', 'titul_scanner'],
  ['/teacher/ai-converter', 'nav_converter'],
  ['/teacher/essays', 'teacher_queue'],
  ['/teacher/finance', 'tuition_title'],
  ['/teacher', 'teacher_cabinet'],
  ['/analytics', 'analytics'],
];

const WORKSPACE_LABELS: Record<WorkspaceMode, readonly [string, string]> = {
  admin: ['workspace_mode_admin', 'Admin'],
  teacher: ['workspace_mode_teacher', 'Teacher'],
  student: ['workspace_mode_student', 'Student'],
  parent: ['workspace_mode_parent', 'Parent'],
};

export default function Layout() {
  const { user, logout } = useAuth();
  const { t } = useLang();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem('lms_sidebar_collapsed') === '1';
    } catch {
      return false;
    }
  });
  const [streakData, setStreakData] = useState<StreakInfoResponse | null>(null);
  const [navDrawerOpen, setNavDrawerOpen] = useState(false);
  const [profileDrawerOpen, setProfileDrawerOpen] = useState(false);
  const activeSubject = useSubject();
  const { pathname, search } = useLocation();
  // Student primary navigation: Mock is /tests?category=full_mock, everything else under /tests is "Mashqlar".
  const mockView = pathname.startsWith('/tests') && search.includes('category=full_mock');
  const practiceActive = pathname.startsWith('/tests') && !mockView && !OWN_TEST_ITEMS.some((p) => pathname.startsWith(p));

  const availableWorkspaces = getAvailableWorkspaces(user);
  const [workspaceOverride, setWorkspaceOverride] = useState<{ userId: number; mode: WorkspaceMode }>();
  let savedWorkspace: WorkspaceMode | null = null;
  if (user) {
    try {
      savedWorkspace = sessionStorage.getItem(`lms_workspace_mode:${user.id}`) as WorkspaceMode | null;
    } catch {
      // The workspace still works if browser storage is disabled.
    }
  }
  const preferredWorkspace = workspaceOverride && workspaceOverride.userId === user?.id
    ? workspaceOverride.mode : savedWorkspace;
  const workspace = getDefaultWorkspace(user, pathname, preferredWorkspace);

  const selectWorkspace = (mode: WorkspaceMode) => {
    if (!user || !availableWorkspaces.includes(mode)) return;
    setWorkspaceOverride({ userId: user.id, mode });
    try {
      sessionStorage.setItem(`lms_workspace_mode:${user.id}`, mode);
    } catch {
      /* ignore */
    }
    setOpen(false);
    navigate(workspaceLanding(mode, user));
  };

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('lms_sidebar_collapsed', next ? '1' : '0');
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const titleKey = PAGE_TITLES.find(([prefix]) => pathname.startsWith(prefix))?.[1];
  const pageTitle = titleKey ? t(titleKey) : 'GRANDEC';

  const isAdmin = isPlatformAdmin(user);
  const { caps } = useCapabilities();
  const { locked: studentTrackLocked, allowedSubjects: studentAllowedSubjects } =
    resolveStudentAllowedSubjects(user, activeSubject);
  const showSubjectSwitcher =
    shouldShowSubjectSwitcher(workspace, pathname) &&
    !(workspace === 'student' && studentTrackLocked && studentAllowedSubjects.length <= 1);

  useEffect(() => {
    if (!user || isAdmin) return;
    let active = true;
    GamificationApi.streak()
      .then((res) => {
        if (active) setStreakData(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user, isAdmin]);

  const visibleStreakData = !user || isAdmin ? null : streakData;

  const onLogout = async () => {
    await logout();
    navigate('/login');
  };

  const close = () => setOpen(false);
  // Admin Command Center (/panel/*) renders its own unified sidebar + command header
  // via AdminCommandShell, so the generic workspace chrome is skipped here.
  const adminPanelRoute = pathname === '/panel' || pathname.startsWith('/panel/') || pathname === '/control-panel' || pathname.startsWith('/control-panel/');
  if (adminPanelRoute) {
    return <Outlet />;
  }

  const examFocus = /^\/take\/\d+/.test(pathname);
  if (examFocus) {
    return (
      <div className="app exam-focus">
        <main id="main-content" className="content exam-focus-content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    );
  }

  return (
    <div className={`app gx-workspace${sidebarCollapsed ? ' sidebar-collapsed' : ''}`} data-workspace={workspace}>
      <aside className={`sidebar${open ? ' open' : ''}`} aria-label="Yon boshqaruv menyusi">
        <Link
          to={user ? workspaceLanding(workspace, user) : '/'}
          className="side-brand"
          onClick={close}
          aria-label="GRANDEC LMS"
        >
          <Brand />
        </Link>

        {/* Multi-role Workspace Switcher */}
        {availableWorkspaces.length > 1 && (
          <div className="side-workspace-switch" role="group" aria-label="Ish maydoni">
            {availableWorkspaces.map((mode) => (
              <button
                key={mode}
                type="button"
                className={`side-ws-btn${workspace === mode ? ' is-active' : ''}`}
                aria-pressed={workspace === mode}
                onClick={() => selectWorkspace(mode)}
                title={t(...WORKSPACE_LABELS[mode])}
              >
                {t(...WORKSPACE_LABELS[mode])}
              </button>
            ))}
          </div>
        )}

        <nav className="side-nav" aria-label="Ilova bo'limlari">
          {workspace === 'admin' && (
            <>
            <Section title={t('panel', 'Tizim Boshqaruvi')}>
              <NavLink to="/panel" end className={linkClass} onClick={close} title={t('panel_dashboard', 'Boshqaruv Paneli')}>
                <ShieldCheckIcon size={16} className="ico" /> <span className="side-label">{t('panel_dashboard', 'Boshqaruv Paneli')}</span>
              </NavLink>
            </Section>
            <Section title={t('users')}>
              <NavLink to="/panel/users" className={linkClass} onClick={close} title={t('users', 'Foydalanuvchilar')}>
                <UsersIcon size={16} className="ico" /> <span className="side-label">{t('users', 'Foydalanuvchilar')}</span>
              </NavLink>
              <NavLink to="/panel/teachers" className={linkClass} onClick={close} title={t('manage_teachers', "O'qituvchilar")}>
                <UserPlusIcon size={16} className="ico" /> <span className="side-label">{t('manage_teachers', "O'qituvchilar")}</span>
              </NavLink>
              <NavLink to="/enterprise" className={linkClass} onClick={close} title={t('enterprise_title', "O'quv Markazlari")}>
                <LayoutDashboardIcon size={16} className="ico" /> <span className="side-label">{t('enterprise_title', "O'quv Markazlari")}</span>
              </NavLink>
              <NavLink to="/panel/resources" className={linkClass} onClick={close} title={t('rc_title', 'Resource Center')}>
                <ShieldCheckIcon size={16} className="ico" /> <span className="side-label">{t('rc_title', 'Resource Center')}</span>
              </NavLink>
              <NavLink to="/panel/branches" className={linkClass} onClick={close} title={t('branches', 'Filiallar')}>
                <HomeIcon size={16} className="ico" /> <span className="side-label">{t('branches', 'Filiallar')}</span>
              </NavLink>
              <NavLink to="/panel/groups" className={linkClass} onClick={close} title={t('groups', 'Guruhlar')}>
                <FolderOpenIcon size={16} className="ico" /> <span className="side-label">{t('groups', 'Guruhlar')}</span>
              </NavLink>
            </Section>
            <Section title={t('tests')}>
              <NavLink to="/panel/tests" className={linkClass} onClick={close} title={t('all_tests_control', 'Barcha Testlar')}>
                <FileTextIcon size={16} className="ico" /> <span className="side-label">{t('all_tests_control', 'Barcha Testlar')}</span>
              </NavLink>
              <NavLink to="/panel/topics" className={linkClass} onClick={close} title={t('essay_topics', 'Esse Mavzulari')}>
                <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('essay_topics', 'Esse Mavzulari')}</span>
              </NavLink>
              <NavLink to="/teacher/essays" className={linkClass} onClick={close} title={t('teacher_queue', 'Esse Tekshiruvi')}>
                <SparklesIcon size={16} className="ico" /> <span className="side-label">{t('teacher_queue', 'Esse Tekshiruvi')}</span>
              </NavLink>
            </Section>
            <Section title={t('analytics')}>
              <NavLink to="/panel/tuition" className={linkClass} onClick={close} title={t('tuition_title', "To'lovlar va Cheklar")}>
                <CreditCardIcon size={16} className="ico" /> <span className="side-label">{t('tuition_title', "To'lovlar va Cheklar")}</span>
              </NavLink>
              <NavLink to="/panel/billing" className={linkClass} onClick={close} title={t('bl_title')}>
                <CreditCardIcon size={16} className="ico" /> <span className="side-label">{t('bl_title')}</span>
              </NavLink>
              <NavLink to="/panel/subscriptions" className={linkClass} onClick={close} title={t('nav_panel_subscriptions')}>
                <CreditCardIcon size={16} className="ico" /> <span className="side-label">{t('nav_panel_subscriptions')}</span>
              </NavLink>
              <NavLink to="/panel/results" className={linkClass} onClick={close} title={t('nav_panel_results')}>
                <BarChartIcon size={16} className="ico" /> <span className="side-label">{t('nav_panel_results')}</span>
              </NavLink>
              <NavLink to="/analytics" className={linkClass} onClick={close} title={t('analytics', 'Hisobotlar')}>
                <BarChartIcon size={16} className="ico" /> <span className="side-label">{t('analytics', 'Hisobotlar')}</span>
              </NavLink>
              <NavLink to="/panel/feedback" className={linkClass} onClick={close} title={t('fbi_title', 'Fikrlar va Murojaatlar')}>
                <MailIcon size={16} className="ico" /> <span className="side-label">{t('fbi_title', 'Fikrlar va Murojaatlar')}</span>
              </NavLink>
            </Section>
            </>
          )}

          {workspace === 'teacher' && (
            <>
            <Section title={t('role_teacher', "O'qituvchi Kabineti")}>
              <NavLink to={workspaceLanding(workspace, user)} end className={linkClass} onClick={close} title={t('teacher_cabinet', "O'qituvchi Kabineti")}>
                <LayoutDashboardIcon size={16} className="ico" /> <span className="side-label">{t('teacher_cabinet', "O'qituvchi Kabineti")}</span>
              </NavLink>
              <NavLink to="/groups" className={linkClass} onClick={close} title={t('my_groups', 'Mening Guruhlarim')}>
                <FolderOpenIcon size={16} className="ico" /> <span className="side-label">{t('my_groups', 'Mening Guruhlarim')}</span>
              </NavLink>
            </Section>
            <Section title={t('nav_teacher_studio_rash', 'Ustoz Studiyasi & RASH')}>
              <NavLink to="/teacher/studio" className={linkClass} onClick={close} title={t('studio_title', 'Ustoz Studiyasi')}>
                <SparklesIcon size={16} className="ico" /> <span className="side-label">{t('studio_title', 'Ustoz Studiyasi')}</span>
              </NavLink>
              <NavLink to="/teacher/rash-builder" className={linkClass} onClick={close} title="RASH Test Yaratish">
                <PenLineIcon size={16} className="ico" /> <span className="side-label">RASH Test</span>
              </NavLink>
              <NavLink to="/teacher/essays" className={linkClass} onClick={close} title={t('teacher_queue', 'Esse Tekshiruvi')}>
                <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('teacher_queue', 'Esse Tekshiruvi')}</span>
              </NavLink>
            </Section>
            <Section title={t('nav_analytics_results', 'Analitika & Natijalar')}>
              <NavLink to="/analytics" className={linkClass} onClick={close} title={t('nav_analytics_results', 'Analitika & Natijalar')}>
                <BarChartIcon size={16} className="ico" /> <span className="side-label">{t('nav_analytics_results', 'Analitika & Natijalar')}</span>
              </NavLink>
              {caps?.can_use_titul_omr && (
                <NavLink to="/teacher/titul" className={linkClass} onClick={close} title={t('titul_scanner', 'Titul / OMR')}>
                  <CameraIcon size={16} className="ico" /> <span className="side-label">{t('titul_scanner', 'Titul / OMR')}</span>
                </NavLink>
              )}
              <NavLink to="/teacher/finance" className={linkClass} onClick={close} title={t('tuition_title', "To'lov va Davomat")}>
                <CreditCardIcon size={16} className="ico" /> <span className="side-label">{t('tuition_title', "To'lov va Davomat")}</span>
              </NavLink>
            </Section>
            </>
          )}

          {workspace === 'student' && (
            <>
            <Section title={t('main_menu', 'Asosiy Menyu')}>
              <NavLink to={workspaceLanding(workspace, user)} end className={linkClass} onClick={close} title={t('bnav_today', 'Bugun')}>
                <HomeIcon size={16} className="ico" /> <span className="side-label">{t('bnav_today', 'Bugun')}</span>
              </NavLink>
              <NavLink
                to="/tests"
                className={() => `nav-link side-link${practiceActive ? ' active' : ''}`}
                onClick={close}
                title={t('bnav_practice', 'Mashqlar')}
              >
                <FileTextIcon size={16} className="ico" /> <span className="side-label">{t('bnav_practice', 'Mashqlar')}</span>
              </NavLink>
              <NavLink
                to={`/learning?subject=${activeSubject}#mistakes`}
                className={() => `nav-link side-link${pathname.startsWith('/learning') ? ' active' : ''}`}
                onClick={close}
                title={t('bnav_mistakes', 'Xatolar')}
              >
                <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('bnav_mistakes', 'Xatolar')}</span>
              </NavLink>
              <NavLink
                to={`/tests?subject=${activeSubject}&category=full_mock`}
                className={() => `nav-link side-link${mockView ? ' active' : ''}`}
                onClick={close}
                title={t('bnav_mock', 'Mock')}
              >
                <TargetIcon size={16} className="ico" /> <span className="side-label">{t('bnav_mock', 'Mock')}</span>
              </NavLink>
              <NavLink to="/profile" className={linkClass} onClick={close} title={t('bnav_profile', 'Profil')}>
                <UserIcon size={16} className="ico" /> <span className="side-label">{t('bnav_profile', 'Profil')}</span>
              </NavLink>
            </Section>
            {/* Secondary destinations: subject hub, essays, homework, groups, certificates, arena, games */}
            <Section title={t('shome_more', "Qo'shimcha")}>
              <NavLink to={`/${activeSubject}`} className={linkClass} onClick={close} title={t('shome_open_hub', 'Fan markazi')}>
                <SparklesIcon size={16} className="ico" /> <span className="side-label">{t('shome_open_hub', 'Fan markazi')}</span>
              </NavLink>
              <NavLink to="/my-homework" className={linkClass} onClick={close} title={t('my_homework_title', 'Mening vazifalarim')}>
                <FileTextIcon size={16} className="ico" /> <span className="side-label">{t('my_homework_title', 'Mening vazifalarim')}</span>
              </NavLink>
              {activeSubject !== 'english' && (
                <NavLink to="/essays" className={linkClass} onClick={close} title={t('ai_essay_studio', 'AI Esse Studiyasi')}>
                  <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('ai_essay_studio', 'AI Esse Studiyasi')}</span>
                </NavLink>
              )}
              <NavLink to="/results" className={linkClass} onClick={close} title={t('results_analysis', 'Natijalar va Tahlil')}>
                <TrophyIcon size={16} className="ico" /> <span className="side-label">{t('results_analysis', 'Natijalar va Tahlil')}</span>
              </NavLink>
              <NavLink to="/groups" className={linkClass} onClick={close} title={t('my_group_ranking', 'Guruhim va Reyting')}>
                <UsersIcon size={16} className="ico" /> <span className="side-label">{t('my_group_ranking', 'Guruhim va Reyting')}</span>
              </NavLink>
              <NavLink to="/certificates" className={linkClass} onClick={close} title={t('certificates', 'Sertifikatlar')}>
                <ScrollTextIcon size={16} className="ico" /> <span className="side-label">{t('certificates', 'Sertifikatlar')}</span>
              </NavLink>
              <NavLink to="/arena" className={linkClass} onClick={close} title={t('arena_live_duel', '1v1 Arena (Jonli jang)')}>
                <SwordsIcon size={16} className="ico" /> <span className="side-label">{t('arena_live_duel', '1v1 Arena (Jonli jang)')}</span>
              </NavLink>
              <NavLink to="/games" className={linkClass} onClick={close} title={t('games', "O'yinlar")}>
                <SparklesIcon size={16} className="ico" /> <span className="side-label">{t('games', "O'yinlar")}</span>
              </NavLink>
              <NavLink to="/tests/scan-omr" className={linkClass} onClick={close} title={t('titul_scanner', 'Titul Skaner (OMR)')}>
                <CameraIcon size={16} className="ico" /> <span className="side-label">{t('titul_scanner', 'Titul Skaner (OMR)')}</span>
              </NavLink>
              {activeSubject === 'english' && (
                <NavLink to="/speaking" className={linkClass} onClick={close} title="AI Speaking">
                  <MicIcon size={16} className="ico" /> <span className="side-label">AI Speaking</span>
                </NavLink>
              )}
            </Section>
            </>
          )}

          {workspace === 'parent' && (
            <Section title={t('parent', 'Ota-ona')}>
              <NavLink to="/parent" className={linkClass} onClick={close} title={t('children', 'Farzandlarim')}>
                <HomeIcon size={16} className="ico" /> <span className="side-label">{t('children', 'Farzandlarim')}</span>
              </NavLink>
            </Section>
          )}

          {workspace === 'student' && !sidebarCollapsed && <PlanBadge variant="card" onNavigate={close} />}
        </nav>

        <div className="side-user">
          <span className="avatar">{initialsOf(user?.full_name, user?.email)}</span>
          <span className="side-user-meta">
            <strong>{formatDisplayName(user?.full_name, user?.email) || t('user_default')}</strong>
            <small>{user?.role ? t(`role_${user.role}`, user.role) : ''}</small>
          </span>
          <button className="btn ghost sm" onClick={onLogout} title={t('logout')} aria-label={t('logout')}>
            <LogOutIcon size={14} className="ico" />
          </button>
        </div>
      </aside>
      {open && <div className="overlay" onClick={close} aria-hidden="true" />}

      <div className="main">
        <Navbar
          streakData={visibleStreakData}
          onOpenProfile={() => setProfileDrawerOpen(true)}
          onOpenMenu={() => setNavDrawerOpen(true)}
          pageTitle={pageTitle}
          workspace={workspace}
          showSubjectSwitcher={showSubjectSwitcher}
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={toggleSidebar}
        />
        {showSubjectSwitcher && (
          <div className="tb-subject gx-subject-rail">
            <SubjectSwitcher variant="seg" />
          </div>
        )}
        <main id="main-content" className="content" tabIndex={-1}>
          <Outlet />
          <FooterCredit />
        </main>
      </div>

      <BottomNav workspace={workspace} onOpenProfile={() => setProfileDrawerOpen(true)} />
      <MobileNavDrawer
        isOpen={navDrawerOpen}
        onClose={() => setNavDrawerOpen(false)}
        workspace={workspace}
        availableWorkspaces={availableWorkspaces}
        onSelectWorkspace={selectWorkspace}
      />
      <MobileProfileDrawer
        isOpen={profileDrawerOpen}
        onClose={() => setProfileDrawerOpen(false)}
        onOpenMenu={() => {
          setProfileDrawerOpen(false);
          setNavDrawerOpen(true);
        }}
      />
    </div>
  );
}
