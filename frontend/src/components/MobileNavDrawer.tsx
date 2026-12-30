import { AnimatePresence, motion } from 'framer-motion';
import { NavLink } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useTheme } from '../theme/themeState';
import { useLang } from '../i18n/LangContext';
import { canTeach, isPlatformAdmin } from '../lib/api';
import { useCapabilities } from '../lib/entitlements';
import { formatContextPillLabel, hasEssayModuleForUser } from '../ecosystem/subjectState';
import { getVisiblePanelNavGroups } from './panel/panelNav';
import { BookOpen, Radio, User } from 'lucide-react';
import {
  CameraIcon,
  FileTextIcon,
  FolderOpenIcon,
  HomeIcon,
  MoonIcon,
  PenLineIcon,
  SparklesIcon,
  SunIcon,
  XIcon,
} from './icons';

import type { WorkspaceMode } from '../lib/routeTitle';
import Brand from './Brand';
import FooterCredit from './FooterCredit';
import LanguageSwitcher from './LanguageSwitcher';
import { openTelegramUrl } from '../pages/tma/telegram';
import { useTelegramBotUsername } from '../lib/telegramBot';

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
  const botUsername = useTelegramBotUsername();
  const { user } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const { t, lang } = useLang();

  const isDark = resolvedTheme === 'dark';
  const isTeacher = canTeach(user);
  const isAdmin = isPlatformAdmin(user);
  const { caps } = useCapabilities();
  const essayEnabled = hasEssayModuleForUser(user);
  const contextPillText = formatContextPillLabel(user, lang);
  const visibleAdminGroups = getVisiblePanelNavGroups();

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
                aria-label={t('close', 'Yopish')}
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
              <div className="ui-seg" style={{ marginBottom: 12 }} role="group" aria-label={t('workspace_switch_label', 'Ish maydoni')}>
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
                    {mode === 'admin'
                      ? t('workspace_mode_admin', 'Admin')
                      : mode === 'teacher'
                        ? t('workspace_mode_teacher', 'Ustoz')
                        : mode === 'parent'
                          ? t('workspace_mode_parent', 'Ota-ona')
                          : t('workspace_mode_student', "O'quvchi")}
                  </button>
                ))}
              </div>
            )}

            {/* Main Navigation List */}
            <nav style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
              {workspace === 'admin' && isAdmin && (
                <>
                  {visibleAdminGroups.map((group) => (
                    <div key={group.id} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                      <p style={{ margin: '10px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-muted)' }}>
                        {t(group.titleKey, group.titleFallback)}
                      </p>
                      {group.items.map((item) => {
                        const Icon = item.icon;
                        return (
                          <NavLink key={item.to} to={item.to} end={item.end} style={linkStyle} onClick={onClose}>
                            <Icon size={18} aria-hidden="true" />
                            <span>{t(item.labelKey, item.labelFallback)}</span>
                          </NavLink>
                        );
                      })}
                    </div>
                  ))}
                </>
              )}

              {workspace === 'teacher' && isTeacher && (
                <>
                  <p style={{ margin: '8px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-muted)' }}>
                    {t('nav_sec_teacher', 'Ustoz kabineti')}
                  </p>
                  <NavLink to="/teacher" end style={linkStyle} onClick={onClose}>
                    <HomeIcon size={18} />
                    <span>{t('nav_teacher_home', 'Ustoz paneli')}</span>
                  </NavLink>
                  <NavLink to="/groups" style={linkStyle} onClick={onClose}>
                    <FolderOpenIcon size={18} />
                    <span>{t('nav_teacher_groups', 'Guruhlarim')}</span>
                  </NavLink>
                  <NavLink to="/teacher/studio" style={linkStyle} onClick={onClose}>
                    <SparklesIcon size={18} />
                    <span>{t('nav_teacher_exams', 'Imtihonlarim')}</span>
                  </NavLink>
                  <NavLink to="/teacher/essays" style={linkStyle} onClick={onClose}>
                    <PenLineIcon size={18} />
                    <span>{t('nav_teacher_essays', 'Esse navbati')}</span>
                  </NavLink>
                  <NavLink to="/teacher/live" style={linkStyle} onClick={onClose}>
                    <Radio size={18} />
                    <span>{t('eco_live_title', 'PIN Live')}</span>
                  </NavLink>
                  {caps?.can_use_titul_omr === true && (
                    <NavLink to="/teacher/titul" style={linkStyle} onClick={onClose}>
                      <CameraIcon size={18} />
                      <span>{t('nav_teacher_titul', 'Titul (OMR)')}</span>
                    </NavLink>
                  )}
                </>
              )}

              {workspace === 'student' && (
                <>
                  <p style={{ margin: '8px 0 4px', fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--text-muted)' }}>
                    {t('nav_sec_main', 'Asosiy menyu')}
                  </p>
                  <NavLink to="/dashboard/student" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--warning-text)' }}><HomeIcon size={18} /></span>
                    <span>{t('nav_student_home', 'Bosh sahifa')}</span>
                  </NavLink>
                  <NavLink to="/tests" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--success-text)' }}><FileTextIcon size={18} /></span>
                    <span>{t('nav_student_exams', 'Imtihonlar')}</span>
                  </NavLink>
                  <NavLink to="/topics" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--info-text)' }}><BookOpen size={18} /></span>
                    <span>{t('eco_topics_title', 'Mavzuli testlar')}</span>
                  </NavLink>
                  {essayEnabled && (
                    <NavLink to="/essays" style={linkStyle} onClick={onClose}>
                      <span style={{ color: 'var(--info-text)' }}><PenLineIcon size={18} /></span>
                      <span>{t('nav_student_essays', 'AI Esse')}</span>
                    </NavLink>
                  )}
                  <NavLink to="/live" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--warning-text)' }}><Radio size={18} /></span>
                    <span>{t('eco_live_title', 'PIN Live')}</span>
                  </NavLink>
                  <NavLink to="/profile#subject-choose" style={linkStyle} onClick={onClose}>
                    <span style={{ color: 'var(--success-text)' }}><User size={18} /></span>
                    <span className="truncate">{contextPillText}</span>
                  </NavLink>
                </>
              )}
            </nav>

            {/* Bottom Actions: Language, Theme Toggle & Telegram Bot */}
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
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ fontSize: 13, fontWeight: 700 }}>{t('lang_switcher_label', 'Til')}</span>
                <LanguageSwitcher />
              </div>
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
                href={`https://t.me/${botUsername}`}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  if (openTelegramUrl(`https://t.me/${botUsername}`)) e.preventDefault();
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
