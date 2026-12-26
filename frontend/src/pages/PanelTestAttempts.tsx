import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { Alert, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useLang } from '../i18n/LangContext';
import { Panel, Resources, type AdminAttemptPage, type AdminAttemptReview } from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';
import { formatDisplayEmail } from '../lib/displayIdentity';
import { validateDestructiveConfirmation } from '../lib/panelGovernance';

type Action = 'void' | 'regrade' | 'terminate';

/** Superadmin attempt review: void invalid attempts, terminate active attempts, and regrade with an audit trail. */
export default function PanelTestAttempts() {
  const { id = '' } = useParams();
  const [searchParams] = useSearchParams();
  const { t } = useLang();
  const [data, setData] = useState<AdminAttemptPage>();
  const [status, setStatus] = useState(searchParams.get('status') || '');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      Panel.testAttempts(id, { status, q, page }).then((r) => { if (current) { setData(r); setError(''); } })
        .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    }, 200);
    return () => { current = false; window.clearTimeout(timer); };
  }, [id, status, q, page, reload, t]);

  return (
    <div className="st-panel-page pu-page">
      <p><Link to="/panel/tests">← {t('back')}</Link></p>
      <header className="st-panel-header">
        <div>
          <h1>{t('ta_title')}{data ? `: ${data.test.title}` : ''}</h1>
        </div>
        <div className="gx-page-actions">
          <Link className="btn secondary sm" to="/panel/resources?resource=student_answers">
            {t('panel_grade_correction_nav')}
          </Link>
          <Link className="btn secondary sm" to="/panel/resources?resource=manual_results">
            {t('panel_manual_results_nav')}
          </Link>
        </div>
      </header>

      {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
      <div className="pu-filters">
        <input
          type="search"
          aria-label={t('panel_search_users')}
          placeholder={t('panel_search_users')}
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }}
        />
        <select aria-label={t('status_header')} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">{t('status_header')}</option>
          {['completed', 'timeout', 'pending_grading', 'in_progress', 'voided'].map((s) => (
            <option key={s} value={s}>{t(`ta_status_${s}`)}</option>
          ))}
        </select>
      </div>
      {!data ? <p role="status">{t('loading')}</p> : !data.results.length ? <p className="muted">{t('ta_empty')}</p> : (
        <div className="pu-list">
          {data.results.map((a) => (
            <article key={a.id} className="ta-row">
              <div className="pu-row__identity">
                <strong>{a.student.name}</strong>
                <small>{formatDisplayEmail(a.student.email, t('tg_user_badge'))}</small>
              </div>
              <span className={`badge ${a.voided_at ? 'rose' : a.status === 'in_progress' ? 'amber' : 'green'}`}>
                {t(`ta_status_${a.voided_at ? 'voided' : a.status}`)}
              </span>
              <span>{a.percentage !== null ? `${a.score}/${a.max_score} · ${a.percentage}%` : '—'}</span>
              <small>{formatDateDMY(a.completed_at || a.started_at)}</small>
              <button type="button" className="btn sm" onClick={() => setSelected(a.id)}>{t('ta_review')}</button>
            </article>
          ))}
        </div>
      )}
      {data && data.total_pages > 1 && (
        <nav className="pt-pager" aria-label={t('ta_title')}>
          <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('pt_prev')}</button>
          <span>{data.page} / {data.total_pages} · {data.total}</span>
          <button type="button" className="btn" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{t('pt_next')}</button>
        </nav>
      )}
      {selected !== null && (
        <AttemptReview
          attemptId={selected}
          onClose={() => setSelected(null)}
          onChanged={(message) => { setNotice(message); setReload((n) => n + 1); }}
        />
      )}
    </div>
  );
}

function AttemptReview({ attemptId, onClose, onChanged }: { attemptId: number; onClose: () => void; onChanged: (m: string) => void }) {
  const { t } = useLang();
  const { user } = useAuth();
  const [review, setReview] = useState<AdminAttemptReview>();
  const [action, setAction] = useState<Action | null>(null);
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [notify, setNotify] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sending = useRef(false);

  const load = useCallback(() => {
    Panel.attemptReview(attemptId).then(setReview).catch((e: unknown) => setError(e instanceof Error ? e.message : t('error')));
  }, [attemptId, t]);
  useEffect(() => { load(); }, [load]);

  const phrase = action
    ? (action === 'terminate' ? `TERMINATE ATTEMPT ${attemptId}` : `${action.toUpperCase()} ${attemptId}`)
    : '';
  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });
  const ready = Boolean(action && validation.valid);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!action || !ready || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError('');
    try {
      if (action === 'terminate') {
        await Resources.confirmAction('attempts', attemptId, 'terminate_attempt', {
          reason: reason.trim(),
          confirmation,
          password,
        });
        setAction(null);
        setReason('');
        setConfirmation('');
        load();
        onChanged(t('panel_attempt_terminated'));
      } else {
        const r = await Panel.attemptAction(attemptId, {
          action,
          reason: reason.trim(),
          confirmation,
          password,
          notify,
        });
        setReview(r.review);
        setAction(null);
        setReason('');
        setConfirmation('');
        onChanged(t(action === 'void' ? 'ta_done_void' : 'ta_done_regrade'));
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setPassword('');
      sending.current = false;
      setBusy(false);
    }
  }

  const result = review?.result;
  const isInProgress = Boolean(review && review.attempt.status === 'in_progress' && !review.attempt.voided_at);
  return (
    <Modal
      open
      title={t('ta_review')}
      subtitle={review ? `${review.attempt.student.name} · #${attemptId}` : `#${attemptId}`}
      maxWidth={680}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('close')}</button>
          {action && (
            <button
              className={`btn ${action === 'regrade' ? 'primary' : 'danger'}`}
              type="submit"
              form="attempt-action"
              disabled={busy || !ready}
            >
              {busy
                ? t('pt_processing')
                : action === 'terminate'
                  ? t('panel_stop_active_attempts')
                  : t(`ta_${action}`)}
            </button>
          )}
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      {!review ? <p role="status">{t('loading')}</p> : (
        <div className="tm-sections">
          {review.attempt.voided_at && <Alert tone="warning">{t('ta_voided_note')} {review.attempt.void_reason}</Alert>}
          {result && (
            <dl className="pt-preview">
              <dt>{t('ta_score')}</dt><dd>{String(result.score)}/{String(result.max_score)} ({String(result.percentage)}%)</dd>
              <dt>{t('ta_correct')}</dt><dd>{String(result.correct_answers)}/{String(result.total_questions)}</dd>
              <dt>{t('status_header')}</dt><dd>{t(`ta_status_${review.attempt.voided_at ? 'voided' : review.attempt.status}`)}</dd>
            </dl>
          )}
          <section aria-labelledby="ta-answers">
            <h3 id="ta-answers" className="tm-heading">{t('ta_answers')}</h3>
            <ol className="ta-answers">
              {review.answers.map((a) => (
                <li key={a.question_id}>
                  <span className="ta-answers__q">{a.question}</span>
                  <span className={a.is_correct ? 'ta-ok' : a.is_correct === false ? 'ta-bad' : 'muted'}>
                    {(a.selected.join(', ') || a.text_answer || '—')}
                  </span>
                </li>
              ))}
            </ol>
          </section>
          {review.history.length > 0 && (
            <section aria-labelledby="ta-history">
              <h3 id="ta-history" className="tm-heading">{t('ta_history')}</h3>
              <ul className="tm-list">
                {review.history.map((h, i) => (
                  <li key={i}>
                    {formatDateDMY(h.created_at)} · {t(`ta_event_${h.action.replace('attempt.', '')}`, h.action)} · {h.reason}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!action && (
            <div className="tm-actions">
              {review.can_regrade && (
                <button className="btn secondary sm" type="button" onClick={() => setAction('regrade')}>
                  {t('ta_regrade')}
                </button>
              )}
              {review.can_void && (
                <button className="btn danger sm" type="button" onClick={() => setAction('void')}>
                  {t('ta_void')}
                </button>
              )}
              {isInProgress && user?.is_superuser && (
                <button className="btn danger sm" type="button" onClick={() => setAction('terminate')}>
                  {t('panel_stop_active_attempts')}
                </button>
              )}
            </div>
          )}
          {action && (
            <div>
              <Alert tone={action === 'regrade' ? 'info' : 'warning'}>
                {action === 'terminate' ? t('rc_impact_terminate_attempt') : t(`ta_${action}_hint`)}
              </Alert>
              <PanelConfirmationSection
                formId="attempt-action"
                targetLabel={`${review.attempt.student.name} · #${attemptId}`}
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
                  action !== 'terminate' ? (
                    <label className="lesson-editor__check">
                      <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> {t('ta_notify')}
                    </label>
                  ) : null
                }
                onSubmit={submit}
              />
              <div style={{ marginTop: 8 }}>
                <button type="button" className="btn ghost sm" onClick={() => setAction(null)} disabled={busy}>{t('cancel')}</button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
