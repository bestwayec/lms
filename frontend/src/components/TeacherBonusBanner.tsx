import { ArrowRight, Gift, Users } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import type { AccessBonusInfo } from '../lib/api';

interface TeacherBonusBannerProps {
  accessBonus?: AccessBonusInfo | null;
  onContinue?: () => void;
  continueLabel?: string;
  disabled?: boolean;
}

export default function TeacherBonusBanner({
  accessBonus,
  onContinue,
  continueLabel,
  disabled = false,
}: TeacherBonusBannerProps) {
  const { t } = useLang();

  if (!accessBonus?.is_teacher_bonus) return null;

  const teacherName = accessBonus.teacher_name || t('teacher_bonus_default_teacher');
  const message = t('teacher_bonus_banner_msg').replace('{teacher_name}', teacherName);

  return (
    <section
      role="status"
      aria-live="polite"
      data-testid="teacher-bonus-banner"
      className="st-card"
      style={{
        padding: '16px 18px',
        borderRadius: 16,
        border: '1.5px solid var(--success-border)',
        background:
          'linear-gradient(135deg, var(--success-bg) 0%, var(--brand-tint) 100%)',
        display: 'grid',
        gap: 12,
        marginTop: 12,
        marginBottom: 12,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: 12,
          flexWrap: 'wrap',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flex: '1 1 260px', minWidth: 0 }}>
          <span
            style={{
              width: 42,
              height: 42,
              borderRadius: 12,
              display: 'inline-grid',
              placeItems: 'center',
              background: 'var(--success-text)',
              color: '#fff',
              flexShrink: 0,
            }}
            aria-hidden
          >
            <Gift size={20} />
          </span>
          <div style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
              <span
                className="st-pill st-pill--emerald"
                style={{ fontWeight: 800, fontSize: 11.5 }}
              >
                {t('teacher_bonus_badge')}
              </span>
              {accessBonus.group_name && (
                <span
                  className="st-pill st-pill--indigo"
                  style={{ fontWeight: 700, fontSize: 11.5, display: 'inline-flex', alignItems: 'center', gap: 4 }}
                >
                  <Users size={12} aria-hidden />
                  <span>{accessBonus.group_name}</span>
                </span>
              )}
            </div>
            <p
              style={{
                margin: 0,
                fontSize: 14.5,
                lineHeight: 1.45,
                fontWeight: 700,
                color: 'var(--text-primary)',
              }}
            >
              {message}
            </p>
          </div>
        </div>

        {onContinue && (
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald"
            onClick={onContinue}
            disabled={disabled}
            style={{
              minHeight: 44,
              whiteSpace: 'nowrap',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              alignSelf: 'center',
            }}
          >
            <span>{continueLabel || t('teacher_bonus_continue_cta')}</span>
            <ArrowRight size={16} aria-hidden />
          </button>
        )}
      </div>
    </section>
  );
}
