import type { LucideIcon } from 'lucide-react';
import {
  BarChart3,
  Building2,
  CreditCard,
  FilePlus2,
  FileText,
  FlaskConical,
  FolderKanban,
  FolderOpen,
  GraduationCap,
  LayoutDashboard,
  MessageSquare,
  PenLine,
  ReceiptText,
  RefreshCcw,
  Sparkles,
  Users,
} from 'lucide-react';

export interface PanelNavItem {
  to: string;
  labelKey: string;
  labelFallback: string;
  icon: LucideIcon;
  /** Extra match: forces active state for nested routes (e.g. /panel/tests/12/questions). */
  isActive?: (pathname: string) => boolean;
  end?: boolean;
}

export interface PanelNavGroup {
  id: string;
  titleKey: string;
  titleFallback: string;
  items: PanelNavItem[];
}

const isExact = (pathname: string, to: string) => pathname === to || pathname === `${to}/`;

/**
 * Single source of truth for the admin panel information architecture.
 * 16 admin sections grouped in 4 areas: Management, Content & RASH, Finance, Contact.
 */
export const PANEL_NAV_GROUPS: PanelNavGroup[] = [
  {
    id: 'manage',
    titleKey: 'panel_grp_manage',
    titleFallback: 'Boshqaruv',
    items: [
      { to: '/panel', labelKey: 'panel_nav_overview', labelFallback: 'Umumiy', icon: LayoutDashboard, end: true },
      { to: '/panel/users', labelKey: 'users', labelFallback: 'Foydalanuvchilar', icon: Users, isActive: (p) => p.startsWith('/panel/users') },
      { to: '/panel/teachers', labelKey: 'panel_nav_teachers', labelFallback: "O'qituvchilar", icon: GraduationCap, isActive: (p) => p.startsWith('/panel/teachers') },
      { to: '/panel/branches', labelKey: 'branches', labelFallback: 'Filiallar', icon: Building2, isActive: (p) => p.startsWith('/panel/branches') },
      { to: '/panel/groups', labelKey: 'groups', labelFallback: 'Guruhlar', icon: FolderKanban, isActive: (p) => p.startsWith('/panel/groups') },
    ],
  },
  {
    id: 'content',
    titleKey: 'panel_grp_content',
    titleFallback: 'Kontent va RASH',
    items: [
      {
        to: '/panel/tests',
        labelKey: 'panel_nav_tests',
        labelFallback: 'Testlar',
        icon: FileText,
        isActive: (p) => p.startsWith('/panel/tests') && !p.startsWith('/panel/tests/new') && !p.startsWith('/panel/tests/smart-create'),
      },
      { to: '/panel/tests/new', labelKey: 'panel_new_test', labelFallback: 'Yangi test', icon: FilePlus2, isActive: (p) => p.startsWith('/panel/tests/new') },
      {
        to: '/panel/tests/smart-create',
        labelKey: 'panel_action_smart_test',
        labelFallback: 'Smart test (JSON/AI)',
        icon: Sparkles,
        isActive: (p) => p.startsWith('/panel/tests/smart-create'),
      },
      { to: '/panel/topics', labelKey: 'essay_topics', labelFallback: 'Mavzular', icon: PenLine, isActive: (p) => p.startsWith('/panel/topics') },
      { to: '/panel/resources', labelKey: 'panel_nav_resources', labelFallback: 'Resurslar', icon: FolderOpen, isActive: (p) => p.startsWith('/panel/resources') },
      { to: '/panel/results', labelKey: 'panel_nav_results', labelFallback: 'Natijalar', icon: BarChart3, isActive: (p) => p.startsWith('/panel/results') },
      { to: '/panel/rash-admin', labelKey: 'panel_nav_rash_admin', labelFallback: 'RASH Admin', icon: FlaskConical, isActive: (p) => p.startsWith('/panel/rash-admin') },
    ],
  },
  {
    id: 'finance',
    titleKey: 'panel_grp_finance',
    titleFallback: 'Moliya',
    items: [
      { to: '/panel/tuition', labelKey: 'panel_nav_tuition', labelFallback: "To'lovlar (UZS)", icon: ReceiptText, isActive: (p) => p.startsWith('/panel/tuition') },
      { to: '/panel/subscriptions', labelKey: 'panel_nav_subscriptions', labelFallback: 'Obunalar', icon: CreditCard, isActive: (p) => p.startsWith('/panel/subscriptions') },
      { to: '/panel/billing', labelKey: 'panel_nav_billing', labelFallback: "Oylik to'lov", icon: RefreshCcw, isActive: (p) => p.startsWith('/panel/billing') },
    ],
  },
  {
    id: 'contact',
    titleKey: 'panel_grp_contact',
    titleFallback: 'Aloqa',
    items: [
      { to: '/panel/feedback', labelKey: 'panel_nav_feedback', labelFallback: 'Fikrlar', icon: MessageSquare, isActive: (p) => p.startsWith('/panel/feedback') },
    ],
  },
];

export const ALL_PANEL_NAV_ITEMS: PanelNavItem[] = PANEL_NAV_GROUPS.flatMap((g) => g.items);

export function panelNavItemActive(item: PanelNavItem, pathname: string): boolean {
  if (item.isActive) return item.isActive(pathname);
  if (item.end) return isExact(pathname, item.to);
  return pathname === item.to || pathname.startsWith(`${item.to}/`);
}

/** Most specific (longest) matching route wins, so nested pages highlight correctly. */
export function resolveActivePanelItem(pathname: string): PanelNavItem | undefined {
  return ALL_PANEL_NAV_ITEMS.filter((item) => panelNavItemActive(item, pathname)).sort((a, b) => b.to.length - a.to.length)[0];
}
