import { useState, type FormEvent } from 'react';
import { Award, BookOpen, Check, Target } from 'lucide-react';
import { Modal, Alert } from './ui';
import { api } from '../lib/api';
import { useLang } from '../i18n/LangContext';

export interface StudentTargetData {
  target_exam_type: string;
  target_subject: string;
  target_grade: string;
  api_subject: string;
  exam_type_label: string;
  subject_label: string;
  label?: string;
  label_uz: string;
  labels?: { uz: string; ru: string; en: string };
  is_configured: boolean;
}

const EXAM_TYPE_OPTIONS = [
  { value: 'milliy_sertifikat', key: 'target_exam_ms', fallback: 'Milliy sertifikat' },
  { value: 'bmb', key: 'target_exam_bmb', fallback: 'BMB' },
  { value: 'attestatsiya', key: 'target_exam_att', fallback: 'Attestatsiya' },
  { value: 'dtm', key: 'target_exam_dtm', fallback: 'DTM' },
];

const SUBJECT_OPTIONS = [
  { value: 'ona_tili', key: 'target_subj_ona_tili', fallback: 'Ona tili' },
  { value: 'matematika', key: 'target_subj_matematika', fallback: 'Matematika' },
  { value: 'ingliz_tili', key: 'target_subj_ingliz_tili', fallback: 'Ingliz tili' },
  { value: 'kimyo', key: 'target_subj_kimyo', fallback: 'Kimyo' },
  { value: 'biologiya', key: 'target_subj_biologiya', fallback: 'Biologiya' },
  { value: 'huquq', key: 'target_subj_huquq', fallback: 'Huquq' },
  { value: 'fizika', key: 'target_subj_fizika', fallback: 'Fizika' },
  { value: 'tarix', key: 'target_subj_tarix', fallback: 'Tarix' },
];

const GRADE_OPTIONS = ['A+', 'A', 'B+', 'B', 'C+'];

interface TargetPickerModalProps {
  open: boolean;
  initial?: StudentTargetData | null;
  onClose: () => void;
  onSaved: (next: StudentTargetData) => void;
}

export default function TargetPickerModal({ open, initial, onClose, onSaved }: TargetPickerModalProps) {
  const { t } = useLang();
  const [examType, setExamType] = useState(initial?.target_exam_type || 'milliy_sertifikat');
  const [subject, setSubject] = useState(initial?.target_subject || 'ona_tili');
  const [grade, setGrade] = useState(initial?.target_grade || 'A+');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      const saved = await api<StudentTargetData>('/api/v1/auth/target/', {
        method: 'PATCH',
        body: JSON.stringify({
          target_exam_type: examType,
          target_subject: subject,
          target_grade: grade,
        }),
      });
      try {
        localStorage.setItem('lms_subject', saved.api_subject);
        localStorage.setItem('active_subject', saved.api_subject);
        window.dispatchEvent(new CustomEvent('subject-changed', { detail: saved.api_subject }));
      } catch {
        /* ignore storage errors */
      }
      onSaved(saved);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('target_save_error', "Maqsadni saqlab bo'lmadi."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      title={t('target_modal_title', 'Imtihon maqsadini tanlang')}
      subtitle={t('target_modal_subtitle', 'Bosh sahifa va tavsiya etiladigan imtihonlar shu tanlovga moslashtiriladi.')}
      maxWidth={560}
      onClose={() => {
        if (!saving) onClose();
      }}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={saving}>
            {t('cancel', 'Bekor qilish')}
          </button>
          <button type="submit" form="student-target-form" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={saving}>
            <Check size={15} aria-hidden />
            <span>{saving ? t('saving', 'Saqlanmoqda...') : t('target_save_btn', 'Maqsadni saqlash')}</span>
          </button>
        </>
      }
    >
      {error && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>
        </div>
      )}
      <form id="student-target-form" onSubmit={(e) => void handleSubmit(e)} style={{ display: 'grid', gap: 18 }}>
        <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
          <legend style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800, marginBottom: 10 }}>
            <Target size={15} aria-hidden /> {t('target_exam_type_label', 'Imtihon turi')}
          </legend>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8 }}>
            {EXAM_TYPE_OPTIONS.map((opt) => {
              const active = examType === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setExamType(opt.value)}
                  className={`shome-picker-pill${active ? ' is-active' : ''}`}
                >
                  {t(opt.key, opt.fallback)}
                </button>
              );
            })}
          </div>
        </fieldset>

        <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
          <legend style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800, marginBottom: 10 }}>
            <BookOpen size={15} aria-hidden /> {t('target_subject_label', 'Asosiy fan')}
          </legend>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(115px, 1fr))', gap: 8 }}>
            {SUBJECT_OPTIONS.map((opt) => {
              const active = subject === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSubject(opt.value)}
                  className={`shome-picker-pill${active ? ' is-active' : ''}`}
                >
                  {t(opt.key, opt.fallback)}
                </button>
              );
            })}
          </div>
        </fieldset>

        <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
          <legend style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800, marginBottom: 10 }}>
            <Award size={15} aria-hidden /> {t('target_grade_label', 'Maqsad daraja')}
          </legend>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {GRADE_OPTIONS.map((g) => {
              const active = grade === g;
              return (
                <button
                  key={g}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setGrade(g)}
                  className={`shome-picker-pill shome-picker-pill--grade${active ? ' is-active' : ''}`}
                >
                  {g}
                </button>
              );
            })}
          </div>
        </fieldset>
      </form>
    </Modal>
  );
}
