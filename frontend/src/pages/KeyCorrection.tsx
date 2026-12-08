import { useRef, useState, type FormEvent } from 'react';
import { Alert, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useLang } from '../i18n/LangContext';
import { Panel } from '../lib/api';
import { validateDestructiveConfirmation } from '../lib/panelGovernance';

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

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });
  const ready = validation.valid && (isText ? text.trim().length > 0 : selected.length > 0);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError('');
    try {
      setOutcome(await Panel.correctAnswerKey(testId, qid, {
        ...(isText ? { correct_text: text } : { correct_choice_ids: selected }),
        reason: reason.trim(),
        confirmation,
        password,
        notify,
      }));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setPassword('');
      sending.current = false;
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={t('kc_title')}
      subtitle={String(question.text ?? '').slice(0, 120)}
      maxWidth={620}
      onClose={() => { if (busy) return; if (outcome) onDone(); else onClose(); }}
      footer={
        outcome ? (
          <button className="btn primary" type="button" onClick={onDone}>{t('close')}</button>
        ) : (
          <>
            <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('cancel')}</button>
            <button className="btn danger" type="submit" form="key-correction" disabled={busy || !ready}>
              {busy ? t('pt_processing') : t('kc_submit')}
            </button>
          </>
        )
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      {outcome ? (
        <Alert tone="success">
          {t('kc_done').replace('{regraded}', String(outcome.regraded)).replace('{changed}', String(outcome.changed))}
        </Alert>
      ) : (
        <>
          <div style={{ marginBottom: 12 }}><Alert tone="warning">{t('kc_hint')}</Alert></div>
          <PanelConfirmationSection
            formId="key-correction"
            targetLabel={`#${qid}`}
            phrase={phrase}
            reason={reason}
            onReasonChange={setReason}
            confirmation={confirmation}
            onConfirmationChange={setConfirmation}
            password={password}
            onPasswordChange={setPassword}
            passwordRequired
            busy={busy}
            extraFields={
              <>
                {isText ? (
                  <label htmlFor="kc-text">
                    <span>{t('kc_correct_text')}</span>
                    <input id="kc-text" type="text" maxLength={255} value={text} onChange={(e) => setText(e.target.value)} />
                  </label>
                ) : (
                  <fieldset className="kc-choices">
                    <legend>{t('kc_correct_choices')}</legend>
                    {choices.map((c) => (
                      <label key={c.id} className="lesson-editor__check">
                        <input
                          type="checkbox"
                          checked={selected.includes(Number(c.id))}
                          onChange={(e) => setSelected((prev) => e.target.checked ? [...prev, Number(c.id)] : prev.filter((x) => x !== Number(c.id)))}
                        />
                        {c.text}
                      </label>
                    ))}
                  </fieldset>
                )}
                <label className="lesson-editor__check">
                  <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> {t('ta_notify')}
                </label>
              </>
            }
            onSubmit={submit}
          />
        </>
      )}
    </Modal>
  );
}
