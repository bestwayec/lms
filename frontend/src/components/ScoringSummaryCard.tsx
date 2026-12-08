import { useLang } from '../i18n/LangContext';
import {
  resolveScoringPresentation,
  type ResultPresentationInput,
  type ScoringBadgeTone,
} from '../lib/resultPresentation';

const TONE_CLASS: Record<ScoringBadgeTone, string> = {
  neutral: 'st-pill',
  violet: 'st-pill st-pill--violet',
  amber: 'st-pill st-pill--amber',
  indigo: 'st-pill st-pill--indigo',
  gold: 'st-pill st-pill--gold',
};

interface Props {
  data: ResultPresentationInput;
  compact?: boolean;
}

/**
 * Unified Stitch 2.0 Result Header / Card Summary:
 * - English (`is_english=true`): dedicated English Skill Card (band_score, cefr_level, section_scores)
 *   with ZERO Rasch terminology, scales, or badges.
 * - Non-English: exact canonical badge across all 5 `scoring_state` values, raw score,
 *   Rasch scaled score, ability theta & SE when present, honest non-official disclaimer,
 *   and pending grading alert.
 */
export default function ScoringSummaryCard({ data, compact = false }: Props) {
  const { t } = useLang();
  const pres = resolveScoringPresentation(data);

  if (pres.isEnglish && pres.english) {
    const en = pres.english;
    return (
      <section
        className="st-card"
        style={{
          display: 'grid',
          gap: compact ? 10 : 14,
          borderTop: '3px solid var(--st-indigo-bright)',
        }}
        aria-label={t('en_card_badge')}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <span className="st-pill st-pill--indigo">{t('en_card_badge')}</span>
          {pres.isPendingGrading && (
            <span className="st-pill st-pill--amber">{t('rash_pending_grading_badge')}</span>
          )}
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
            gap: 10,
          }}
        >
          {en.bandScore && (
            <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
              <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
                {t('en_card_band_label')}
              </span>
              <strong className="st-font-mono" style={{ fontSize: compact ? 18 : 22, color: 'var(--st-indigo)' }}>
                {en.bandScore}
              </strong>
            </div>
          )}
          {en.cefrLevel && (
            <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
              <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
                {t('en_card_cefr_label')}
              </span>
              <strong className="st-font-mono" style={{ fontSize: compact ? 18 : 22, color: 'var(--st-text-primary)' }}>
                {en.cefrLevel}
              </strong>
            </div>
          )}
          {pres.percentage !== null && (
            <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
              <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
                {t('rash_metric_raw')}
              </span>
              <strong className="st-font-mono" style={{ fontSize: compact ? 16 : 20, color: 'var(--st-text-primary)' }}>
                {pres.rawScore ?? 0}/{pres.rawMaxScore ?? 0} ({Math.round(pres.percentage)}%)
              </strong>
            </div>
          )}
        </div>

        {en.sections.length > 0 && (
          <div>
            <p style={{ margin: '0 0 8px', fontSize: 12, fontWeight: 800, color: 'var(--st-text-secondary)' }}>
              {t('en_card_sections_title')}
            </p>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(125px, 1fr))',
                gap: 8,
              }}
            >
              {en.sections.map((sec) => (
                <div
                  key={sec.key}
                  style={{
                    padding: '8px 11px',
                    borderRadius: 12,
                    background: 'var(--st-indigo-soft)',
                    border: '1px solid var(--st-indigo-border)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                  }}
                >
                  <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--st-text-primary)' }}>{sec.label}</span>
                  <strong className="st-font-mono" style={{ fontSize: 13.5, color: 'var(--st-indigo)' }}>
                    {sec.scoreText}
                    {sec.subText ? ` (${sec.subText})` : ''}
                  </strong>
                </div>
              ))}
            </div>
          </div>
        )}

        {!compact && (
          <p style={{ margin: 0, fontSize: 12.5, color: 'var(--st-text-muted)' }}>
            {t('en_card_estimate_note')}
          </p>
        )}
      </section>
    );
  }

  const rasch = pres.rasch;
  if (!rasch) return null;

  return (
    <section
      className="st-card"
      style={{
        display: 'grid',
        gap: compact ? 10 : 14,
        borderTop: `3px solid ${rasch.isOfficialEquivalent ? 'var(--st-gold-bright)' : 'var(--st-emerald)'}`,
      }}
      aria-label={t(rasch.badgeKey)}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <span className={TONE_CLASS[rasch.tone]}>{t(rasch.badgeKey)}</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {rasch.level && (
            <span className="st-pill st-pill--gold">
              {rasch.level}
            </span>
          )}
          {pres.isPendingGrading && (
            <span className="st-pill st-pill--amber">{t('rash_pending_grading_badge')}</span>
          )}
        </div>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
          gap: 10,
        }}
      >
        {pres.rawMaxScore !== null && (
          <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
              {t('rash_metric_raw')}
            </span>
            <strong className="st-font-mono" style={{ fontSize: compact ? 16 : 20, color: 'var(--st-text-primary)' }}>
              {pres.rawScore ?? 0}/{pres.rawMaxScore}
              {pres.percentage !== null ? ` (${Math.round(pres.percentage)}%)` : ''}
            </strong>
          </div>
        )}

        {rasch.scaledScore !== null && (
          <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
              {t('rash_metric_scaled')}
            </span>
            <strong className="st-font-mono" style={{ fontSize: compact ? 16 : 20, color: 'var(--st-emerald)' }}>
              {rasch.scaledScore.toFixed(1)}
              {rasch.maxScaledScore ? ` / ${rasch.maxScaledScore}` : ''}
            </strong>
          </div>
        )}

        {rasch.theta !== null && (
          <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
              {t('rash_metric_theta')}
            </span>
            <strong className="st-font-mono" style={{ fontSize: compact ? 16 : 20, color: 'var(--st-text-primary)' }}>
              {rasch.theta >= 0 ? `+${rasch.theta.toFixed(2)}` : rasch.theta.toFixed(2)}
            </strong>
          </div>
        )}

        {rasch.personSe !== null && (
          <div style={{ padding: 12, borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase' }}>
              {t('rash_metric_se')}
            </span>
            <strong className="st-font-mono" style={{ fontSize: compact ? 16 : 20, color: 'var(--st-text-primary)' }}>
              ±{rasch.personSe.toFixed(2)}
            </strong>
          </div>
        )}
      </div>

      {!compact && pres.isPendingGrading && (
        <p style={{ margin: 0, fontSize: 12.5, fontWeight: 600, color: 'var(--st-streak)' }}>
          {t('rash_pending_grading_desc')}
        </p>
      )}

      <p
        style={{
          margin: 0,
          fontSize: 12,
          fontWeight: 600,
          color: rasch.isOfficialEquivalent ? 'var(--st-emerald)' : 'var(--st-text-muted)',
        }}
      >
        {t(rasch.disclaimerKey)}
      </p>
    </section>
  );
}
