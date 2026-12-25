import { workspaceLanding } from '../lib/routeTitle';
import { useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { BarChart3, FileText, Home, PenLine, Radio, ShieldCheck, User, Users } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { hasEssayModuleForUser } from '../ecosystem/subjectState';
import { hapticSelect } from '../lib/haptics';
import type { WorkspaceMode } from '../lib/routeTitle';

interface BottomNavProps {
  onOpenProfile?: () => void;
  workspace?: WorkspaceMode;
}

export default function BottomNav({ onOpenProfile, workspace = 'student' }: BottomNavProps) {
  const { user, openAuthModal } = useAuth();
  const { t } = useLang();
  const { pathname } = useLocation();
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
          const essayEnabled = hasEssayModuleForUser(user);
          return [
            {
              to: '/dashboard/student',
              label: t('nav_student_home', 'Bosh sahifa'),
              Icon: Home,
              isActive: pathname === '/' || pathname === '/dashboard/student' || pathname === '/dashboard',
            },
            {
              to: '/tests',
              label: t('nav_student_exams', 'Imtihonlar'),
              Icon: FileText,
              isActive: pathname.startsWith('/tests'),
            },
            ...(essayEnabled
              ? [
                  {
                    to: '/essays',
                    label: t('nav_student_essays', 'AI Esse'),
                    Icon: PenLine,
                    isActive: pathname.startsWith('/essays'),
                  },
                ]
              : []),
            {
              to: '/live',
              label: t('eco_live_title', 'PIN Live'),
              Icon: Radio,
              isActive: pathname.startsWith('/live'),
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
