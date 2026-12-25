import { Link } from 'react-router-dom';
import { BookOpen, ArrowRight } from 'lucide-react';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';
import { useLang } from '../i18n/LangContext';
import { useAuth } from '../auth/authState';
import { getActiveSubjectCode, localizedSubjectLabel } from '../ecosystem/subjectState';

export default function TopicsShell() {
  const { t, lang } = useLang();
  const { user } = useAuth();
  const activeSubject = getActiveSubjectCode(user);

  return (
    <div className="max-w-5xl mx-auto px-3 sm:px-4 py-4">
      <UnifiedResultStrip />
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-6 sm:p-8 text-center">
        <div className="mx-auto w-12 h-12 rounded-2xl bg-indigo-500/12 text-indigo-600 dark:text-indigo-400 inline-flex items-center justify-center mb-3">
          <BookOpen size={24} />
        </div>
        <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-slate-100 m-0">
          {t('eco_topics_title', 'Mavzuli testlar')}
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400 max-w-md mx-auto mt-2 mb-5">
          {localizedSubjectLabel(activeSubject, lang)} — {t('eco_topics_coming_soon', 'Mavzu bo‘yicha adaptiv mashq dvigateli tez kunda ishga tushadi.')}
        </p>
        <Link
          to="/tests"
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold px-5 py-2.5 no-underline"
        >
          <span>{t('eco_go_to_exams', 'Imtihonlarga o‘tish')}</span>
          <ArrowRight size={16} />
        </Link>
      </div>
    </div>
  );
}
