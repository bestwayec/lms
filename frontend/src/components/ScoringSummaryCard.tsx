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
 * Computes easy / medium / hard & wrong / blank breakdown for quick analysis on RASH results.
 */
function summarizeQuestionBreakdown(data: ResultPresentationInput) {
  const details = Array.isArray(data.question_details) ? data.question_details : [];
  let easyCorrect = 0;
  let easyTotal = 0;
  let medCorrect = 0;
  let medTotal = 0;
  let hardCorrect = 0;
  let hardTotal = 0;
  let missedCount = 0;

  for (const q of details) {
    const ok = q.is_correct === true || q.status === 'correct';
    if (q.is_correct === false || q.status === 'wrong' || q.status === 'blank' || q.status === 'partial') {
      missedCount += 1;
    }
    const lvl = (q.difficulty_level || '').toLowerCase();
    if (lvl === 'easy') {
      easyTotal += 1;
      if (ok) easyCorrect += 1;
    } else if (lvl === 'medium') {
      medTotal += 1;
      if (ok) medCorrect += 1;
    } else if (lvl === 'hard') {
      hardTotal += 1;
      if (ok) hardCorrect += 1;
    }
  }

  const hasLevels = easyTotal + medTotal + hardTotal > 0;
  const fallbackMissed =
    details.length > 0
      ? missedCount
      : (Number(data.wrong_answers ?? 0) || 0) + (Number(data.unanswered ?? 0) || 0);

  return {
    hasLevels,
    easyCorrect,
    easyTotal,
    medCorrect,
    medTotal,
    hardCorrect,
    hardTotal,
    missedCount: fallbackMissed,
  };
}

function RaschHighlightBlock({
  data,
  pres,
  compact,
  t,
}: {
  data: ResultPresentationInput;
  pres: ReturnType<typeof resolveScoringPresentation>;
  compact: boolean;
  t: (k: string, fb?: string) => string;
}) {
  const rasch = pres.rasch;
  if (!rasch) return null;
  const breakdown = summarizeQuestionBreakdown(data);
  const accuracyPct =
    pres.percentage !== null
      ? Math.round(pres.percentage)
      : pres.rawMaxScore && pres.rawMaxScore > 0 && pres.rawScore !== null
        ? Math.round((pres.rawScore / pres.rawMaxScore) * 100)
        : null;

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
            <span
              className={`st-pill ${rasch.level === 'NC' ? 'st-pill--danger' : 'st-pill--gold'}`}
              style={{ fontSize: compact ? 12 : 14, fontWeight: 800 }}
            >
              RASH: {rasch.level}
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
          gridTemplateColumns: 'repeat(auto-fit, minmax(125px, 1fr))',
          gap: 10,
        }}
      >
        {rasch.level && (
          <div
            style={{
              padding: '14px 16px',
              borderRadius: 14,
              background: rasch.level === 'NC' ? 'var(--st-danger-soft, rgba(239, 68, 68, 0.1))' : 'var(--st-emerald-soft)',
              border: `1px solid ${rasch.level === 'NC' ? 'var(--st-danger-border, rgba(239, 68, 68, 0.35))' : 'var(--st-emerald-border)'}`,
            }}
          >
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              RASH Daraja
            </span>
            <strong
              className="st-font-mono tabular-nums"
              style={{
                fontSize: compact ? 22 : 28,
                lineHeight: 1.15,
                color: rasch.level === 'NC' ? 'var(--st-danger)' : 'var(--st-emerald-text)',
              }}
            >
              {rasch.level}
            </strong>
          </div>
        )}

        {rasch.scaledScore !== null && (
          <div style={{ padding: '14px 16px', borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              {t('rash_metric_scaled')}
            </span>
            <strong className="st-font-mono tabular-nums" style={{ fontSize: compact ? 18 : 22, lineHeight: 1.2, color: 'var(--st-emerald-text)' }}>
              {rasch.scaledScore.toFixed(1)}
              {rasch.maxScaledScore ? ` / ${rasch.maxScaledScore}` : ''}
            </strong>
            {!compact && (
              <span style={{ display: 'block', marginTop: 2, fontSize: 10.5, fontWeight: 600, color: 'var(--st-text-muted)' }}>
                T = 50 + 10·Z
              </span>
            )}
          </div>
        )}

        {(pres.rawMaxScore !== null || accuracyPct !== null) && (
          <div style={{ padding: '14px 16px', borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              To‘g‘ri javoblar
            </span>
            <strong className="st-font-mono tabular-nums" style={{ fontSize: compact ? 16 : 20, lineHeight: 1.2, color: 'var(--st-text-primary)' }}>
              {data.correct_answers !== undefined && data.total_questions !== undefined
                ? `${data.correct_answers}/${data.total_questions}`
                : `${pres.rawScore ?? 0}/${pres.rawMaxScore ?? 0}`}
              {accuracyPct !== null ? ` (${accuracyPct}%)` : ''}
            </strong>
          </div>
        )}

        {rasch.theta !== null && (
          <div style={{ padding: '14px 16px', borderRadius: 14, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)' }}>
            <span style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              {t('rash_metric_theta')}
            </span>
            <strong className="st-font-mono tabular-nums" style={{ fontSize: compact ? 16 : 20, lineHeight: 1.2, color: 'var(--st-text-primary)' }}>
              {rasch.theta >= 0 ? `+${rasch.theta.toFixed(2)}` : rasch.theta.toFixed(2)}
            </strong>
          </div>
        )}
      </div>

      {accuracyPct !== null && (
        <div style={{ display: 'grid', gap: 5 }} aria-label={`${accuracyPct}%`}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12 }}>
            <span style={{ color: 'var(--st-text-muted)', fontWeight: 600 }}>Aniqlik</span>
            <strong className="st-font-mono tabular-nums" style={{ color: 'var(--st-text-primary)' }}>
              {Math.max(0, Math.min(100, accuracyPct))}%
            </strong>
          </div>
          <div style={{ height: 7, borderRadius: 999, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)', overflow: 'hidden' }}>
            <div
              style={{
                width: `${Math.max(0, Math.min(100, accuracyPct))}%`,
                height: '100%',
                borderRadius: 999,
                background: accuracyPct >= 75 ? 'var(--st-emerald)' : accuracyPct >= 50 ? 'var(--st-streak)' : 'var(--st-danger)',
                transition: 'width 260ms var(--ease-ui)',
              }}
            />
          </div>
        </div>
      )}

      {!compact && rasch.whyGrade && (
        <div
          style={{
            padding: '12px 14px',
            borderRadius: 12,
            background: 'var(--st-bg-elevated)',
            border: '1px solid var(--st-border-subtle)',
            display: 'grid',
            gap: 6,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
            <strong style={{ fontSize: 13.5, color: 'var(--st-text-primary)' }}>
              🎯 {rasch.whyGrade.title}
            </strong>
            <span className="st-font-mono" style={{ fontSize: 11, fontWeight: 700, color: 'var(--st-text-muted)' }}>
              {rasch.whyGrade.formula}
            </span>
          </div>
          <p style={{ margin: 0, fontSize: 13, lineHeight: 1.55, color: 'var(--st-text-secondary)' }}>
            {rasch.whyGrade.summary}
          </p>
          {rasch.whyGrade.nextGradeHint && (
            <p style={{ margin: 0, fontSize: 12.5, fontWeight: 700, color: 'var(--st-emerald-text)' }}>
              {rasch.whyGrade.nextGradeHint}
            </p>
          )}
          <div className="st-font-mono" style={{ fontSize: 11, color: 'var(--st-text-muted)', paddingTop: 4, borderTop: '1px solid var(--st-border-subtle)' }}>
            {rasch.whyGrade.thresholds}
          </div>
        </div>
      )}

      {!compact && (breakdown.hasLevels || breakdown.missedCount > 0) && (
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 8,
            alignItems: 'center',
            paddingTop: 6,
            borderTop: '1px solid var(--st-border-subtle)',
            fontSize: 12.5,
          }}
        >
          {breakdown.easyTotal > 0 && (
            <span className="st-pill st-pill--emerald">
              Oson: {breakdown.easyCorrect}/{breakdown.easyTotal}
            </span>
          )}
          {breakdown.medTotal > 0 && (
            <span className="st-pill st-pill--amber">
              O‘rta: {breakdown.medCorrect}/{breakdown.medTotal}
            </span>
          )}
          {breakdown.hardTotal > 0 && (
            <span className="st-pill st-pill--danger">
              Qiyin: {breakdown.hardCorrect}/{breakdown.hardTotal}
            </span>
          )}
          <span className="st-pill">
            Xato / bo‘sh: {breakdown.missedCount} ta
          </span>
        </div>
      )}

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

/**
 * Unified Stitch 2.0 Result Header / Card Summary:
 * - English (`is_english=true`): dedicated English Skill Card (band_score, cefr_level, section_scores)
 *   with ZERO Rasch terminology, scales, or badges unless `enable_rash === true`.
 * - Non-English or `enable_rash === true`: exact canonical badge, RASH grade (A+..C), scaled score,
 *   accuracy %, and easy/medium/hard + missed breakdown.
 */
export default function ScoringSummaryCard({ data, compact = false }: Props) {
  const { t } = useLang();
  const pres = resolveScoringPresentation(data);

  if (pres.isEnglish && pres.english) {
    const en = pres.english;
    return (
      <div style={{ display: 'grid', gap: 14 }}>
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

        {data.enable_rash === true && pres.rasch && (
          <RaschHighlightBlock data={data} pres={pres} compact={compact} t={t} />
        )}
      </div>
    );
  }

  return <RaschHighlightBlock data={data} pres={pres} compact={compact} t={t} />;
}
