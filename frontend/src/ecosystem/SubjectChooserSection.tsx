import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Check, CheckCircle2, FileText, PenLine, PlayCircle } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import type { ApiError } from '../lib/api';
import { EcosystemApi } from './api';
import { ecosystemKeys, queryClient } from './queryClient';
import { applySubjectSwitchSideEffects } from './subjectState';
import type { ActiveSubjectPayload, SubjectExamProfileDTO } from './types';

export default function SubjectChooserSection() {
  const { updateUserLocal } = useAuth();
  const { t, lang } = useLang();

  const [payload, setPayload] = useState<ActiveSubjectPayload | null>(null);
  const [selectedCode, setSelectedCode] = useState<string>('ona_tili');
  const [selectedExamType, setSelectedExamType] = useState<string>('milliy_sertifikat');
  const [selectedGrade, setSelectedGrade] = useState<string>('A+');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lockedAttemptId, setLockedAttemptId] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    EcosystemApi.getActiveSubject()
      .then((res) => {
        if (!alive) return;
        queryClient.setQueryData(ecosystemKeys.activeSubject(), res);
        setPayload(res);
        setSelectedCode(res.subject_code);
        setSelectedExamType(res.exam_type);
        setSelectedGrade(res.target_grade);
        setLockedAttemptId(res.active_attempt_id);
      })
      .catch(() => {
        if (alive) setErrorMsg(t('eco_subject_load_error', "Fanlar ro'yxatini yuklab bo'lmadi."));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [lang, t]);

  const handleSave = async () => {
    setSaving(true);
    setSuccessMsg(null);
    setErrorMsg(null);
    try {
      const res = await EcosystemApi.updateActiveSubject({
        subject_code: selectedCode,
        exam_type: selectedExamType,
        target_grade: selectedGrade,
      });
      setPayload(res);
      setLockedAttemptId(res.active_attempt_id);
      updateUserLocal({
        active_subject: res.legacy_subject,
        active_subject_code: res.subject_code,
        exam_target: res.exam_type,
        target_exam: res.exam_type,
        target_grade: res.target_grade,
        subject_capabilities: res.subject_capabilities,
      } as Parameters<typeof updateUserLocal>[0]);
      try {
        localStorage.setItem('lms_subject', res.legacy_subject);
      } catch {
        /* ignore storage error */
      }
      // Wipe entire query cache so zero stale subject data leaks across pages.
      applySubjectSwitchSideEffects(queryClient, res.legacy_subject, (legacy) => {
        window.dispatchEvent(new CustomEvent('subject-changed', { detail: legacy }));
      });
      setSuccessMsg(res.message || t('eco_subject_saved', 'Faol fan va imtihon yo‘nalishi saqlandi.'));
    } catch (err) {
      const apiErr = err as ApiError & { code?: string };
      if (apiErr?.status === 409 || apiErr?.code === 'ACTIVE_ATTEMPT_IN_PROGRESS') {
        const maybeAttempt = payload?.active_attempt_id ?? lockedAttemptId;
        setLockedAttemptId(maybeAttempt);
        setErrorMsg(
          apiErr.detail ||
            apiErr.message ||
            t('eco_active_attempt_locked', 'Faol imtihon davom etmoqda. Avval joriy urinishni yakunlang.'),
        );
      } else {
        setErrorMsg(
          apiErr?.detail || apiErr?.message || t('eco_subject_save_error', "Fanni o'zgartirib bo'lmadi."),
        );
      }
    } finally {
      setSaving(false);
    }
  };

  const subjects: SubjectExamProfileDTO[] = payload?.available_subjects ?? [];

  return (
    <section
      id="subject-choose"
      className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 sm:p-5"
      aria-labelledby="subject-choose-heading"
    >
      <div className="mb-4">
        <h2 id="subject-choose-heading" className="text-base sm:text-lg font-extrabold text-slate-900 dark:text-slate-100 m-0">
          {t('eco_chooser_title', "Fan va imtihon yo'nalishi")}
        </h2>
        <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mt-1 m-0">
          {t('eco_chooser_subtitle', "Platformadagi barcha testlar va vositalar faqat bu yerda tanlangan fanga moslashadi.")}
        </p>
      </div>

      {payload?.has_active_attempt && lockedAttemptId && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-3 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-start gap-2.5 text-xs sm:text-sm text-amber-800 dark:text-amber-200">
            <AlertTriangle size={17} className="shrink-0 mt-0.5" />
            <span>{t('eco_active_attempt_locked', 'Faol imtihon davom etmoqda. Avval joriy urinishni yakunlang.')}</span>
          </div>
          <Link
            to="/tests"
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold px-3 py-1.5 no-underline"
          >
            <PlayCircle size={14} />
            <span>{t('eco_resume_exam_btn', 'Imtihonni davom ettirish')}</span>
          </Link>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-rose-500/35 bg-rose-500/10 px-3.5 py-2.5 text-xs sm:text-sm text-rose-700 dark:text-rose-300 flex flex-wrap items-center justify-between gap-2"
        >
          <span>{errorMsg}</span>
          {lockedAttemptId && (
            <Link to="/tests" className="text-xs font-bold underline text-rose-700 dark:text-rose-200">
              {t('eco_resume_exam_btn', 'Imtihonni davom ettirish')}
            </Link>
          )}
        </div>
      )}

      {successMsg && (
        <div
          role="status"
          className="mb-4 rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-3.5 py-2.5 text-xs sm:text-sm text-emerald-700 dark:text-emerald-300 flex items-center gap-2"
        >
          <CheckCircle2 size={16} />
          <span>{successMsg}</span>
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div key={n} className="h-20 rounded-xl bg-slate-100 dark:bg-slate-800 animate-pulse" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 mb-4">
            {subjects.map((subj) => {
              const isSelected = selectedCode === subj.subject_code;
              return (
                <button
                  key={subj.subject_code}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => {
                    setSelectedCode(subj.subject_code);
                    setSuccessMsg(null);
                  }}
                  className={`text-left rounded-xl border p-3.5 transition-all flex flex-col gap-2 cursor-pointer ${
                    isSelected
                      ? 'border-emerald-500 bg-emerald-500/8 dark:bg-emerald-500/12 ring-1 ring-emerald-500/40'
                      : 'border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 bg-transparent'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold text-slate-900 dark:text-slate-100 truncate">
                      {subj.title}
                    </span>
                    {isSelected && (
                      <span className="w-5 h-5 rounded-full bg-emerald-500 text-white inline-flex items-center justify-center shrink-0">
                        <Check size={12} strokeWidth={3} />
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold ${
                        subj.has_essay_module
                          ? 'bg-indigo-500/12 text-indigo-700 dark:text-indigo-300 border border-indigo-500/25'
                          : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      {subj.has_essay_module ? <PenLine size={11} /> : <FileText size={11} />}
                      <span>{subj.badge_label}</span>
                    </span>
                    <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 tabular-nums">
                      {subj.default_rasch_duration_minutes} {t('eco_min_short', 'daq')}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-4">
            <label className="block">
              <span className="block text-xs font-bold text-slate-600 dark:text-slate-300 mb-1.5">
                {t('eco_exam_type_label', 'Imtihon turi')}
              </span>
              <select
                value={selectedExamType}
                onChange={(e) => setSelectedExamType(e.target.value)}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
              >
                {(payload?.exam_type_options ?? []).map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="block text-xs font-bold text-slate-600 dark:text-slate-300 mb-1.5">
                {t('eco_target_grade_label', 'Maqsad darajasi')}
              </span>
              <select
                value={selectedGrade}
                onChange={(e) => setSelectedGrade(e.target.value)}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
              >
                {(payload?.target_grade_options ?? ['A+', 'A', 'B+', 'B', 'C+', 'C']).map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-bold px-5 py-2.5 transition-colors cursor-pointer"
          >
            {saving ? t('saving', 'Saqlanmoqda...') : t('eco_save_subject_btn', 'Yo‘nalishni saqlash')}
          </button>
        </>
      )}
    </section>
  );
}
