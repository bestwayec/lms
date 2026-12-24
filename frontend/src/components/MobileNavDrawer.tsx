import { workspaceLanding } from '../lib/routeTitle';
import { AnimatePresence, motion } from 'framer-motion';
import { NavLink } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useTheme } from '../theme/themeState';
import { useLang } from '../i18n/LangContext';
import { canReviewEssays, canTeach, isPlatformAdmin } from '../lib/api';
import { useCapabilities } from '../lib/entitlements';
import { useSubject } from '../lib/useSubject';
import {
  BarChartIcon,
  CameraIcon,
  CreditCardIcon,
  CrownIcon,
  FileTextIcon,
  FolderOpenIcon,
  HomeIcon,
  MoonIcon,
  PenLineIcon,
  ShieldCheckIcon,
  SparklesIcon,
  SunIcon,
  SwordsIcon,
  TrophyIcon,
  UsersIcon,
  XIcon,
} from './icons';

import type { WorkspaceMode } from '../lib/routeTitle';
import Brand from './Brand';
import FooterCredit from './FooterCredit';
import { openTelegramUrl } from '../pages/tma/telegram';

interface MobileNavDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  workspace?: WorkspaceMode;
  availableWorkspaces?: WorkspaceMode[];
  onSelectWorkspace?: (mode: WorkspaceMode) => void;
}

export type CategoryTrack = 'milliy' | 'attestatsiya' | 'ielts';

export default function MobileNavDrawer({
  isOpen,
  onClose,
  workspace = 'student',
  availableWorkspaces = ['student'],
  onSelectWorkspace,
}: MobileNavDrawerProps) {
  const { user } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const { t } = useLang();
  const activeSubject = useSubject();

  const isDark = resolvedTheme === 'dark';
  const isTeacher = canTeach(user);
  const isAdmin = isPlatformAdmin(user);
  const isReviewer = canReviewEssays(user);
  const { caps } = useCapabilities();

  const linkStyle = ({ isActive }: { isActive: boolean }) => ({
    display: 'flex',
    alignItems: 'center',
    gap: 12,
    minHeight: 44,
    padding: '10px 14px',
    borderRadius: 12,
    textDecoration: 'none',
    fontSize: 14,
    fontWeight: isActive ? 750 : 650,
    color: isActive ? 'var(--brand-primary)' : 'var(--text-primary)',
    background: isActive ? 'var(--brand-tint)' : 'transparent',
    transition: 'background-color 150ms ease, color 150ms ease',
  });

  return (
    <AnimatePresence>
      {isOpen && (
        <div style={{ position: 'fixed', inset: 0, zIndex: 100 }}>
          {/* Backdrop Blur */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            onClick={onClose}
            style={{
              position: 'fixed',
              inset: 0,
              background: 'rgba(4, 7, 13, 0.65)',
              backdropFilter: 'blur(8px)',
              WebkitBackdropFilter: 'blur(8px)',
            }}
            aria-hidden="true"
          />

          {/* Slide-over Drawer from Right */}
          <motion.div
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 28, stiffness: 300 }}
            role="dialog"
            aria-modal="true"
            aria-label={t('nav_menu_label')}
            className="fixed inset-y-0 right-0 w-full max-w-[340px] sm:max-w-[380px] overflow-y-auto overflow-x-hidden px-5 py-6 box-border"
            style={{
              position: 'fixed',
              top: 0,
              right: 0,
              bottom: 0,
              left: 'auto',
              width: '100%',
              maxWidth: 'min(340px, 100vw)',
              boxSizing: 'border-box',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              borderLeft: '1px solid var(--border-subtle)',
              boxShadow: '-12px 0 40px rgba(0, 0, 0, 0.45)',
              display: 'flex',
              flexDirection: 'column',
              overflowY: 'auto',
              overflowX: 'hidden',
              padding: '20px 20px calc(20px + env(safe-area-inset-bottom, 0px))',
              zIndex: 101,
            }}
          >
            {/* Header */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                paddingBottom: 14,
                borderBottom: '1px solid var(--border-subtle)',
                marginBottom: 14,
              }}
            >
              <Brand size="sm" />

              <button
                type="button"
                onClick={onClose}
                aria-label="Yopish"
                style={{
                  width: 44,
                  height: 44,
                  borderRadius: 12,
                  background: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-secondary)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  cursor: 'pointer',
                }}
              >
                <XIcon size={18} />
              </button>
            </div>

            {/* Multi-Role Workspace Switcher */}
            {availableWorkspaces.length > 1 && onSelectWorkspace && (
              <div className="ui-seg" style={{ marginBottom: 12 }} role="group" aria-label="Ish maydoni">
                {availableWorkspaces.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={workspace === mode}
                    onClick={() => {
                      onSelectWorkspace(mode);
                      onClose();
                    }}
                  >
                    {mode === 'admin' ? 'Admin' : mode === 'teacher' ? 'Ustoz' : mode === 'parent' ? 'Ota-ona' : "O'quvchi"}
                  </button>
                ))}
              </div>
            )}

            {/* Main Navigation List */}
            <nav style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
              {workspace === 'admin' && isAdmin && (
                <>
                  <p style={{ margin: '8px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--danger-text)' }}>
                    {t('drawer_admin_panel')}
                  </p>
                  <NavLink to="/panel" end style={linkStyle} onClick={onClose}>
                    <ShieldCheckIcon size={18} style={{ color: 'var(--danger-text)' }} />
                    <span>{t('panel_dashboard', 'Admin Panel')}</span>
                  </NavLink>
                  <NavLink to="/panel/users" style={linkStyle} onClick={onClose}>
                    <UsersIcon size={18} />
                    <span>{t('users', 'Foydalanuvchilar')}</span>
                  </NavLink>
                  <NavLink to="/panel/teachers" style={linkStyle} onClick={onClose}>
                    <UsersIcon size={18} />
                    <span>{t('manage_teachers', "O'qituvchilar")}</span>
                  </NavLink>
                  <NavLink to="/enterprise" style={linkStyle} onClick={onClose}>
                    <HomeIcon size={18} />
                    <span>{t('enterprise_title', "O'quv Markazlari")}</span>
                  </NavLink>
                  <NavLink to="/panel/groups" style={linkStyle} onClick={onClose}>
                    <FolderOpenIcon size={18} />
                    <span>{t('groups', 'Guruhlar')}</span>
                  </NavLink>
                  <NavLink to="/panel/tests" style={linkStyle} onClick={onClose}>
                    <FileTextIcon size={18} />
                    <span>{t('all_tests_control', 'Barcha Testlar')}</span>
                  </NavLink>
                  <NavLink to="/panel/tuition" style={linkStyle} onClick={onClose}>
                    <CreditCardIcon size={18} />
                    <span>{t('tuition_title', "To'lovlar")}</span>
                  </NavLink>
                  <NavLink to="/panel/billing" style={linkStyle} onClick={onClose}>
                    <CreditCardIcon size={18} /> <span>{t('bl_title')}</span>
                  </NavLink>
                  <NavLink to="/panel/subscriptions" style={linkStyle} onClick={onClose}>
                    <CreditCardIcon size={18} /> <span>{t('nav_panel_subscriptions')}</span>
                  </NavLink>
                  <NavLink to="/panel/results" style={linkStyle} onClick={onClose}>
                    <PenLineIcon size={18} /> <span>{t('nav_panel_results')}</span>
                  </NavLink>
                  <NavLink to="/panel/resources" style={linkStyle} onClick={onClose}>
                    <PenLineIcon size={18} /> <span>{t('rc_title', 'Resource Center')}</span>
                  </NavLink>
                  <NavLink to="/panel/feedback" style={linkStyle} onClick={onClose}>
                    <PenLineIcon size={18} />
                    <span>{t('fbi_title', 'Fikrlar')}</span>
                  </NavLink>
                </>
              )}

              {workspace === 'teacher' && isTeacher && (
                <>
                  <p style={{ margin: '8px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-muted)' }}>
                    {t('nav_sec_teacher')}
                  </p>
                  <NavLink to={workspaceLanding(workspace, user)} end style={linkStyle} onClick={onClose}>
                    <HomeIcon size={18} />
                    <span>{t('teacher_cabinet', "O'qituvchi Kabineti")}</span>
                  </NavLink>
                  <NavLink to="/groups" style={linkStyle} onClick={onClose}>
                    <FolderOpenIcon size={18} />
                    <span>{t('tf_groups')}</span>
                  </NavLink>
                  <NavLink to="/teacher/studio" style={linkStyle} onClick={onClose}>
                    <SparklesIcon size={18} />
                    <span>{t('studio_title')}</span>
                  </NavLink>
                  <NavLink to="/teacher/rash-builder" style={linkStyle} onClick={onClose}>
                    <PenLineIcon size={18} />
                    <span>RASH Test</span>
                  </NavLink>
                  <NavLink to="/analytics" style={linkStyle} onClick={onClose}>
                    <BarChartIcon size={18} />
                    <span>{t('nav_analytics_results', 'Analitika & Natijalar')}</span>
                  </NavLink>
                  {caps?.can_use_titul_omr && (
                    <NavLink to="/teacher/titul" style={linkStyle} onClick={onClose}>
                      <CameraIcon size={18} />
                      <span>{t('titul_scanner', 'Titul / OMR')}</span>
                    </NavLink>
                  )}
                  <NavLink to="/teacher/finance" style={linkStyle} onClick={onClose}>
                    <CreditCardIcon size={18} />
                    <span>{t('tuition_title')}</span>
                  </NavLink>
                  {isReviewer && (
                    <NavLink to="/teacher/essays" style={linkStyle} onClick={onClose}>
                      <PenLineIcon size={18} />
                      <span>{t('nav_review_queue')}</span>
                    </NavLink>
                  )}
                </>
              )}

              {workspace === 'student' && (
                <>
                  <p style={{ margin: '8px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-muted)' }}>
                    {t('nav_sec_main')}
                  </p>
                  <NavLink to={workspaceLanding(workspace, user)} style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--warning-text)' }}><HomeIcon size={18} /></span>
                    <span>{t('nav_home')}</span>
                  </NavLink>
                  <NavLink to="/tests" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--success-text)' }}><FileTextIcon size={18} /></span>
                    <span>{t('nav_tests')}</span>
                  </NavLink>
                  <NavLink to="/essays" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--info-text)' }}><PenLineIcon size={18} /></span>
                    <span>{t('nav_essays')}</span>
                  </NavLink>
                  <NavLink to="/arena" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--danger-text)' }}><SwordsIcon size={18} /></span>
                    <span>{t('nav_arena')}</span>
                  </NavLink>
                  <NavLink to="/groups" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--info-text)' }}><UsersIcon size={18} /></span>
                    <span>{t('my_group_ranking', 'Guruhim va Reyting')}</span>
                  </NavLink>
                  <NavLink to="/tests/scan-omr" style={linkStyle} onClick={onClose}>
                    <span style={{ color: '#8B5CF6' }}><CameraIcon size={18} /></span>
                    <span>{t('nav_omr')}</span>
                  </NavLink>
                  <NavLink to="/results" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--warning-text)' }}><TrophyIcon size={18} /></span>
                    <span>{t('nav_results')}</span>
                  </NavLink>
                  <NavLink to="/my-homework" style={linkStyle} onClick={onClose}>
                    <FileTextIcon size={18} /> <span>{t('my_homework_title')}</span>
                  </NavLink>
                  <NavLink to="/learning" style={linkStyle} onClick={onClose}>
                    <SparklesIcon size={18} /> <span>{t('lp_title')}</span>
                  </NavLink>
                  <NavLink to={`/${activeSubject}`} style={linkStyle} onClick={onClose}>
                    <SparklesIcon size={18} /> <span>{t('rash2_subject_centers')}</span>
                  </NavLink>
                  <NavLink to="/leaderboard" style={linkStyle} onClick={onClose}>
                    <TrophyIcon size={18} /> <span>{t('bnav_leaderboard')}</span>
                  </NavLink>
                  <NavLink to="/subscribe" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--warning-text)' }}><CrownIcon size={18} /></span>
                    <span>{t('drawer_plans')}</span>
                  </NavLink>
                </>
              )}
            </nav>

            {/* Bottom Actions: Theme Toggle & Telegram Bot */}
            <div
              style={{
                borderTop: '1px solid var(--border-subtle)',
                paddingTop: 14,
                marginTop: 14,
                display: 'flex',
                flexDirection: 'column',
                gap: 10,
              }}
            >
              {/* Theme Toggle: 2-Segment Switch */}
              <div style={{ display: 'grid', gap: 6 }}>
                <span style={{ fontSize: 13, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 6 }}>
                  {isDark ? <MoonIcon size={16} style={{ color: 'var(--warning-text)' }} /> : <SunIcon size={16} style={{ color: 'var(--warning-text)' }} />}
                  <span>{t('drawer_theme')}</span>
                </span>
                <div className="ui-seg" role="group" aria-label={t('drawer_theme')}>
                  <button
                    type="button"
                    aria-pressed={!isDark}
                    onClick={() => setTheme('light')}
                    style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}
                  >
                    <span>☀️</span>
                    <span>{t('nav_theme_light')}</span>
                  </button>
                  <button
                    type="button"
                    aria-pressed={isDark}
                    onClick={() => setTheme('dark')}
                    style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}
                  >
                    <span>🌙</span>
                    <span>{t('nav_theme_dark')}</span>
                  </button>
                </div>
              </div>

              {/* Telegram Bot Link */}
              <a
                href="https://t.me/uz_essaygrader_bot"
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  if (openTelegramUrl('https://t.me/uz_essaygrader_bot')) e.preventDefault();
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 8,
                  minHeight: 44,
                  padding: '10px 14px',
                  borderRadius: 12,
                  background: 'var(--brand-telegram-bg)',
                  color: 'var(--info-text)',
                  border: '1px solid var(--info-border)',
                  fontSize: 13,
                  fontWeight: 700,
                  textDecoration: 'none',
                }}
              >
                <span>✈️</span>
                <span>{t('nav_tg_bot')}</span>
              </a>
              <FooterCredit compact />
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}
