import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { BookOpen, Plus, Save, Trash2 } from 'lucide-react';
import { Alert, Modal } from '../ui';
import { useLang } from '../../i18n/LangContext';
import { api } from '../../lib/api';

interface CurriculumTopicRow {
  id: number | null;
  slug: string;
  title: string;
  title_uz: string;
  title_ru: string;
  title_en: string;
  section_title: string;
  sort_order: number;
  is_custom: boolean;
}

const SUBJECT_CODES = [
  'ona_tili',
  'ingliz_tili',
  'kimyo',
  'biologiya',
  'huquq',
  'matematika',
  'fizika',
  'tarix',
  'geografiya',
] as const;

export default function TopicManagerModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useLang();
  const [subject, setSubject] = useState<string>('ona_tili');
  const [rows, setRows] = useState<CurriculumTopicRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');

  const [titleUz, setTitleUz] = useState('');
  const [slug, setSlug] = useState('');
  const [sectionTitle, setSectionTitle] = useState('');
  const [sortOrder, setSortOrder] = useState(70);

  const load = useCallback(async (subj: string) => {
    setLoading(true);
    setErr('');
    try {
      const res = await api<{ subject_code: string; results: CurriculumTopicRow[] }>(
        `/api/v1/panel/curriculum-topics/?subject=${encodeURIComponent(subj)}`,
      );
      setRows(res.results || []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (open) {
      void load(subject);
    }
  }, [open, subject, load]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!titleUz.trim()) return;
    setSaving(true);
    setErr('');
    setNotice('');
    try {
      await api('/api/v1/panel/curriculum-topics/', {
        method: 'POST',
        body: JSON.stringify({
          subject_code: subject,
          title_uz: titleUz.trim(),
          slug: slug.trim() || undefined,
          section_title: sectionTitle.trim(),
          sort_order: Number(sortOrder) || 100,
        }),
      });
      setTitleUz('');
      setSlug('');
      setSectionTitle('');
      setNotice(t('pt_topic_saved_ok', 'Mavzu muvaffaqiyatli saqlandi.'));
      await load(subject);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : t('error'));
    } finally {
      setSaving(false);
    }
  };

  const handleInlineRename = async (row: CurriculumTopicRow, nextTitle: string, nextOrder: number) => {
    if (!nextTitle.trim()) return;
    setSaving(true);
    setErr('');
    try {
      if (row.id) {
        await api(`/api/v1/panel/curriculum-topics/${row.id}/`, {
          method: 'PATCH',
          body: JSON.stringify({
            title_uz: nextTitle.trim(),
            sort_order: nextOrder,
          }),
        });
      } else {
        await api('/api/v1/panel/curriculum-topics/', {
          method: 'POST',
          body: JSON.stringify({
            subject_code: subject,
            slug: row.slug,
            title_uz: nextTitle.trim(),
            title_ru: row.title_ru,
            title_en: row.title_en,
            section_title: row.section_title,
            sort_order: nextOrder,
          }),
        });
      }
      setNotice(t('pt_topic_saved_ok', 'Mavzu muvaffaqiyatli saqlandi.'));
      await load(subject);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (row: CurriculumTopicRow) => {
    if (!row.id) return;
    setSaving(true);
    setErr('');
    try {
      await api(`/api/v1/panel/curriculum-topics/${row.id}/`, { method: 'DELETE' });
      await load(subject);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={t('pt_topic_manager_title', 'Mavzular katalogi boshqaruvi')}
      onClose={onClose}
      maxWidth={720}
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <BookOpen size={15} className="text-emerald-600" aria-hidden />
            <span>{t('pt_topic_manager_desc', 'Fanlar bo‘yicha kanonik va maxsus mavzularni qo‘shing, nomini o‘zgartiring yoki tartiblang.')}</span>
          </div>
          <select
            value={subject}
            onChange={(e) => {
              setSubject(e.target.value);
              setNotice('');
            }}
            aria-label={t('sp_subject_label')}
            className="h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-xs font-bold"
          >
            {SUBJECT_CODES.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </div>

        {err && <Alert tone="danger" onClose={() => setErr('')}>{err}</Alert>}
        {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}

        <form onSubmit={(e) => void handleCreate(e)} className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end rounded-xl border border-slate-200 dark:border-slate-800 p-3 bg-slate-50/70 dark:bg-slate-900/50">
          <label className="sm:col-span-4 space-y-1 text-xs font-bold">
            <span>{t('pt_topic_name_label', 'Mavzu nomi')}</span>
            <input
              type="text"
              required
              value={titleUz}
              onChange={(e) => setTitleUz(e.target.value)}
              placeholder={t('pt_topic_name_ph', 'Masalan: Punktuatsiya tahlili')}
              className="w-full h-10 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 text-xs"
            />
          </label>
          <label className="sm:col-span-3 space-y-1 text-xs font-bold">
            <span>{t('pt_topic_slug_label', 'Kod (slug)')}</span>
            <input
              type="text"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              placeholder="ixtiyoriy"
              className="w-full h-10 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 text-xs font-mono"
            />
          </label>
          <label className="sm:col-span-3 space-y-1 text-xs font-bold">
            <span>{t('pt_topic_category_label', 'Bo‘lim')}</span>
            <input
              type="text"
              value={sectionTitle}
              onChange={(e) => setSectionTitle(e.target.value)}
              placeholder={t('pt_topic_category_ph', 'Grammatika')}
              className="w-full h-10 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 text-xs"
            />
          </label>
          <label className="sm:col-span-2 space-y-1 text-xs font-bold">
            <span>{t('pt_topic_order_label', 'Tartib')}</span>
            <input
              type="number"
              min={0}
              max={999}
              value={sortOrder}
              onChange={(e) => setSortOrder(Number(e.target.value))}
              className="w-full h-10 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 text-xs tabular-nums"
            />
          </label>
          <div className="sm:col-span-12 flex justify-end">
            <button
              type="submit"
              disabled={saving || !titleUz.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white px-4 min-h-[44px] text-xs font-bold cursor-pointer disabled:opacity-50"
            >
              <Plus size={14} aria-hidden />
              <span>{t('pt_topic_add_btn', 'Mavzu qo‘shish')}</span>
            </button>
          </div>
        </form>

        <div className="space-y-2 max-h-[340px] overflow-y-auto pr-1">
          {loading ? (
            <div className="g-skeleton" style={{ height: 80 }} aria-busy="true" />
          ) : (
            rows.map((row) => (
              <TopicManagerRow
                key={`${subject}:${row.slug}`}
                row={row}
                disabled={saving}
                onSave={(nextTitle, nextOrder) => void handleInlineRename(row, nextTitle, nextOrder)}
                onDelete={() => void handleDelete(row)}
              />
            ))
          )}
        </div>
      </div>
    </Modal>
  );
}

function TopicManagerRow({
  row,
  disabled,
  onSave,
  onDelete,
}: {
  row: CurriculumTopicRow;
  disabled: boolean;
  onSave: (title: string, order: number) => void;
  onDelete: () => void;
}) {
  const { t } = useLang();
  const [title, setTitle] = useState(row.title_uz || row.title);
  const [order, setOrder] = useState(row.sort_order);
  const dirty = title.trim() !== (row.title_uz || row.title) || order !== row.sort_order;

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 dark:border-slate-800 px-3 py-2 bg-white dark:bg-slate-900/70">
      <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
        {row.slug}
      </span>
      <input
        type="text"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        aria-label={row.slug}
        className="flex-1 min-w-[160px] h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent px-2 text-xs font-semibold"
      />
      <input
        type="number"
        min={0}
        max={999}
        value={order}
        onChange={(e) => setOrder(Number(e.target.value))}
        className="w-16 h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent px-2 text-xs tabular-nums"
      />
      <button
        type="button"
        disabled={disabled || !dirty}
        onClick={() => onSave(title, order)}
        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 text-white px-2.5 h-9 text-xs font-bold cursor-pointer"
        title={t('save', 'Saqlash')}
      >
        <Save size={13} aria-hidden />
      </button>
      {row.id !== null && row.is_custom && (
        <button
          type="button"
          disabled={disabled}
          onClick={onDelete}
          className="inline-flex items-center gap-1 rounded-lg border border-rose-300 dark:border-rose-800 text-rose-600 dark:text-rose-400 px-2.5 h-9 text-xs font-bold cursor-pointer hover:bg-rose-50 dark:hover:bg-rose-950/40"
          title={t('delete', "O'chirish")}
        >
          <Trash2 size={13} aria-hidden />
        </button>
      )}
    </div>
  );
}
