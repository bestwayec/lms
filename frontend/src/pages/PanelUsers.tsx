import { useEffect, useState, useRef, type FormEvent } from 'react';
import { Ellipsis, Search } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { Alert, ConfirmDialog, Dropdown, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { Panel, type AccountLifecycleAction, type AccountResolution, type PanelUser } from '../lib/api';
import { formatDate } from '../lib/billingPanelGames';
import AccountRetentionDialog from './AccountRetentionDialog';
import PermanentDeletionReview from './PermanentDeletionReview';

const subjects = ['uzbek', 'english', 'chemistry', 'biology', 'law'];
type UsersPage = Awaited<ReturnType<typeof Panel.users>>;
type AccountOperation = 'transfer' | 'telegram' | 'quota';
type Action = { kind: 'details' | 'subscription' | 'status' | 'deletion' | 'anonymize' | 'reassign' | 'sheet' | 'retire_service' | AccountOperation; user: PanelUser };
type Lifecycle = { action: AccountLifecycleAction; ids: number[] };

function displayName(user: PanelUser) {
  return user.full_name || user.email;
}

export default function PanelUsers() {
  const { t } = useLang();
  const { user: actor } = useAuth();
  const [searchParams] = useSearchParams();
  const [filters, setFilters] = useState({ q: searchParams.get('q') || '', role: searchParams.get('role') || '', status: '', joined: '', plan: '', center: '', subject: '' });
  const [page, setPage] = useState(1);
  const [data, setData] = useState<UsersPage>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [reload, setReload] = useState(0);
  const [action, setAction] = useState<Action>();
  const [statusBusy, setStatusBusy] = useState(false);
  const [selected, setSelected] = useState<number[]>([]);
  const [lifecycle, setLifecycle] = useState<Lifecycle>();
  const [filtersExpanded, setFiltersExpanded] = useState(Boolean(searchParams.get('role')));

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      Panel.users({ ...filters, page: String(page) }).then((result) => {
        if (current) { setData(result); setError(''); }
      }).catch((err: unknown) => {
        if (current) setError(err instanceof Error ? err.message : t('error'));
      }).finally(() => { if (current) setLoading(false); });
    }, 200);
    return () => { current = false; window.clearTimeout(timer); };
  }, [filters, page, reload, t]);

  function changeFilter(key: keyof typeof filters, value: string) {
    setLoading(true);
    setFilters((previous) => ({ ...previous, [key]: value }));
    setPage(1);
    setSelected([]);
  }

  function changed(msg: string) {
    setMessage(msg);
    setSelected([]);
    setAction(undefined);
    setReload((count) => count + 1);
  }

  const editable = (user: PanelUser) => !user.is_system_account && !user.anonymized_at && actor?.id !== user.id && (actor?.is_superuser || (!user.is_superuser && user.role !== 'admin'));
  const options = {
    role: data?.roles.map((r) => [r.value, r.label]) ?? [],
    status: [['active', t('panel_active')], ['blocked', t('panel_blocked')], ['anonymized', t('ar_anonymized')]],
    plan: [['free', 'Free'], ['pro', 'PRO'], ['premium', 'Premium']],
    center: data?.centers?.map((center) => [String(center.id), center.name]) ?? [],
    subject: subjects.map((subject) => [subject, t(`subject_${subject}`, subject)]),
    joined: [['today', t('panel_joined_today')], ['7d', t('panel_joined_7d')], ['30d', t('panel_joined_30d')]],
  };
  const filterLabels = { role: t('role'), status: t('status_header'), plan: t('pu_subscription', 'Subscription'), center: t('enterprise_title'), subject: t('subject'), joined: t('panel_joined') };

  const eligible = (user: PanelUser) => editable(user) && ['student', 'teacher'].includes(user.role);
  const accountItems = (user: PanelUser) => [
    { id: 'details', label: t('pu_account', 'Account details'), onClick: () => setAction({ kind: 'details', user }) },
    ...(user.is_system_account ? [] : [{ id: 'subscription', label: t('pu_subscription', 'Subscription'), onClick: () => setAction({ kind: 'subscription', user }) }]),
    ...(user.is_system_account && actor?.is_superuser && actor.id !== user.id
      ? [{ id: 'retire_service', danger: true, label: t('pu_retire_service', 'Retire / replace service account'), onClick: () => setAction({ kind: 'retire_service', user }) }]
      : []),
    ...(editable(user) ? [{ id: 'status', danger: user.is_active, label: t(user.is_active ? 'panel_block' : 'panel_unblock'), onClick: () => setAction({ kind: 'status', user }) }] : []),
    ...((eligible(user) || user.is_system_account) ? [{
      id: 'deletion', danger: !user.is_system_account, label: t('pu_delete_review', 'Review account deletion'), onClick: () => setAction({ kind: 'deletion', user }),
    }] : []),
    ...(editable(user) && user.role === 'teacher' && !user.anonymized_at ? [{
      id: 'reassign', label: t('ar_reassign_title'), onClick: () => setAction({ kind: 'reassign', user }),
    }] : []),
    ...(editable(user) && ['student', 'teacher'].includes(user.role) && !user.anonymized_at ? [{
      id: 'anonymize', danger: true, label: t('ar_anonymize_title'), onClick: () => setAction({ kind: 'anonymize', user }),
    }] : []),
    ...(editable(user) && user.is_active && user.role === 'student' ? [{
      id: 'transfer', label: t('pu_transfer', 'Transfer classroom membership'), onClick: () => setAction({ kind: 'transfer', user }),
    }] : []),
    ...(editable(user) && user.telegram_status && user.telegram_status !== 'unlinked' ? [{
      id: 'telegram', label: t('pu_telegram_unlink', 'Disconnect Telegram'), onClick: () => setAction({ kind: 'telegram', user }),
    }] : []),
    ...(user.is_active && user.role === 'teacher' ? [{
      id: 'quota', label: t('pu_teacher_licenses', 'Teacher licenses'), onClick: () => setAction({ kind: 'quota', user }),
    }] : []),
  ];
  const resolve = (user: PanelUser, kind: AccountResolution) => {
    if (kind === 'archive' || kind === 'restore' || kind === 'revoke_sessions') {
      setAction(undefined);
      setLifecycle({ action: kind, ids: [user.id] });
    } else {
      setAction({ kind, user });
    }
  };

  return <div className="pu-page">
    <header className="gx-page-header"><h1>{t('users')}</h1></header>
    {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
    {message && <Alert tone="success" onClose={() => setMessage('')}>{message}</Alert>}
    <div className={`gx-management-filters pu-filters${filtersExpanded ? ' is-expanded' : ''}`}>
      <label className="gx-management-filters__search">{t('panel_search_users')}
        <span><Search size={16} aria-hidden /><input type="search" placeholder={t('next93_user_search_hint')}
          value={filters.q} onChange={(event) => changeFilter('q', event.target.value)} /></span>
      </label>
      <button className="btn pu-filters__toggle" type="button" aria-expanded={filtersExpanded} aria-controls="user-filters"
        onClick={() => setFiltersExpanded(!filtersExpanded)}>{t('next92_filters')}</button>
      <div className="pu-filters__choices" id="user-filters">
        {(Object.keys(options) as (keyof typeof options)[]).map((key) => <label key={key}>{filterLabels[key]}
          <select value={filters[key]} onChange={(event) => changeFilter(key, event.target.value)}>
            <option value="">{t('next93_all')}</option>
            {options[key].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>)}
      </div>
    </div>
    {selected.length > 0 && <div className="pu-bulk" aria-label={t('next93_resolution_actions')}>
      <strong>{t('next93_selected').replace('{n}', String(selected.length))}</strong>
      {(['archive', 'restore', 'revoke_sessions'] as const).map((kind) =>
        <button className="btn secondary sm" key={kind} type="button"
          onClick={() => setLifecycle({ action: kind, ids: selected })}>{t(`next93_action_${kind}`)}</button>)}
      <button className="btn secondary sm" type="button" onClick={() => setSelected([])}>{t('next93_clear_selection')}</button>
    </div>}
    <section aria-busy={loading}>
      {loading && !data ? <p role="status" className="muted">{t('loading')}</p> : !data?.results.length ? (
        <p className="muted">{t('panel_no_users')}</p>
      ) : <div className="pu-list" role="table" aria-label={t('users')}>
        <div className="pu-list__head" role="row">
          {['users', 'role', 'status_header', 'pu_subscription', 'panel_joined', 'pt_col_actions'].map((label) =>
            <span role="columnheader" key={label}>{t(label)}</span>)}
        </div>
        {data.results.map((user) => <article key={user.id} className="pu-row" role="row" aria-label={displayName(user)}>
          <div className="pu-row__identity" role="cell">
            {actor?.is_superuser && eligible(user) && <input type="checkbox" checked={selected.includes(user.id)}
              aria-label={t('next93_select_user').replace('{name}', displayName(user))}
              onChange={(event) => setSelected(event.target.checked ? [...selected, user.id] : selected.filter((id) => id !== user.id))} />}
            <div><strong>{displayName(user)}</strong><small>{user.email}</small></div>
          </div>
          <span role="cell">{data.roles.find(({ value }) => value === user.role)?.label ?? user.role}</span>
          <span role="cell"><span className={`badge ${user.is_active ? 'green' : 'rose'}`}>
            {t(user.is_system_account ? 'next93_system' : user.anonymized_at ? 'ar_anonymized' : user.is_active ? 'panel_active' : 'panel_blocked')}
          </span></span>
          <span role="cell">{user.plan?.toUpperCase() || 'FREE'}{user.subscription_expires_at && <small>{formatDate(user.subscription_expires_at)}</small>}</span>
          <span className="pu-row__joined" role="cell"><small>{formatDate(user.date_joined)}</small></span>
          <div className="pu-row__actions" role="cell">
            <div className="pu-row__desktop-actions">
              <Dropdown trigger={<span className="btn sm" aria-label={t('pt_col_actions')}><Ellipsis size={18} aria-hidden /></span>}
                items={accountItems(user)} />
            </div>
            <button className="btn secondary sm pu-row__mobile-actions" type="button" aria-label={t('pt_col_actions')} aria-haspopup="dialog"
              onClick={() => setAction({ kind: 'sheet', user })}><Ellipsis size={19} aria-hidden /></button>
          </div>
        </article>)}
      </div>}
    </section>
    {data && data.total_pages > 1 && <nav className="pt-pager" aria-label={t('pu_user_pages', 'User pages')}>
      <button type="button" className="btn" disabled={loading || data.page <= 1} onClick={() => { setLoading(true); setPage(data.page - 1); setSelected([]); }}>{t('pt_prev')}</button>
      <span>{data.page} / {data.total_pages} · {data.total}</span>
      <button type="button" className="btn" disabled={loading || data.page >= data.total_pages} onClick={() => { setLoading(true); setPage(data.page + 1); setSelected([]); }}>{t('pt_next')}</button>
    </nav>}
    {action?.kind === 'sheet' && <Modal open sheet title={t('pt_col_actions')} subtitle={displayName(action.user)} onClose={() => setAction(undefined)}>
      <div className="pu-action-sheet">{accountItems(action.user).map((item) => <button key={item.id} type="button"
        className={`btn ${item.danger ? 'danger' : 'secondary'}`} onClick={item.onClick}>{item.label}</button>)}</div>
    </Modal>}
    {lifecycle && <LifecycleDialog key={`${lifecycle.action}-${lifecycle.ids.join(',')}`} lifecycle={lifecycle}
      onClose={() => setLifecycle(undefined)} onDone={() => { setLifecycle(undefined); changed(t('pu_saved', 'Changes saved.')); }} />}
    {action?.kind === 'details' && <AccountDetails key={action.user.id} user={action.user} editable={Boolean(editable(action.user))}
      roles={data?.roles ?? []} allowAdminRole={Boolean(actor?.is_superuser)} close={() => setAction(undefined)} done={changed} />}
    {action?.kind === 'subscription' && <SubscriptionEditor key={action.user.id} user={action.user} close={() => setAction(undefined)} done={changed} />}
    {action?.kind === 'deletion' && <PermanentDeletionReview resource="account" key={action.user.id}
      target={{ id: action.user.id, title: displayName(action.user) }} onClose={() => setAction(undefined)}
      onResolve={(kind) => resolve(action.user, kind)} onDeleted={() => changed(t('pu_deleted', 'Account permanently deleted.'))} />}
    {(action?.kind === 'anonymize' || action?.kind === 'reassign') && <AccountRetentionDialog key={`${action.kind}-${action.user.id}`}
      kind={action.kind} user={action.user} close={() => setAction(undefined)} done={changed} />}
    {(action?.kind === 'transfer' || action?.kind === 'telegram' || action?.kind === 'quota') && <AccountOperationDialog key={`${action.kind}-${action.user.id}`}
      operation={action.kind} user={action.user} close={() => setAction(undefined)} done={changed} />}
    {action?.kind === 'retire_service' && <RetireServiceAccountDialog key={`retire-${action.user.id}`}
      user={action.user} close={() => setAction(undefined)} done={changed} />}
    <ConfirmDialog open={action?.kind === 'status'} title={t(action?.user.is_active ? 'panel_block' : 'panel_unblock')}
      message={t(action?.user.is_active ? 'panel_confirm_block' : 'panel_confirm_unblock')}
      danger={action?.user.is_active} loading={statusBusy} onClose={() => { if (!statusBusy) setAction(undefined); }}
      onConfirm={async () => {
        if (!action || statusBusy) return;
        setStatusBusy(true);
        try { await Panel.setUserActive(action.user.id, !action.user.is_active); changed(t('pu_saved', 'Changes saved.')); }
        catch (err) { setError(err instanceof Error ? err.message : t('error')); setAction(undefined); }
        finally { setStatusBusy(false); }
      }} />
  </div>;
}

function LifecycleDialog({ lifecycle, onClose, onDone }: {
  lifecycle: Lifecycle; onClose: () => void; onDone: () => void;
}) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const phrase = `${lifecycle.action.replaceAll('_', ' ').toUpperCase()} ${[...lifecycle.ids].sort((a, b) => a - b).join(',')}`;
  const title = t(`next93_action_${lifecycle.action}`);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setError('');
    setBusy(true);
    try {
      await Panel.accountLifecycle({
        ...lifecycle, reason: String(form.get('reason')), confirmation: String(form.get('confirmation')),
        password: String(form.get('password')),
      });
      onDone();
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  return <Modal open title={title} onClose={() => { if (!busy) onClose(); }} footer={<>
    <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
    <button className="btn primary" form="account-lifecycle" type="submit" disabled={busy}>{busy ? t('loading') : title}</button>
  </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form className="pu-form" id="account-lifecycle" onSubmit={submit}>
      <label>{t('pt_delete_reason', 'Administrative reason')}<textarea name="reason" minLength={10} maxLength={500} required /></label>
      <label>{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}
        <input name="confirmation" autoComplete="off" required /></label>
      <label>{t('pt_delete_password', 'Current password')}<input name="password" type="password" autoComplete="current-password" required /></label>
    </form>
  </Modal>;
}

function AccountDetails({ user, editable, allowAdminRole, roles, close, done }: {
  user: PanelUser; editable: boolean; allowAdminRole: boolean; roles: UsersPage['roles']; close: () => void; done: (message: string) => void;
}) {
  const { t } = useLang();
  const [first, setFirst] = useState(user.first_name);
  const [last, setLast] = useState(user.last_name);
  const [role, setRole] = useState(user.role);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !editable) return;
    setBusy(true);
    try {
      if (first !== user.first_name || last !== user.last_name || role !== user.role) {
        await Panel.updateUser(user.id, {
          ...(first !== user.first_name && { first_name: first }),
          ...(last !== user.last_name && { last_name: last }),
          ...(role !== user.role && { role }),
        });
      }
      done(t('pu_saved', 'Changes saved.'));
    } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
    finally { setBusy(false); }
  }
  return <Modal open title={t('pu_account', 'Account details')} subtitle={user.email} onClose={() => { if (!busy) close(); }}
    footer={<><button className="btn" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
      {editable && <button type="submit" form="account-details" disabled={busy} className="btn primary">{t('save')}</button>}</>}>
    {error && <Alert tone="danger">{error}</Alert>}
    {(user.center || user.branch) && <p className="muted">{[user.center, user.branch].filter(Boolean).join(' · ')}</p>}
    {user.telegram_status && <p>{t(`pu_telegram_${user.telegram_status}`, user.telegram_status)}</p>}
    <form className="pu-form" id="account-details" onSubmit={submit}>
      <label>{t('first_name', 'First name')}<input value={first} maxLength={150} readOnly={!editable} onChange={(event) => setFirst(event.target.value)} /></label>
      <label>{t('last_name', 'Last name')}<input value={last} maxLength={150} readOnly={!editable} onChange={(event) => setLast(event.target.value)} /></label>
      <label>{t('role')}<select value={role} disabled={!editable} onChange={(event) => setRole(event.target.value)}>
        {roles.filter(({ value }) => allowAdminRole || value !== 'admin' || value === user.role).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
      </select></label>
    </form>
  </Modal>;
}

function AccountOperationDialog({ operation, user, close, done }: {
  operation: AccountOperation; user: PanelUser; close: () => void; done: (message: string) => void;
}) {
  const { t } = useLang();
  const isTransfer = operation === 'transfer';
  const isQuota = operation === 'quota';
  const [options, setOptions] = useState<Awaited<ReturnType<typeof Panel.studentTransferOptions>>>();
  const [source, setSource] = useState('');
  const [destination, setDestination] = useState('');
  const [quota, setQuota] = useState('pro');
  const [amount, setAmount] = useState(1);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const requestId = useRef<string | undefined>(undefined);
  const ready = Boolean(reason.trim() && (!isTransfer || (source && destination)) && (!isQuota || (amount >= 1 && amount <= 100000)));

  useEffect(() => {
    if (!isTransfer) return;
    let current = true;
    Panel.studentTransferOptions(user.id).then((result) => { if (current) setOptions(result); })
      .catch((err: unknown) => { if (current) setError(err instanceof Error ? err.message : t('error')); });
    return () => { current = false; };
  }, [isTransfer, user.id, t]);

  const title = isTransfer ? t('pu_transfer', 'Transfer classroom membership')
    : isQuota ? t('pu_teacher_licenses', 'Teacher licenses') : t('pu_telegram_unlink', 'Disconnect Telegram');
  return <Modal open title={title} subtitle={displayName(user)} onClose={() => { if (!busy) close(); }}
    footer={<><button type="button" className="btn" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
      <button type="submit" className={`btn ${operation === 'telegram' ? 'danger' : 'primary'}`} form="account-operation" disabled={!ready || busy}>
        {isQuota ? t('pu_allocate_licenses', 'Allocate licenses') : title}
      </button></>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <p>{isTransfer ? t('pu_transfer_retention', 'Previous attendance, assignments, and results stay with the original classroom.')
      : isQuota ? `PRO ${user.teacher_quota?.pro ?? 0} · Premium ${user.teacher_quota?.premium ?? 0}`
        : t('pu_telegram_unlink_info', 'This disconnects Telegram and signs the user out. Linking again requires the normal verification process.')}</p>
    <form id="account-operation" className="pu-form" onSubmit={async (event) => {
      event.preventDefault();
      if (!ready || pending.current) return;
      pending.current = true;
      setBusy(true);
      setError('');
      try {
        if (isTransfer) await Panel.transferStudent(user.id, Number(source), Number(destination), reason);
        else if (isQuota) {
          requestId.current ??= crypto.randomUUID();
          await Panel.allocateTeacherQuota(user.id, { quota_type: quota, amount, reason, request_id: requestId.current });
        }
        else await Panel.disconnectTelegram(user.id, reason);
        done(t('pu_saved', 'Changes saved.'));
      } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
      finally { pending.current = false; setBusy(false); }
    }}>
      {isTransfer && <>
        <label>{t('pu_source_classroom', 'Current classroom')}
          <select required value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="">{t('groups')}</option>
            {options?.memberships.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <label>{t('pu_destination_classroom', 'Destination classroom')}
          <select required value={destination} onChange={(event) => setDestination(event.target.value)}>
            <option value="">{t('groups')}</option>
            {options?.destinations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
      </>}
      {isQuota && <>
        <label>{t('pu_subscription', 'Subscription')}<select value={quota} disabled={busy} onChange={(event) => { requestId.current = undefined; setQuota(event.target.value); }}>
          <option value="pro">PRO</option><option value="premium">Premium</option>
        </select></label>
        <label>{t('pu_license_count', 'Number of licenses')}<input type="number" required min={1} max={100000} value={amount} disabled={busy}
          onChange={(event) => { requestId.current = undefined; setAmount(Number(event.target.value)); }} /></label>
      </>}
      <label>{t('pt_delete_reason', 'Administrative reason')}<textarea required rows={3} maxLength={500} value={reason} disabled={busy}
        onChange={(event) => { requestId.current = undefined; setReason(event.target.value); }} /></label>
    </form>
  </Modal>;
}

function SubscriptionEditor({ user, close, done }: { user: PanelUser; close: () => void; done: (message: string) => void }) {
  const { t } = useLang();
  const [plan, setPlan] = useState('pro');
  const [days, setDays] = useState(30);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [history, setHistory] = useState<Awaited<ReturnType<typeof Panel.subscriptionHistory>>>();
  const requestId = useRef<string | undefined>(undefined);
  const inFlight = useRef(false);
  useEffect(() => {
    let current = true;
    Panel.subscriptionHistory(user.id).then((result) => { if (current) setHistory(result); })
      .catch((err: unknown) => { if (current) setError(err instanceof Error ? err.message : t('error')); });
    return () => { current = false; };
  }, [user.id, t]);

  async function update(revoke: boolean) {
    if (!reason.trim() || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      if (revoke) {
        await Panel.revokeSubscription(user.id, reason);
        done(t('pu_saved', 'Changes saved.'));
      } else {
        requestId.current ??= crypto.randomUUID();
        const result = await Panel.grantSubscription(user.id, { plan_type: plan, days, reason, request_id: requestId.current });
        done(result.message);
      }
    } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
    finally { inFlight.current = false; setBusy(false); }
  }

  return <Modal open title={t('pu_subscription', 'Subscription')} subtitle={displayName(user)} onClose={() => { if (!busy) close(); }}
    footer={<><button className="btn" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
      {user.subscription_active && <button className="btn danger" type="button" disabled={busy || !reason.trim()} onClick={() => void update(true)}>{t('pu_revoke', 'Revoke subscription')}</button>}
      <button className="btn primary" type="submit" form="account-subscription" disabled={busy || !reason.trim()}>{t('pu_grant', 'Grant or extend')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <p>{user.plan?.toUpperCase() || 'FREE'}{user.subscription_expires_at && <> · {formatDate(user.subscription_expires_at)}</>}</p>
    <form className="pu-form" id="account-subscription" onSubmit={(event) => { event.preventDefault(); void update(false); }}>
      <label>{t('pu_subscription', 'Subscription')}<select value={plan} disabled={busy} onChange={(event) => { requestId.current = undefined; setPlan(event.target.value); }}><option value="pro">PRO</option><option value="premium">Premium</option></select></label>
      <label>{t('pu_duration_days', 'Duration in days')}<input type="number" min={1} max={3650} required value={days} disabled={busy} onChange={(event) => { requestId.current = undefined; setDays(Number(event.target.value)); }} /></label>
      <label>{t('pt_delete_reason', 'Administrative reason')}<textarea rows={3} maxLength={500} required value={reason} disabled={busy} onChange={(event) => { requestId.current = undefined; setReason(event.target.value); }} /></label>
    </form>
    <h3>{t('pu_subscription_history', 'Subscription history')}</h3>
    {history?.history.length ? <ul className="pu-history">{history.history.map((entry, index) => <li key={`${entry.created_at}-${index}`}>
      <strong>{t(`pu_event_${entry.action}`, entry.action)}{entry.details.plan && ` · ${entry.details.plan.toUpperCase()}`}</strong>
      <small>{formatDate(entry.created_at)}{entry.details.reason && ` · ${entry.details.reason}`}</small>
    </li>)}</ul> : <p className="muted">{history ? t('pu_no_history', 'No subscription activity yet.') : t('loading')}</p>}
    {history && <>
      <h3>{t('pu_verified_payments', 'Verified platform payments')}</h3>
      {history.verified_payments?.length ? <ul className="pu-history">{history.verified_payments.map((payment) => <li key={payment.id}>
        <strong>{payment.plan_name} · {payment.amount} {payment.currency}</strong>
        <small>{formatDate(payment.created_at)} · {t(`pu_payment_${payment.status}`, payment.status)}</small>
      </li>)}</ul> : <p className="muted">{t('pu_no_payments', 'No verified platform payments.')}</p>}
    </>}
  </Modal>;
}

function RetireServiceAccountDialog({ user, close, done }: { user: PanelUser; close: () => void; done: (message: string) => void }) {
  const { t } = useLang();
  const [replacementEmail, setReplacementEmail] = useState('');
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const phrase = `RETIRE SERVICE ${user.id}`;
  const ready = confirmation === phrase && password.length > 0 && reason.trim().length >= 10 && !busy;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await Panel.retireServiceAccount(user.id, {
        replacement_email: replacementEmail.trim() || undefined,
        reason: reason.trim(),
        confirmation,
        password,
      });
      done(t('pu_service_retired', 'Service account retired and ownership transferred.'));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      inFlight.current = false;
      setBusy(false);
      setPassword('');
    }
  }

  return <Modal open title={t('pu_retire_service', 'Retire / replace service account')} subtitle={displayName(user)}
    onClose={() => { if (!busy) close(); }}
    footer={<>
      <button type="button" className="btn" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
      <button type="submit" form="pu-retire-service" className="btn danger" disabled={!ready}>
        {busy ? t('pt_processing') : t('pu_retire_service_btn', 'Retire service account')}
      </button>
    </>}>
    <Alert tone="warning">{t('pu_retire_service_warn', 'Sessions are revoked and this service account is deactivated while audit logs remain preserved. Optionally enter a replacement service identity email.')}</Alert>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="pu-retire-service" className="pu-form" onSubmit={(event) => { void submit(event); }}>
      <label>{t('pu_replacement_email', 'Replacement service identity email (optional)')}
        <input type="email" value={replacementEmail} disabled={busy} onChange={(e) => setReplacementEmail(e.target.value)}
          placeholder={t('pu_replacement_placeholder', 'e.g. svc-worker-v2@example.com (optional)')} /></label>
      <label>{t('pt_delete_reason', 'Administrative reason')}
        <textarea required minLength={10} maxLength={500} rows={3} value={reason} disabled={busy} onChange={(e) => setReason(e.target.value)} /></label>
      <label>{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}
        <input type="text" required autoComplete="off" value={confirmation} disabled={busy} onChange={(e) => setConfirmation(e.target.value)} /></label>
      <label>{t('pt_delete_password', 'Current password')}
        <input type="password" required autoComplete="current-password" value={password} disabled={busy} onChange={(e) => setPassword(e.target.value)} /></label>
    </form>
  </Modal>;
}

