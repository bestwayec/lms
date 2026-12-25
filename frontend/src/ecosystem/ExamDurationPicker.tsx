import { Clock } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { DURATION_PRESETS, MIN_CUSTOM_DURATION, MAX_CUSTOM_DURATION } from './durationHelpers';

interface ExamDurationPickerProps {
  valueMinutes: number | null;
  isUntimed: boolean;
  onChange: (next: { durationMinutes: number | null; isUntimed: boolean }) => void;
  disabled?: boolean;
}

export default function ExamDurationPicker({
  valueMinutes,
  isUntimed,
  onChange,
  disabled = false,
}: ExamDurationPickerProps) {
  const { t } = useLang();

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3.5 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-extrabold text-slate-700 dark:text-slate-200">
          <Clock size={14} className="text-emerald-500" />
          <span>{t('eco_dur_picker_label', 'Imtihon vaqti')}</span>
        </div>
        <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 dark:text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            disabled={disabled}
            checked={isUntimed}
            onChange={(e) =>
              onChange({
                durationMinutes: e.target.checked ? null : valueMinutes || 120,
                isUntimed: e.target.checked,
              })
            }
          />
          <span>{t('eco_unlimited_mode', 'Vaqtsiz')}</span>
        </label>
      </div>

      {!isUntimed && (
        <>
          <div className="flex flex-wrap gap-1.5">
            {DURATION_PRESETS.map((preset) => {
              const active = valueMinutes === preset;
              return (
                <button
                  key={preset}
                  type="button"
                  disabled={disabled}
                  onClick={() => onChange({ durationMinutes: preset, isUntimed: false })}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold border tabular-nums cursor-pointer transition-colors ${
                    active
                      ? 'bg-emerald-600 text-white border-transparent'
                      : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                  }`}
                >
                  {preset} {t('eco_min_short', 'daq')}
                </button>
              );
            })}
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <span className="font-semibold">{t('eco_custom_duration', '5–360 daq')}:</span>
            <input
              type="number"
              disabled={disabled}
              min={MIN_CUSTOM_DURATION}
              max={MAX_CUSTOM_DURATION}
              value={valueMinutes ?? 120}
              onChange={(e) => {
                const raw = Number(e.target.value);
                if (Number.isFinite(raw)) {
                  const clamped = Math.max(MIN_CUSTOM_DURATION, Math.min(MAX_CUSTOM_DURATION, Math.round(raw)));
                  onChange({ durationMinutes: clamped, isUntimed: false });
                }
              }}
              className="w-20 rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent px-2 py-1 text-xs font-bold tabular-nums"
            />
            <span>{t('eco_min_short', 'daq')}</span>
          </label>
        </>
      )}
    </div>
  );
}
