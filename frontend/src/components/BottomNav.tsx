import { workspaceLanding } from '../lib/routeTitle';
import { useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { BarChart3, FileText, Home, ListChecks, NotebookPen, ShieldCheck, Timer, User, Users } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { hapticSelect } from '../lib/haptics';
import { useSubject } from '../lib/useSubject';
import type { WorkspaceMode } from '../lib/routeTitle';

interface BottomNavProps {
  onOpenProfile?: () => void;
  workspace?: WorkspaceMode;
}

export default function BottomNav({ onOpenProfile, workspace = 'student' }: BottomNavProps) {
  const { user, openAuthModal } = useAuth();
  const { t } = useLang();
  const { pathname, search } = useLocation();
  const activeSubject = useSubject();
  const [isKeyboardOpen, setIsKeyboardOpen] = useState(false);

  useEffect(() => {
    const handleFocusIn = (e: FocusEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        setIsKeyboardOpen(true);
      }
    };

    const handleFocusOut = () => {
      setIsKeyboardOpen(false);
    };

    const handleResize = () => {
      if (window.visualViewport) {
        const diff = window.innerHeight - window.visualViewport.height;
        setIsKeyboardOpen(diff > 120);
      }
    };

    window.addEventListener('focusin', handleFocusIn);
    window.addEventListener('focusout', handleFocusOut);
    window.visualViewport?.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('focusin', handleFocusIn);
      window.removeEventListener('focusout', handleFocusOut);
      window.visualViewport?.removeEventListener('resize', handleResize);
    };
  }, []);

  const isExamRoute =
    pathname.startsWith('/take-test') ||
    pathname.startsWith('/take/') ||
    pathname.startsWith('/english-exam') ||
    pathname.includes('/test-run');

  const isGuestOnLanding = !user && (pathname === '/' || pathname === '/landing');
  const isAuthRoute =
    pathname === '/login' ||
    pathname === '/register' ||
    pathname.startsWith('/password-reset');

  if (isExamRoute || isGuestOnLanding || isAuthRoute || isKeyboardOpen) {
    return null;
  }

  const handleProfileClick = (e: React.MouseEvent) => {
    if (onOpenProfile) {
      e.preventDefault();
      onOpenProfile();
      return;
    }
    if (!user) {
      e.preventDefault();
      openAuthModal('login');
    }
  };

  const navItems =
    workspace === 'admin'
      ? [
          {
            to: '/panel',
            label: t('tb_admin_panel', 'Panel'),
            Icon: ShieldCheck,
            isActive: pathname === '/panel',
          },
          {
            to: '/panel/users',
            label: t('users', 'A’zolar'),
            Icon: Users,
            isActive: pathname.startsWith('/panel/users') || pathname.startsWith('/panel/teachers'),
          },
          {
            to: '/panel/tests',
            label: t('bnav_tests', 'Testlar'),
            Icon: FileText,
            isActive: pathname.startsWith('/panel/tests'),
          },
          {
            to: '/panel/groups',
            label: t('groups', 'Guruhlar'),
            Icon: BarChart3,
            isActive: pathname.startsWith('/panel/groups') || pathname.startsWith('/groups'),
          },
          {
            to: '/profile',
            label: t('bnav_profile', 'Profil'),
            Icon: User,
            onClick: handleProfileClick,
            isActive: pathname.startsWith('/profile'),
          },
        ]
      : workspace === 'teacher'
      ? [
          {
            to: workspaceLanding('teacher', user),
            label: t('bnav_home', 'Kabinet'),
            Icon: Home,
            isActive: pathname === workspaceLanding('teacher', user) || pathname === '/dashboard',
          },
          {
            to: '/groups',
            label: t('groups', 'Guruhlar'),
            Icon: Users,
            isActive: pathname.startsWith('/groups'),
          },
          {
            to: '/tests',
            label: t('bnav_tests', 'Testlar'),
            Icon: FileText,
            isActive: pathname.startsWith('/tests') || pathname.startsWith('/teacher/studio'),
          },
          {
            to: '/analytics',
            label: t('analytics', 'Tahlil'),
            Icon: BarChart3,
            isActive: pathname.startsWith('/analytics'),
          },
          {
            to: '/profile',
            label: t('bnav_profile', 'Profil'),
            Icon: User,
            onClick: handleProfileClick,
            isActive: pathname.startsWith('/profile'),
          },
        ]
      : (() => {
          // Student primary navigation: exactly 5 clean destinations.
          // Arena / Games / Certificates / Groups live in the secondary "More" section (sidebar + profile).
          const studentLanding = user ? workspaceLanding('student', user) : '/';
          const mockView = pathname.startsWith('/tests') && search.includes('category=full_mock');
          return [
            {
              to: studentLanding,
              label: t('bnav_today', 'Bugun'),
              Icon: Home,
              isActive: pathname === '/' || pathname === studentLanding || pathname === '/dashboard',
            },
            {
              to: '/tests',
              label: t('bnav_practice', 'Mashqlar'),
              Icon: ListChecks,
              isActive: pathname.startsWith('/tests') && !mockView,
            },
            {
              to: `/learning?subject=${activeSubject}#mistakes`,
              label: t('bnav_mistakes', 'Xatolar'),
              Icon: NotebookPen,
              isActive: pathname.startsWith('/learning'),
            },
            {
              to: `/tests?subject=${activeSubject}&category=full_mock`,
              label: t('bnav_mock', 'Mock'),
              Icon: Timer,
              isActive: mockView,
            },
            {
              to: '/profile',
              label: t('bnav_profile', 'Profil'),
              Icon: User,
              onClick: handleProfileClick,
              isActive: pathname.startsWith('/profile'),
            },
          ];
        })();

  return (
    <nav className="bnav gx-bottom-nav" aria-label={t('bnav_label', 'Asosiy navigatsiya')}>
      {navItems.map(({ to, label, Icon, isActive, onClick }) => (
        <NavLink
          key={to}
          to={to}
          onClick={(event) => {
            hapticSelect();
            onClick?.(event);
          }}
          className={`bnav__item${isActive ? ' is-on is-active' : ''}`}
          aria-current={isActive ? 'page' : undefined}
        >
          <span className="gx-bottom-nav__icon"><Icon size={21} strokeWidth={isActive ? 2.3 : 1.8} aria-hidden="true" /></span>
          <span className="bnav__label">{label}</span>
        </NavLink>
      ))}
    </nav>
  );
}
