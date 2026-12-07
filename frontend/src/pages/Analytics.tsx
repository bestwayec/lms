import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { School, type WeeklyReportRow } from '../lib/api';
import AnalyticsChart from '../components/AnalyticsChart';
import { TrendingUpIcon } from '../components/icons';
import type { AnalyticsData } from '../lib/school';
import { errMessage } from '../lib/school';

const RANGES = [7, 14, 30, 60, 90];

export default function Analytics() {
  const { t } = useLang();
  const [days, setDays] = useState(14);
  const [loaded, setLoaded] = useState<{ days: number; data: AnalyticsData | null; error: string | null } | null>(null);
  const [weeklyReports, setWeeklyReports] = useState<WeeklyReportRow[]>([]);
  const [rebuildingId, setRebuildingId] = useState<number | null>(null);
  const [reportErr, setReportErr] = useState<string | null>(null);
  const data = loaded?.days === days ? loaded.data : null;
  const err = loaded?.days === days ? loaded.error : null;

  useEffect(() => {
    let alive = true;
    School.analytics(days)
      .then((r) => {
        if (alive) setLoaded({ days, data: r as unknown as AnalyticsData, error: null });
      })
      .catch((e: unknown) => {
        if (alive) setLoaded({ days, data: null, error: errMessage(e) });
      });
    return () => {
      alive = false;
    };
  }, [days]);

  useEffect(() => {
    let alive = true;
    School.weeklyReports()
      .then(({ results }) => {
        if (alive) setWeeklyReports(results || []);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const handleRebuildReport = async (reportId: number) => {
    setRebuildingId(reportId);
    setReportErr(null);
    try {
      const fresh = await School.weeklyReportDetail(reportId, true);
      setWeeklyReports((prev) => prev.map((r) => (r.id === reportId ? { ...r, ...fresh } : r)));
    } catch (e) {
      setReportErr(errMessage(e));
    } finally {
      setRebuildingId(null);
    }
  };

  const attempts = data?.totals.attempts ?? 0;
  const passed = data?.totals.passed ?? 0;
  const failed = Math.max(attempts - passed, 0);
  const passRate = attempts > 0 ? Math.round((passed / attempts) * 1000) / 10 : 0;
  const avgOfAvgs =
    data && data.avg_percentage.length > 0
      ? Math.round((data.avg_percentage.reduce((a, b) => a + b, 0) / data.avg_percentage.length) * 10) / 10
      : 0;

  if (!data && !err) return <p className="muted">{t('loading')}</p>;
  return (
    <div className="studio-page" style={{ maxWidth: 1140, margin: '0 auto', padding: '16px' }}>
      <header className="st-card" style={{ padding: '18px 20px', marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <div>
            <span className="st-pill st-pill--indigo" style={{ marginBottom: 6 }}>
              {t('an3_badge', 'Analytics 3.0')}
            </span>
            <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
              <TrendingUpIcon size={24} className="ico" /> {t('analytics')}
            </h1>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Link to="/teacher" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              ← {t('teacher_dashboard')}
            </Link>
            <Link to="/teacher/studio" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
              {t('studio_my_tests')} →
            </Link>
            <Link to="/teacher/english" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
              {t('ten_workspace_title')} →
            </Link>
          </div>
        </div>
      </header>
      {err && <p className="error">{err}</p>}

      {/* Day-range selector — backend clamps days to 1..90. */}
      <div className="st-chip-row" role="group" aria-label={t('analytics')} style={{ marginBottom: 16 }}>
        {RANGES.map((d) => (
          <button
            key={d}
            type="button"
            className={`st-chip${days === d ? ' is-active' : ''}`}
            onClick={() => setDays(d)}
            aria-pressed={days === d}
          >
            {d} {t('an_days_suffix')}
          </button>
        ))}
      </div>

      {data && (
        <>
          <div className="grid">
            <div className="st-card stat">
              <span className="stat-label">{t('an_total_submissions')}</span>
              <span className="stat-value">{attempts}</span>
              <span className="muted small">
                {t('an_last_days_prefix')} {days} {t('an_days_suffix')}
              </span>
            </div>
            <div className="st-card stat">
              <span className="stat-label">{t('passed_lbl')}</span>
              <span className="stat-value">{passed}</span>
              <span className="muted small">
                {t('failed_lbl')}: {failed}
              </span>
            </div>
            <div className="st-card stat">
              <span className="stat-label">{t('pass_rate_title')}</span>
              <span className="stat-value">{passRate}%</span>
            </div>
            <div className="st-card stat">
              <span className="stat-label">{t('average_score')}</span>
              <span className="stat-value">{avgOfAvgs}%</span>
            </div>
          </div>

          {/* Weekly Reports with Stale Status & Auto-Rebuild */}
          {weeklyReports.length > 0 && (
            <section className="st-card" style={{ padding: 16, marginTop: 18 }}>
              <h2 style={{ marginTop: 0 }}>📊 {t('weekly_group_reports_title')}</h2>
              {reportErr && <p className="error">{reportErr}</p>}
              <div style={{ display: 'grid', gap: 10 }}>
                {weeklyReports.map((rep) => (
                  <article key={rep.id} className="st-card" style={{ padding: 12 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                      <strong>{rep.group_name} · {rep.period_label} · v{rep.version}</strong>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        {rep.is_stale && (
                          <>
                            <span className="st-pill st-pill--amber" title={rep.stale_reason || undefined}>
                              {t('td_report_stale', 'Yangilanish talab qiladi')}
                            </span>
                            <button
                              type="button"
                              className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                              disabled={rebuildingId === rep.id}
                              onClick={() => void handleRebuildReport(rep.id)}
                            >
                              <RefreshCw size={13} aria-hidden="true" />{' '}
                              {rebuildingId === rep.id ? t('studio_saving') : t('td_rebuild_report', 'Qayta qurish')}
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    <p className="muted small" style={{ marginTop: 6, marginBottom: 0 }}>{rep.text.replace(/\*/g, '')}</p>
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* Pass / fail split bar */}
          <h2 style={{ marginTop: 20 }}>
            {t('passed_lbl')} / {t('failed_lbl')}
          </h2>
          <div className="st-card">
            {attempts === 0 ? (
              <p className="muted">{t('an_no_data')}</p>
            ) : (
              <div
                style={{ display: 'flex', height: 18, borderRadius: 9, overflow: 'hidden' }}
                role="img"
                aria-label={`${t('passed_lbl')}: ${passed}, ${t('failed_lbl')}: ${failed}`}
              >
                <div style={{ width: `${passRate}%`, background: '#10b981' }} />
                <div style={{ width: `${100 - passRate}%`, background: '#fb7185' }} />
              </div>
            )}
          </div>

          <h2 style={{ marginTop: 20 }}>📊 {t('an_daily_attempts')}</h2>
          <div className="st-card">
            {data.labels.length === 0 ? (
              <p className="muted">{t('an_no_data')}</p>
            ) : (
              <AnalyticsChart
                data={data.labels.map((label, i) => ({
                  date: label,
                  attempts: data.attempts[i] ?? 0,
                  avg: data.avg_percentage[i] ?? 0,
                }))}
                attemptsLabel={t('an_js_attempts')}
                avgLabel={t('an_js_avg_pct')}
              />
            )}
          </div>

          <h2 style={{ marginTop: 20 }}>{t('an_per_day')}</h2>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>{t('date')}</th>
                  <th>{t('th_attempts')}</th>
                  <th>{t('average_score')}</th>
                </tr>
              </thead>
              <tbody>
                {[...data.labels]
                  .map((label, i) => ({ label, i }))
                  .reverse()
                  .map(({ label, i }) => (
                    <tr key={label}>
                      <td>{label}</td>
                      <td>{data.attempts[i] ?? 0}</td>
                      <td>{data.avg_percentage[i] ?? 0}%</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
