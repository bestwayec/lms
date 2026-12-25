import { useEffect, useState } from 'react';
import { CheckCircle2, Clock, Save } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { EcosystemApi } from './api';
import type { SubjectExamProfileDTO } from './types';

export default function PanelSubjectProfilesTab() {
  const { t, lang } = useLang();
  const [profiles, setProfiles] = useState<SubjectExamProfileDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingCode, setSavingCode] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    EcosystemApi.panelListSubjectProfiles()
      .then((res) => {
        if (alive) setProfiles(res.results || []);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : t('eco_admin_load_err', 'Yuklab bo‘lmadi.'));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [lang, t]);

  const updateLocal = (code: string, patch: Partial<SubjectExamProfileDTO>) => {
    setProfiles((prev) => prev.map((p) => (p.subject_code === code ? { ...p, ...patch } : p)));
  };

  const handleSave = async (profile: SubjectExamProfileDTO) => {
    setSavingCode(profile.subject_code);
    setNotice('');
    setError('');
    try {
      const updated = await EcosystemApi.panelUpdateSubjectProfile(profile.subject_code, {
        default_rasch_duration_minutes: profile.default_rasch_duration_minutes,
        allowed_duration_presets: profile.allowed_duration_presets,
        allow_custom_duration: profile.allow_custom_duration,
        allow_unlimited_practice: profile.allow_unlimited_practice,
        has_essay_module: profile.has_essay_module,
        is_active: profile.is_active,
      });
      setProfiles((prev) => prev.map((p) => (p.subject_code === updated.subject_code ? updated : p)));
      setNotice(`${updated.title}: ${t('saved', 'Saqlandi')}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('eco_subject_save_error', "Saqlab bo'lmadi."));
    } finally {
      setSavingCode(null);
    }
  };

  if (loading) {
    return (
      <div className="space-y-2.5">
        {[1, 2, 3].map((n) => (
          <div key={n} className="h-24 rounded-xl bg-slate-100 dark:bg-slate-800 animate-pulse" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Clock size={18} className="text-emerald-500" />
        <div>
          <h3 className="text-base font-extrabold text-slate-900 dark:text-slate-100 m-0">
            {t('eco_admin_tab_title', 'Fan va vaqt sozlamalari')}
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
            {t('eco_admin_tab_subtitle', 'Har bir fan uchun Rasch standart vaqti (5–360 daq), presetlar va esse modulini boshqaring.')}
          </p>
        </div>
      </div>

      {notice && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs font-bold text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 size={15} />
          <span>{notice}</span>
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs font-bold text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="space-y-3">
        {profiles.map((p) => (
          <div
            key={p.subject_code}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 flex flex-col gap-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="text-sm font-extrabold text-slate-900 dark:text-slate-100">{p.title}</span>
                <span className="ml-2 text-xs font-mono text-slate-500">{p.subject_code}</span>
              </div>
              <button
                type="button"
                disabled={savingCode === p.subject_code}
                onClick={() => handleSave(p)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold px-3 py-1.5 cursor-pointer"
              >
                <Save size={13} />
                <span>{savingCode === p.subject_code ? t('saving', 'Saqlanmoqda...') : t('save', 'Saqlash')}</span>
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <label className="block">
                <span className="block font-semibold text-slate-600 dark:text-slate-300 mb-1">
                  {t('eco_default_duration', 'Standart Rasch vaqti (daq)')}
                </span>
                <input
                  type="number"
                  min={5}
                  max={360}
                  value={p.default_rasch_duration_minutes}
                  onChange={(e) =>
                    updateLocal(p.subject_code, {
                      default_rasch_duration_minutes: Number(e.target.value) || 120,
                    })
                  }
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent px-2.5 py-1.5 tabular-nums"
                />
              </label>

              <label className="block">
                <span className="block font-semibold text-slate-600 dark:text-slate-300 mb-1">
                  {t('eco_duration_presets', 'Presetlar (vergul bilan)')}
                </span>
                <input
                  type="text"
                  value={(p.allowed_duration_presets || []).join(', ')}
                  onChange={(e) => {
                    const parsed = e.target.value
                      .split(',')
                      .map((v) => Number(v.trim()))
                      .filter((n) => Number.isInteger(n) && n >= 5 && n <= 360);
                    if (parsed.length > 0) {
                      updateLocal(p.subject_code, { allowed_duration_presets: parsed });
                    }
                  }}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent px-2.5 py-1.5 tabular-nums"
                />
              </label>

              <label className="flex items-center gap-2 pt-4 cursor-pointer">
                <input
                  type="checkbox"
                  checked={p.has_essay_module}
                  onChange={(e) => updateLocal(p.subject_code, { has_essay_module: e.target.checked })}
                />
                <span className="font-semibold text-slate-700 dark:text-slate-200">
                  {t('eco_has_essay_module', 'Esse moduli')}
                </span>
              </label>

              <div className="flex flex-wrap items-center gap-3 pt-4">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={p.allow_custom_duration}
                    onChange={(e) => updateLocal(p.subject_code, { allow_custom_duration: e.target.checked })}
                  />
                  <span>{t('eco_custom_duration', '5–360')}</span>
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={p.allow_unlimited_practice}
                    onChange={(e) => updateLocal(p.subject_code, { allow_unlimited_practice: e.target.checked })}
                  />
                  <span>{t('eco_unlimited_mode', 'Vaqtsiz')}</span>
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={p.is_active}
                    onChange={(e) => updateLocal(p.subject_code, { is_active: e.target.checked })}
                  />
                  <span>{t('active', 'Faol')}</span>
                </label>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
