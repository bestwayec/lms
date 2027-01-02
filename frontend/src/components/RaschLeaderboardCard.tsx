import { Award, ShieldCheck, Trophy } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { formatGradeLabel } from '../lib/gradeFormat';
import TeacherReportExportBar from './TeacherReportExportBar';

export interface RaschLeaderboardRow {
  rank: number;
  display_name: string;
  raw_score: number;
  max_score: number;
  score_pct: number;
  essay_score?: number | null;
  essay_status?: string;
  rasch_score?: number;
  t_score_75?: number;
  combined_score?: number;
  rasch_grade?: string;
  grade_label?: string;
  trust_score?: number;
  is_me?: boolean;
}

interface RaschLeaderboardCardProps {
  title?: string;
  teacherName?: string;
  groupName?: string;
  dateDmy?: string;
  hasEssay?: boolean;
  rows: RaschLeaderboardRow[];
  gradeDistribution?: Record<string, number>;
  testId?: number;
  groupId?: number | null;
  sessionId?: number | null;
  canExport?: boolean;
}

const GRADE_TONE: Record<string, { bg: string; fg: string; border: string }> = {
  'A+': { bg: 'rgba(16,185,129,0.16)', fg: '#047857', border: 'rgba(16,185,129,0.45)' },
  A: { bg: 'rgba(34,197,94,0.14)', fg: '#15803d', border: 'rgba(34,197,94,0.4)' },
  'B+': { bg: 'rgba(59,130,246,0.15)', fg: '#1d4ed8', border: 'rgba(59,130,246,0.4)' },
  B: { bg: 'rgba(99,102,241,0.15)', fg: '#4338ca', border: 'rgba(99,102,241,0.4)' },
  'C+': { bg: 'rgba(245,158,11,0.16)', fg: '#b45309', border: 'rgba(245,158,11,0.45)' },
  C: { bg: 'rgba(234,179,8,0.15)', fg: '#a16207', border: 'rgba(234,179,8,0.4)' },
};

function medalForRank(rank: number): string {
  if (rank === 1) return '🥇 #1';
  if (rank === 2) return '🥈 #2';
  if (rank === 3) return '🥉 #3';
  return `#${rank}`;
}

export default function RaschLeaderboardCard({
  title,
  teacherName,
  groupName,
  dateDmy,
  hasEssay = false,
  rows,
  gradeDistribution,
  testId,
  groupId = null,
  sessionId = null,
  canExport = false,
}: RaschLeaderboardCardProps) {
  const { t } = useLang();

  if (!rows || rows.length === 0) return null;

  return (
    <section
      className="st-card"
      data-testid="rasch-live-leaderboard"
      style={{
        padding: 16,
        borderRadius: 16,
        border: '1px solid var(--border-subtle)',
        display: 'grid',
        gap: 14,
      }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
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
            aria-hidden
          >
            <Trophy size={19} />
          </span>
          <div>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>
              {title || t('lb_rasch_title')}
            </h3>
            <p className="muted small" style={{ margin: '2px 0 0' }}>
              {[teacherName, groupName, dateDmy].filter(Boolean).join(' · ')}
            </p>
          </div>
        </div>

        {canExport && testId && (
          <TeacherReportExportBar testId={testId} groupId={groupId} sessionId={sessionId} />
        )}
      </div>

      {gradeDistribution && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {(['A+', 'A', 'B+', 'B', 'C+', 'C'] as const).map((g) => {
            const tone = GRADE_TONE[g];
            return (
              <span
                key={g}
                className="st-pill"
                style={{
                  background: tone.bg,
                  color: tone.fg,
                  border: `1px solid ${tone.border}`,
                  fontWeight: 800,
                }}
              >
                {g}: {gradeDistribution[g] ?? 0}
              </span>
            );
          })}
        </div>
      )}

      <div style={{ overflowX: 'auto' }}>
        <table className="w-full text-xs border-collapse tabular-nums">
          <thead>
            <tr className="border-b border-slate-200 dark:border-slate-800 text-left">
              <th className="py-2 pr-3">{t('lb_col_rank')}</th>
              <th className="py-2 pr-3">{t('lb_col_student')}</th>
              <th className="py-2 pr-3">{t('lb_col_raw_accuracy')}</th>
              {hasEssay && <th className="py-2 pr-3">{t('lb_col_essay')}</th>}
              <th className="py-2 pr-3">{t('lb_col_rasch')}</th>
              <th className="py-2 pr-3">{t('lb_col_grade')}</th>
              <th className="py-2 text-right">{t('lb_col_trust')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const grade = (r.rasch_grade || r.grade_label || '—').trim();
              const tone = GRADE_TONE[grade] || {
                bg: 'var(--bg-elevated)',
                fg: 'var(--text-secondary)',
                border: 'var(--border-subtle)',
              };
              const displayScore =
                r.combined_score ?? r.t_score_75 ?? r.rasch_score ?? 0;
              return (
                <tr
                  key={`${r.rank}-${r.display_name}`}
                  className="border-b border-slate-100 dark:border-slate-800/60"
                  style={r.is_me ? { background: 'var(--brand-tint)' } : undefined}
                >
                  <td className="py-2.5 pr-3 font-black whitespace-nowrap">
                    {medalForRank(r.rank)}
                  </td>
                  <td className="py-2.5 pr-3 font-bold">
                    {r.display_name}
                  </td>
                  <td className="py-2.5 pr-3 whitespace-nowrap">
                    <strong>{r.raw_score}/{r.max_score}</strong> ({r.score_pct}%)
                  </td>
                  {hasEssay && (
                    <td className="py-2.5 pr-3 whitespace-nowrap">
                      {r.essay_score != null ? (
                        <strong>{r.essay_score.toFixed(1)}</strong>
                      ) : r.essay_status === 'pending_regrade' ? (
                        <span className="muted">{t('lb_essay_pending')}</span>
                      ) : (
                        '—'
                      )}
                    </td>
                  )}
                  <td className="py-2.5 pr-3 font-extrabold whitespace-nowrap">
                    {Number(displayScore).toFixed(2)}
                  </td>
                  <td className="py-2.5 pr-3">
                    <span
                      data-testid={`grade-badge-${grade}`}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                        padding: '3px 9px',
                        borderRadius: 999,
                        fontWeight: 900,
                        fontSize: 12,
                        background: tone.bg,
                        color: tone.fg,
                        border: `1px solid ${tone.border}`,
                      }}
                    >
                      <Award size={12} aria-hidden />
                      <span>{formatGradeLabel(grade, t)}</span>
                    </span>
                  </td>
                  <td className="py-2.5 text-right whitespace-nowrap">
                    <span className="inline-flex items-center gap-1 font-bold">
                      <ShieldCheck size={13} aria-hidden />
                      <span>{r.trust_score ?? 100}%</span>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
