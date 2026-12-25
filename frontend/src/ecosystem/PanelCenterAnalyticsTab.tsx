import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Building2, Download, Radio, TrendingUp } from 'lucide-react';
import { api, getTokens } from '../lib/api';
import { useLang } from '../i18n/LangContext';

interface CenterAnalyticsDTO {
  scope: string;
  center_id: number | null;
  completed_exams: number;
  avg_t_score_75: number | null;
  delta_t_score: number | null;
  active_live_sessions: number;
  grade_distribution: Record<string, number>;
  teachers: Array<{
    teacher_id: number;
    full_name: string;
    active_groups: number;
    completed_exams: number;
    avg_t_score_75: number | null;
  }>;
  centers: Array<{ id: number; name: string; slug: string }>;
}

export default function PanelCenterAnalyticsTab() {
  const { t, lang } = useLang();
  const [centerFilter, setCenterFilter] = useState<string>('all');
  const [data, setData] = useState<CenterAnalyticsDTO | null>(null);

  useEffect(() => {
    let alive = true;
    api<CenterAnalyticsDTO>(`/api/v1/ecosystem/center/analytics/?center_id=${encodeURIComponent(centerFilter)}`)
      .then((res) => {
        if (alive) setData(res);
      })
      .catch(() => {
        if (alive) setData(null);
      });
    return () => {
      alive = false;
    };
  }, [centerFilter]);

  const handleExport = async () => {
    const { access } = getTokens();
    const headers: Record<string, string> = { 'Accept-Language': lang };
    if (access) headers.Authorization = `Bearer ${access}`;
    const res = await fetch(`/api/v1/ecosystem/center/export-excel/?center_id=${encodeURIComponent(centerFilter)}`, {
      headers,
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `grandec_center_${centerFilter}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Building2 size={18} className="text-emerald-500" />
          <h3 className="text-base font-extrabold text-slate-900 dark:text-slate-100 m-0">
            {t('eco_center_tab_title', 'Markaz va ustozlar tahlili')}
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(data?.centers?.length ?? 0) > 0 && (
            <select
              value={centerFilter}
              onChange={(e) => setCenterFilter(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 text-xs font-bold"
            >
              <option value="all">{t('all', 'Barchasi')}</option>
              {data!.centers.map((c) => (
                <option key={c.id} value={String(c.id)}>{c.name}</option>
              ))}
            </select>
          )}
          <Link
            to="/teacher/live"
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200 px-3 py-1.5 text-xs font-bold no-underline"
          >
            <Radio size={13} /> {t('eco_live_title', 'PIN Live')} ({data?.active_live_sessions ?? 0})
          </Link>
          <button
            type="button"
            onClick={() => void handleExport()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-1.5 text-xs font-bold cursor-pointer"
          >
            <Download size={13} /> Excel (.xlsx)
          </button>
        </div>
      </div>

      {data && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
              <div className="text-[11px] font-bold text-slate-500">{t('eco_attempts_count', 'Imtihonlar')}</div>
              <div className="text-xl font-black">{data.completed_exams}</div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
              <div className="text-[11px] font-bold text-slate-500">{t('eco_rasch_grade', 'O‘rtacha T-ball')}</div>
              <div className="text-xl font-black">{data.avg_t_score_75 ?? '—'}</div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
              <div className="text-[11px] font-bold text-slate-500">{t('eco_growth_delta', 'O‘sish (Δ T)')}</div>
              <div className="text-xl font-black inline-flex items-center gap-1">
                <TrendingUp size={15} className="text-emerald-500" />
                {data.delta_t_score !== null ? (data.delta_t_score >= 0 ? `+${data.delta_t_score}` : data.delta_t_score) : '—'}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
              <div className="text-[11px] font-bold text-slate-500">{t('eco_live_title', 'PIN Live')}</div>
              <div className="text-xl font-black">{data.active_live_sessions}</div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse tabular-nums">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-left">
                  <th className="py-2 pr-3">{t('grasch_col_name', 'Ustoz')}</th>
                  <th className="py-2 pr-3">{t('groups', 'Guruhlar')}</th>
                  <th className="py-2 pr-3">{t('eco_attempts_count', 'Imtihonlar')}</th>
                  <th className="py-2">{t('eco_rasch_grade', 'T-ball')}</th>
                </tr>
              </thead>
              <tbody>
                {data.teachers.map((row) => (
                  <tr key={row.teacher_id} className="border-b border-slate-100 dark:border-slate-800/60">
                    <td className="py-2 pr-3 font-bold">{row.full_name}</td>
                    <td className="py-2 pr-3">{row.active_groups}</td>
                    <td className="py-2 pr-3">{row.completed_exams}</td>
                    <td className="py-2 font-bold">{row.avg_t_score_75 ?? '—'}</td>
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
