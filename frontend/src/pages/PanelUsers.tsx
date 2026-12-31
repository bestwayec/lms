import { useEffect, useState, useRef, type FormEvent } from 'react';
import { Ellipsis, Search, ShieldAlert, UserPlus } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { Alert, ConfirmDialog, Dropdown, Modal } from '../components/ui';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import AdminForceDeleteModal from '../components/panel/AdminForceDeleteModal';
import { useLang } from '../i18n/LangContext';
import { Panel, api, type AccountLifecycleAction, type AccountResolution, type PanelUser } from '../lib/api';
import { formatDate } from '../lib/billingPanelGames';
import { formatDisplayEmail, isSyntheticTelegramEmail } from '../lib/displayIdentity';
import { classifyUserProtectionBadges, validateDestructiveConfirmation } from '../lib/panelGovernance';
import AccountRetentionDialog from './AccountRetentionDialog';
import PermanentDeletionReview from './PermanentDeletionReview';

const subjects = ['uzbek', 'english', 'chemistry', 'biology', 'law'];
type UsersPage = Awaited<ReturnType<typeof Panel.users>>;
type AccountOperation = 'transfer' | 'telegram' | 'quota';
type Action = {
  kind: 'details' | 'subscription' | 'status' | 'deletion' | 'force_delete' | 'anonymize' | 'reassign' | 'sheet' | 'retire_service' | 'create' | 'reset_password' | 'bulk_delete' | AccountOperation;
  user?: PanelUser;
};
type Lifecycle = { action: AccountLifecycleAction; ids: number[]; targetLabel: string };

function isTgPlaceholder(email: string) {
  return isSyntheticTelegramEmail(email);
}

function displayName(user: PanelUser, tgFallback = 'Telegram foydalanuvchi') {
  if (user.full_name && user.full_name.trim()) return user.full_name;
  if (isTgPlaceholder(user.email)) return tgFallback;
  return user.email;
}

function displayContact(user: PanelUser, tgFallback = 'Telegram foydalanuvchi') {
  return formatDisplayEmail(user.email, tgFallback);
}

export default function PanelUsers() {
  const { t } = useLang();
  const { user: actor } = useAuth();
  const [searchParams] = useSearchParams();
  const [filters, setFilters] = useState({ q: searchParams.get('q') || '', role: searchParams.get('role') || '', status: '', joined: '', plan: '', center: '', subject: '', hide_bots: '1' });
  const [resetPw, setResetPw] = useState('');
  const [bulkPurge, setBulkPurge] = useState(false);
  const [bulkConfirm, setBulkConfirm] = useState('');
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
    plan: [['free', 'Bepul'], ['pro', 'PRO'], ['premium', 'Premium']],
    center: data?.centers?.map((center) => [String(center.id), center.name]) ?? [],
    subject: subjects.map((subject) => [subject, t(`subject_${subject}`, subject)]),
    joined: [['today', t('panel_joined_today')], ['7d', t('panel_joined_7d')], ['30d', t('panel_joined_30d')]],
  };
  const filterLabels = { role: t('role'), status: t('status_header'), plan: t('pu_subscription'), center: t('enterprise_title'), subject: t('subject'), joined: t('panel_joined') };

  const activeSuperadminCount = (data?.results ?? []).filter((u) => u.is_superuser && u.is_active).length;

  const eligible = (user: PanelUser) => editable(user) && ['student', 'teacher'].includes(user.role);
  const canDeleteReview = (user: PanelUser) =>
    eligible(user) || user.is_system_account || (Boolean(actor?.is_superuser) && actor?.id !== user.id);

  const accountItems = (user: PanelUser) => [
    { id: 'details', label: t('pu_account'), onClick: () => setAction({ kind: 'details', user }) },
    ...(user.is_system_account ? [] : [{ id: 'subscription', label: t('pu_subscription'), onClick: () => setAction({ kind: 'subscription', user }) }]),
    { id: 'results', label: t('nav_panel_results'), onClick: () => { window.location.assign(`/panel/results?student_id=${user.id}`); } },
    ...(actor?.is_superuser && !user.is_system_account && actor.id !== user.id
      ? [{ id: 'reset_pw', label: t('s2_reset_password'), onClick: () => { setResetPw(''); setAction({ kind: 'reset_password', user }); } }]
      : []),
    ...(user.is_system_account && actor?.is_superuser && actor.id !== user.id
      ? [{ id: 'retire_service', danger: true, label: t('pu_retire_service'), onClick: () => setAction({ kind: 'retire_service', user }) }]
      : []),
    ...(editable(user) ? [{ id: 'status', danger: user.is_active, label: t(user.is_active ? 'panel_block' : 'panel_unblock'), onClick: () => setAction({ kind: 'status', user }) }] : []),
    ...(canDeleteReview(user) ? [{
      id: 'deletion', danger: !user.is_system_account, label: t('pu_delete_review'), onClick: () => setAction({ kind: 'deletion', user }),
    }] : []),
    ...((actor?.is_superuser || actor?.role === 'admin') && actor?.id !== user.id ? [{
      id: 'force_delete', danger: true, label: t('afd_action_btn'), onClick: () => setAction({ kind: 'force_delete', user }),
    }] : []),
    ...(editable(user) && user.role === 'teacher' && !user.anonymized_at ? [{
      id: 'reassign', label: t('ar_reassign_title'), onClick: () => setAction({ kind: 'reassign', user }),
    }] : []),
    ...(editable(user) && ['student', 'teacher'].includes(user.role) && !user.anonymized_at ? [{
      id: 'anonymize', danger: true, label: t('ar_anonymize_title'), onClick: () => setAction({ kind: 'anonymize', user }),
    }] : []),
    ...(editable(user) && user.is_active && user.role === 'student' ? [{
      id: 'transfer', label: t('pu_transfer'), onClick: () => setAction({ kind: 'transfer', user }),
    }] : []),
    ...(editable(user) && user.telegram_status && user.telegram_status !== 'unlinked' ? [{
      id: 'telegram', label: t('pu_telegram_unlink'), onClick: () => setAction({ kind: 'telegram', user }),
    }] : []),
    ...(user.is_active && user.role === 'teacher' ? [{
      id: 'quota', label: t('pu_teacher_licenses'), onClick: () => setAction({ kind: 'quota', user }),
    }] : []),
  ];

  const resolve = (user: PanelUser, kind: AccountResolution) => {
    if (kind === 'archive' || kind === 'restore' || kind === 'revoke_sessions') {
      setAction(undefined);
      setLifecycle({
        action: kind,
        ids: [user.id],
        targetLabel: `${displayName(user, t('tg_user_badge'))} (${displayContact(user, t('tg_user_badge'))})`,
      });
    } else {
      setAction({ kind, user });
    }
  };

  const openBulkLifecycle = (kind: AccountLifecycleAction) => {
    const names = (data?.results ?? [])
      .filter((u) => selected.includes(u.id))
      .map((u) => displayName(u));
    const targetLabel = names.length > 0 ? names.slice(0, 3).join(', ') + (names.length > 3 ? ` (+${names.length - 3})` : '') : `${selected.length}`;
    setLifecycle({ action: kind, ids: selected, targetLabel });
  };

  return (
    <div className="st-panel-page pu-page">
      <header className="st-panel-header">
        <div>
          <p className="muted small" style={{ margin: '0 0 4px' }}>
            <Link to="/panel">← {t('panel_back')}</Link>
          </p>
          <h1>{t('users')}</h1>
        </div>
        <div className="gx-page-actions">
          <Link className="btn secondary sm" to="/panel/resources?resource=manual_results">
            {t('panel_manual_results_nav')}
          </Link>
          <Link className="btn secondary sm" to="/panel/resources?resource=certificates">
            {t('panel_certificates_nav')}
          </Link>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            onClick={() => setAction({ kind: 'create' })}
          >
            <UserPlus size={15} aria-hidden />
            <span>{t('panel_create_user')}</span>
          </button>
        </div>
      </header>

      {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
      {message && <Alert tone="success" onClose={() => setMessage('')}>{message}</Alert>}

      <div className={`st-card gx-management-filters pu-filters${filtersExpanded ? ' is-expanded' : ''}`}>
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
          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 40, alignSelf: 'flex-end' }}
            onClick={() => changeFilter('hide_bots', filters.hide_bots === '1' ? '' : '1')}
          >
            {filters.hide_bots === '1' ? t('s2_show_bots') : t('s2_hide_bots')}
          </button>
        </div>
      </div>

      {selected.length > 0 && (
        <div className="st-card pu-bulk" style={{ padding: '12px 16px' }} aria-label={t('next93_resolution_actions')}>
          <strong>{t('next93_selected').replace('{n}', String(selected.length))}</strong>
          {(['archive', 'restore', 'revoke_sessions'] as const).map((kind) => (
            <button className="btn secondary sm" key={kind} type="button" onClick={() => openBulkLifecycle(kind)}>
              {t(`next93_action_${kind}`)}
            </button>
          ))}
          {actor?.is_superuser && (
            <button
              className="btn danger sm"
              type="button"
              onClick={() => { setBulkPurge(false); setBulkConfirm(''); setAction({ kind: 'bulk_delete' }); }}
            >
              {t('s2_hard_delete')}
            </button>
          )}
          <button className="btn secondary sm" type="button" onClick={() => setSelected([])}>{t('next93_clear_selection')}</button>
        </div>
      )}

      <section aria-busy={loading}>
        {loading && !data ? <p role="status" className="muted">{t('loading')}</p> : !data?.results.length ? (
          <p className="muted">{t('panel_no_users')}</p>
        ) : (
          <div className="pu-list" role="table" aria-label={t('users')}>
            <div className="pu-list__head" role="row">
              {['users', 'role', 'status_header', 'pu_subscription', 'panel_joined', 'pt_col_actions'].map((label) => (
                <span role="columnheader" key={label}>{t(label)}</span>
              ))}
            </div>
            {data.results.map((user) => {
              const badges = classifyUserProtectionBadges(user, actor?.id, activeSuperadminCount || undefined);
              return (
                <article key={user.id} className="pu-row" role="row" aria-label={displayName(user)}>
                  <div className="pu-row__identity" role="cell">
                    {actor?.is_superuser && eligible(user) && (
                      <input
                        type="checkbox"
                        checked={selected.includes(user.id)}
                        aria-label={t('next93_select_user').replace('{name}', displayName(user))}
                        onChange={(event) => setSelected(event.target.checked ? [...selected, user.id] : selected.filter((id) => id !== user.id))}
                      />
                    )}
                    <div>
                      <strong>{displayName(user, t('s2_tg_user'))}</strong>
                      <small>{displayContact(user, t('s2_tg_user'))}</small>
                      {badges.length > 0 && (
                        <div className="st-protection-row">
                          {badges.map((b) => (
                            <span key={b.kind} className={`st-pill st-pill--${b.tone === 'warning' ? 'amber' : b.tone === 'violet' ? 'violet' : 'indigo'}`}>
                              <ShieldAlert size={11} aria-hidden />
                              {t(b.labelKey, b.fallbackLabel)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                  <span role="cell">{data.roles.find(({ value }) => value === user.role)?.label ?? user.role}</span>
                  <span role="cell">
                    <span className={`st-pill ${user.is_active ? 'st-pill--emerald' : 'st-pill--danger'}`}>
                      {t(user.is_system_account ? 'next93_system' : user.anonymized_at ? 'ar_anonymized' : user.is_active ? 'panel_active' : 'panel_blocked')}
                    </span>
                  </span>
                  <span role="cell">{!user.plan || user.plan.toLowerCase() === 'free' ? 'Bepul' : user.plan.toUpperCase()}{user.subscription_expires_at && <small>{formatDate(user.subscription_expires_at)}</small>}</span>
                  <span className="pu-row__joined" role="cell"><small>{formatDate(user.date_joined)}</small></span>
                  <div className="pu-row__actions" role="cell">
                    <div className="pu-row__desktop-actions">
                      <Dropdown
                        trigger={<span className="btn sm" aria-label={t('pt_col_actions')}><Ellipsis size={18} aria-hidden /></span>}
                        items={accountItems(user)}
                      />
                    </div>
                    <button
                      className="btn secondary sm pu-row__mobile-actions"
                      type="button"
                      aria-label={t('pt_col_actions')}
                      aria-haspopup="dialog"
                      onClick={() => setAction({ kind: 'sheet', user })}
                    >
                      <Ellipsis size={19} aria-hidden />
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {data && data.total_pages > 1 && (
        <nav className="pt-pager" aria-label={t('pu_user_pages')}>
          <button type="button" className="btn" disabled={loading || data.page <= 1} onClick={() => { setLoading(true); setPage(data.page - 1); setSelected([]); }}>{t('pt_prev')}</button>
          <span>{data.page} / {data.total_pages} · {data.total}</span>
          <button type="button" className="btn" disabled={loading || data.page >= data.total_pages} onClick={() => { setLoading(true); setPage(data.page + 1); setSelected([]); }}>{t('pt_next')}</button>
        </nav>
      )}

      {action?.kind === 'sheet' && action.user && (
        <Modal open sheet title={t('pt_col_actions')} subtitle={displayName(action.user)} onClose={() => setAction(undefined)}>
          <div className="pu-action-sheet">
            {accountItems(action.user).map((item) => (
              <button
                key={item.id}
                type="button"
                className={`btn ${item.danger ? 'danger' : 'secondary'}`}
                style={{ minHeight: 44 }}
                onClick={item.onClick}
              >
                {item.label}
              </button>
            ))}
          </div>
        </Modal>
      )}

      {action?.kind === 'create' && (
        <CreateUserDialog
          roles={data?.roles ?? []}
          allowAdmin={Boolean(actor?.is_superuser)}
          onClose={() => setAction(undefined)}
          onDone={(msg) => changed(msg)}
        />
      )}
      {action?.kind === 'reset_password' && action.user && (
        <Modal
          open
          title={t('s2_reset_password')}
          subtitle={displayName(action.user, t('s2_tg_user'))}
          onClose={() => !statusBusy && setAction(undefined)}
          footer={
            <>
              <button type="button" className="btn secondary" onClick={() => setAction(undefined)}>{t('pt_cancel')}</button>
              <button
                type="button"
                className="btn primary"
                style={{ minHeight: 44 }}
                disabled={statusBusy || resetPw.length < 8}
                onClick={async () => {
                  setStatusBusy(true);
                  try {
                    await api(`/api/v1/panel/users/${action.user!.id}/reset-password/`, {
                      method: 'POST',
                      body: JSON.stringify({ password: resetPw, reason: 'Superadmin password reset' }),
                    });
                    changed(t('s2_reset_password'));
                  } catch (err: unknown) {
                    setError(err instanceof Error ? err.message : t('error'));
                  } finally {
                    setStatusBusy(false);
                  }
                }}
              >
                {t('s2_reset_password')}
              </button>
            </>
          }
        >
          <input
            type="password"
            className="input"
            placeholder="New password (min 8)"
            value={resetPw}
            onChange={(e) => setResetPw(e.target.value)}
            style={{ width: '100%', minHeight: 44 }}
          />
        </Modal>
      )}
      {action?.kind === 'bulk_delete' && (
        <Modal
          open
          title={t('s2_hard_delete')}
          subtitle={`${selected.length}`}
          onClose={() => !statusBusy && setAction(undefined)}
          footer={
            <>
              <button type="button" className="btn secondary" onClick={() => setAction(undefined)}>{t('pt_cancel')}</button>
              <button
                type="button"
                className="btn danger"
                style={{ minHeight: 44 }}
                disabled={statusBusy || ((selected.length > 5 || bulkPurge) && bulkConfirm.trim() !== 'OCHIRISH')}
                onClick={async () => {
                  setStatusBusy(true);
                  try {
                    await api('/api/v1/panel/users/bulk-delete/', {
                      method: 'POST',
                      body: JSON.stringify({
                        ids: selected,
                        purge_finance_and_audit: bulkPurge,
                        reason: 'Superadmin bulk user delete',
                      }),
                    });
                    changed(t('s2_hard_delete'));
                  } catch (err: unknown) {
                    setError(err instanceof Error ? err.message : t('error'));
                  } finally {
                    setStatusBusy(false);
                  }
                }}
              >
                {t('s2_hard_delete')}
              </button>
            </>
          }
        >
          {actor?.is_superuser && (
            <label style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginBottom: 12, padding: '10px 12px', borderRadius: 10, border: '1px solid var(--danger, #dc2626)', background: 'rgba(220,38,38,0.06)', minHeight: 44 }}>
              <input type="checkbox" checked={bulkPurge} onChange={(e) => setBulkPurge(e.target.checked)} style={{ marginTop: 3 }} />
              <span>{t('s2_purge_finance_audit')}</span>
            </label>
          )}
          {(selected.length > 5 || bulkPurge) && (
            <>
              <p><strong>OCHIRISH</strong></p>
              <input className="input" value={bulkConfirm} onChange={(e) => setBulkConfirm(e.target.value)} placeholder="OCHIRISH" style={{ width: '100%', minHeight: 44 }} />
            </>
          )}
        </Modal>
      )}

      {lifecycle && (
        <LifecycleDialog
          key={`${lifecycle.action}-${lifecycle.ids.join(',')}`}
          lifecycle={lifecycle}
          onClose={() => setLifecycle(undefined)}
          onDone={() => { setLifecycle(undefined); changed(t('pu_saved')); }}
        />
      )}

      {action?.kind === 'details' && action.user && (
        <AccountDetails
          key={action.user.id}
          user={action.user}
          actorId={actor?.id}
          activeSuperadminCount={activeSuperadminCount || undefined}
          editable={Boolean(editable(action.user))}
          roles={data?.roles ?? []}
          allowAdminRole={Boolean(actor?.is_superuser)}
          close={() => setAction(undefined)}
          done={changed}
        />
      )}

      {action?.kind === 'subscription' && action.user && (
        <SubscriptionEditor key={action.user.id} user={action.user} close={() => setAction(undefined)} done={changed} />
      )}

      {action?.kind === 'deletion' && action.user && (
        <PermanentDeletionReview
          resource="account"
          key={action.user.id}
          target={{ id: action.user.id, title: displayName(action.user) }}
          onClose={() => setAction(undefined)}
          onResolve={(kind) => resolve(action.user!, kind)}
          onDeleted={() => changed(t('pu_deleted'))}
        />
      )}

      {action?.kind === 'force_delete' && action.user && (
        <AdminForceDeleteModal
          isOpen
          entityType="user"
          entityId={action.user.id}
          entityTitle={displayName(action.user)}
          onClose={() => setAction(undefined)}
          onDeleted={() => changed(t('pu_deleted'))}
        />
      )}

      {(action?.kind === 'anonymize' || action?.kind === 'reassign') && action.user && (
        <AccountRetentionDialog
          key={`${action.kind}-${action.user.id}`}
          kind={action.kind}
          user={action.user}
          close={() => setAction(undefined)}
          done={changed}
        />
      )}

      {(action?.kind === 'transfer' || action?.kind === 'telegram' || action?.kind === 'quota') && action.user && (
        <AccountOperationDialog
          key={`${action.kind}-${action.user.id}`}
          operation={action.kind}
          user={action.user}
          close={() => setAction(undefined)}
          done={changed}
        />
      )}

      {action?.kind === 'retire_service' && action.user && (
        <RetireServiceAccountDialog
          key={`retire-${action.user.id}`}
          user={action.user}
          close={() => setAction(undefined)}
          done={changed}
        />
      )}

      <ConfirmDialog
        open={action?.kind === 'status'}
        title={t(action?.user?.is_active ? 'panel_block' : 'panel_unblock')}
        message={t(action?.user?.is_active ? 'panel_confirm_block' : 'panel_confirm_unblock')}
        danger={action?.user?.is_active}
        loading={statusBusy}
        onClose={() => { if (!statusBusy) setAction(undefined); }}
        onConfirm={async () => {
          if (!action?.user || statusBusy) return;
          setStatusBusy(true);
          try {
            await Panel.setUserActive(action.user.id, !action.user.is_active);
            changed(t('pu_saved'));
          } catch (err) {
            setError(err instanceof Error ? err.message : t('error'));
            setAction(undefined);
          } finally {
            setStatusBusy(false);
          }
        }}
      />
    </div>
  );
}

function CreateUserDialog({ roles, allowAdmin, onClose, onDone }: {
  roles: UsersPage['roles'];
  allowAdmin: boolean;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const { t } = useLang();
  const [email, setEmail] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [phone, setPhone] = useState('');
  const [role, setRole] = useState('student');
  const [password, setPassword] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const valid = email.includes('@') && password.length >= 8 && reason.trim().length >= 10 && !busy;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError('');
    try {
      await Panel.createUser({
        email: email.trim(),
        password,
        role,
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        phone: phone.trim() || undefined,
        reason: reason.trim(),
      });
      onDone(t('panel_user_created'));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={t('panel_create_user')}
      onClose={() => { if (!busy) onClose(); }}
      maxWidth={560}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" form="pu-create-user" className="btn primary" disabled={!valid}>
            {busy ? t('pt_processing') : t('panel_create_user')}
          </button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <form id="pu-create-user" className="pu-form" onSubmit={(e) => void submit(e)}>
        <label>
          <span>{t('email', 'Email')} *</span>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy} />
        </label>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
          <label>
            <span>{t('first_name')}</span>
            <input type="text" maxLength={150} value={firstName} onChange={(e) => setFirstName(e.target.value)} disabled={busy} />
          </label>
          <label>
            <span>{t('last_name')}</span>
            <input type="text" maxLength={150} value={lastName} onChange={(e) => setLastName(e.target.value)} disabled={busy} />
          </label>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
          <label>
            <span>{t('role')}</span>
            <select value={role} onChange={(e) => setRole(e.target.value)} disabled={busy}>
              {(roles.length ? roles : [
                { value: 'student', label: 'Student' },
                { value: 'teacher', label: 'Teacher' },
                { value: 'admin', label: 'Admin' },
              ])
                .filter((r) => allowAdmin || r.value !== 'admin')
                .map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </label>
          <label>
            <span>{t('phone', 'Telefon')}</span>
            <input type="tel" maxLength={30} value={phone} onChange={(e) => setPhone(e.target.value)} disabled={busy} />
          </label>
        </div>
        <label>
          <span>{t('password', 'Parol')} (min. 8) *</span>
          <input type="password" required minLength={8} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy} />
        </label>
        <label>
          <span>{t('pt_delete_reason')} *</span>
          <textarea rows={2} required minLength={10} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} disabled={busy} />
        </label>
      </form>
    </Modal>
  );
}

function LifecycleDialog({ lifecycle, onClose, onDone }: {
  lifecycle: Lifecycle; onClose: () => void; onDone: () => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const phrase = `${lifecycle.action.replaceAll('_', ' ').toUpperCase()} ${[...lifecycle.ids].sort((a, b) => a - b).join(',')}`;
  const title = t(`next93_action_${lifecycle.action}`);

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });
  const ready = validation.valid && !busy;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    setError('');
    setBusy(true);
    try {
      await Panel.accountLifecycle({
        action: lifecycle.action,
        ids: lifecycle.ids,
        reason: reason.trim(),
        confirmation,
        password,
      });
      onDone();
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : t('error'));
      setPassword('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={title}
      subtitle={lifecycle.targetLabel}
      maxWidth={560}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button className="btn danger" form="account-lifecycle" type="submit" disabled={!ready}>
            {busy ? t('loading') : title}
          </button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <PanelConfirmationSection
        formId="account-lifecycle"
        targetLabel={lifecycle.targetLabel}
        phrase={phrase}
        reason={reason}
        onReasonChange={setReason}
        confirmation={confirmation}
        onConfirmationChange={setConfirmation}
        password={password}
        onPasswordChange={setPassword}
        passwordRequired
        busy={busy}
        onSubmit={(e) => void submit(e)}
      />
    </Modal>
  );
}

function AccountDetails({ user, actorId, activeSuperadminCount, editable, allowAdminRole, roles, close, done }: {
  user: PanelUser; actorId?: number; activeSuperadminCount?: number; editable: boolean; allowAdminRole: boolean; roles: UsersPage['roles']; close: () => void; done: (message: string) => void;
}) {
  const { t } = useLang();
  const [first, setFirst] = useState(user.first_name);
  const [last, setLast] = useState(user.last_name);
  const [role, setRole] = useState(user.role);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const protectionBadges = classifyUserProtectionBadges(user, actorId, activeSuperadminCount);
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
      done(t('pu_saved'));
    } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
    finally { setBusy(false); }
  }
  return (
    <Modal
      open
      title={t('pu_account')}
      subtitle={displayContact(user, t('tg_user_badge'))}
      onClose={() => { if (!busy) close(); }}
      footer={
        <>
          <button className="btn secondary" type="button" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
          {editable && <button type="submit" form="account-details" disabled={busy} className="btn primary">{t('save')}</button>}
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      {protectionBadges.length > 0 && (
        <div className="st-protection-row" style={{ marginBottom: 10 }}>
          {protectionBadges.map((b) => (
            <span key={b.kind} className={`st-pill st-pill--${b.tone === 'warning' ? 'amber' : b.tone === 'violet' ? 'violet' : 'indigo'}`}>
              <ShieldAlert size={11} aria-hidden />
              {t(b.labelKey, b.fallbackLabel)}
            </span>
          ))}
        </div>
      )}
      {(user.center || user.branch) && <p className="muted">{[user.center, user.branch].filter(Boolean).join(' · ')}</p>}
      {user.telegram_status && (
        <p>
          {t(`pu_telegram_${user.telegram_status}`, user.telegram_status)}
          {user.telegram_username ? ` (@${user.telegram_username})` : ''}
        </p>
      )}
      <form className="pu-form" id="account-details" onSubmit={(e) => void submit(e)}>
        <label><span>{t('first_name')}</span><input type="text" value={first} maxLength={150} readOnly={!editable} onChange={(event) => setFirst(event.target.value)} /></label>
        <label><span>{t('last_name')}</span><input type="text" value={last} maxLength={150} readOnly={!editable} onChange={(event) => setLast(event.target.value)} /></label>
        <label><span>{t('role')}</span><select value={role} disabled={!editable} onChange={(event) => setRole(event.target.value)}>
          {roles.filter(({ value }) => allowAdminRole || value !== 'admin' || value === user.role).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
        </select></label>
      </form>
    </Modal>
  );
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
  const ready = Boolean(reason.trim().length >= 3 && (!isTransfer || (source && destination)) && (!isQuota || (amount >= 1 && amount <= 100000)));

  useEffect(() => {
    if (!isTransfer) return;
    let current = true;
    Panel.studentTransferOptions(user.id).then((result) => { if (current) setOptions(result); })
      .catch((err: unknown) => { if (current) setError(err instanceof Error ? err.message : t('error')); });
    return () => { current = false; };
  }, [isTransfer, user.id, t]);

  const title = isTransfer ? t('pu_transfer')
    : isQuota ? t('pu_teacher_licenses') : t('pu_telegram_unlink');
  return (
    <Modal
      open
      title={title}
      subtitle={displayName(user)}
      onClose={() => { if (!busy) close(); }}
      footer={
        <>
          <button type="button" className="btn secondary" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
          <button
            type="submit"
            className={`btn ${operation === 'telegram' ? 'danger' : 'primary'}`}
            form="account-operation"
            disabled={!ready || busy}
          >
            {isQuota ? t('pu_allocate_licenses') : title}
          </button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <p>
        {isTransfer
          ? t('pu_transfer_retention')
          : isQuota
            ? `PRO ${user.teacher_quota?.pro ?? 0} · Premium ${user.teacher_quota?.premium ?? 0}`
            : t('pu_telegram_unlink_info')}
      </p>
      <form
        id="account-operation"
        className="pu-form"
        onSubmit={async (event) => {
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
            } else await Panel.disconnectTelegram(user.id, reason);
            done(t('pu_saved'));
          } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
          finally { pending.current = false; setBusy(false); }
        }}
      >
        {isTransfer && (
          <>
            <label><span>{t('pu_source_classroom')}</span>
              <select required value={source} onChange={(event) => setSource(event.target.value)}>
                <option value="">{t('groups')}</option>
                {options?.memberships.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <label><span>{t('pu_destination_classroom')}</span>
              <select required value={destination} onChange={(event) => setDestination(event.target.value)}>
                <option value="">{t('groups')}</option>
                {options?.destinations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
          </>
        )}
        {isQuota && (
          <>
            <label><span>{t('pu_subscription')}</span>
              <select value={quota} disabled={busy} onChange={(event) => { requestId.current = undefined; setQuota(event.target.value); }}>
                <option value="pro">PRO</option><option value="premium">Premium</option>
              </select>
            </label>
            <label><span>{t('pu_license_count')}</span>
              <input type="number" required min={1} max={100000} value={amount} disabled={busy}
                onChange={(event) => { requestId.current = undefined; setAmount(Number(event.target.value)); }} />
            </label>
          </>
        )}
        <label><span>{t('pt_delete_reason')}</span>
          <textarea required rows={3} maxLength={500} value={reason} disabled={busy}
            onChange={(event) => { requestId.current = undefined; setReason(event.target.value); }} />
        </label>
      </form>
    </Modal>
  );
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
        done(t('pu_saved'));
      } else {
        requestId.current ??= crypto.randomUUID();
        const result = await Panel.grantSubscription(user.id, { plan_type: plan, days, reason, request_id: requestId.current });
        done(result.message);
      }
    } catch (err) { setError(err instanceof Error ? err.message : t('error')); }
    finally { inFlight.current = false; setBusy(false); }
  }

  return (
    <Modal
      open
      title={t('pu_subscription')}
      subtitle={displayName(user)}
      onClose={() => { if (!busy) close(); }}
      footer={
        <>
          <button className="btn secondary" type="button" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
          {user.subscription_active && (
            <button className="btn danger" type="button" disabled={busy || !reason.trim()} onClick={() => void update(true)}>
              {t('pu_revoke')}
            </button>
          )}
          <button className="btn primary" type="submit" form="account-subscription" disabled={busy || !reason.trim()}>
            {t('pu_grant')}
          </button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <p>{user.plan?.toUpperCase() || 'FREE'}{user.subscription_expires_at && <> · {formatDate(user.subscription_expires_at)}</>}</p>
      <form className="pu-form" id="account-subscription" onSubmit={(event) => { event.preventDefault(); void update(false); }}>
        <label><span>{t('pu_subscription')}</span>
          <select value={plan} disabled={busy} onChange={(event) => { requestId.current = undefined; setPlan(event.target.value); }}>
            <option value="pro">PRO</option><option value="premium">Premium</option>
          </select>
        </label>
        <label><span>{t('pu_duration_days')}</span>
          <input type="number" min={1} max={3650} required value={days} disabled={busy}
            onChange={(event) => { requestId.current = undefined; setDays(Number(event.target.value)); }} />
        </label>
        <label><span>{t('pt_delete_reason')}</span>
          <textarea rows={3} maxLength={500} required value={reason} disabled={busy}
            onChange={(event) => { requestId.current = undefined; setReason(event.target.value); }} />
        </label>
      </form>
      <h3>{t('pu_subscription_history')}</h3>
      {history?.history.length ? (
        <ul className="pu-history">
          {history.history.map((entry, index) => (
            <li key={`${entry.created_at}-${index}`}>
              <strong>{t(`pu_event_${entry.action}`, entry.action)}{entry.details.plan && ` · ${entry.details.plan.toUpperCase()}`}</strong>
              <small>{formatDate(entry.created_at)}{entry.details.reason && ` · ${entry.details.reason}`}</small>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">{history ? t('pu_no_history') : t('loading')}</p>
      )}
      {history && (
        <>
          <h3>{t('pu_verified_payments')}</h3>
          {history.verified_payments?.length ? (
            <ul className="pu-history">
              {history.verified_payments.map((payment) => (
                <li key={payment.id}>
                  <strong>{payment.plan_name} · {payment.amount} {payment.currency}</strong>
                  <small>{formatDate(payment.created_at)} · {t(`pu_payment_${payment.status}`, payment.status)}</small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{t('pu_no_payments')}</p>
          )}
        </>
      )}
    </Modal>
  );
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

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });
  const ready = validation.valid && !busy;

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
      done(t('pu_service_retired'));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      inFlight.current = false;
      setBusy(false);
      setPassword('');
    }
  }

  return (
    <Modal
      open
      title={t('pu_retire_service')}
      subtitle={displayName(user)}
      maxWidth={580}
      onClose={() => { if (!busy) close(); }}
      footer={
        <>
          <button type="button" className="btn secondary" disabled={busy} onClick={close}>{t('pt_cancel')}</button>
          <button type="submit" form="pu-retire-service" className="btn danger" disabled={!ready}>
            {busy ? t('pt_processing') : t('pu_retire_service_btn')}
          </button>
        </>
      }
    >
      <div style={{ marginBottom: 12 }}>
        <Alert tone="warning">{t('pu_retire_service_warn')}</Alert>
      </div>
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <PanelConfirmationSection
        formId="pu-retire-service"
        targetLabel={`${displayName(user, t('tg_user_badge'))} (${displayContact(user, t('tg_user_badge'))})`}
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
          <label htmlFor="pu-replacement-email">
            <span>{t('pu_replacement_email')}</span>
            <input
              id="pu-replacement-email"
              type="email"
              value={replacementEmail}
              disabled={busy}
              onChange={(e) => setReplacementEmail(e.target.value)}
              placeholder={t('pu_replacement_placeholder')}
            />
          </label>
        }
        onSubmit={(e) => { void submit(e); }}
      />
    </Modal>
  );
}
