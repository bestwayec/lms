import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Shield } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { formatDateTimeLocalized } from '../lib/dateFormat';
import { EcosystemApi } from './api';
import type { AuditEventDTO } from './types';

/**
 * Superadmin-only read-only Audit Trail tab for `/panel/settings`.
 * Backed by GET /api/v1/panel/ecosystem/audit-events/ (latest <= 100 rows).
 */
export default function PanelAuditTrailTab() {
  const { t, lang } = useLang();
  const [actionFilter, setActionFilter] = useState('');
  const [events, setEvents] = useState<AuditEventDTO[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  const load = useCallback(
    async (selectedAction: string) => {
      setLoading(true);
      setErr('');
      try {
        const res = await EcosystemApi.panelListAuditEvents(selectedAction, 100);
        setEvents(res.results || []);
        setActions(res.available_actions || []);
      } catch (e: unknown) {
        setErr(e instanceof Error ? e.message : t('pset_load_err', "Ma'lumotlarni yuklab bo'lmadi."));
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void load(actionFilter);
  }, [actionFilter, load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Shield size={18} className="text-indigo-500" aria-hidden />
          <div>
            <h3 className="text-base font-extrabold text-slate-900 dark:text-slate-100 m-0">
              {t('eco_audit_tab_title', 'Audit jurnali')}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
              {t(
                'eco_audit_subtitle',
                'Oxirgi 100 ta muhim boshqaruv amallari (faqat o‘qish uchun, o‘zgarmas jurnal).',
              )}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-2 text-xs font-semibold">
            <span>{t('eco_audit_filter_action', 'Amal bo‘yicha filtr')}</span>
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs font-bold"
            >
              <option value="">{t('eco_audit_all_actions', 'Barcha amallar')}</option>
              {actions.map((act) => (
                <option key={act} value={act}>
                  {act}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={loading}
            onClick={() => void load(actionFilter)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-bold cursor-pointer"
          >
            <RefreshCw size={13} aria-hidden />
            <span>{t('refresh', 'Yangilash')}</span>
          </button>
        </div>
      </div>

      {err && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs font-bold text-rose-700 dark:text-rose-300"
        >
          {err}
        </div>
      )}

      {loading ? (
        <div className="space-y-2" aria-busy="true">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-11 rounded-xl bg-slate-100 dark:bg-slate-800 animate-pulse" />
          ))}
        </div>
      ) : events.length === 0 ? (
        <p className="text-sm text-slate-500 dark:text-slate-400 text-center py-6 m-0">
          {t('eco_audit_empty', 'Audit yozuvlari topilmadi.')}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
          <table className="w-full text-xs border-collapse tabular-nums">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/60 text-left">
                <th className="py-2.5 px-3">{t('eco_audit_col_time', 'Vaqt')}</th>
                <th className="py-2.5 px-3">{t('eco_audit_col_action', 'Amal')}</th>
                <th className="py-2.5 px-3">{t('eco_audit_col_actor', 'Ijrochi')}</th>
                <th className="py-2.5 px-3">{t('eco_audit_col_target', 'Obyekt ID')}</th>
                <th className="py-2.5 px-3">{t('eco_audit_col_reason', 'Izoh')}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((ev) => (
                <tr key={ev.id} className="border-b border-slate-100 dark:border-slate-800/60">
                  <td className="py-2 px-3 whitespace-nowrap text-slate-500 dark:text-slate-400">
                    {formatDateTimeLocalized(ev.created_at, lang)}
                  </td>
                  <td className="py-2 px-3 whitespace-nowrap">
                    <code className="px-2 py-0.5 rounded-md bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 font-bold">
                      {ev.action}
                    </code>
                  </td>
                  <td className="py-2 px-3">
                    <div className="font-bold text-slate-900 dark:text-slate-100">{ev.actor_name}</div>
                    {ev.actor_email && (
                      <div className="text-[11px] text-slate-500 dark:text-slate-400">{ev.actor_email}</div>
                    )}
                  </td>
                  <td className="py-2 px-3 font-mono">#{ev.subject_id}</td>
                  <td className="py-2 px-3 text-slate-700 dark:text-slate-300 max-w-md break-words">
                    {ev.reason || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
