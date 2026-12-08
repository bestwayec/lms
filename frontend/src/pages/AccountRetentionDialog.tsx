import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Alert, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useLang } from '../i18n/LangContext';
import { Panel, type AccountAnonymizationReview, type PanelUser, type TeacherReassignmentPreview } from '../lib/api';
import { validateDestructiveConfirmation } from '../lib/panelGovernance';

type Kind = 'anonymize' | 'reassign';

/**
 * Account retention workflows. The server decides eligibility, enforces
 * re-authentication and records every change in the administrative audit log.
 */
export default function AccountRetentionDialog({ kind, user, close, done }: {
  kind: Kind;
  user: PanelUser;
  close: () => void;
  done: (message: string) => void;
}) {
  const { t } = useLang();
  const [anon, setAnon] = useState<AccountAnonymizationReview>();
  const [reassign, setReassign] = useState<TeacherReassignmentPreview>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [destination, setDestination] = useState('');
  const submitting = useRef(false);
  const phrase = `ANONYMIZE ${user.id}`;
  const formId = `account-${kind}-${user.id}`;
  const name = user.full_name || user.email;

  useEffect(() => {
    let current = true;
    const request = kind === 'anonymize'
      ? Panel.accountAnonymization(user.id).then((r) => { if (current) setAnon(r); })
      : Panel.teacherReassignment(user.id).then((r) => { if (current) setReassign(r); });
    request.catch((err: unknown) => { if (current) setError(err instanceof Error ? err.message : t('error')); });
    return () => { current = false; };
  }, [kind, user.id, t]);

  const anonValidation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });

  const ready = kind === 'anonymize'
    ? Boolean(anon?.eligible && anonValidation.valid)
    : Boolean(destination && reason.trim().length >= 10 && reason.trim().length <= 500);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      if (kind === 'anonymize') {
        await Panel.anonymizeAccount(user.id, { reason: reason.trim(), confirmation, password });
        done(t('ar_done_anonymize'));
      } else {
        await Panel.reassignTeacherResources(user.id, { destination_id: Number(destination), reason: reason.trim() });
        done(t('ar_done_reassign'));
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
      setPassword('');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  const loaded = kind === 'anonymize' ? anon : reassign;
  const canSubmit = kind === 'anonymize' ? anon?.eligible : Boolean(reassign?.candidates.length) && Boolean(
    reassign && (reassign.owned.groups || reassign.owned.tests || reassign.owned.courses),
  );

  return (
    <Modal
      open
      title={t(kind === 'anonymize' ? 'ar_anonymize_title' : 'ar_reassign_title')}
      subtitle={`${name} (${user.email})`}
      maxWidth={580}
      onClose={() => { if (!busy) close(); }}
      footer={
        <>
          <button className="btn secondary" type="button" onClick={close} disabled={busy}>{t('pt_cancel')}</button>
          {canSubmit && (
            <button
              className={`btn ${kind === 'anonymize' ? 'danger' : 'primary'}`}
              type="submit"
              form={formId}
              disabled={busy || !ready}
            >
              {busy ? t('pt_processing') : t(kind === 'anonymize' ? 'ar_anonymize_submit' : 'ar_reassign_submit')}
            </button>
          )}
        </>
      }
    >
      {!loaded && !error && <p role="status">{t('loading')}</p>}
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}

      {kind === 'anonymize' && anon && (
        <>
          <dl className="pt-preview">
            <dt>{t('pt_delete_attempts')}</dt><dd>{anon.retained.attempts}</dd>
            <dt>{t('pt_delete_results')}</dt><dd>{anon.retained.results}</dd>
            <dt>{t('ar_submissions')}</dt><dd>{anon.retained.submissions}</dd>
            <dt>{t('ar_payments')}</dt><dd>{anon.retained.payments}</dd>
          </dl>
          <Alert tone={anon.eligible ? 'warning' : 'info'}>{t(anon.eligible ? 'ar_anonymize_hint' : `ar_code_${anon.code}`)}</Alert>
        </>
      )}

      {kind === 'reassign' && reassign && (
        <>
          <dl className="pt-preview">
            <dt>{t('groups')}</dt><dd>{reassign.owned.groups}</dd>
            <dt>{t('tests')}</dt><dd>{reassign.owned.tests}</dd>
            <dt>{t('ar_courses')}</dt><dd>{reassign.owned.courses}</dd>
          </dl>
          <Alert tone="info">
            {t(
              reassign.owned.groups || reassign.owned.tests || reassign.owned.courses
                ? (reassign.candidates.length ? 'ar_reassign_hint' : 'ar_no_candidates')
                : 'ar_nothing_owned',
            )}
          </Alert>
        </>
      )}

      {canSubmit && kind === 'anonymize' && (
        <PanelConfirmationSection
          formId={formId}
          targetLabel={`${name} (${user.email})`}
          phrase={phrase}
          reason={reason}
          onReasonChange={setReason}
          confirmation={confirmation}
          onConfirmationChange={setConfirmation}
          password={password}
          onPasswordChange={setPassword}
          passwordRequired
          busy={busy}
          onSubmit={submit}
        />
      )}

      {canSubmit && kind === 'reassign' && reassign && (
        <form className="pt-deletion-form" id={formId} onSubmit={submit}>
          <label htmlFor={`${formId}-dest`}>
            <span>{t('ar_destination')}</span>
            <select id={`${formId}-dest`} required disabled={busy} value={destination} onChange={(e) => setDestination(e.target.value)}>
              <option value="">{t('tm_choose_owner')}</option>
              {reassign.candidates.map((c) => <option key={c.id} value={c.id}>{c.name} · {c.email}</option>)}
            </select>
          </label>
          <label htmlFor={`${formId}-reason`}>
            <span>{t('pt_delete_reason')}</span>
            <textarea
              id={`${formId}-reason`}
              rows={3}
              minLength={10}
              maxLength={500}
              required
              disabled={busy}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
        </form>
      )}
    </Modal>
  );
}
