import { Link } from 'react-router-dom';
import { Activity, AlertTriangle, ArrowRightLeft, BookOpenCheck, Clock, Sparkles } from 'lucide-react';
import { useLang } from '../i18n/LangContext';

export interface CognitiveDiagnosticsData {
  answered_with_timing: number;
  avg_time_ms: number;
  avg_time_seconds: number;
  total_tracked_ms: number;
  slowest_questions: {
    question_id: number;
    question_number: number;
    text_preview: string;
    time_spent_ms: number;
    time_spent_seconds: number;
    change_count: number;
    is_correct: boolean | null;
  }[];
  right_to_wrong_count: number;
  wrong_to_right_count: number;
  total_answer_changes: number;
  coaching_hint_key: string;
}

export interface BmbCombinedBreakdownData {
  has_linked_essay: boolean;
  linked_essay_topic_id: number | null;
  linked_essay_title: string;
  objective_score: number;
  writing_score: number;
  combined_score: number;
  grading_status: string;
}

interface CognitiveDiagnosticsCardProps {
  diagnostics?: CognitiveDiagnosticsData | null;
  bmbCombined?: BmbCombinedBreakdownData | null;
}

function formatSecondsCompact(sec: number, secUnit: string, minUnit: string): string {
  const rounded = Math.max(0, Math.round(sec));
  if (rounded < 60) return `${rounded} ${secUnit}`;
  const mins = Math.floor(rounded / 60);
  const rem = rounded % 60;
  return rem > 0 ? `${mins} ${minUnit} ${rem} ${secUnit}` : `${mins} ${minUnit}`;
}

export default function CognitiveDiagnosticsCard({
  diagnostics,
  bmbCombined,
}: CognitiveDiagnosticsCardProps) {
  const { t } = useLang();

  const hasTiming = Boolean(
    diagnostics &&
      (diagnostics.answered_with_timing > 0 ||
        diagnostics.total_answer_changes > 0 ||
        diagnostics.right_to_wrong_count > 0 ||
        diagnostics.wrong_to_right_count > 0),
  );

  if (!hasTiming && !bmbCombined) return null;

  const secUnit = t('cog_unit_sec');
  const minUnit = t('cog_unit_min');

  return (
    <section
      className="st-card"
      aria-labelledby="cognitive-diag-title"
      style={{ padding: 18, display: 'grid', gap: 14 }}
    >
      {hasTiming && diagnostics && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span
                style={{
                  width: 38,
                  height: 38,
                  borderRadius: 12,
                  display: 'inline-grid',
                  placeItems: 'center',
                  background: 'var(--brand-tint)',
                  color: 'var(--brand-primary)',
                  flexShrink: 0,
                }}
              >
                <Activity size={19} aria-hidden />
              </span>
              <div>
                <h3 id="cognitive-diag-title" style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>
                  {t('cog_title')}
                </h3>
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  {t('cog_subtitle')}
                </p>
              </div>
            </div>
            <Link
              to="/tests?tab=errors"
              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              style={{ minHeight: 44, textDecoration: 'none' }}
            >
              <BookOpenCheck size={15} aria-hidden />
              <span>{t('errnb_open_cta')}</span>
            </Link>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: 10,
            }}
          >
            <div
              style={{
                padding: 12,
                borderRadius: 12,
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Clock size={14} aria-hidden />
                {t('cog_avg_time')}
              </span>
              <strong style={{ display: 'block', marginTop: 4, fontSize: 18 }}>
                {formatSecondsCompact(diagnostics.avg_time_seconds, secUnit, minUnit)}
              </strong>
            </div>

            <div
              style={{
                padding: 12,
                borderRadius: 12,
                background: diagnostics.right_to_wrong_count > 0 ? 'var(--danger-bg)' : 'var(--bg-elevated)',
                border: `1px solid ${diagnostics.right_to_wrong_count > 0 ? 'var(--danger-border)' : 'var(--border-subtle)'}`,
              }}
            >
              <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <AlertTriangle size={14} aria-hidden />
                {t('cog_right_to_wrong')}
              </span>
              <strong
                style={{
                  display: 'block',
                  marginTop: 4,
                  fontSize: 18,
                  color: diagnostics.right_to_wrong_count > 0 ? 'var(--danger-text)' : 'var(--text-primary)',
                }}
              >
                {diagnostics.right_to_wrong_count}
              </strong>
            </div>

            <div
              style={{
                padding: 12,
                borderRadius: 12,
                background: diagnostics.wrong_to_right_count > 0 ? 'var(--success-bg)' : 'var(--bg-elevated)',
                border: `1px solid ${diagnostics.wrong_to_right_count > 0 ? 'var(--success-border)' : 'var(--border-subtle)'}`,
              }}
            >
              <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <ArrowRightLeft size={14} aria-hidden />
                {t('cog_wrong_to_right')}
              </span>
              <strong
                style={{
                  display: 'block',
                  marginTop: 4,
                  fontSize: 18,
                  color: diagnostics.wrong_to_right_count > 0 ? 'var(--success-text)' : 'var(--text-primary)',
                }}
              >
                {diagnostics.wrong_to_right_count}
              </strong>
            </div>
          </div>

          <div
            role="note"
            style={{
              padding: '10px 14px',
              borderRadius: 12,
              background: 'var(--brand-tint)',
              border: '1px solid var(--info-border)',
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
              fontSize: 13.5,
            }}
          >
            <Sparkles size={16} aria-hidden style={{ marginTop: 2, flexShrink: 0, color: 'var(--brand-primary)' }} />
            <span>{t(diagnostics.coaching_hint_key || 'cog_hint_balanced')}</span>
          </div>

          {diagnostics.slowest_questions.length > 0 && (
            <div style={{ display: 'grid', gap: 8 }}>
              <strong style={{ fontSize: 13.5 }}>{t('cog_slowest_title')}</strong>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
                {diagnostics.slowest_questions.map((sq) => (
                  <li
                    key={sq.question_id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 10,
                      flexWrap: 'wrap',
                      padding: '10px 12px',
                      borderRadius: 10,
                      background: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                    }}
                  >
                    <div style={{ minWidth: 0, flex: '1 1 200px' }}>
                      <strong style={{ marginRight: 6 }}>#{sq.question_number}</strong>
                      <span className="muted small">{sq.text_preview}</span>
                    </div>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                      <span className="st-pill st-pill--neutral">
                        {formatSecondsCompact(sq.time_spent_seconds, secUnit, minUnit)}
                      </span>
                      <span className={`st-pill ${sq.is_correct ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                        {sq.is_correct ? t('cog_status_correct') : t('cog_status_wrong')}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      {bmbCombined && (
        <div
          style={{
            padding: 14,
            borderRadius: 14,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-strong)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <strong style={{ fontSize: 15 }}>{t('bmb_combined_title')}</strong>
            {bmbCombined.linked_essay_topic_id && (
              <Link
                to={`/essays/write/${bmbCombined.linked_essay_topic_id}`}
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                style={{ minHeight: 44, textDecoration: 'none' }}
              >
                {t('bmb_continue_essay_cta')}
              </Link>
            )}
          </div>
          {bmbCombined.linked_essay_title && (
            <p className="muted small" style={{ margin: 0 }}>
              {bmbCombined.linked_essay_title}
            </p>
          )}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            <span className="st-pill st-pill--neutral">
              {t('bmb_objective_part')}: <strong>{bmbCombined.objective_score}</strong>
            </span>
            <span className="st-pill st-pill--neutral">
              {t('bmb_essay_part')}: <strong>{bmbCombined.writing_score}</strong>
            </span>
            <span className="st-pill st-pill--emerald">
              {t('bmb_total_part')}: <strong>{bmbCombined.combined_score}</strong>
            </span>
          </div>
        </div>
      )}
    </section>
  );
}
