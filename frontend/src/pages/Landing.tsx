import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { useTheme } from '../theme/themeState';
import {
  Billing,
  FeedbackApi,
  landingFor,
  type BillingPlan,
  type PublicFeedbackItem,
} from '../lib/api';
import { VALID_SUBJECTS, type Subject } from '../lib/useSubject';
import Brand from '../components/Brand';
import SEO from '../components/SEO';
import LanguageSwitcher from '../components/LanguageSwitcher';
import FeedbackModal from '../components/FeedbackModal';
import PassingScoresModal from '../components/PassingScoresModal';
import '../styles/landing.css';

const BOT_URL = 'https://t.me/uz_essaygrader_bot';
const YEAR = new Date().getFullYear();
const EXAM_PREVIEW = '/brand/landing/preview-exam.webp';
const EXAM_PREVIEW_SET = '/brand/landing/preview-exam-560.webp 560w, /brand/landing/preview-exam.webp 1050w';
const MINI_APP_PREVIEW = '/brand/landing/preview-mini-app.webp';
const MINI_APP_PREVIEW_SET = '/brand/landing/preview-mini-app-188.webp 188w, /brand/landing/preview-mini-app.webp 349w';

/* Inline 24px stroke icons (no icon-font / extra chunk on the public page). */
const ICONS: Record<string, string> = {
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  people: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Zm5-3.9a4 4 0 0 1 0 7.8',
  book: 'M3 5c4-1 7 0 9 2 2-2 5-3 9-2v14c-4-1-7 0-9 2-2-2-5-3-9-2ZM12 7v14',
  flask: 'M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3M7 15h10',
  leaf: 'M5 19c0-8 6-14 15-14 0 9-6 15-14 15H5Zm0 0 8-8',
  cap: 'm2 9 10-5 10 5-10 5Zm4 2v5c4 3 8 3 12 0v-5m4-2v6',
  pen: 'm4 16 12-12 4 4L8 20H4Zm10-10 4 4',
  file: 'M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6',
  check: 'm4 12 5 5L20 6',
  send: 'm3 10 18-6-5 16-5-6-8-4Zm8 4L21 4',
  menu: 'M4 6h16M4 12h16M4 18h16',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  moon: 'M20.6 14a9 9 0 0 1-10.5-10.5A9 9 0 1 0 20.6 14Z',
};

function Icon({ name }: { name: keyof typeof ICONS }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  );
}

const SUBJECT_ICON: Record<Subject, keyof typeof ICONS> = {
  english: 'book',
  chemistry: 'flask',
  biology: 'leaf',
  law: 'cap',
  uzbek: 'pen',
};
/* Landing order of the five subject cards. */
const SUBJECT_ORDER: Subject[] = ['english', 'chemistry', 'biology', 'law', 'uzbek'];

type Track = { key: string; icon: keyof typeof ICONS; to: string; subject: Subject; track?: string };
const TRACKS: Track[] = [
  { key: 'nc', icon: 'pen', to: '/tests', subject: 'uzbek', track: 'national_certificate' },
  { key: 'att', icon: 'cap', to: '/tests', subject: 'uzbek', track: 'attestation' },
  { key: 'en', icon: 'book', to: '/english', subject: 'english', track: 'ielts' },
  { key: 'essay', icon: 'file', to: '/essays', subject: 'uzbek' },
];

/** Same keys ExamTracks/SubjectSwitcher already use, so /tests opens on that subject. */
function rememberSubject(subject: Subject, track?: string) {
  try {
    localStorage.setItem('lms_subject', subject);
    localStorage.setItem('active_subject', subject);
    localStorage.setItem('landing_subject', subject);
    if (track) localStorage.setItem('grandec_selected_track', track);
  } catch {
    /* private mode — the catalogue falls back to its default subject */
  }
  window.dispatchEvent(new CustomEvent('subject-changed', { detail: subject }));
}

function formatPrice(value: number | string | undefined): string {
  const n = Number(value ?? 0);
  return Number.isFinite(n) ? n.toLocaleString('uz-UZ').replace(/,/g, ' ') : '0';
}

export default function Landing() {
  const { t } = useLang();
  const { user } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();
  const navigate = useNavigate();
  const [plans, setPlans] = useState<BillingPlan[] | null>(null);
  const [reviews, setReviews] = useState<PublicFeedbackItem[]>([]);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [scoresOpen, setScoresOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    Billing.plans()
      .then((res) => { if (alive) setPlans(res.results || []); })
      .catch(() => { if (alive) setPlans([]); });
    FeedbackApi.listPublic()
      .then((res) => { if (alive) setReviews((res.results || []).slice(0, 3)); })
      .catch(() => undefined);
    return () => { alive = false; };
  }, []);

  const cabinetTo = user ? landingFor(user) : '/login';
  const visiblePlans = useMemo(
    () => (plans || []).slice().sort((a, b) => (a.display_order ?? 0) - (b.display_order ?? 0)).slice(0, 4),
    [plans],
  );

  const openSubject = (subject: Subject, to = '/tests', track?: string) => {
    rememberSubject(subject, track);
    navigate(to);
  };

  const planFeatures = (p: BillingPlan): string[] => {
    const f: string[] = [];
    if (p.unlimited_tests) f.push(t('lp2_pricing_unlimited_tests'));
    else if (p.max_tests_per_day) f.push(t('lp2_pricing_tests_day').replace('{n}', String(p.max_tests_per_day)));
    if (p.unlimited_essays) f.push(t('lp2_pricing_unlimited_essays'));
    else if (p.max_essays_per_week) f.push(t('lp2_pricing_essays_week').replace('{n}', String(p.max_essays_per_week)));
    if (p.detailed_analytics) f.push(t('lp2_pricing_analytics'));
    if (p.pdf_certificate) f.push(t('lp2_pricing_cert'));
    return f;
  };

  const navLinks = (
    <>
      <Link to="/tests">{t('lp2_nav_tests')}</Link>
      <Link to="/groups">{t('lp2_nav_courses')}</Link>
      <Link to="/essays">{t('lp2_nav_essay')}</Link>
      <a href="#pricing">{t('lp2_nav_pricing')}</a>
    </>
  );

  return (
    <div className="lp2">
      <SEO title={t('lp2_seo_title')} description={t('lp2_seo_desc')} canonical="https://grandec.uz/" />

      <header className="lp2-header">
        <div className="lp2-wrap lp2-nav">
          <Link to="/" className="lp2-brand-link" aria-label="GRANDEC">
            <Brand />
          </Link>
          <nav className="lp2-links" aria-label="GRANDEC">{navLinks}</nav>
          <div className="lp2-actions">
            <div className="lp2-desktop-only"><LanguageSwitcher /></div>
            <button
              type="button"
              className="lp2-icon-btn"
              aria-label={t('lp2_theme')}
              onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
            >
              <Icon name={resolvedTheme === 'dark' ? 'sun' : 'moon'} />
            </button>
            <Link className="lp2-btn lp2-btn--ghost lp2-login" to={cabinetTo}>
              {user ? t('lp2_cabinet') : t('lp2_login')}
            </Link>
            <details className="lp2-menu" onKeyDown={(event) => {
              if (event.key === 'Escape' && event.currentTarget.open) {
                event.currentTarget.open = false;
                event.currentTarget.querySelector('summary')?.focus();
              }
            }} onClick={(event) => {
              if (event.target instanceof Element && event.target.closest('a')) event.currentTarget.open = false;
            }}>
              <summary className="lp2-icon-btn" aria-label={t('lp2_nav_menu')}><Icon name="menu" /></summary>
              <nav aria-label={t('lp2_nav_menu')}>
                {navLinks}
                <div className="lp2-menu__lang"><LanguageSwitcher /></div>
              </nav>
            </details>
          </div>
        </div>
      </header>

      <main id="main-content" tabIndex={-1}>
        <section className="lp2-hero">
          <div className="lp2-wrap lp2-hero__inner">
            <div className="lp2-hero__copy">
              <p className="lp2-eyebrow">{t('lp2_eyebrow')}</p>
              <h1>
                {t('lp2_h1_a')} <em>{t('lp2_h1_b')}</em>
              </h1>
              <p className="lp2-lead">{t('lp2_lead')}</p>
              <div className="lp2-hero__cta">
                <Link className="lp2-btn lp2-btn--primary" to="/tests">{t('lp2_cta_tests')}<Icon name="arrow" /></Link>
                <a className="lp2-btn lp2-btn--ghost" href={BOT_URL} target="_blank" rel="noreferrer">
                  <Icon name="send" />{t('lp2_cta_bot')}
                </a>
              </div>
            </div>
            <figure className="lp2-hero__product">
              <div className="lp2-hero__exam">
                <span className="lp2-hero__preview-label" aria-hidden="true"><Icon name="file" />{t('cbt_tests')}</span>
                <img src={EXAM_PREVIEW} srcSet={EXAM_PREVIEW_SET} sizes="(max-width: 767px) 67vw, 398px" width={1050} height={592}
                  fetchPriority="high" alt={t('lp92_exam_alt')} />
              </div>
              <div className="lp2-hero__phone">
                <img src={MINI_APP_PREVIEW} srcSet={MINI_APP_PREVIEW_SET} sizes="(max-width: 767px) 24vw, 145px" width={349} height={760}
                  alt={t('lp92_telegram_alt')} />
              </div>
            </figure>
          </div>
        </section>

        <section className="lp2-section lp2-wrap" aria-labelledby="lp2-subjects">
          <h2 id="lp2-subjects">{t('lp2_subjects_title')}</h2>
          <div className="lp2-subject-list">
            {SUBJECT_ORDER.filter((s) => VALID_SUBJECTS.includes(s)).map((s) => (
              <button key={s} type="button" className="lp2-subject" onClick={() => openSubject(s)}>
                <span className="lp2-tile"><Icon name={SUBJECT_ICON[s]} /></span>
                <span className="lp2-subject__copy"><span className="lp2-card__title">{t(`subject_${s}`)}</span>
                  <span className="lp2-card__desc">{t(`lp2_subj_${s}_d`)}</span></span>
                <Icon name="arrow" />
              </button>
            ))}
          </div>
        </section>

        <section className="lp2-section lp2-wrap" aria-labelledby="lp2-platform">
          <h2 id="lp2-platform">{t('lp92_platform_title')}</h2>
          <div className="lp2-products">
            <article className="lp2-product lp2-product--exam">
              <div className="lp2-product__copy">
                <h3>{t('lp92_exam_title')}</h3>
                <p>{t('lp92_exam_body')}</p>
                <Link className="lp2-text-link" to="/tests">{t('lp2_cta_tests')} <Icon name="arrow" /></Link>
              </div>
              <img className="lp2-product__shot" src={EXAM_PREVIEW} srcSet={EXAM_PREVIEW_SET}
                sizes="(max-width: 767px) calc(100vw - 68px), 650px" width={1050} height={592}
                loading="lazy" decoding="async" alt={t('lp92_exam_alt')} />
            </article>
            <article className="lp2-product lp2-product--telegram">
              <div className="lp2-product__copy">
                <h3>{t('lp92_telegram_title')}</h3>
                <p>{t('lp92_telegram_body')}</p>
                <Link className="lp2-text-link" to="/tma">{t('lp92_open_mini_app')} <Icon name="arrow" /></Link>
              </div>
              <img className="lp2-product__shot" src={MINI_APP_PREVIEW} srcSet={MINI_APP_PREVIEW_SET}
                sizes="132px" width={349} height={760}
                loading="lazy" decoding="async" alt={t('lp92_telegram_alt')} />
            </article>
            <article className="lp2-product lp2-product--classroom">
              <span className="lp2-tile"><Icon name="people" /></span>
              <div className="lp2-product__copy">
                <h3>{t('lp92_classroom_title')}</h3>
                <p>{t('lp92_classroom_body')}</p>
              </div>
              <Link className="lp2-text-link" to="/join">{t('lp92_join_classroom')} <Icon name="arrow" /></Link>
            </article>
          </div>
        </section>

        <section className="lp2-section lp2-wrap" aria-labelledby="lp2-tracks">
          <h2 id="lp2-tracks">{t('lp2_tracks_title')}</h2>
          <div className="lp2-grid lp2-grid--4">
            {TRACKS.map((tr) => (
              <button key={tr.key} type="button" className="lp2-card" onClick={() => openSubject(tr.subject, tr.to, tr.track)}>
                <span className="lp2-tile"><Icon name={tr.icon} /></span>
                <span className="lp2-card__title">{t(`lp2_tr_${tr.key}`)}</span>
                <span className="lp2-card__desc">{t(`lp2_tr_${tr.key}_d`)}</span>
              </button>
            ))}
          </div>
        </section>

        <section id="pricing" className="lp2-band" aria-labelledby="lp2-pricing">
          <div className="lp2-wrap lp2-section">
            <div className="lp2-section__head">
              <div>
                <h2 id="lp2-pricing">{t('lp2_pricing_title')}</h2>
                <p className="lp2-muted">{t('lp2_pricing_lead')}</p>
              </div>
              <Link className="lp2-btn lp2-btn--primary" to="/pricing">{t('lp2_pricing_all')}</Link>
            </div>
            {plans === null ? (
              <div className="lp2-grid lp2-grid--4" aria-busy="true">
                {[0, 1, 2, 3].map((i) => <div key={i} className="lp2-card lp2-skeleton" />)}
              </div>
            ) : visiblePlans.length === 0 ? (
              <p className="lp2-muted">{t('lp2_pricing_empty')}</p>
            ) : (
              <div className="lp2-grid lp2-grid--4">
                {visiblePlans.map((p) => {
                  const price = Number(p.price_uzs ?? p.price_monthly ?? 0);
                  const features = planFeatures(p);
                  const isPro = /pro|premium/i.test(p.code || p.plan_type || '');
                  return (
                    <article key={p.id} className={`lp2-card lp2-plan${isPro ? ' is-pro' : ''}`}>
                      <h3>{p.name}{isPro && <span className="gx-pro">PRO</span>}</h3>
                      <p className="lp2-plan__price">
                        {price > 0 ? <>{formatPrice(price)} <small>so‘m</small></> : t('lp2_pricing_free')}
                      </p>
                      {(p.duration_days ?? 0) > 0 && (
                        <p className="lp2-muted lp2-small">{p.duration_days} {t('lp2_pricing_days')}</p>
                      )}
                      {p.telegram_stars_price ? (
                        <p className="lp2-small">⭐ {p.telegram_stars_price} Stars · {t('lp2_pricing_stars')}</p>
                      ) : null}
                      {features.length > 0 && (
                        <ul>{features.map((f) => <li key={f}><Icon name="check" />{f}</li>)}</ul>
                      )}
                      {price > 0 && (
                        <Link className="lp2-btn lp2-btn--outline-dark" to={`/subscribe/${p.id}`}>{t('lp2_pricing_choose')}</Link>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </div>
        </section>

        <section className="lp2-section lp2-wrap" aria-labelledby="lp2-faq">
          <h2 id="lp2-faq">{t('lp2_faq_title')}</h2>
          <div className="lp2-faq">
            {[1, 2, 3, 4].map((n) => (
              <details key={n} className="lp2-card">
                <summary>{t(`lp2_faq_q${n}`)}</summary>
                <p>{t(`lp2_faq_a${n}`)}</p>
              </details>
            ))}
          </div>
        </section>

        {reviews.length > 0 && (
          <section className="lp2-section lp2-wrap" aria-labelledby="lp2-reviews">
            <h2 id="lp2-reviews">{t('lp2_reviews_title')}</h2>
            <div className="lp2-grid lp2-grid--3">
              {reviews.map((r) => (
                <figure key={r.id} className="lp2-card lp2-review">
                  <span className="lp2-stars" aria-label={`${r.rating}/5`}>{'★'.repeat(Math.max(0, Math.min(5, r.rating)))}</span>
                  <blockquote>{r.message}</blockquote>
                  <figcaption><strong>{r.name}</strong>{r.role ? ` · ${r.role}` : ''}</figcaption>
                </figure>
              ))}
            </div>
          </section>
        )}
      </main>

      <footer className="lp2-footer">
        <div className="lp2-wrap lp2-footer__inner">
          <Brand size="sm" />
          <nav className="lp2-footer__links" aria-label="GRANDEC">
            <Link to="/verify">{t('lp2_footer_verify')}</Link>
            <button type="button" onClick={() => setScoresOpen(true)}>{t('lp2_footer_scores')}</button>
            <button type="button" onClick={() => setFeedbackOpen(true)}>{t('lp2_footer_feedback')}</button>
            <a href={BOT_URL} target="_blank" rel="noreferrer">{t('lp2_footer_bot')}</a>
          </nav>
          <span className="lp2-small lp2-muted">© {YEAR} GRANDEC · grandec.uz</span>
        </div>
      </footer>

      <PassingScoresModal isOpen={scoresOpen} onClose={() => setScoresOpen(false)} />
      <FeedbackModal isOpen={feedbackOpen} onClose={() => setFeedbackOpen(false)} />
    </div>
  );
}
