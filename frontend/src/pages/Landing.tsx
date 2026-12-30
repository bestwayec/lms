import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  Bot,
  Building2,
  Check,
  Compass,
  GraduationCap,
  Layers,
  Menu,
  Monitor,
  Moon,
  PenLine,
  QrCode,
  Radio,
  Send,
  Sparkles,
  Sun,
  Target,
  Users,
  Zap,
} from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { useTheme } from '../theme/themeState';
import { landingFor } from '../lib/api';
import { useTelegramBotUsername } from '../lib/telegramBot';
import { VALID_SUBJECTS, type Subject } from '../lib/useSubject';
import Brand from '../components/Brand';
import FooterCredit from '../components/FooterCredit';
import LanguageSwitcher from '../components/LanguageSwitcher';
import SEO from '../components/SEO';
import FeedbackModal from '../components/FeedbackModal';
import PassingScoresModal from '../components/PassingScoresModal';
import '../styles/landing.css';

const YEAR = new Date().getFullYear();

type WorkbenchTab = 'rasch' | 'live' | 'essay';

type BankSubject = {
  id: string;
  labelKey: string;
  subject?: Subject;
  to: string;
};

const BANK_SUBJECTS: BankSubject[] = [
  { id: 'uzbek', labelKey: 'glp_subj_uzbek', subject: 'uzbek', to: '/tests?subject=uzbek' },
  { id: 'math', labelKey: 'glp_subj_math', to: '/tests' },
  { id: 'english', labelKey: 'glp_subj_english', subject: 'english', to: '/english' },
  { id: 'chemistry', labelKey: 'glp_subj_chemistry', subject: 'chemistry', to: '/tests?subject=chemistry' },
  { id: 'biology', labelKey: 'glp_subj_biology', subject: 'biology', to: '/tests?subject=biology' },
  { id: 'law', labelKey: 'glp_subj_law', subject: 'law', to: '/tests?subject=law' },
  { id: 'physics', labelKey: 'glp_subj_physics', to: '/tests' },
  { id: 'history', labelKey: 'glp_subj_history', to: '/tests' },
  { id: 'geography', labelKey: 'glp_subj_geography', to: '/tests' },
];

const WORKBENCH_BARS = [
  { key: 'glp_wb_subj_uzbek', value: 88, tone: 'emerald' },
  { key: 'glp_wb_subj_math', value: 79, tone: 'gold' },
  { key: 'glp_wb_subj_english', value: 92, tone: 'emerald' },
  { key: 'glp_wb_subj_chemistry', value: 71, tone: 'teal' },
] as const;

const LIVE_LEADERS = [
  { rank: '1', nameKey: 'glp_wb_live_player_1', score: '940', streak: '8x' },
  { rank: '2', nameKey: 'glp_wb_live_player_2', score: '895', streak: '6x' },
  { rank: '3', nameKey: 'glp_wb_live_player_3', score: '840', streak: '5x' },
] as const;

const ESSAY_CRITERIA = [
  { key: 'glp_wb_essay_crit_content', score: '24 / 25', pct: 96, tone: 'emerald' },
  { key: 'glp_wb_essay_crit_grammar', score: '22 / 25', pct: 88, tone: 'gold' },
  { key: 'glp_wb_essay_crit_style', score: '22 / 25', pct: 88, tone: 'teal' },
] as const;

function hasExplicitStoredTheme(): boolean {
  try {
    const t2 = localStorage.getItem('theme_v2');
    const t1 = localStorage.getItem('theme');
    return t2 === 'dark' || t2 === 'light' || t2 === 'system' || t1 === 'dark' || t1 === 'light' || t1 === 'system';
  } catch {
    return false;
  }
}

function rememberSubject(subject: Subject) {
  try {
    localStorage.setItem('lms_subject', subject);
    localStorage.setItem('active_subject', subject);
    localStorage.setItem('landing_subject', subject);
  } catch {
    /* private mode fallback */
  }
  window.dispatchEvent(new CustomEvent('subject-changed', { detail: subject }));
}

function revealDelay(ms: number): CSSProperties {
  return { '--glp-reveal-delay': `${ms}ms` } as CSSProperties;
}

/**
 * Lightweight 60fps scroll-reveal hook (zero external animation libraries).
 * Respects prefers-reduced-motion and reveals immediately if Observer is absent.
 */
function useScrollReveal(rootRef: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const root = rootRef.current;
    if (!root) return undefined;
    const nodes = Array.from(root.querySelectorAll<HTMLElement>('[data-reveal]'));
    if (nodes.length === 0) return undefined;

    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (prefersReduced || typeof IntersectionObserver === 'undefined') {
      nodes.forEach((el) => el.classList.add('is-revealed'));
      return undefined;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-revealed');
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.12, rootMargin: '0px 0px -32px 0px' },
    );

    nodes.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [rootRef]);
}

export default function Landing() {
  const { t } = useLang();
  const { user } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const navigate = useNavigate();
  const botUsername = useTelegramBotUsername();
  const botUrl = `https://t.me/${botUsername}`;
  const rootRef = useRef<HTMLDivElement | null>(null);

  useScrollReveal(rootRef);

  const [manualTheme, setManualTheme] = useState<'dark' | 'light' | null>(() =>
    hasExplicitStoredTheme() ? resolvedTheme : 'dark',
  );
  const [wbTab, setWbTab] = useState<WorkbenchTab>('rasch');
  const [scoresOpen, setScoresOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);

  const activeTheme: 'dark' | 'light' = manualTheme ?? resolvedTheme;
  const cabinetTo = useMemo(() => (user ? landingFor(user) : '/login'), [user]);

  const toggleTheme = () => {
    const next: 'dark' | 'light' = activeTheme === 'dark' ? 'light' : 'dark';
    setManualTheme(next);
    setTheme(next);
  };

  const openBankSubject = (item: BankSubject) => {
    if (item.subject && VALID_SUBJECTS.includes(item.subject)) {
      rememberSubject(item.subject);
    }
    navigate(item.to);
  };

  const navLinks = (
    <>
      <a href="#ecosystem">{t('glp_nav_ecosystem')}</a>
      <a href="#rasch-ai">{t('glp_nav_rasch_ai')}</a>
      <a href="#audience">{t('glp_nav_audience')}</a>
      <a href="#platform">{t('glp_nav_platform')}</a>
    </>
  );

  return (
    <div ref={rootRef} className="glp" data-lp-theme={activeTheme}>
      <SEO title={t('glp_seo_title')} description={t('glp_seo_desc')} canonical="https://grandec.uz/" />

      <div className="glp-aura" aria-hidden="true" />
      <div className="glp-grid-bg" aria-hidden="true" />

      {/* ─── Sticky Single-Row Topbar ─────────────────────────────────── */}
      <header className="glp-header">
        <div className="glp-wrap glp-nav">
          <Link to="/" className="glp-brand-link" aria-label="GRANDEC">
            <Brand size="sm" />
          </Link>

          <nav className="glp-links" aria-label="GRANDEC">
            {navLinks}
          </nav>

          <div className="glp-actions">
            <button
              type="button"
              className="glp-icon-btn"
              aria-label={activeTheme === 'dark' ? t('glp_theme_to_light') : t('glp_theme_to_dark')}
              onClick={toggleTheme}
            >
              {activeTheme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>

            <div className="glp-desktop-only">
              <LanguageSwitcher />
            </div>

            <Link to={cabinetTo} className="glp-btn glp-btn--ghost glp-nav-login">
              {user ? t('glp_nav_cabinet') : t('glp_nav_login')}
            </Link>

            <Link to={cabinetTo} className="glp-btn glp-btn--primary glp-nav-start glp-desktop-only">
              {t('glp_nav_start')}
              <ArrowRight size={15} />
            </Link>

            <details
              className="glp-menu"
              onKeyDown={(event) => {
                if (event.key === 'Escape' && event.currentTarget.open) {
                  event.currentTarget.open = false;
                  event.currentTarget.querySelector('summary')?.focus();
                }
              }}
              onClick={(event) => {
                if (event.target instanceof Element && event.target.closest('a')) {
                  event.currentTarget.open = false;
                }
              }}
            >
              <summary className="glp-icon-btn" aria-label={t('glp_nav_menu')}>
                <Menu size={18} />
              </summary>
              <nav aria-label={t('glp_nav_menu')}>
                {navLinks}
                <Link to="/live">{t('glp_hero_cta_live')}</Link>
                <Link to={cabinetTo} className="glp-menu__cta">
                  {t('glp_nav_start')}
                  <ArrowRight size={15} />
                </Link>
                <div className="glp-menu__lang">
                  <LanguageSwitcher />
                </div>
              </nav>
            </details>
          </div>
        </div>
      </header>

      <main id="main-content" tabIndex={-1}>
        {/* ─── Asymmetric Hero + Interactive Workbench ─────────────────── */}
        <section className="glp-hero">
          <div className="glp-wrap glp-hero__inner">
            <div className="glp-hero__copy">
              <p className="glp-eyebrow">
                <Sparkles size={14} aria-hidden="true" />
                <span>{t('glp_hero_eyebrow')}</span>
              </p>

              <h1>
                <span>{t('glp_hero_h1_line1')}</span>
                <span className="glp-hero__accent">{t('glp_hero_h1_accent')}</span>
              </h1>

              <p className="glp-lead">{t('glp_hero_subtitle')}</p>

              <div className="glp-hero__cta">
                <Link to="/login" className="glp-btn glp-btn--primary glp-btn--lg">
                  <Send size={16} aria-hidden="true" />
                  <span>{t('glp_hero_cta_primary')}</span>
                </Link>
                <Link to="/live" className="glp-btn glp-btn--outline glp-btn--lg">
                  <Radio size={16} aria-hidden="true" />
                  <span>{t('glp_hero_cta_live')}</span>
                </Link>
              </div>

              <ul className="glp-proof" aria-label="GRANDEC">
                <li>
                  <Check size={14} aria-hidden="true" />
                  <span>{t('glp_proof_subjects')}</span>
                </li>
                <li>
                  <Check size={14} aria-hidden="true" />
                  <span>{t('glp_proof_rasch')}</span>
                </li>
                <li>
                  <Check size={14} aria-hidden="true" />
                  <span>{t('glp_proof_essay')}</span>
                </li>
                <li>
                  <Check size={14} aria-hidden="true" />
                  <span>{t('glp_proof_tg')}</span>
                </li>
              </ul>
            </div>

            {/* Right: Interactive 3-Tab Live Workbench */}
            <aside className="glp-wb" aria-label={t('glp_wb_aria')}>
              <div className="glp-wb__chrome">
                <div className="glp-wb__dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </div>
                <span className="glp-wb__badge">
                  <span className="glp-pulse" aria-hidden="true" />
                  {t('glp_wb_live_badge')}
                </span>
              </div>

              <div className="glp-wb__tabs" role="tablist" aria-label={t('glp_wb_aria')}>
                <button
                  type="button"
                  role="tab"
                  aria-selected={wbTab === 'rasch'}
                  className={`glp-wb__tab${wbTab === 'rasch' ? ' is-active' : ''}`}
                  onClick={() => setWbTab('rasch')}
                >
                  <BarChart3 size={14} aria-hidden="true" />
                  <span>{t('glp_wb_tab_rasch')}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={wbTab === 'live'}
                  className={`glp-wb__tab${wbTab === 'live' ? ' is-active' : ''}`}
                  onClick={() => setWbTab('live')}
                >
                  <QrCode size={14} aria-hidden="true" />
                  <span>{t('glp_wb_tab_live')}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={wbTab === 'essay'}
                  className={`glp-wb__tab${wbTab === 'essay' ? ' is-active' : ''}`}
                  onClick={() => setWbTab('essay')}
                >
                  <PenLine size={14} aria-hidden="true" />
                  <span>{t('glp_wb_tab_essay')}</span>
                </button>
              </div>

              {wbTab === 'rasch' && (
                <div key="rasch" className="glp-wb__panel" role="tabpanel">
                  <div className="glp-wb__score-card">
                    <div>
                      <span className="glp-wb__kicker">{t('glp_wb_rasch_label')}</span>
                      <div className="glp-wb__score-row">
                        <span className="glp-grade-pill">A+</span>
                        <strong className="glp-num">{t('glp_wb_rasch_score')}</strong>
                      </div>
                    </div>
                    <span className="glp-theta-chip glp-num">{t('glp_wb_rasch_theta')}</span>
                  </div>

                  <div className="glp-wb__bars">
                    {WORKBENCH_BARS.map((bar) => (
                      <div key={bar.key} className="glp-bar-row">
                        <div className="glp-bar-row__meta">
                          <span>{t(bar.key)}</span>
                          <strong className="glp-num">{bar.value}%</strong>
                        </div>
                        <div className="glp-bar-track">
                          <div
                            className={`glp-bar-fill glp-bar-fill--${bar.tone}`}
                            style={{ width: `${bar.value}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="glp-wb__rec">
                    <Target size={15} aria-hidden="true" />
                    <div>
                      <span className="glp-wb__rec-label">{t('glp_wb_weak_label')}</span>
                      <p>{t('glp_wb_weak_value')}</p>
                    </div>
                  </div>

                  <Link to="/tests" className="glp-wb__foot-link">
                    <span>{t('glp_wb_cta_tests')}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                </div>
              )}

              {wbTab === 'live' && (
                <div key="live" className="glp-wb__panel" role="tabpanel">
                  <div className="glp-wb__live-head">
                    <div>
                      <span className="glp-wb__kicker">{t('glp_wb_live_room')}</span>
                      <div className="glp-pin-code glp-num">PIN: 482 910</div>
                      <span className="glp-online-pill">
                        <span className="glp-pulse" aria-hidden="true" />
                        {t('glp_wb_live_online')}
                      </span>
                    </div>
                    <div className="glp-qr-badge">
                      <QrCode size={42} strokeWidth={1.6} aria-hidden="true" />
                      <span>{t('glp_wb_live_qr_title')}</span>
                      <small>{t('glp_wb_live_qr_sub')}</small>
                    </div>
                  </div>

                  <div className="glp-leader">
                    <span className="glp-wb__kicker">{t('glp_wb_live_leader_title')}</span>
                    {LIVE_LEADERS.map((player) => (
                      <div key={player.rank} className={`glp-leader__row${player.rank === '1' ? ' is-top' : ''}`}>
                        <span className="glp-leader__rank glp-num">{player.rank}</span>
                        <span className="glp-leader__name">{t(player.nameKey)}</span>
                        <span className="glp-leader__streak glp-num">{player.streak}</span>
                        <strong className="glp-leader__score glp-num">{player.score}</strong>
                      </div>
                    ))}
                  </div>

                  <Link to="/live" className="glp-wb__foot-link">
                    <span>{t('glp_wb_cta_live')}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                </div>
              )}

              {wbTab === 'essay' && (
                <div key="essay" className="glp-wb__panel" role="tabpanel">
                  <div className="glp-wb__score-card">
                    <div>
                      <span className="glp-wb__kicker">{t('glp_wb_essay_title')}</span>
                      <div className="glp-wb__score-row">
                        <span className="glp-grade-pill glp-grade-pill--gold">AI</span>
                        <strong className="glp-num">68 / 75</strong>
                      </div>
                    </div>
                    <span className="glp-theta-chip glp-num">90.7%</span>
                  </div>

                  <div className="glp-wb__bars">
                    {ESSAY_CRITERIA.map((crit) => (
                      <div key={crit.key} className="glp-bar-row">
                        <div className="glp-bar-row__meta">
                          <span>{t(crit.key)}</span>
                          <strong className="glp-num">{crit.score}</strong>
                        </div>
                        <div className="glp-bar-track">
                          <div
                            className={`glp-bar-fill glp-bar-fill--${crit.tone}`}
                            style={{ width: `${crit.pct}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="glp-paste-banner">
                    <Zap size={16} aria-hidden="true" />
                    <div>
                      <strong>{t('glp_wb_paste_badge')}</strong>
                      <p>{t('glp_wb_paste_desc')}</p>
                    </div>
                  </div>

                  <Link to="/essays" className="glp-wb__foot-link">
                    <span>{t('glp_wb_cta_essay')}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                </div>
              )}
            </aside>
          </div>
        </section>

        {/* ─── Asymmetric Bento Feature Grid ────────────────────────────── */}
        <section id="rasch-ai" className="glp-section glp-wrap" aria-labelledby="glp-bento-heading">
          <div className="glp-section__head" data-reveal>
            <span className="glp-section__eyebrow">{t('glp_bento_eyebrow')}</span>
            <h2 id="glp-bento-heading">{t('glp_bento_title')}</h2>
            <p className="glp-section__sub">{t('glp_bento_subtitle')}</p>
          </div>

          <div className="glp-bento">
            {/* Wide Card (7 cols): 1PL + PCM Rasch & DTM Shkalasi */}
            <article className="glp-bcard glp-bcard--rasch" data-reveal style={revealDelay(40)}>
              <div className="glp-bcard__top">
                <span className="glp-tag glp-tag--emerald">{t('glp_bento_rasch_tag')}</span>
                <BarChart3 size={18} className="glp-bcard__icon" aria-hidden="true" />
              </div>
              <h3>{t('glp_bento_rasch_title')}</h3>
              <p>{t('glp_bento_rasch_desc')}</p>

              <div className="glp-bell-wrap" aria-hidden="true">
                <svg viewBox="0 0 420 118" className="glp-bell-svg" role="img">
                  <defs>
                    <linearGradient id="glpBellFill" x1="0" y1="0" x2="1" y2="0">
                      <stop offset="0%" stopColor="#10B981" stopOpacity="0.16" />
                      <stop offset="55%" stopColor="#10B981" stopOpacity="0.34" />
                      <stop offset="100%" stopColor="#F59E0B" stopOpacity="0.42" />
                    </linearGradient>
                    <linearGradient id="glpBellStroke" x1="0" y1="0" x2="1" y2="0">
                      <stop offset="0%" stopColor="#10B981" />
                      <stop offset="100%" stopColor="#F59E0B" />
                    </linearGradient>
                  </defs>
                  <path
                    d="M 10 104 C 65 104, 100 94, 136 58 C 168 26, 190 14, 210 14 C 230 14, 252 26, 284 58 C 320 94, 355 104, 410 104 L 410 112 L 10 112 Z"
                    fill="url(#glpBellFill)"
                  />
                  <path
                    d="M 10 104 C 65 104, 100 94, 136 58 C 168 26, 190 14, 210 14 C 230 14, 252 26, 284 58 C 320 94, 355 104, 410 104"
                    fill="none"
                    stroke="url(#glpBellStroke)"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                  />
                  <line x1="316" y1="22" x2="316" y2="112" stroke="#F59E0B" strokeWidth="1.5" strokeDasharray="4 4" />
                  <circle cx="316" cy="86" r="5" fill="#F59E0B" />
                </svg>
                <div className="glp-bell-axis glp-num">
                  <span>{t('glp_bento_rasch_axis_low')}</span>
                  <span>{t('glp_bento_rasch_axis_mid')}</span>
                  <span className="glp-bell-axis__gold">{t('glp_bento_rasch_axis_high')}</span>
                </div>
              </div>
            </article>

            {/* Featured Card (5 cols): Smart Paste 2.0 & 1-klik PIN Live */}
            <article className="glp-bcard glp-bcard--paste" data-reveal style={revealDelay(110)}>
              <div className="glp-bcard__top">
                <span className="glp-tag glp-tag--gold">{t('glp_bento_paste_tag')}</span>
                <Zap size={18} className="glp-bcard__icon glp-bcard__icon--gold" aria-hidden="true" />
              </div>
              <h3>{t('glp_bento_paste_title')}</h3>
              <p>{t('glp_bento_paste_desc')}</p>

              <ol className="glp-mini-flow">
                <li>
                  <span className="glp-mini-flow__num glp-num">1</span>
                  <span>{t('glp_bento_paste_step1')}</span>
                </li>
                <li>
                  <span className="glp-mini-flow__num glp-num">2</span>
                  <span>{t('glp_bento_paste_step2')}</span>
                </li>
                <li>
                  <span className="glp-mini-flow__num glp-num">3</span>
                  <span>{t('glp_bento_paste_step3')}</span>
                </li>
              </ol>

              <Link to="/live" className="glp-inline-link">
                <span>{t('glp_hero_cta_live')}</span>
                <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </article>

            {/* Focused Card (4 cols): AI Esse Tekshiruvi */}
            <article className="glp-bcard glp-bcard--essay" data-reveal style={revealDelay(60)}>
              <div className="glp-bcard__top">
                <span className="glp-tag glp-tag--gold">{t('glp_bento_essay_tag')}</span>
                <PenLine size={18} className="glp-bcard__icon glp-bcard__icon--gold" aria-hidden="true" />
              </div>
              <h3>{t('glp_bento_essay_title')}</h3>
              <p>{t('glp_bento_essay_desc')}</p>
              <div className="glp-mini-rubric glp-num">
                <span>{t('glp_wb_essay_crit_content')} · 96%</span>
                <span>{t('glp_wb_essay_crit_grammar')} · 88%</span>
              </div>
            </article>

            {/* Focused Card (4 cols): Zaif Mavzular Xaritasi */}
            <article className="glp-bcard glp-bcard--weak" data-reveal style={revealDelay(130)}>
              <div className="glp-bcard__top">
                <span className="glp-tag glp-tag--emerald">{t('glp_bento_weak_tag')}</span>
                <Compass size={18} className="glp-bcard__icon" aria-hidden="true" />
              </div>
              <h3>{t('glp_bento_weak_title')}</h3>
              <p>{t('glp_bento_weak_desc')}</p>
              <div className="glp-chip-row glp-num">
                <span className="glp-chip glp-chip--warn">{t('glp_bento_weak_chip1')}</span>
                <span className="glp-chip glp-chip--gold">{t('glp_bento_weak_chip2')}</span>
                <span className="glp-chip glp-chip--ok">{t('glp_bento_weak_chip3')}</span>
              </div>
            </article>

            {/* Focused Card (4 cols): 9 Fan Milliy Sertifikat Banki */}
            <article className="glp-bcard glp-bcard--bank" data-reveal style={revealDelay(200)}>
              <div className="glp-bcard__top">
                <span className="glp-tag glp-tag--emerald">{t('glp_bento_bank_tag')}</span>
                <Layers size={18} className="glp-bcard__icon" aria-hidden="true" />
              </div>
              <h3>{t('glp_bento_bank_title')}</h3>
              <p>{t('glp_bento_bank_desc')}</p>
              <div className="glp-subject-pills">
                {BANK_SUBJECTS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="glp-subject-pill"
                    onClick={() => openBankSubject(item)}
                  >
                    {t(item.labelKey)}
                  </button>
                ))}
              </div>
            </article>
          </div>
        </section>

        {/* ─── 3-Step Progression ──────────────────────────────────────── */}
        <section id="ecosystem" className="glp-section glp-wrap" aria-labelledby="glp-steps-heading">
          <div className="glp-section__head" data-reveal>
            <span className="glp-section__eyebrow">{t('glp_steps_eyebrow')}</span>
            <h2 id="glp-steps-heading">{t('glp_steps_title')}</h2>
          </div>

          <div className="glp-steps">
            {[
              { n: '01', title: 'glp_step1_title', desc: 'glp_step1_desc' },
              { n: '02', title: 'glp_step2_title', desc: 'glp_step2_desc' },
              { n: '03', title: 'glp_step3_title', desc: 'glp_step3_desc' },
            ].map((step, idx) => (
              <article key={step.n} className="glp-step" data-reveal style={revealDelay(idx * 80)}>
                <span className="glp-step__num glp-num">{step.n}</span>
                <h3>{t(step.title)}</h3>
                <p>{t(step.desc)}</p>
              </article>
            ))}
          </div>
        </section>

        {/* ─── Audience Value Cards ────────────────────────────────────── */}
        <section id="audience" className="glp-section glp-wrap" aria-labelledby="glp-aud-heading">
          <div className="glp-section__head" data-reveal>
            <span className="glp-section__eyebrow">{t('glp_aud_eyebrow')}</span>
            <h2 id="glp-aud-heading">{t('glp_aud_title')}</h2>
          </div>

          <div className="glp-aud-grid">
            <article className="glp-aud-card" data-reveal style={revealDelay(40)}>
              <span className="glp-aud-icon glp-aud-icon--emerald">
                <GraduationCap size={22} aria-hidden="true" />
              </span>
              <h3>{t('glp_aud_student_title')}</h3>
              <p>{t('glp_aud_student_desc')}</p>
              <ul>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_student_b1')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_student_b2')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_student_b3')}</span></li>
              </ul>
            </article>

            <article className="glp-aud-card" data-reveal style={revealDelay(120)}>
              <span className="glp-aud-icon glp-aud-icon--gold">
                <Users size={22} aria-hidden="true" />
              </span>
              <h3>{t('glp_aud_teacher_title')}</h3>
              <p>{t('glp_aud_teacher_desc')}</p>
              <ul>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_teacher_b1')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_teacher_b2')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_teacher_b3')}</span></li>
              </ul>
            </article>

            <article className="glp-aud-card" data-reveal style={revealDelay(200)}>
              <span className="glp-aud-icon glp-aud-icon--teal">
                <Building2 size={22} aria-hidden="true" />
              </span>
              <h3>{t('glp_aud_center_title')}</h3>
              <p>{t('glp_aud_center_desc')}</p>
              <ul>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_center_b1')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_center_b2')}</span></li>
                <li><Check size={14} aria-hidden="true" /><span>{t('glp_aud_center_b3')}</span></li>
              </ul>
            </article>
          </div>
        </section>

        {/* ─── Multi-Platform Strip ────────────────────────────────────── */}
        <section id="platform" className="glp-section glp-wrap" aria-labelledby="glp-plat-heading">
          <div className="glp-section__head" data-reveal>
            <span className="glp-section__eyebrow">{t('glp_plat_eyebrow')}</span>
            <h2 id="glp-plat-heading">{t('glp_plat_title')}</h2>
          </div>

          <div className="glp-plat-grid">
            <article className="glp-plat-card glp-plat-card--tg" data-reveal style={revealDelay(40)}>
              <div className="glp-plat-card__icon">
                <Bot size={26} aria-hidden="true" />
              </div>
              <h3>{t('glp_plat_tg_title')}</h3>
              <p>{t('glp_plat_tg_desc')}</p>
              <div className="glp-plat-card__actions">
                <Link to="/tma" className="glp-btn glp-btn--primary">
                  <Send size={15} aria-hidden="true" />
                  <span>{t('glp_plat_tg_cta_tma')}</span>
                </Link>
                <a href={botUrl} target="_blank" rel="noopener noreferrer" className="glp-btn glp-btn--outline">
                  @{botUsername}
                </a>
              </div>
            </article>

            <article className="glp-plat-card glp-plat-card--web" data-reveal style={revealDelay(120)}>
              <div className="glp-plat-card__icon glp-plat-card__icon--gold">
                <Monitor size={26} aria-hidden="true" />
              </div>
              <h3>{t('glp_plat_web_title')}</h3>
              <p>{t('glp_plat_web_desc')}</p>
              <div className="glp-plat-card__actions">
                <Link to="/live" className="glp-btn glp-btn--gold">
                  <Radio size={15} aria-hidden="true" />
                  <span>{t('glp_plat_web_cta_live')}</span>
                </Link>
                <Link to="/register" className="glp-btn glp-btn--outline">
                  {t('glp_plat_web_cta_reg')}
                </Link>
              </div>
            </article>
          </div>
        </section>

        {/* ─── Final Luminous CTA Banner ───────────────────────────────── */}
        <section className="glp-section glp-wrap">
          <div className="glp-final-cta" data-reveal>
            <div className="glp-final-cta__copy">
              <span className="glp-section__eyebrow">{t('glp_final_eyebrow')}</span>
              <h2>{t('glp_final_title')}</h2>
              <p>{t('glp_final_desc')}</p>
            </div>
            <div className="glp-final-cta__actions">
              <Link to="/login" className="glp-btn glp-btn--primary glp-btn--lg">
                <span>{t('glp_hero_cta_primary')}</span>
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
              <Link to="/live" className="glp-btn glp-btn--outline glp-btn--lg">
                <Radio size={16} aria-hidden="true" />
                <span>{t('glp_hero_cta_live')}</span>
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* ─── Clean 3-Column Footer + Watermark + FooterCredit ──────────── */}
      <footer className="glp-footer">
        <div className="glp-wrap">
          <div className="glp-footer__grid">
            <div className="glp-footer__brand">
              <Brand size="sm" />
              <p>{t('glp_foot_tagline')}</p>
              <span className="glp-footer__copy">© {YEAR} GRANDEC · grandec.uz</span>
            </div>

            <div className="glp-footer__col">
              <h4>{t('glp_foot_col_product')}</h4>
              <Link to="/tests">{t('glp_foot_tests')}</Link>
              <Link to="/essays">{t('glp_foot_essays')}</Link>
              <Link to="/live">{t('glp_foot_live')}</Link>
              <Link to="/pricing">{t('glp_foot_pricing')}</Link>
            </div>

            <div className="glp-footer__col">
              <h4>{t('glp_foot_col_platform')}</h4>
              <Link to="/login">{t('glp_foot_login')}</Link>
              <Link to="/register">{t('glp_foot_register')}</Link>
              <Link to="/tma">{t('glp_foot_tma')}</Link>
              <a href={botUrl} target="_blank" rel="noopener noreferrer">@{botUsername}</a>
            </div>

            <div className="glp-footer__col">
              <h4>{t('glp_foot_col_grandec')}</h4>
              <Link to="/verify">{t('glp_foot_verify')}</Link>
              <button type="button" onClick={() => setScoresOpen(true)}>
                {t('glp_foot_scores')}
              </button>
              <button type="button" onClick={() => setFeedbackOpen(true)}>
                {t('glp_foot_feedback')}
              </button>
            </div>
          </div>

          <div className="glp-watermark" aria-hidden="true">
            GRANDEC
          </div>
        </div>

        <FooterCredit compact />
      </footer>

      <PassingScoresModal isOpen={scoresOpen} onClose={() => setScoresOpen(false)} />
      <FeedbackModal isOpen={feedbackOpen} onClose={() => setFeedbackOpen(false)} />
    </div>
  );
}
