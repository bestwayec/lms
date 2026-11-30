import { useRef, useState, type FormEvent } from 'react';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { Panel } from '../lib/api';

type KeyChoice = { id?: number; text: string; is_correct: boolean };

/** Correct a wrong answer key on an answered test; the server regrades every finished attempt. */
export default function KeyCorrection({ testId, question, onClose, onDone }: {
  testId: string;
  question: Record<string, unknown>;
  onClose: () => void;
  onDone: () => void;
}) {
  const { t } = useLang();
  const qid = Number(question.id);
  const isText = String(question.question_type) === 'text';
  const choices = ((question.choices as KeyChoice[]) || []).filter((c) => c.id);
  const [selected, setSelected] = useState<number[]>(choices.filter((c) => c.is_correct).map((c) => Number(c.id)));
  const [text, setText] = useState(String(question.correct_text ?? ''));
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [notify, setNotify] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [outcome, setOutcome] = useState<{ regraded: number; changed: number } | null>(null);
  const sending = useRef(false);
  const phrase = `CORRECT KEY ${qid}`;
  const ready = reason.trim().length >= 10 && confirmation === phrase && Boolean(password)
    && (isText ? text.trim().length > 0 : selected.length > 0);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError('');
    try {
      setOutcome(await Panel.correctAnswerKey(testId, qid, {
        ...(isText ? { correct_text: text } : { correct_choice_ids: selected }),
        reason, confirmation, password, notify,
      }));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setPassword('');
      sending.current = false;
      setBusy(false);
    }
  }

  return <Modal open title={t('kc_title')} subtitle={String(question.text ?? '').slice(0, 120)} maxWidth={600}
    onClose={() => { if (busy) return; if (outcome) onDone(); else onClose(); }}
    footer={outcome ? <button className="btn primary" type="button" onClick={onDone}>{t('close')}</button> : <>
      <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('cancel')}</button>
      <button className="btn danger" type="submit" form="key-correction" disabled={busy || !ready}>
        {busy ? t('pt_processing') : t('kc_submit')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    {outcome ? <Alert tone="success">{t('kc_done').replace('{regraded}', String(outcome.regraded)).replace('{changed}', String(outcome.changed))}</Alert>
      : <form id="key-correction" className="pt-deletion-form" onSubmit={submit}>
        <Alert tone="warning">{t('kc_hint')}</Alert>
        {isText ? <>
          <label htmlFor="kc-text">{t('kc_correct_text')}</label>
          <input id="kc-text" maxLength={255} value={text} onChange={(e) => setText(e.target.value)} />
        </> : <fieldset className="kc-choices">
          <legend>{t('kc_correct_choices')}</legend>
          {choices.map((c) => <label key={c.id} className="lesson-editor__check">
            <input type="checkbox" checked={selected.includes(Number(c.id))}
              onChange={(e) => setSelected((prev) => e.target.checked ? [...prev, Number(c.id)] : prev.filter((x) => x !== Number(c.id)))} />
            {c.text}
          </label>)}
        </fieldset>}
        <label htmlFor="kc-reason">{t('pt_delete_reason', 'Administrative reason')}</label>
        <textarea id="kc-reason" rows={2} minLength={10} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} />
        <label htmlFor="kc-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}</label>
        <input id="kc-confirm" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
        <label htmlFor="kc-password">{t('pt_delete_password', 'Current password')}</label>
        <input id="kc-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <label className="lesson-editor__check"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> {t('ta_notify')}</label>
      </form>}
  </Modal>;
}
