import React from 'react';
import { ShieldAlert, ShieldCheck } from 'lucide-react';
import { useLang } from '../i18n/LangContext';

export interface IntegrityBadgeData {
  integrity_score?: number | null;
  trust_level?: 'high' | 'medium' | 'low' | string | null;
  tab_switch_count?: number | null;
  copy_attempt_count?: number | null;
  auto_submitted_for_integrity?: boolean | null;
}

export function resolveTrustTone(score: number): 'high' | 'medium' | 'low' {
  if (score >= 85) return 'high';
  if (score >= 60) return 'medium';
  return 'low';
}

const IntegrityTrustBadge = React.memo(function IntegrityTrustBadge({
  data,
  compact = false,
}: {
  data?: IntegrityBadgeData | null;
  compact?: boolean;
}) {
  const { t } = useLang();
  if (!data || data.integrity_score === undefined || data.integrity_score === null) {
    return null;
  }

  const score = Math.max(0, Math.min(100, Math.round(Number(data.integrity_score))));
  const tone = resolveTrustTone(score);
  const tabSwitches = Number(data.tab_switch_count ?? 0);
  const copyAttempts = Number(data.copy_attempt_count ?? 0);
  const autoSub = Boolean(data.auto_submitted_for_integrity);

  const colors =
    tone === 'high'
      ? { bg: 'rgba(16, 185, 129, 0.12)', border: 'rgba(16, 185, 129, 0.36)', text: '#059669' }
      : tone === 'medium'
        ? { bg: 'rgba(245, 158, 11, 0.14)', border: 'rgba(245, 158, 11, 0.38)', text: '#D97706' }
        : { bg: 'rgba(239, 68, 68, 0.14)', border: 'rgba(239, 68, 68, 0.42)', text: '#DC2626' };

  const Icon = tone === 'high' ? ShieldCheck : ShieldAlert;
  const toneLabel =
    tone === 'high'
      ? t('integrity_trust_high')
      : tone === 'medium'
        ? t('integrity_trust_medium')
        : t('integrity_trust_low');

  return (
    <div
      data-testid="integrity-trust-badge"
      data-trust-level={tone}
      style={{
        display: 'inline-flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: compact ? 6 : 10,
        padding: compact ? '4px 10px' : '10px 14px',
        borderRadius: compact ? 999 : 12,
        background: colors.bg,
        border: `1px solid ${colors.border}`,
        color: colors.text,
        fontSize: compact ? 12 : 13,
        fontWeight: 700,
      }}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
        <Icon size={compact ? 14 : 16} aria-hidden="true" />
        <span>{t('integrity_trust_score').replace('{score}', String(score))}</span>
      </span>
      {!compact && <span style={{ opacity: 0.85, fontWeight: 600 }}>· {toneLabel}</span>}
      {(tabSwitches > 0 || !compact) && (
        <span style={{ fontSize: 12, fontWeight: 600, opacity: 0.9 }}>
          {t('integrity_tab_switches').replace('{n}', String(tabSwitches))}
        </span>
      )}
      {copyAttempts > 0 && (
        <span style={{ fontSize: 12, fontWeight: 600, opacity: 0.9 }}>
          {t('integrity_copy_attempts').replace('{n}', String(copyAttempts))}
        </span>
      )}
      {autoSub && (
        <span
          style={{
            fontSize: 11,
            fontWeight: 800,
            padding: '2px 7px',
            borderRadius: 999,
            background: 'rgba(239, 68, 68, 0.2)',
            color: '#DC2626',
          }}
        >
          {t('integrity_auto_submitted_badge')}
        </span>
      )}
    </div>
  );
});

export default IntegrityTrustBadge;
