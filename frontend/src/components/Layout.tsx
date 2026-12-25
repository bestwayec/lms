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
import { hasEssayModuleForUser } from '../ecosystem/subjectState';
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
import { getVisiblePanelNavGroups, panelNavItemActive } from './panel/panelNav';
import { BookOpen, Radio, User } from 'lucide-react';
import {
  CameraIcon,
  FileTextIcon,
  FolderOpenIcon,
  HomeIcon,
  LayoutDashboardIcon,
  LogOutIcon,
  PenLineIcon,
  SparklesIcon,
} from './icons';
import Brand from './Brand';

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `nav-link side-link${isActive ? ' active' : ''}`;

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
  ['/panel/billing', 'panel_nav_billing'],
  ['/panel/subscriptions', 'panel_nav_billing'],
  ['/panel/settings', 'panel_nav_ai_system'],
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
  const { pathname } = useLocation();
  const visibleAdminGroups = getVisiblePanelNavGroups();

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
  const essayEnabled = hasEssayModuleForUser(user);
  const showSubjectSwitcher = shouldShowSubjectSwitcher(workspace, pathname);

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
      <aside className={`sidebar${open ? ' open' : ''}`} aria-label={t('nav_sidebar_label', 'Yon boshqaruv menyusi')}>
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
          <div className="side-workspace-switch" role="group" aria-label={t('workspace_switch_label', 'Ish maydoni')}>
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

        <nav className="side-nav" aria-label={t('nav_sections_label', "Ilova bo'limlari")}>
          {workspace === 'admin' && (
            <>
              {visibleAdminGroups.map((group) => (
                <Section key={group.id} title={t(group.titleKey, group.titleFallback)}>
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    const label = t(item.labelKey, item.labelFallback);
                    const active = panelNavItemActive(item, pathname);
                    return (
                      <NavLink
                        key={item.to}
                        to={item.to}
                        end={item.end}
                        className={({ isActive }) => linkClass({ isActive: isActive || active })}
                        onClick={close}
                        title={label}
                      >
                        <Icon size={16} className="ico" aria-hidden="true" />
                        <span className="side-label">{label}</span>
                      </NavLink>
                    );
                  })}
                </Section>
              ))}
            </>
          )}

          {workspace === 'teacher' && (
            <Section title={t('nav_sec_teacher', 'Ustoz kabineti')}>
              <NavLink to="/teacher" end className={linkClass} onClick={close} title={t('nav_teacher_home', 'Ustoz paneli')}>
                <LayoutDashboardIcon size={16} className="ico" /> <span className="side-label">{t('nav_teacher_home', 'Ustoz paneli')}</span>
              </NavLink>
              <NavLink to="/groups" className={linkClass} onClick={close} title={t('nav_teacher_groups', 'Guruhlarim')}>
                <FolderOpenIcon size={16} className="ico" /> <span className="side-label">{t('nav_teacher_groups', 'Guruhlarim')}</span>
              </NavLink>
              <NavLink to="/teacher/studio" className={linkClass} onClick={close} title={t('nav_teacher_exams', 'Imtihonlarim')}>
                <SparklesIcon size={16} className="ico" /> <span className="side-label">{t('nav_teacher_exams', 'Imtihonlarim')}</span>
              </NavLink>
              <NavLink to="/teacher/essays" className={linkClass} onClick={close} title={t('nav_teacher_essays', 'Esse navbati')}>
                <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('nav_teacher_essays', 'Esse navbati')}</span>
              </NavLink>
              <NavLink to="/teacher/live" className={linkClass} onClick={close} title={t('eco_live_title', 'PIN Live')}>
                <Radio size={16} className="ico" /> <span className="side-label">{t('eco_live_title', 'PIN Live')}</span>
              </NavLink>
              {caps?.can_use_titul_omr === true && (
                <NavLink to="/teacher/titul" className={linkClass} onClick={close} title={t('nav_teacher_titul', 'Titul (OMR)')}>
                  <CameraIcon size={16} className="ico" /> <span className="side-label">{t('nav_teacher_titul', 'Titul (OMR)')}</span>
                </NavLink>
              )}
            </Section>
          )}

          {workspace === 'student' && (
            <Section title={t('nav_sec_main', 'Asosiy menyu')}>
              <NavLink
                to="/dashboard/student"
                className={() => `nav-link side-link${pathname === '/dashboard/student' || pathname === '/dashboard' ? ' active' : ''}`}
                onClick={close}
                title={t('nav_student_home', 'Bosh sahifa')}
              >
                <HomeIcon size={16} className="ico" /> <span className="side-label">{t('nav_student_home', 'Bosh sahifa')}</span>
              </NavLink>
              <NavLink
                to="/tests"
                className={() => `nav-link side-link${pathname.startsWith('/tests') ? ' active' : ''}`}
                onClick={close}
                title={t('nav_student_exams', 'Imtihonlar')}
              >
                <FileTextIcon size={16} className="ico" /> <span className="side-label">{t('nav_student_exams', 'Imtihonlar')}</span>
              </NavLink>
              <NavLink
                to="/topics"
                className={linkClass}
                onClick={close}
                title={t('eco_topics_title', 'Mavzuli testlar')}
              >
                <BookOpen size={16} className="ico" /> <span className="side-label">{t('eco_topics_title', 'Mavzuli testlar')}</span>
              </NavLink>
              {essayEnabled && (
                <NavLink to="/essays" className={linkClass} onClick={close} title={t('nav_student_essays', 'AI Esse')}>
                  <PenLineIcon size={16} className="ico" /> <span className="side-label">{t('nav_student_essays', 'AI Esse')}</span>
                </NavLink>
              )}
              <NavLink to="/live" className={linkClass} onClick={close} title={t('eco_live_title', 'PIN Live')}>
                <Radio size={16} className="ico" /> <span className="side-label">{t('eco_live_title', 'PIN Live')}</span>
              </NavLink>
              <NavLink to="/profile" className={linkClass} onClick={close} title={t('bnav_profile', 'Profil')}>
                <User size={16} className="ico" /> <span className="side-label">{t('bnav_profile', 'Profil')}</span>
              </NavLink>
            </Section>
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
