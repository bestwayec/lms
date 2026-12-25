import type { LucideIcon } from 'lucide-react';
import {
  Building2,
  CreditCard,
  FileText,
  FolderKanban,
  FolderOpen,
  GraduationCap,
  LayoutDashboard,
  PenLine,
  ReceiptText,
  Settings,
  Users,
} from 'lucide-react';
import { isFeatureEnabled } from '../../lib/featureFlags.ts';

export interface PanelNavItem {
  to: string;
  labelKey: string;
  labelFallback: string;
  icon: LucideIcon;
  /** Optional feature flag required to show this item in the primary sidebar. */
  featureFlag?: string;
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
 * Single source of truth for Admin Panel navigation.
 * Focused on 4 core groups (8 primary items). Non-essential enterprise items
 * (O'quv markazlari, Filiallar, Resurslar markazi, Kurs to'lovlari) are gated
 * behind `enterpriseOrg` (default: false) and there is strictly ONE billing link.
 */
export const PANEL_NAV_GROUPS: PanelNavGroup[] = [
  {
    id: 'manage',
    titleKey: 'panel_grp_manage',
    titleFallback: 'Boshqaruv',
    items: [
      { to: '/panel', labelKey: 'panel_nav_overview', labelFallback: 'Admin panel', icon: LayoutDashboard, end: true },
    ],
  },
  {
    id: 'users',
    titleKey: 'panel_grp_users',
    titleFallback: 'Foydalanuvchilar',
    items: [
      { to: '/panel/users', labelKey: 'users', labelFallback: 'Foydalanuvchilar', icon: Users, isActive: (p) => p.startsWith('/panel/users') },
      { to: '/panel/teachers', labelKey: 'panel_nav_teachers', labelFallback: 'Ustozlar', icon: GraduationCap, isActive: (p) => p.startsWith('/panel/teachers') },
      { to: '/panel/groups', labelKey: 'groups', labelFallback: 'Guruhlar', icon: FolderKanban, isActive: (p) => p.startsWith('/panel/groups') },
    ],
  },
  {
    id: 'exams',
    titleKey: 'panel_grp_exams',
    titleFallback: 'Imtihonlar',
    items: [
      {
        to: '/panel/tests',
        labelKey: 'panel_nav_tests',
        labelFallback: 'Barcha testlar',
        icon: FileText,
        isActive: (p) => p.startsWith('/panel/tests'),
      },
      {
        to: '/panel/topics',
        labelKey: 'panel_nav_essays_rubrics',
        labelFallback: 'Esse va rubrikalar',
        icon: PenLine,
        isActive: (p) => p.startsWith('/panel/topics') || p.startsWith('/panel/essays'),
      },
    ],
  },
  {
    id: 'finance_system',
    titleKey: 'panel_grp_finance_system',
    titleFallback: 'Moliya va Tizim',
    items: [
      {
        to: '/panel/billing',
        labelKey: 'panel_nav_billing',
        labelFallback: "Obuna va to'lovlar",
        icon: CreditCard,
        isActive: (p) => p.startsWith('/panel/billing') || p.startsWith('/panel/subscriptions'),
      },
      {
        to: '/panel/settings',
        labelKey: 'panel_nav_ai_system',
        labelFallback: 'AI va tizim',
        icon: Settings,
        isActive: (p) => p.startsWith('/panel/settings') || p.startsWith('/panel/rash-admin'),
      },
    ],
  },
];

/** Optional enterprise / secondary links hidden unless `enterpriseOrg` is ON. */
export const ENTERPRISE_PANEL_NAV_ITEMS: PanelNavItem[] = [
  { to: '/enterprise', labelKey: 'enterprise_title', labelFallback: "O'quv markazlari", icon: Building2, featureFlag: 'enterpriseOrg', isActive: (p) => p.startsWith('/enterprise') },
  { to: '/panel/branches', labelKey: 'branches', labelFallback: 'Filiallar', icon: Building2, featureFlag: 'enterpriseOrg', isActive: (p) => p.startsWith('/panel/branches') },
  { to: '/panel/resources', labelKey: 'panel_nav_resources', labelFallback: 'Resurslar markazi', icon: FolderOpen, featureFlag: 'enterpriseOrg', isActive: (p) => p.startsWith('/panel/resources') },
  { to: '/panel/tuition', labelKey: 'panel_nav_tuition', labelFallback: "Kurs to'lovlari", icon: ReceiptText, featureFlag: 'enterpriseOrg', isActive: (p) => p.startsWith('/panel/tuition') },
];

export const ALL_PANEL_NAV_ITEMS: PanelNavItem[] = PANEL_NAV_GROUPS.flatMap((g) => g.items);

export function getVisiblePanelNavGroups(): PanelNavGroup[] {
  const showEnterprise = isFeatureEnabled('enterpriseOrg');
  if (!showEnterprise) return PANEL_NAV_GROUPS;
  return [
    ...PANEL_NAV_GROUPS,
    {
      id: 'enterprise',
      titleKey: 'panel_grp_enterprise',
      titleFallback: 'Enterprise',
      items: ENTERPRISE_PANEL_NAV_ITEMS,
    },
  ];
}

export function getVisiblePanelNavItems(): PanelNavItem[] {
  return getVisiblePanelNavGroups().flatMap((g) => g.items);
}

export function panelNavItemActive(item: PanelNavItem, pathname: string): boolean {
  if (item.isActive) return item.isActive(pathname);
  if (item.end) return isExact(pathname, item.to);
  return pathname === item.to || pathname.startsWith(`${item.to}/`);
}

/** Most specific (longest) matching route wins, so nested pages highlight correctly. */
export function resolveActivePanelItem(pathname: string): PanelNavItem | undefined {
  const all = [...ALL_PANEL_NAV_ITEMS, ...ENTERPRISE_PANEL_NAV_ITEMS];
  return all.filter((item) => panelNavItemActive(item, pathname)).sort((a, b) => b.to.length - a.to.length)[0];
}
