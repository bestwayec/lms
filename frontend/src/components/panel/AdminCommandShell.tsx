import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  ExternalLink,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sun,
  X,
} from 'lucide-react';
import { useAuth } from '../../auth/authState';
import { useLang } from '../../i18n/LangContext';
import { formatDisplayName, initialsOf } from '../../lib/displayName';
import { useTheme } from '../../theme/themeState';
import Brand from '../Brand';
import LanguageSwitcher from '../LanguageSwitcher';
import {
  getVisiblePanelNavGroups,
  getVisiblePanelNavItems,
  panelNavItemActive,
  resolveActivePanelItem,
} from './panelNav';

const COLLAPSE_KEY = 'lms_panel_sidebar_collapsed';

/**
 * Unified Admin Command Center chrome for every /panel/* page:
 * one left sidebar (4 groups, 16 sections) + a top command header with
 * quick jump (Ctrl/Cmd+K), theme switch, back-to-site link and account menu.
 */
export default function AdminCommandShell() {
  const { user, logout } = useAuth();
  const { t } = useLang();
  const { resolvedTheme, setTheme } = useTheme();
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(COLLAPSE_KEY) === '1';
    } catch {
      return false;
    }
  });
  const [query, setQuery] = useState('');
  const [cmdOpen, setCmdOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement | null>(null);
  const searchWrapRef = useRef<HTMLDivElement | null>(null);

  const activeItem = resolveActivePanelItem(pathname);
  const pageTitle = activeItem ? t(activeItem.labelKey, activeItem.labelFallback) : t('panel_dashboard', 'Admin paneli');

  const visibleGroups = useMemo(() => getVisiblePanelNavGroups(), []);
  const visibleItems = useMemo(() => getVisiblePanelNavItems(), []);

  const commands = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rows = visibleItems.map((item) => ({
      item,
      label: t(item.labelKey, item.labelFallback),
      group: visibleGroups.find((g) => g.items.includes(item)),
    }));
    if (!q) return rows;
    return rows.filter(
      (r) =>
        r.label.toLowerCase().includes(q) ||
        r.item.to.toLowerCase().includes(q) ||
        r.item.labelFallback.toLowerCase().includes(q) ||
        r.item.labelKey.toLowerCase().includes(q),
    );
  }, [query, t, visibleGroups, visibleItems]);

  // Close transient UI on navigation. Adjusting during render shuts the overlays
  // in the same pass as the new route, so no stale menu flashes and no extra
  // render is scheduled.
  const [navPathname, setNavPathname] = useState(pathname);
  if (navPathname !== pathname) {
    setNavPathname(pathname);
    setMobileOpen(false);
    setCmdOpen(false);
    setQuery('');
  }

  // Ctrl/Cmd+K focuses the command search, Esc closes overlays.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchRef.current?.focus();
        setCmdOpen(true);
      } else if (e.key === 'Escape') {
        setCmdOpen(false);
        setMobileOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Close the command dropdown when clicking outside of it.
  useEffect(() => {
    if (!cmdOpen) return;
    const onDown = (e: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target as Node)) setCmdOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [cmdOpen]);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0');
      } catch {
        /* storage disabled — shell still works */
      }
      return next;
    });
  };

  const runFirstCommand = () => {
    const first = commands[0];
    if (!first) return;
    navigate(first.item.to);
    setCmdOpen(false);
    setQuery('');
    searchRef.current?.blur();
  };

  const onLogout = async () => {
    await logout();
    navigate('/login');
  };

  const linkClass = ({ isActive }: { isActive: boolean }) => `nav-link side-link${isActive ? ' active' : ''}`;

  return (
    <div className={`app gx-panel-shell${collapsed ? ' sidebar-collapsed' : ''}`}>
      <aside
        className={`sidebar panel-sidebar${mobileOpen ? ' open' : ''}`}
        aria-label={t('panel_shell_sidebar', 'Admin boshqaruv menyusi')}
      >
        <Link to="/panel" className="side-brand" aria-label="GRANDEC Admin">
          <Brand />
        </Link>

        <div className="panel-sidebar__role">
          <span className="panel-sidebar__role-dot" aria-hidden="true" />
          <span className="side-label panel-sidebar__role-text">
            {t('panel_shell_admin', 'Admin Command Center')}
          </span>
          <button
            type="button"
            className="panel-sidebar__close md:hidden"
            onClick={() => setMobileOpen(false)}
            aria-label={t('close', 'Yopish')}
          >
            <X size={18} />
          </button>
        </div>

        <nav className="side-nav panel-sidebar__nav" aria-label={t('panel_shell_nav', 'Panel bo‘limlari')}>
          {visibleGroups.map((group) => (
            <div className="side-group panel-side-group" key={group.id}>
              <p className="side-section">{t(group.titleKey, group.titleFallback)}</p>
              {group.items.map((item) => {
                const Icon = item.icon;
                const label = t(item.labelKey, item.labelFallback);
                const active = activeItem ? item.to === activeItem.to : panelNavItemActive(item, pathname);
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === '/panel'}
                    className={({ isActive }) => linkClass({ isActive: isActive || active })}
                    onClick={() => setMobileOpen(false)}
                    title={label}
                  >
                    <Icon size={16} className="ico" aria-hidden="true" />
                    <span className="side-label">{label}</span>
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="side-user panel-sidebar__user">
          <span className="avatar">{initialsOf(user?.full_name, user?.email)}</span>
          <span className="side-user-meta">
            <strong>{formatDisplayName(user?.full_name, user?.email) || t('user_default', 'Foydalanuvchi')}</strong>
            <small>{user?.role ? t(`role_${user.role}`, user.role) : ''}</small>
          </span>
          <button
            type="button"
            className="btn ghost sm"
            onClick={onLogout}
            title={t('logout', 'Chiqish')}
            aria-label={t('logout', 'Chiqish')}
          >
            <LogOut size={14} className="ico" />
          </button>
        </div>
      </aside>

      {mobileOpen && <div className="overlay" onClick={() => setMobileOpen(false)} aria-hidden="true" />}

      <div className="main panel-shell__main">
        <header className="panel-command-header" aria-label={t('panel_shell_header', 'Boshqaruv paneli sarlavhasi')}>
          <div className="panel-command-header__left">
            <button
              type="button"
              className="panel-icon-btn md:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label={t('nav_menu_label', 'Menyuni ochish')}
            >
              <Menu size={19} />
            </button>
            <button
              type="button"
              className="panel-icon-btn hidden md:inline-flex"
              onClick={toggleCollapsed}
              aria-label={collapsed ? t('panel_shell_expand', 'Menyuni ochish') : t('panel_shell_collapse', "Menyuni yig'ish")}
              aria-expanded={!collapsed}
              title={collapsed ? t('panel_shell_expand', 'Menyuni ochish') : t('panel_shell_collapse', "Menyuni yig'ish")}
            >
              {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
            </button>
            <div className="panel-command-header__title">
              <span className="panel-command-header__eyebrow">GRANDEC · {t('panel_shell_admin', 'Admin Command Center')}</span>
              <h1>{pageTitle}</h1>
            </div>
          </div>

          <div className="panel-command-header__right">
            <div className="panel-cmd" ref={searchWrapRef}>
              <Search size={15} className="panel-cmd__icon" aria-hidden="true" />
              <input
                ref={searchRef}
                type="search"
                role="combobox"
                aria-expanded={cmdOpen}
                aria-controls="panel-cmd-list"
                aria-label={t('panel_cmd_placeholder', "Bo'lim qidirish... (Ctrl+K)")}
                placeholder={t('panel_cmd_placeholder', "Bo'lim qidirish... (Ctrl+K)")}
                value={query}
                onFocus={() => setCmdOpen(true)}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setCmdOpen(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    runFirstCommand();
                  }
                }}
                className="panel-cmd__input"
              />
              <kbd className="panel-cmd__kbd" aria-hidden="true">⌘K</kbd>
              {cmdOpen && (
                <ul id="panel-cmd-list" role="listbox" className="panel-cmd__list">
                  {commands.length === 0 ? (
                    <li className="panel-cmd__empty">{t('panel_cmd_no_results', "Bo'lim topilmadi")}</li>
                  ) : (
                    commands.slice(0, 8).map(({ item, label, group }) => {
                      const Icon = item.icon;
                      return (
                        <li key={item.to} role="option" aria-selected={activeItem?.to === item.to}>
                          <Link to={item.to} className="panel-cmd__item" onClick={() => setCmdOpen(false)}>
                            <Icon size={15} className="ico" aria-hidden="true" />
                            <span className="panel-cmd__item-label">{label}</span>
                            <span className="panel-cmd__item-group">
                              {group ? t(group.titleKey, group.titleFallback) : ''}
                            </span>
                          </Link>
                        </li>
                      );
                    })
                  )}
                </ul>
              )}
            </div>

            <LanguageSwitcher />

            <button
              type="button"
              className="panel-icon-btn"
              onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
              aria-label={t('drawer_theme', 'Mavzuni almashtirish')}
              title={resolvedTheme === 'dark' ? `☀️ ${t('nav_theme_light', "Yorug' rejim")}` : `🌙 ${t('nav_theme_dark', 'Tungi rejim')}`}
            >
              {resolvedTheme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>

            <Link to="/" className="panel-site-link" title={t('panel_back_to_site', 'Saytga qaytish')}>
              <ExternalLink size={15} aria-hidden="true" />
              <span className="hidden lg:inline">{t('panel_back_to_site', 'Saytga qaytish')}</span>
            </Link>
          </div>
        </header>

        <main id="main-content" className="content panel-shell__content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
