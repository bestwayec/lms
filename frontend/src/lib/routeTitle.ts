/** Route title & role-workspace helpers (pure TS for Node tests + React shell). */

export type WorkspaceMode = 'admin' | 'teacher' | 'student' | 'parent';

export interface WorkspaceUserShape {
  role?: string;
  is_staff?: boolean;
  is_superuser?: boolean;
  is_platform_admin?: boolean;
  is_active?: boolean;
}

const ROUTE_TITLES: ReadonlyArray<readonly [string, string, string]> = [
  ['/panel/tests/smart-create', 'x_smart_create', 'Smart Test Yaratish'],
  ['/panel/tests/new', 'panel_new_test', 'Yangi Test Yaratish'],
  ['/panel/tests', 'panel_test_control_center', 'Testlar Nazorati'],
  ['/panel/rash-admin', 'panel_nav_rash_admin', 'RASH Admin'],
  ['/panel/resources', 'rc_title', 'Resurslar markazi'],
  ['/panel/teachers', 'manage_teachers', "O'qituvchilarni Boshqarish"],
  ['/panel/branches', 'branches', 'Filiallar'],
  ['/panel/topics', 'essay_topics', 'Esse Mavzulari'],
  ['/panel/feedback', 'fbi_title', 'Fikr-mulohazalar'],
  ['/panel/tuition', 'tuition_title', "To'lov Cheklari"],
  ['/panel/billing', 'bl_title', 'Obuna va to‘lovlar'],
  ['/panel/subscriptions', 'nav_panel_subscriptions', 'Obunalar va to‘lovlar'],
  ['/panel/results', 'nav_panel_results', 'Natijalar va urinishlar'],
  ['/learning', 'lp_title', 'O‘quv yo‘li'],
  ['/panel/users', 'users', 'Foydalanuvchilar'],
  ['/panel/groups', 'groups', 'Guruhlar'],
  ['/panel', 'tb_admin_panel', 'Admin Panel'],
  ['/enterprise', 'enterprise_title', "O'quv Markazlari"],
  ['/teacher/rash-builder', 'rash_builder_simple_title', 'RASH Test Konstruktori'],
  ['/teacher/studio', 'studio_title', 'Test Studio'],
  ['/teacher/essays', 'teacher_queue', 'Esse Tekshiruvi'],
  ['/teacher/finance', 'tuition_title', "O'qituvchi Moliyasi"],
  ['/teacher/ai-converter', 'nav_converter', 'AI Test Konvertor'],
  ['/teacher', 'teacher_cabinet', "O'qituvchi Kabineti"],
  ['/tests/create', 'create_smart_test', 'Yangi Test Yaratish'],
  ['/tests/scan-omr', 'titul_scanner', 'Titul Skaner (OMR)'],
  ['/tests', 'tests', 'Testlar'],
  ['/take', 'tests', 'Test Topshirish'],
  ['/english-exam', 'tests', 'Imtihon'],
  ['/groups', 'groups', 'Guruhlar'],
  ['/join', 'join', "Guruhga Qo'shilish"],
  ['/my-homework', 'my_homework_title', 'Vazifalarim'],
  ['/essays', 'tb_title_essays', 'AI Esse Studiyasi'],
  ['/results', 'results_analysis', 'Natijalar va Tahlil'],
  ['/certificates', 'certificates', 'Sertifikatlar'],
  ['/arena', 'arena', '1v1 Arena'],
  ['/tournaments', 'tournaments', 'Turnirlar'],
  ['/games', 'games', "O'yinlar"],
  ['/analytics', 'analytics', 'Tahlillar'],
  ['/import', 'import_title', 'CSV Import'],
  ['/speaking', 'tb_title_speaking', 'AI Speaking'],
  ['/english', 'english_center_title', 'English Center'],
  ['/vocabulary', 'voc_studio_title', 'Vocabulary Studio'],
  ['/teacher/english', 'ten_workspace_title', 'English Workspace'],
  ['/grammar', 'gram_studio_title', 'Grammar Studio'],
  ['/parent', 'parent', 'Ota-ona Nazorati'],
  ['/profile', 'tb_title_profile', 'Profil'],
  ['/subscribe', 'pay_plans_title', 'Obuna Rejalari'],
  ['/plans', 'pay_plans_title', 'Obuna Rejalari'],
  ['/my-subscription', 'pay_current_sub', 'Mening Obunam'],
  ['/dashboard', 'tb_title_home', 'Boshqaruv Paneli'],
  ['/tma', 'tma_title', 'GRANDEC Telegram Mini App'],
  ['/login', 'login', 'Tizimga kirish'],
  ['/register', 'register', "Ro'yxatdan o'tish"],
  ['/password-reset', 'forgot_password_title', 'Parolni tiklash'],
  ['/pricing', 'pay_plans_title', 'Tariflar'],
];

export function resolveRouteTitle(
  pathname: string,
  tr?: (key: string, fallback?: string) => string,
): string {
  const clean = (pathname || '/').replace(/\/+$/, '') || '/';
  if (clean === '/') return 'GRANDEC — Milliy Sertifikat, IELTS/CEFR va BMBA Intellektual LMS';
  for (const [prefix, key, fallback] of ROUTE_TITLES) {
    if (clean === prefix || clean.startsWith(`${prefix}/`)) {
      const label = tr ? tr(key, fallback) : fallback;
      const resolved = label && label !== key ? label : fallback;
      return `${resolved} | GRANDEC`;
    }
  }
  return 'GRANDEC';
}

export function isAdminRole(user: WorkspaceUserShape | null | undefined): boolean {
  if (!user || user.is_active === false) return false;
  return Boolean(
    user.is_platform_admin ||
      user.is_superuser ||
      user.role === 'admin',
  );
}

export function getAvailableWorkspaces(user: WorkspaceUserShape | null | undefined): WorkspaceMode[] {
  if (!user || user.is_active === false) return ['student'];
  const admin = isAdminRole(user);
  const teacher = admin || user.role === 'teacher' || user.role === 'center_admin';
  const parent = user.role === 'parent';
  const modes: WorkspaceMode[] = [];
  if (admin) modes.push('admin');
  if (teacher) modes.push('teacher');
  if (parent) modes.push('parent');
  if (!admin && user.role !== 'parent') modes.push('student');
  else if (admin) modes.push('student');
  return modes.length ? modes : ['student'];
}

export function getDefaultWorkspace(
  user: WorkspaceUserShape | null | undefined,
  pathname?: string,
  preference?: WorkspaceMode | null,
): WorkspaceMode {
  if (!user || user.is_active === false) return 'student';
  const admin = isAdminRole(user);
  if (pathname) {
    if (inRoute(pathname, '/panel') && admin) return 'admin';
    if (inRoute(pathname, '/enterprise') && (admin || user.role === 'center_admin')) {
      return admin ? 'admin' : 'teacher';
    }
    if (inRoute(pathname, '/teacher') && (admin || user.role === 'teacher')) {
      return 'teacher';
    }
    if (inRoute(pathname, '/dashboard/student') && getAvailableWorkspaces(user).includes('student')) return 'student';
  }
  if (preference && getAvailableWorkspaces(user).includes(preference)) return preference;
  if (admin) return 'admin';
  if (user.role === 'teacher' || user.role === 'center_admin') return 'teacher';
  if (user.role === 'parent') return 'parent';
  return 'student';
}

function inRoute(pathname: string, prefix: string) {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function workspaceLanding(workspace: WorkspaceMode, user?: WorkspaceUserShape | null): string {
  if (workspace === 'teacher') return user?.role === 'center_admin' && !isAdminRole(user) ? '/enterprise' : '/teacher';
  if (workspace === 'admin') return '/panel';
  if (workspace === 'parent') return '/parent';
  return user && (user.role !== 'student' || isAdminRole(user)) ? '/dashboard/student' : '/dashboard';
}

export function shouldShowSubjectSwitcher(workspace: WorkspaceMode, pathname: string): boolean {
  if (workspace === 'admin' || workspace === 'parent') return false;
  if (workspace === 'teacher') {
    if (pathname.startsWith('/tests/create') || pathname.startsWith('/tests/scan-omr')) {
      return false;
    }
    return (
      pathname.startsWith('/tests') ||
      pathname.startsWith('/essays') ||
      pathname.startsWith('/speaking')
    );
  }
  return !pathname.startsWith('/panel') && !pathname.startsWith('/enterprise');
}
