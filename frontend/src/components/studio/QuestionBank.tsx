import { useEffect, useState } from 'react';
import { Alert, Modal } from '../ui';
import { useLang } from '../../i18n/LangContext';
import { BLOCK_TYPES, StudioApi, type BankItem } from '../../lib/studio';

/** Reuse questions (with their answer keys) from the teacher's own Studio tests. */
export default function QuestionBank({ subject, excludeTest, onClose, onInsert }: {
  subject: string;
  excludeTest?: number;
  onClose: () => void;
  onInsert: (items: BankItem[]) => void;
}) {
  const { t } = useLang();
  const [q, setQ] = useState('');
  const [type, setType] = useState('');
  const [items, setItems] = useState<BankItem[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [error, setError] = useState('');

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      StudioApi.bank({ subject, q, type, exclude_test: excludeTest })
        .then((r) => { if (current) { setItems(r.results); setError(''); } })
        .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
  }, [subject, q, type, excludeTest, t]);

  const toggle = (id: string) => setPicked((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const visible = items ?? [];
  const allVisible = visible.length > 0 && visible.every((i) => picked.has(i.id));

  return <Modal open title={t('studio_bank_title')} subtitle={t('studio_bank_subtitle')} maxWidth={760} onClose={onClose}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose}>{t('cancel')}</button>
      <button type="button" className="btn primary" disabled={!picked.size}
        onClick={() => onInsert(visible.filter((i) => picked.has(i.id)))}>
        {t('studio_bank_insert').replace('{n}', String(picked.size))}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <div className="pu-filters">
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('studio_bank_search')} aria-label={t('studio_bank_search')} />
      <select value={type} onChange={(e) => setType(e.target.value)} aria-label={t('studio_bank_type')}>
        <option value="">{t('studio_bank_type')}</option>
        {BLOCK_TYPES.filter((b) => b !== 'gap').map((b) => <option key={b} value={b}>{t(`studio_type_${b}`, b)}</option>)}
      </select>
    </div>
    {items === null ? <p role="status">{t('loading')}</p> : !visible.length ? <p className="muted">{t('studio_bank_empty')}</p> : <>
      <label className="lesson-editor__check studio-bank__all">
        <input type="checkbox" checked={allVisible}
          onChange={() => setPicked(allVisible ? new Set() : new Set(visible.map((i) => i.id)))} /> {t('studio_bank_all')}
      </label>
      <ul className="studio-bank">{visible.map((item) => <li key={item.id}>
        <label>
          <input type="checkbox" checked={picked.has(item.id)} onChange={() => toggle(item.id)} />
          <span className="studio-bank__body">
            <span className="studio-bank__text">{item.question.text || '—'}</span>
            <span className="muted small">{t(`studio_type_${item.type}`, item.type)} · {item.test_title}
              {item.question.answer ? ` · ${t('answer', 'Kalit')}: ${item.question.answer}` : ` · ${t('studio_report_missing', 'Javob kaliti yo‘q')}`}</span>
          </span>
        </label>
      </li>)}</ul>
    </>}
  </Modal>;
}
