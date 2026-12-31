import { useEffect, useState } from 'react';
import LimitExceededModal from '../components/LimitExceededModal';
import TeacherBonusBanner from '../components/TeacherBonusBanner';
import TeacherCodeUnlockModal from '../components/TeacherCodeUnlockModal';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Tests as TestsApi, canTeach, type AccessBonusInfo, type ApiError } from '../lib/api';
import { paywallSubject, type CefrScaleRule } from '../lib/paywall';
import { Results as ResultsApi } from '../lib/api';
import { num } from '../lib/testing';
import { CheckIcon, ClockIcon, HashIcon, StarIcon } from '../components/icons';
import SEO from '../components/SEO';

interface Detail {
  id: number;
  title: string;
  description: string;
  course?: number;
  difficulty: string;
  time_limit_minutes: number;
  max_attempts: number;
  pass_percentage: number;
  total_questions: number;
  total_points: number;
  has_time_limit: boolean;
  shuffle_questions?: boolean;
  shuffle_choices?: boolean;
  show_results_immediately?: boolean;
  subject?: string;
  exam_type?: string;
  /** Section → part → group layout (CD exam engine), e.g. Teacher Studio tests. */
  has_cd_structure?: boolean;
  access_type?: 'PUBLIC' | 'PRO_ONLY' | 'STUDENTS_ONLY';
  audience_mode?: 'GROUP_ONLY' | 'GROUP_AND_SUBSCRIBERS' | 'SUBSCRIBERS_ONLY' | 'PUBLIC_FREE';
  has_pin?: boolean;
  requires_pin?: boolean;
  strict_anti_cheat?: boolean;
  is_strict_mode?: boolean;
  auto_archive_on_completion?: boolean;
  cefr_scale?: CefrScaleRule | null;
  free_trial?: { section_code: string; section_name: string; part: string; questions: number; used: boolean } | null;
  questions?: { id: number; text: string; points: number }[];
  access_bonus?: AccessBonusInfo | null;
  access?: {
    allowed?: boolean;
    has_access?: boolean;
    access_reason?: string;
    access_bonus?: AccessBonusInfo | null;
    subscription_price_uzs?: number;
    can_redeem_teacher_code?: boolean;
  };
}

export default function TestDetail() {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { t } = useLang();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [myAttempts, setMyAttempts] = useState<number | null>(null);
  const [limitModalOpen, setLimitModalOpen] = useState(false);
  const [limitModalMsg, setLimitModalMsg] = useState<string | undefined>();
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [modeModalOpen, setModeModalOpen] = useState(false);
  const [unlockOpen, setUnlockOpen] = useState(false);
  const [detailReload, setDetailReload] = useState(0);
  const [pin, setPin] = useState('');
  const [pinError, setPinError] = useState<string | null>(null);

  useEffect(() => {
    if (!modeModalOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setModeModalOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [modeModalOpen]);

  useEffect(() => {
    let cancelled = false;
    setErr(null);
    TestsApi.detail(id)
      .then((d) => {
        if (!cancelled) setDetail(d as unknown as Detail);
      })
      .catch((e: unknown) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    // Attempts used on this test (for "X/Y urinish" parity with legacy stats).
    ResultsApi.mine()
      .then((p) => {
        if (cancelled) return;
        const n = (p.results ?? []).filter(
          (r) => String((r as Record<string, unknown>).test ?? '') === String(id),
        ).length;
        setMyAttempts(n);
      })
      .catch(() => {
        /* non-fatal */
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, detailReload]);

  const startWithMode = async (mode: 'strict' | 'practice', trial = false) => {
    if ((detail?.has_pin || detail?.requires_pin) && !pin.trim()) {
      setPinError(t('td_pin_enter'));
      return;
    }
    setStarting(true);
    setErr(null);
    setPinError(null);
    try {
      const res = await TestsApi.start(id, mode, pin.trim(), trial);
      const attemptId =
        'id' in res && typeof res.id === 'number'
          ? res.id
          : (res as { attempt_id: number })?.attempt_id;
      
      if (!attemptId) {
        throw new Error(t('td_attempt_create_err'));
      }
      setModeModalOpen(false);
      setLimitModalOpen(false);

      const isEnglish = detail?.has_cd_structure || detail?.subject === 'english' ||
        detail?.exam_type?.includes('ielts') ||
        detail?.exam_type?.includes('cefr');

      if (isEnglish) {
        navigate(`/english-exam/${attemptId}`);
      } else {
        navigate(`/take/${attemptId}`);
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : t('err_retry_js');
      const apiErr = e as ApiError;
      const code = apiErr?.code;
      const reasonCode = apiErr?.reasonCode;
      const isSubscriptionDenied =
        code === 'DENIED_SUBSCRIPTION_REQUIRED' ||
        reasonCode === 'DENIED_SUBSCRIPTION_REQUIRED' ||
        (code === 'ACCESS_DENIED' && (msg.includes('PRO') || msg.includes('Premium') || msg.includes('obuna')));
      if (code === 'DENIED_GROUP_ONLY' || reasonCode === 'DENIED_GROUP_ONLY' || msg.includes('guruhi o\'quvchilari') || msg.includes('biriktirilgan guruh')) {
        setModeModalOpen(false);
        setErr(msg || t('td_group_only_err'));
      } else if (isSubscriptionDenied) {
        setModeModalOpen(false);
        setUnlockOpen(true);
      } else if (code === 'LIMIT_EXCEEDED') {
        setModeModalOpen(false);
        setLimitModalMsg(t('paywall_reason_test_limit'));
        setLimitModalOpen(true);
      } else if (msg.includes('PIN_REQUIRED') || msg.includes('PIN') || msg.includes('PIN kodni kiritishingiz shart')) {
        setModeModalOpen(true);
        setPinError(msg.includes('noto') ? t('td_pin_invalid') : t('td_pin_required'));
      } else {
        setModeModalOpen(false);
        setErr(msg);
      }
      setStarting(false);
    }
  };

  if (!detail && !err) return <p className="muted">{t('loading')}</p>;

  const maxAttempts = detail ? num(detail.max_attempts, 1) : 1;
  // Teachers/admins are exempt from max_attempts on the backend
  // (StartAttemptService), so never block them here.
  const unlimitedForStaff = canTeach(user);
  const attemptsLeft =
    unlimitedForStaff || myAttempts === null || maxAttempts === 0
      ? null
      : Math.max(0, maxAttempts - myAttempts);

  return (
    <div>
      <SEO
        title={detail ? `${detail.title} — Online Test | GRANDEC` : `Test #${id} | GRANDEC`}
        description={detail?.description || `GRANDEC platformasida ${detail?.title || 'test'} bo'yicha online imtihon topshiring.`}
        canonical={`/tests/${id}`}
        type="article"
      />
      <p className="muted small">
        <Link to="/tests">← {t('tests')}</Link>
      </p>
      <h1>{detail ? detail.title : `Test #${id}`}</h1>
      {err && <p className="error">{err}</p>}
      {detail && (
        <>
          {detail.description && <p className="muted">{detail.description}</p>}
          <div className="toolbar">
            <span className="badge blue">{detail.difficulty}</span>
            <span className="badge">
              <HashIcon size={12} className="ico" /> {detail.total_questions} {t('questions_suffix')}
            </span>
            <span className="badge">
              <StarIcon size={12} className="ico" />{' '}
              {detail.cefr_scale
                ? t('cefr_scale_badge').replace('{max}', String(detail.cefr_scale.scale_max))
                : `${detail.total_points} ${t('points')}`}
            </span>
            {detail.has_time_limit && (
              <span className="badge amber">
                <ClockIcon size={12} className="ico" /> {detail.time_limit_minutes} {t('minutes_suffix')}
              </span>
            )}
            <span className="badge green">
              <CheckIcon size={12} className="ico" />{' '}
              {detail.cefr_scale
                ? t('cefr_pass_rule')
                    .replace('{level}', detail.cefr_scale.level)
                    .replace('{min}', String(detail.cefr_scale.min))
                    .replace('{max}', String(detail.cefr_scale.scale_max))
                : `${t('pass_suffix')}: ${detail.pass_percentage}%`}
            </span>
            {(detail.audience_mode === 'GROUP_ONLY' || detail.access_type === 'STUDENTS_ONLY') && (
              <span className="badge" style={{ background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)', fontWeight: 700 }}>
                {t('td_badge_group_only')}
              </span>
            )}
            {detail.audience_mode === 'GROUP_AND_SUBSCRIBERS' && (
              <span className="badge" style={{ background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)', fontWeight: 700 }}>
                {t('td_badge_group_pro')}
              </span>
            )}
            {(detail.audience_mode === 'SUBSCRIBERS_ONLY' || detail.access_type === 'PRO_ONLY') && (
              <span className="badge" style={{ background: 'var(--brand-gold-bg)', color: 'var(--brand-gold)', fontWeight: 700 }}>
                {t('td_badge_pro_only')}
              </span>
            )}
            {detail.audience_mode === 'PUBLIC_FREE' && (
              <span className="badge green" style={{ fontWeight: 700 }}>
                {t('td_badge_public_free')}
              </span>
            )}
            {Boolean(detail.has_pin || detail.requires_pin) && (
              <span className="badge" style={{ background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)', fontWeight: 700 }}>
                {t('td_badge_pin')}
              </span>
            )}
            {Boolean(detail.strict_anti_cheat || detail.is_strict_mode) && (
              <span className="badge" style={{ background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)', fontWeight: 700 }}>
                {t('td_badge_anticheat')}
              </span>
            )}
          </div>
          <TeacherBonusBanner
            accessBonus={detail.access_bonus || detail.access?.access_bonus}
            onContinue={() => setModeModalOpen(true)}
            disabled={starting || attemptsLeft === 0}
          />
          <div className="st-card" style={{ marginTop: 14, padding: 20, display: 'grid', gap: 14 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              {detail.subject && (
                <span className="st-pill st-pill--indigo">
                  {t(`subject_${detail.subject}`, detail.subject)}
                </span>
              )}
              {detail.exam_type && (
                <span className="st-pill">{detail.exam_type.replace(/_/g, ' ')}</span>
              )}
              {detail.subject !== 'english' && !detail.exam_type?.includes('ielts') && !detail.exam_type?.includes('cefr') && (
                <span className="st-pill st-pill--emerald">1PL Rasch</span>
              )}
              {detail.total_questions >= 40 && detail.subject !== 'english' && (
                <span className="st-pill st-pill--amber">1–35 · 36a–45b</span>
              )}
            </div>
            <p className="muted small" style={{ margin: 0 }}>
              {t('test_attempts_label')}: {maxAttempts === 0 || unlimitedForStaff ? t('test_attempts_unlimited') : maxAttempts}
              {unlimitedForStaff && maxAttempts > 0 && ` (${t('test_attempts_unlimited_staff')})`}
              {attemptsLeft !== null && ` · ${t('test_attempts_left')}: ${attemptsLeft}`}
              {myAttempts !== null && myAttempts > 0 && ` · ${t('test_my_attempts')}: ${myAttempts}`}
            </p>
            {attemptsLeft === 0 && (
              <p className="error" style={{ margin: 0 }}>{t('test_no_attempts_left')}</p>
            )}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
              {detail.access && detail.access.has_access === false && detail.access.access_reason === 'DENIED_SUBSCRIPTION_REQUIRED' ? (
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--amber"
                  onClick={() => setUnlockOpen(true)}
                >
                  {t('tac_unlock_cta')}
                </button>
              ) : (
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--emerald"
                  onClick={() => setModeModalOpen(true)}
                  disabled={starting || attemptsLeft === 0}
                >
                  {starting ? t('loading') : t('td_start_exam_btn')}
                </button>
              )}
              {detail.access?.can_redeem_teacher_code !== false && detail.access?.has_access === false && (
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => setUnlockOpen(true)}
                >
                  {t('tac_path_code_title')}
                </button>
              )}
              <Link className="btn ghost" to="/results">
                {t('my_results')}
              </Link>
              {(user?.role === 'teacher' || user?.role === 'admin' || user?.role === 'center_admin') && (
                <Link
                  className="btn secondary"
                  to={`/tests/${id}/gradebook`}
                  style={{ fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 6 }}
                >
                  {t('x_view_gradebook')}
                </Link>
              )}
            </div>
          </div>
        </>
      )}
      <LimitExceededModal
        isOpen={limitModalOpen}
        onClose={() => setLimitModalOpen(false)}
        message={limitModalMsg}
        feature="test"
        subject={detail ? paywallSubject(detail) : undefined}
        trial={
          detail?.free_trial
            ? {
                label: t('paywall_trial_part')
                  .replace('{section}', detail.free_trial.section_name)
                  .replace('{part}', detail.free_trial.part)
                  .replace('{n}', String(detail.free_trial.questions)),
                used: detail.free_trial.used,
                onStart: () => void startWithMode('practice', true),
              }
            : null
        }
      />

      <TeacherCodeUnlockModal
        isOpen={unlockOpen}
        testTitle={detail?.title}
        subscriptionPriceUzs={detail?.access?.subscription_price_uzs || 27000}
        onClose={() => setUnlockOpen(false)}
        onUnlocked={() => {
          setUnlockOpen(false);
          setErr(null);
          setDetailReload((n) => n + 1);
        }}
      />

      {/* Mode Selection Modal */}
      {modeModalOpen && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="td-mode-title"
          onClick={() => setModeModalOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'var(--modal-backdrop)',
            zIndex: 999,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 16,
          }}
        >
          <div
            className="card"
            onClick={(e) => e.stopPropagation()}
            style={{
              maxWidth: 560,
              width: '100%',
              padding: 24,
              borderRadius: 16,
              background: 'var(--modal-bg)',
              color: 'var(--text-primary)',
              border: '1px solid var(--border-subtle)',
            }}
          >
            <h3 id="td-mode-title" style={{ marginTop: 0, fontSize: 20, color: 'var(--text-primary)' }}>
              {t('td_mode_title')}
            </h3>
            <p className="muted" style={{ fontSize: 13, marginBottom: 16 }}>
              {t('td_mode_desc')}
            </p>

            {Boolean(detail?.has_pin || detail?.requires_pin) && (
              <div
                style={{
                  marginBottom: 16,
                  background: 'var(--bg-elevated)',
                  padding: 14,
                  borderRadius: 12,
                  border: '1px solid var(--border-subtle)',
                }}
              >
                <label
                  htmlFor="td-pin-input"
                  style={{ display: 'block', fontSize: 12.5, fontWeight: 700, color: 'var(--text-primary)', marginBottom: 6 }}
                >
                  {t('td_pin_label')}
                </label>
                <input
                  id="td-pin-input"
                  type="password"
                  maxLength={10}
                  value={pin}
                  onChange={(e) => {
                    setPin(e.target.value);
                    setPinError(null);
                  }}
                  placeholder={t('td_pin_placeholder')}
                  style={{
                    width: '100%',
                    padding: '10px 14px',
                    borderRadius: 10,
                    border: pinError ? '1.5px solid var(--status-danger)' : '1px solid var(--border-strong)',
                    fontSize: 16,
                    fontWeight: 800,
                    letterSpacing: '3px',
                    textAlign: 'center',
                    background: 'var(--bg-surface)',
                    color: 'var(--text-primary)',
                  }}
                />
                {pinError && <p style={{ color: 'var(--danger-text)', fontSize: 12, margin: '6px 0 0', fontWeight: 600 }}>{pinError}</p>}
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 12 }}>
              {/* Option 1: Strict Exam Mode */}
              <button
                type="button"
                onClick={() => startWithMode('strict')}
                style={{
                  textAlign: 'left',
                  padding: 16,
                  borderRadius: 12,
                  border: '2px solid var(--danger-border)',
                  backgroundColor: 'var(--danger-bg)',
                  color: 'var(--danger-text)',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 'bold', color: 'var(--danger-text)' }}>
                  <span>{t('exam_mode_strict')}</span>
                </div>
                <p style={{ margin: 0, fontSize: 12, color: 'var(--text-secondary)' }}>
                  {t('exam_mode_strict_body')}
                </p>
              </button>

              {/* Option 2: Practice / Study Mode */}
              <button
                type="button"
                onClick={() => startWithMode('practice')}
                style={{
                  textAlign: 'left',
                  padding: 16,
                  borderRadius: 12,
                  border: '2px solid var(--success-border)',
                  backgroundColor: 'var(--success-bg)',
                  color: 'var(--success-text)',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 'bold', color: 'var(--success-text)' }}>
                  <span>{t('exam_mode_practice')}</span>
                </div>
                <p style={{ margin: 0, fontSize: 12, color: 'var(--text-secondary)' }}>
                  {t('exam_mode_practice_body')}
                </p>
              </button>
            </div>

            <div style={{ marginTop: 20, textAlign: 'right' }}>
              <button
                type="button"
                className="btn ghost"
                onClick={() => setModeModalOpen(false)}
                style={{ fontSize: 13 }}
              >
                {t('cancel')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
