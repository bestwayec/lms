import { useEffect } from 'react';
import { useLang } from '../i18n/LangContext';
import { XIcon } from './icons';

interface PassingScoresModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function PassingScoresModal({ isOpen, onClose }: PassingScoresModalProps) {
  const { t } = useLang();

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="passing-scores-title"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'var(--modal-backdrop)',
        backdropFilter: 'blur(8px)',
        padding: 16,
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: 'var(--modal-bg)',
          color: 'var(--text-primary)',
          border: '1px solid var(--border-subtle)',
          maxWidth: 580,
          width: '100%',
          borderRadius: 24,
          padding: '28px 24px',
          boxShadow: 'var(--card-shadow)',
          position: 'relative',
          maxHeight: '90vh',
          overflowY: 'auto',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 26 }} aria-hidden="true">📊</span>
            <div>
              <h2 id="passing-scores-title" style={{ margin: 0, fontSize: 18, fontWeight: 900, color: 'var(--text-primary)' }}>
                {t('ps_title')}
              </h2>
              <p style={{ margin: '2px 0 0', fontSize: 12, color: 'var(--text-muted)', fontWeight: 600 }}>
                {t('ps_subtitle')}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('close')}
            style={{
              width: 34,
              height: 34,
              borderRadius: 10,
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-subtle)',
              color: 'var(--text-muted)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              cursor: 'pointer',
            }}
          >
            <XIcon size={18} />
          </button>
        </div>

        {/* 1. BMB Milliy Sertifikat Table */}
        <div style={{ marginBottom: 20 }}>
          <h3 style={{ fontSize: 14, fontWeight: 800, color: 'var(--warning-text)', marginBottom: 10, display: 'flex', alignItems: 'center', gap: 6 }}>
            <span aria-hidden="true">📖</span> {t('ps_bmb_heading')}
          </h3>
          <div style={{ borderRadius: 14, border: '1px solid var(--border-subtle)', overflow: 'hidden' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, textAlign: 'left', color: 'var(--text-primary)' }}>
              <thead>
                <tr style={{ background: 'var(--bg-elevated)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_grade')}</th>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_pct')}</th>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_benefit')}</th>
                </tr>
              </thead>
              <tbody>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 900, color: 'var(--success-text)' }}>A+</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>86% – 100%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--success-text)', fontWeight: 700 }}>{t('ps_benefit_aplus')}</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 900, color: 'var(--success-text)' }}>A</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>75% – 85%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--success-text)', fontWeight: 700 }}>{t('ps_benefit_a')}</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 800, color: 'var(--info-text)' }}>B+</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>68% – 74%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--info-text)' }}>{t('ps_benefit_diff')}</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 800, color: 'var(--info-text)' }}>B</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>60% – 67%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--info-text)' }}>{t('ps_benefit_diff')}</td>
                </tr>
                <tr>
                  <td style={{ padding: '8px 12px', fontWeight: 700, color: 'var(--warning-text)' }}>C+ / C</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>46% – 59%</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-muted)' }}>{t('ps_benefit_limited')}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        {/* 2. Pedagoglar Attestatsiyasi 2026 */}
        <div style={{ marginBottom: 20 }}>
          <h3 style={{ fontSize: 14, fontWeight: 800, color: 'var(--brand-primary)', marginBottom: 10, display: 'flex', alignItems: 'center', gap: 6 }}>
            <span aria-hidden="true">🎓</span> {t('ps_att_heading')}
          </h3>
          <div style={{ borderRadius: 14, border: '1px solid var(--border-subtle)', overflow: 'hidden' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, textAlign: 'left', color: 'var(--text-primary)' }}>
              <thead>
                <tr style={{ background: 'var(--bg-elevated)', borderBottom: '1px solid var(--border-subtle)' }}>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_tier')}</th>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_min_score')}</th>
                  <th style={{ padding: '8px 12px', fontWeight: 800 }}>{t('ps_col_bonus')}</th>
                </tr>
              </thead>
              <tbody>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 800, color: 'var(--brand-primary)' }}>{t('ps_tier_highest')}</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>{t('ps_score_80')}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--success-text)', fontWeight: 800 }}>{t('ps_bonus_70')}</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 800, color: 'var(--brand-primary)' }}>{t('ps_tier_first')}</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>{t('ps_score_70')}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--success-text)', fontWeight: 700 }}>{t('ps_bonus_50')}</td>
                </tr>
                <tr>
                  <td style={{ padding: '8px 12px', fontWeight: 800, color: 'var(--brand-primary)' }}>{t('ps_tier_second')}</td>
                  <td style={{ padding: '8px 12px', fontWeight: 700 }}>{t('ps_score_60')}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--text-muted)' }}>{t('ps_bonus_confirm')}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          style={{
            width: '100%',
            padding: '11px 16px',
            borderRadius: 14,
            background: 'var(--brand-primary)',
            color: 'var(--brand-primary-text)',
            fontWeight: 800,
            fontSize: 14,
            border: 'none',
            cursor: 'pointer',
          }}
        >
          {t('close')}
        </button>
      </div>
    </div>
  );
}
