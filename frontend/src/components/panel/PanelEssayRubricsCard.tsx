import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Pencil, Plus, Trash2, ToggleLeft, ToggleRight, Check, Sparkles } from 'lucide-react';
import { Alert, ConfirmDialog, Modal } from '../ui';
import { api } from '../../lib/api';
import { useLang } from '../../i18n/LangContext';
import { formatDateDMY } from '../../lib/dateFormat';

export interface RubricCriterionDraft {
  code: string;
  name: string;
  description: string;
  max_score: number;
  is_active: boolean;
}

export interface RubricItem {
  id: number;
  name: string;
  slug: string;
  subject: string;
  description?: string;
  language?: string;
  version?: number;
  is_active: boolean;
  is_default?: boolean;
  include_corrected_essay_default?: boolean;
  system_instructions?: string;
  max_total_score?: number;
  criteria_count?: number;
  updated_at?: string;
  criteria?: RubricCriterionDraft[];
}

const SUBJECT_KEYS = [
  { value: 'uzbek', key: 'target_subj_ona_tili', fallback: 'Ona tili' },
  { value: 'english', key: 'target_subj_ingliz_tili', fallback: 'Ingliz tili' },
  { value: 'chemistry', key: 'target_subj_kimyo', fallback: 'Kimyo' },
  { value: 'biology', key: 'target_subj_biologiya', fallback: 'Biologiya' },
  { value: 'law', key: 'target_subj_huquq', fallback: 'Huquq' },
];

const EMPTY_CRITERION: RubricCriterionDraft = {
  code: '',
  name: '',
  description: '',
  max_score: 10,
  is_active: true,
};

function slugifyName(raw: string): string {
  return raw
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64);
}

/**
 * Full 3-language Admin Dynamic Essay Rubric CRUD manager wired to
 * /api/v1/panel/essay-rubrics/ (list, create, edit with dynamic criteria,
 * active/default toggles, and confirmed deletion).
 */
const ONA_TILI_12_CRITERIA: RubricCriterionDraft[] = [
  { code: 'c1_mavzu', name: '1. Mavzuni yoritish', description: '', max_score: 2, is_active: true },
  { code: 'c2_tuzilma', name: '2. Reja va tuzilma', description: '', max_score: 2, is_active: true },
  { code: 'c3_dalil', name: '3. Dalil va misollar', description: '', max_score: 2, is_active: true },
  { code: 'c4_mantiq', name: '4. Mantiqiy izchillik', description: '', max_score: 2, is_active: true },
  { code: 'c5_xulosa', name: '5. Xulosa va yakun', description: '', max_score: 2, is_active: true },
  { code: 'c6_leksika', name: '6. Leksik boylik', description: '', max_score: 2, is_active: true },
  { code: 'c7_uslub', name: '7. Uslubiy ravonlik', description: '', max_score: 2, is_active: true },
  { code: 'c8_imlo', name: '8. Imlo me’yorlari', description: '', max_score: 2, is_active: true },
  { code: 'c9_tinish', name: '9. Tinish belgilari', description: '', max_score: 2, is_active: true },
  { code: 'c10_grammatika', name: '10. Grammatik aniqlik', description: '', max_score: 2, is_active: true },
  { code: 'c11_ijodkorlik', name: '11. Mustaqil fikr', description: '', max_score: 2, is_active: true },
  { code: 'c12_hajm', name: '12. So‘z hajmi talabi', description: '', max_score: 2, is_active: true },
];

const MULTILEVEL_CRITERIA: RubricCriterionDraft[] = [
  { code: 'task_achievement', name: 'Task Achievement', description: '', max_score: 5, is_active: true },
  { code: 'coherence_cohesion', name: 'Coherence & Cohesion', description: '', max_score: 5, is_active: true },
  { code: 'lexical_resource', name: 'Lexical Resource', description: '', max_score: 5, is_active: true },
  { code: 'grammar_accuracy', name: 'Grammatical Range & Accuracy', description: '', max_score: 5, is_active: true },
];

export default function PanelEssayRubricsCard() {
  const { t } = useLang();
  const [items, setItems] = useState<RubricItem[]>([]);
  const [modelName, setModelName] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<RubricItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<RubricItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [slugTouched, setSlugTouched] = useState(false);
  const [subject, setSubject] = useState('uzbek');
  const [language, setLanguage] = useState('uz');
  const [description, setDescription] = useState('');
  const [systemInstructions, setSystemInstructions] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [isDefault, setIsDefault] = useState(false);
  const [includeCorrected, setIncludeCorrected] = useState(false);
  const [criteria, setCriteria] = useState<RubricCriterionDraft[]>([{ ...EMPTY_CRITERION }]);

  const reload = useCallback(async () => {
    setError('');
    try {
      const res = await api<{ model?: string; results?: RubricItem[] } | RubricItem[]>(
        '/api/v1/panel/essay-rubrics/',
      );
      if (Array.isArray(res)) {
        setItems(res);
      } else {
        setItems(res.results ?? []);
        setModelName(res.model ?? '');
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('rub_load_err', "Rubrikalarni yuklab bo'lmadi."));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    let active = true;
    api<{ model?: string; results?: RubricItem[] } | RubricItem[]>('/api/v1/panel/essay-rubrics/')
      .then((res) => {
        if (!active) return;
        if (Array.isArray(res)) {
          setItems(res);
        } else {
          setItems(res.results ?? []);
          setModelName(res.model ?? '');
        }
        setError('');
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : t('rub_load_err', "Rubrikalarni yuklab bo'lmadi."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [t]);

  const openCreate = () => {
    setEditing(null);
    setName('');
    setSlug('');
    setSlugTouched(false);
    setSubject('uzbek');
    setLanguage('uz');
    setDescription('');
    setSystemInstructions('');
    setIsActive(true);
    setIsDefault(false);
    setIncludeCorrected(false);
    setCriteria([
      { code: 'content', name: t('rub_default_crit_content', 'Mazmun va dalillash'), description: '', max_score: 10, is_active: true },
      { code: 'structure', name: t('rub_default_crit_structure', 'Tuzilma va mantiq'), description: '', max_score: 10, is_active: true },
      { code: 'grammar', name: t('rub_default_crit_grammar', 'Imlo va uslub'), description: '', max_score: 10, is_active: true },
    ]);
    setError('');
    setModalOpen(true);
  };

  const openEdit = (item: RubricItem) => {
    setEditing(item);
    setName(item.name || '');
    setSlug(item.slug || '');
    setSlugTouched(true);
    setSubject(item.subject || 'uzbek');
    setLanguage(item.language || 'uz');
    setDescription(item.description || '');
    setSystemInstructions(item.system_instructions || '');
    setIsActive(Boolean(item.is_active));
    setIsDefault(Boolean(item.is_default));
    setIncludeCorrected(Boolean(item.include_corrected_essay_default));
    setCriteria(
      item.criteria && item.criteria.length > 0
        ? item.criteria.map((c) => ({
            code: c.code || '',
            name: c.name || '',
            description: c.description || '',
            max_score: Number(c.max_score) || 10,
            is_active: c.is_active !== false,
          }))
        : [{ ...EMPTY_CRITERION }],
    );
    setError('');
    setModalOpen(true);
  };

  const updateCriterion = (index: number, patch: Partial<RubricCriterionDraft>) => {
    setCriteria((prev) => prev.map((row, idx) => (idx === index ? { ...row, ...patch } : row)));
  };

  const totalMaxScore = criteria
    .filter((c) => c.is_active)
    .reduce((sum, c) => sum + (Number.isFinite(Number(c.max_score)) ? Number(c.max_score) : 0), 0);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    const cleanName = name.trim();
    const cleanSlug = (slug.trim() || slugifyName(cleanName));
    if (!cleanName || !cleanSlug) {
      setError(t('rub_name_slug_req', 'Nomi va slug kiritilishi shart.'));
      return;
    }
    const cleanCriteria = criteria
      .filter((c) => c.code.trim() && c.name.trim())
      .map((c, idx) => ({
        code: c.code.trim().toLowerCase().replace(/[^a-z0-9_]+/g, '_'),
        name: c.name.trim(),
        description: c.description.trim(),
        max_score: Math.max(0.5, Number(c.max_score) || 10),
        order: idx + 1,
        is_active: c.is_active,
      }));

    setSaving(true);
    setError('');
    setNotice('');
    try {
      const payload = {
        name: cleanName,
        slug: cleanSlug,
        subject,
        language,
        description: description.trim(),
        system_instructions: systemInstructions.trim(),
        is_active: isActive,
        is_default: isDefault,
        include_corrected_essay_default: includeCorrected,
        criteria: cleanCriteria,
      };
      if (editing) {
        await api(`/api/v1/panel/essay-rubrics/${editing.id}/`, {
          method: 'PATCH',
          body: JSON.stringify(payload),
        });
        setNotice(t('rub_updated_ok', 'Rubrika muvaffaqiyatli yangilandi.'));
      } else {
        await api('/api/v1/panel/essay-rubrics/', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        setNotice(t('rub_created_ok', 'Yangi rubrika yaratildi.'));
      }
      setModalOpen(false);
      await reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('rub_save_err', "Rubrikani saqlab bo'lmadi."));
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(item: RubricItem) {
    setError('');
    setNotice('');
    try {
      await api(`/api/v1/panel/essay-rubrics/${item.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !item.is_active }),
      });
      await reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('rub_toggle_err', "Rubrika holatini yangilab bo'lmadi."));
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    setError('');
    try {
      await api(`/api/v1/panel/essay-rubrics/${deleteTarget.id}/`, { method: 'DELETE' });
      setNotice(t('rub_deleted_ok', "Rubrika o'chirildi."));
      setDeleteTarget(null);
      await reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('rub_delete_err', "Rubrikani o'chirib bo'lmadi."));
    } finally {
      setDeleting(false);
    }
  }

  const subjectLabel = (val: string) => {
    const found = SUBJECT_KEYS.find((s) => s.value === val);
    return found ? t(found.key, found.fallback) : val;
  };

  return (
    <section className="st-card" style={{ padding: 20, marginTop: 22 }} aria-label={t('rub_title', 'AI Esse Rubrikalari')}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Sparkles size={18} aria-hidden />
            <h2 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800 }}>
              {t('rub_title', 'AI Esse Rubrikalari (Dinamik)')}
            </h2>
            {modelName && <span className="badge">{modelName}</span>}
          </div>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            {t('rub_subtitle', 'OpenRouter orqali esse tekshirish mezonlari, maksimal ballar va tizim ko‘rsatmalarini boshqaring.')}
          </p>
        </div>
        <button type="button" className="btn primary sm" style={{ gap: 6 }} onClick={openCreate}>
          <Plus size={15} aria-hidden />
          <span>{t('rub_create_btn', 'Yangi rubrika')}</span>
        </button>
      </div>

      {error && (
        <div style={{ marginTop: 12 }}>
          <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>
        </div>
      )}
      {notice && (
        <div style={{ marginTop: 12 }}>
          <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>
        </div>
      )}

      {loading ? (
        <div style={{ display: 'grid', gap: 8, marginTop: 14 }} aria-busy="true">
          <div className="g-skeleton" style={{ height: 42 }} />
          <div className="g-skeleton" style={{ height: 42 }} />
        </div>
      ) : items.length === 0 ? (
        <div className="g-empty-calm" style={{ marginTop: 14 }}>
          <p style={{ margin: 0, fontWeight: 700 }}>{t('rub_empty_title', 'Hozircha dinamik rubrika yaratilmagan.')}</p>
          <p className="muted small" style={{ margin: 0 }}>{t('rub_empty_sub', 'Birinchi rubrikani qo‘shing va baholash mezonlarini sozlang.')}</p>
          <button type="button" className="btn primary sm" style={{ gap: 6 }} onClick={openCreate}>
            <Plus size={14} aria-hidden />
            <span>{t('rub_create_btn', 'Yangi rubrika')}</span>
          </button>
        </div>
      ) : (
        <div className="table-wrap" style={{ marginTop: 14, overflowX: 'auto' }}>
          <table className="data">
            <thead>
              <tr>
                <th>{t('rub_col_name', 'Nomi')}</th>
                <th>{t('rub_col_subject', 'Fan')}</th>
                <th>{t('rub_col_lang', 'Til')}</th>
                <th>{t('rub_col_criteria', 'Mezonlar')}</th>
                <th>{t('rub_col_max', 'Maks. ball')}</th>
                <th>{t('rub_col_status', 'Holat')}</th>
                <th>{t('rub_col_updated', 'Yangilangan')}</th>
                <th>{t('rub_col_actions', 'Amallar')}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <strong>{item.name}</strong>
                      {item.is_default && <span className="badge indigo">{t('rub_default_badge', 'Standart')}</span>}
                    </div>
                    <div className="muted small">{item.slug}</div>
                  </td>
                  <td><span className="badge">{subjectLabel(item.subject)}</span></td>
                  <td className="small">{(item.language || 'uz').toUpperCase()}</td>
                  <td className="tabular-nums">{item.criteria_count ?? item.criteria?.length ?? 0}</td>
                  <td className="tabular-nums"><strong>{item.max_total_score ?? 0}</strong></td>
                  <td>
                    <span className={`badge ${item.is_active ? 'green' : 'amber'}`}>
                      {item.is_active ? t('status_active', 'Faol') : t('status_inactive', 'Nofaol')}
                    </span>
                  </td>
                  <td className="tabular-nums small">{item.updated_at ? formatDateDMY(item.updated_at) : '—'}</td>
                  <td>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="btn secondary sm"
                        style={{ gap: 5 }}
                        onClick={() => openEdit(item)}
                      >
                        <Pencil size={13} aria-hidden />
                        <span>{t('edit', 'Tahrirlash')}</span>
                      </button>
                      <button
                        type="button"
                        className="btn ghost sm"
                        style={{ gap: 5 }}
                        onClick={() => void toggleActive(item)}
                        title={item.is_active ? t('action_disable', "O'chirish") : t('action_enable', 'Yoqish')}
                      >
                        {item.is_active ? <ToggleRight size={15} aria-hidden /> : <ToggleLeft size={15} aria-hidden />}
                        <span>{item.is_active ? t('action_disable', "O'chirish") : t('action_enable', 'Yoqish')}</span>
                      </button>
                      <button
                        type="button"
                        className="btn danger sm"
                        style={{ gap: 5 }}
                        onClick={() => setDeleteTarget(item)}
                      >
                        <Trash2 size={13} aria-hidden />
                        <span>{t('delete', "O'chirish")}</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Create / Edit Rubric Modal */}
      <Modal
        open={modalOpen}
        title={editing ? t('rub_edit_title', 'Rubrikani tahrirlash') : t('rub_create_title', 'Yangi AI esse rubrikasi')}
        subtitle={t('rub_modal_sub', 'Mezonlar, maksimal ballar va AI ko‘rsatmalari shu rubrika asosida ishlaydi.')}
        maxWidth={720}
        onClose={() => {
          if (!saving) setModalOpen(false);
        }}
        footer={
          <>
            <button type="button" className="btn secondary" onClick={() => setModalOpen(false)} disabled={saving}>
              {t('cancel', 'Bekor qilish')}
            </button>
            <button type="submit" form="rubric-crud-form" className="btn primary" style={{ gap: 6 }} disabled={saving}>
              <Check size={15} aria-hidden />
              <span>{saving ? t('saving', 'Saqlanmoqda...') : t('save', 'Saqlash')}</span>
            </button>
          </>
        }
      >
        <form id="rubric-crud-form" onSubmit={(e) => void handleSave(e)} className="pu-form" style={{ display: 'grid', gap: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
            <label>
              <span>{t('rub_field_name', 'Rubrika nomi')}</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => {
                  const val = e.target.value;
                  setName(val);
                  if (!slugTouched && !editing) setSlug(slugifyName(val));
                }}
                placeholder={t('rub_name_placeholder', 'Masalan: Milliy sertifikat esse')}
              />
            </label>
            <label>
              <span>{t('rub_field_slug', 'Slug (noyob kod)')}</span>
              <input
                type="text"
                required
                value={slug}
                onChange={(e) => {
                  setSlugTouched(true);
                  setSlug(e.target.value);
                }}
                placeholder="milliy-sertifikat-esse"
              />
            </label>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
            <label>
              <span>{t('rub_col_subject', 'Fan')}</span>
              <select value={subject} onChange={(e) => setSubject(e.target.value)}>
                {SUBJECT_KEYS.map((s) => (
                  <option key={s.value} value={s.value}>{t(s.key, s.fallback)}</option>
                ))}
              </select>
            </label>
            <label>
              <span>{t('rub_col_lang', 'Til')}</span>
              <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="uz">UZ (O‘zbekcha)</option>
                <option value="ru">RU (Русский)</option>
                <option value="en">EN (English)</option>
              </select>
            </label>
          </div>

          <label>
            <span>{t('rub_field_desc', 'Qisqa tavsif')}</span>
            <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>

          <label>
            <span>{t('rub_field_instructions', 'AI tizim ko‘rsatmalari')}</span>
            <textarea
              rows={3}
              value={systemInstructions}
              onChange={(e) => setSystemInstructions(e.target.value)}
              placeholder={t('rub_instructions_placeholder', 'Qanday mezonlar asosida baholash kerakligini yozing...')}
            />
          </label>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
              <span>{t('status_active', 'Faol')}</span>
            </label>
            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
              <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} />
              <span>{t('rub_default_badge', 'Standart')}</span>
            </label>
            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
              <input type="checkbox" checked={includeCorrected} onChange={(e) => setIncludeCorrected(e.target.checked)} />
              <span>{t('rub_include_corrected', 'Tuzatilgan namuna esse yaratilsin')}</span>
            </label>
          </div>

          {/* Dynamic Criteria Builder */}
          <div style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 12, display: 'grid', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong style={{ fontSize: 14 }}>{t('rub_criteria_title', 'Baholash mezonlari')}</strong>
                <span className="badge emerald tabular-nums" style={{ marginLeft: 8 }}>
                  {t('rub_total_max', 'Jami: {score} ball').replace('{score}', String(totalMaxScore))}
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => {
                    setSubject('uzbek');
                    setLanguage('uz');
                    setCriteria(ONA_TILI_12_CRITERIA.map((c) => ({ ...c })));
                  }}
                >
                  {t('rub_preset_ona_tili_12', 'Ona tili (12 mezon, 24 ball)')}
                </button>
                <button
                  type="button"
                  className="btn ghost sm"
                  onClick={() => {
                    setSubject('english');
                    setLanguage('en');
                    setCriteria(MULTILEVEL_CRITERIA.map((c) => ({ ...c })));
                  }}
                >
                  {t('rub_preset_multilevel', 'Ingliz tili (Multilevel)')}
                </button>
                <button
                  type="button"
                  className="btn secondary sm"
                  style={{ gap: 5 }}
                  onClick={() => setCriteria((prev) => [...prev, { ...EMPTY_CRITERION }])}
                >
                  <Plus size={14} aria-hidden />
                  <span>{t('rub_add_criterion', "Mezon qo'shish")}</span>
                </button>
              </div>
            </div>

            {criteria.map((c, idx) => (
              <div
                key={idx}
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(90px, 0.9fr) minmax(140px, 1.4fr) minmax(76px, 0.6fr) auto',
                  gap: 8,
                  padding: 10,
                  borderRadius: 12,
                  border: '1px solid var(--border-subtle)',
                  background: 'var(--bg-elevated)',
                  alignItems: 'center',
                }}
              >
                <input
                  type="text"
                  placeholder={t('rub_crit_code', 'kod (grammar)')}
                  value={c.code}
                  onChange={(e) => updateCriterion(idx, { code: e.target.value })}
                  aria-label={t('rub_crit_code', 'kod')}
                />
                <input
                  type="text"
                  placeholder={t('rub_crit_name', 'Mezon nomi')}
                  value={c.name}
                  onChange={(e) => updateCriterion(idx, { name: e.target.value })}
                  aria-label={t('rub_crit_name', 'Mezon nomi')}
                />
                <input
                  type="number"
                  step="0.5"
                  min={0.5}
                  value={c.max_score}
                  onChange={(e) => updateCriterion(idx, { max_score: Number(e.target.value) })}
                  className="tabular-nums"
                  aria-label={t('rub_col_max', 'Maks. ball')}
                />
                <button
                  type="button"
                  className="g-icon-btn"
                  aria-label={t('delete', "O'chirish")}
                  disabled={criteria.length <= 1}
                  onClick={() => setCriteria((prev) => prev.filter((_, i) => i !== idx))}
                >
                  <Trash2 size={15} aria-hidden />
                </button>
              </div>
            ))}
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => { if (!deleting) setDeleteTarget(null); }}
        onConfirm={() => void confirmDelete()}
        title={t('rub_delete_title', "Rubrikani o'chirish")}
        message={t('rub_delete_confirm', '"{name}" rubrikasini butunlay o‘chirmoqchimisiz?').replace('{name}', deleteTarget?.name || '')}
        confirmLabel={t('delete', "O'chirish")}
        cancelLabel={t('cancel', 'Bekor qilish')}
        danger
        loading={deleting}
      />
    </section>
  );
}
