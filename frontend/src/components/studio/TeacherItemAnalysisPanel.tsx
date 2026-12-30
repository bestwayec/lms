import { useEffect, useState } from 'react';
import { AlertTriangle, BarChart3, Clock } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { TeacherItemAnalysisApi, type TeacherItemAnalysisResponse } from '../../lib/api';

interface TeacherItemAnalysisPanelProps {
  testId: number | string;
}

export default function TeacherItemAnalysisPanel({ testId }: TeacherItemAnalysisPanelProps) {
  const { t } = useLang();
  const [data, setData] = useState<TeacherItemAnalysisResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    TeacherItemAnalysisApi.get(testId)
      .then((res) => {
        if (!alive) return;
        setData(res);
        setError(null);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err instanceof Error ? err.message : t('err_retry_js'));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [testId, t]);

  return (
    <section
      className="st-card"
      aria-labelledby="teacher-item-analysis-h"
      style={{ padding: 18, marginTop: 16, display: 'grid', gap: 14 }}
    >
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
            <BarChart3 size={18} aria-hidden />
          </span>
          <div>
            <h2 id="teacher-item-analysis-h" style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
              {t('ia_title')}
            </h2>
            <p className="muted small" style={{ margin: '2px 0 0' }}>
              {t('ia_subtitle')}
            </p>
          </div>
        </div>
        {data && (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <span className="st-pill st-pill--neutral">
              {t('ia_attempts_badge').replace('{n}', String(data.total_attempts))}
            </span>
            {data.flagged_count > 0 && (
              <span className="st-pill st-pill--amber">
                <AlertTriangle size={13} aria-hidden /> {t('ia_flagged_badge').replace('{n}', String(data.flagged_count))}
              </span>
            )}
          </div>
        )}
      </div>

      {loading && <p className="muted small">{t('loading')}</p>}
      {error && (
        <div className="studio-alert is-bad" role="alert">
          {error}
        </div>
      )}

      {!loading && data && data.items.length === 0 && (
        <p className="muted small">{t('ia_empty')}</p>
      )}

      {!loading && data && data.items.length > 0 && (
        <div style={{ display: 'grid', gap: 10 }}>
          {data.items.map((item) => (
            <article
              key={item.question_id}
              style={{
                padding: 14,
                borderRadius: 12,
                background: 'var(--bg-elevated)',
                border: `1px solid ${item.flagged_low_accuracy ? 'var(--danger-border)' : 'var(--border-subtle)'}`,
                display: 'grid',
                gap: 10,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ minWidth: 0, flex: '1 1 240px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
                    <strong style={{ fontSize: 14 }}>#{item.question_number}</strong>
                    <span className={`st-pill ${item.flagged_low_accuracy ? 'st-pill--amber' : 'st-pill--emerald'}`}>
                      {t('ia_accuracy_label')}: {item.accuracy_rate}% (p={item.p_value.toFixed(2)})
                    </span>
                    <span className="st-pill st-pill--neutral">
                      <Clock size={12} aria-hidden /> {item.avg_time_seconds} {t('cog_unit_sec')}
                    </span>
                    <span className="muted small">
                      {item.correct_count}/{item.attempt_count}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: 13.5, wordBreak: 'break-word' }}>
                    {item.text.slice(0, 180)}
                  </p>
                </div>

                {item.flagged_low_accuracy && (
                  <span
                    role="status"
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 5,
                      padding: '4px 10px',
                      borderRadius: 999,
                      fontSize: 12,
                      fontWeight: 700,
                      background: 'var(--danger-bg)',
                      color: 'var(--danger-text)',
                      border: '1px solid var(--danger-border)',
                    }}
                  >
                    <AlertTriangle size={13} aria-hidden />
                    {item.potentially_miskeyed ? t('ia_flag_miskeyed') : t('ia_flag_low_acc')}
                  </span>
                )}
              </div>

              {item.distractor_distribution.length > 0 && (
                <div style={{ display: 'grid', gap: 6 }}>
                  {item.distractor_distribution.map((d) => (
                    <div
                      key={d.choice_id}
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'minmax(0, 1fr) auto',
                        gap: 8,
                        alignItems: 'center',
                        fontSize: 12.5,
                      }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 3 }}>
                          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            <strong>{d.label}.</strong> {d.text}
                          </span>
                          <span className="muted" style={{ flexShrink: 0 }}>
                            {d.count} ({d.percentage}%)
                          </span>
                        </div>
                        <div
                          style={{
                            height: 6,
                            borderRadius: 999,
                            background: 'var(--bg-surface)',
                            overflow: 'hidden',
                            border: '1px solid var(--border-subtle)',
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.min(100, Math.max(0, d.percentage))}%`,
                              height: '100%',
                              background: d.is_correct ? 'var(--success-text)' : 'var(--brand-primary)',
                            }}
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
