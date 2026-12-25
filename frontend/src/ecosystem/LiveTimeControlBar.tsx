import { useCallback, useEffect, useState } from 'react';
import { Clock, Pause, Play, Plus, RefreshCw, Square } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { EcosystemApi } from './api';
import { formatCountdownLabel } from './durationHelpers';
import type { ActiveAttemptRow } from './types';

interface LiveTimeControlBarProps {
  testId: number;
  groupId?: number;
  alwaysShow?: boolean;
  onChanged?: () => void;
}

export default function LiveTimeControlBar({
  testId,
  groupId,
  alwaysShow = false,
  onChanged,
}: LiveTimeControlBarProps) {
  const { t } = useLang();
  const [attempts, setAttempts] = useState<ActiveAttemptRow[]>([]);
  const [customMin, setCustomMin] = useState(5);
  const [setRemMin, setSetRemMin] = useState(30);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const refresh = useCallback(async () => {
    try {
      const res = await EcosystemApi.getExamActiveAttempts(testId, groupId);
      setAttempts(res.attempts || []);
    } catch {
      /* non-owners or network errors stay quiet inside optional bar */
    }
  }, [testId, groupId]);

  useEffect(() => {
    let alive = true;
    EcosystemApi.getExamActiveAttempts(testId, groupId)
      .then((res) => {
        if (alive) setAttempts(res.attempts || []);
      })
      .catch(() => {
        if (alive) setAttempts([]);
      });
    return () => {
      alive = false;
    };
  }, [testId, groupId]);

  const runBulk = async (
    action: 'pause' | 'resume' | 'add_minutes' | 'set_remaining_minutes' | 'force_finish',
    minutes?: number,
  ) => {
    setBusy(true);
    setMsg('');
    try {
      const res = await EcosystemApi.examBulkTimeControl(testId, {
        action,
        minutes,
        group_id: groupId,
      });
      setMsg(`${t('eco_tc_affected', 'Yangilandi')}: ${res.affected_count}`);
      await refresh();
      onChanged?.();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setBusy(false);
    }
  };

  const runSingle = async (
    attemptId: number,
    action: 'pause' | 'resume' | 'add_minutes' | 'set_remaining_minutes' | 'force_finish',
    minutes?: number,
  ) => {
    setBusy(true);
    setMsg('');
    try {
      await EcosystemApi.attemptTimeControl(attemptId, { action, minutes });
      setMsg(`${t('eco_tc_affected', 'Yangilandi')}: #${attemptId}`);
      await refresh();
      onChanged?.();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setBusy(false);
    }
  };

  if (!alwaysShow && attempts.length === 0 && !msg) {
    return null;
  }

  return (
    <div className="rounded-xl border border-indigo-200/80 dark:border-indigo-900/60 bg-indigo-50/50 dark:bg-indigo-950/25 p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-extrabold text-indigo-800 dark:text-indigo-200">
          <Clock size={15} aria-hidden />
          <span>{t('eco_tc_title', 'Jonli vaqt boshqaruvi')}</span>
          <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 tabular-nums">
            {attempts.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={busy || attempts.length === 0}
            onClick={() => void runBulk('pause')}
            className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200 px-2.5 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
          >
            <Pause size={12} aria-hidden /> {t('eco_tc_pause', 'Pauza')}
          </button>
          <button
            type="button"
            disabled={busy || attempts.length === 0}
            onClick={() => void runBulk('resume')}
            className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200 px-2.5 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
          >
            <Play size={12} aria-hidden /> {t('eco_tc_resume', 'Davom ettirish')}
          </button>
          <button
            type="button"
            disabled={busy || attempts.length === 0}
            onClick={() => void runBulk('add_minutes', 5)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
          >
            <Plus size={12} aria-hidden /> 5 {t('eco_min_short', 'daq')}
          </button>
          <button
            type="button"
            disabled={busy || attempts.length === 0}
            onClick={() => void runBulk('add_minutes', 10)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
          >
            <Plus size={12} aria-hidden /> 10 {t('eco_min_short', 'daq')}
          </button>
          <div className="inline-flex items-center gap-1">
            <input
              type="number"
              min={1}
              max={180}
              value={customMin}
              onChange={(e) => setCustomMin(Math.max(1, Math.min(180, Number(e.target.value) || 5)))}
              className="w-12 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-1.5 py-1 text-xs font-bold tabular-nums"
              aria-label={t('eco_tc_add_custom', 'Qo‘shimcha daqiqa')}
            />
            <button
              type="button"
              disabled={busy || attempts.length === 0}
              onClick={() => void runBulk('add_minutes', customMin)}
              className="rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white px-2 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
            >
              +{customMin}
            </button>
          </div>
          <div className="inline-flex items-center gap-1">
            <input
              type="number"
              min={1}
              max={180}
              value={setRemMin}
              onChange={(e) => setSetRemMin(Math.max(1, Math.min(180, Number(e.target.value) || 30)))}
              className="w-14 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-1.5 py-1 text-xs font-bold tabular-nums"
              aria-label={t('eco_tc_set_remaining', 'Qolgan vaqtni belgilash')}
            />
            <button
              type="button"
              disabled={busy || attempts.length === 0}
              onClick={() => void runBulk('set_remaining_minutes', setRemMin)}
              className="rounded-lg border border-indigo-400/50 bg-indigo-500/10 text-indigo-800 dark:text-indigo-200 px-2 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
            >
              {t('eco_tc_set_remaining_short', 'Belgilash')}
            </button>
          </div>
          <button
            type="button"
            disabled={busy || attempts.length === 0}
            onClick={() => void runBulk('force_finish')}
            className="inline-flex items-center gap-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white px-2.5 py-1 text-xs font-bold cursor-pointer disabled:opacity-45"
          >
            <Square size={11} aria-hidden /> {t('eco_tc_finish_all', 'Barchasini yakunlash')}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void refresh()}
            aria-label={t('refresh', 'Yangilash')}
            className="p-1.5 rounded-lg border border-slate-300 dark:border-slate-700 cursor-pointer"
          >
            <RefreshCw size={12} aria-hidden />
          </button>
        </div>
      </div>

      {msg && (
        <p role="status" className="text-xs font-semibold text-indigo-700 dark:text-indigo-300 m-0">
          {msg}
        </p>
      )}

      {attempts.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
          {t('eco_tc_no_active', 'Hozirda ushbu imtihon uchun faol urinishlar yo‘q.')}
        </p>
      ) : (
        <div className="space-y-1.5">
          <div className="text-[11px] font-bold text-slate-500 dark:text-slate-400">
            {t('eco_tc_single_actions', 'Alohida urinishlar')}
          </div>
          <div className="flex flex-wrap gap-2 text-[11px] tabular-nums">
            {attempts.slice(0, 20).map((a) => (
              <div
                key={a.attempt_id}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border ${
                  a.is_paused
                    ? 'border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200'
                    : 'border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/70 text-slate-700 dark:text-slate-200'
                }`}
              >
                <span className="font-bold">
                  {a.full_name} · {formatCountdownLabel(a.remaining_seconds, a.is_untimed)} ({a.answered_count}/{a.total_questions})
                </span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void runSingle(a.attempt_id, a.is_paused ? 'resume' : 'pause')}
                  aria-label={a.is_paused ? t('eco_tc_resume', 'Davom ettirish') : t('eco_tc_pause', 'Pauza')}
                  className="px-1.5 py-0.5 rounded border border-slate-300 dark:border-slate-600 font-bold cursor-pointer"
                >
                  {a.is_paused ? '▶' : '⏸'}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void runSingle(a.attempt_id, 'add_minutes', 5)}
                  className="px-1.5 py-0.5 rounded border border-slate-300 dark:border-slate-600 font-bold cursor-pointer"
                >
                  +5
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void runSingle(a.attempt_id, 'force_finish')}
                  aria-label={t('eco_tc_finish_all', 'Barchasini yakunlash')}
                  className="px-1.5 py-0.5 rounded bg-rose-600 text-white font-bold cursor-pointer"
                >
                  ■
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
