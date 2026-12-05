import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Dropdown, EmptyState, Modal } from '../components/ui';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  Resources,
  type ResourceCatalogueItem,
  type ResourceDeletionPlan,
  type ResourceRow,
} from '../lib/api';

type Dialog =
  | { kind: 'record'; row: ResourceRow; resource: string }
  | { kind: 'delete'; row: ResourceRow }
  | { kind: 'state'; row: ResourceRow; action: 'archive' | 'restore' }
  | { kind: 'transfer'; row: ResourceRow }
  | { kind: 'action'; row: ResourceRow; name: string }
  | { kind: 'edit'; row: ResourceRow | null }
  | { kind: 'bulk' }
  | { kind: 'bulk_action'; action: 'archive' | 'restore' }
  | { kind: 'cleanup' };

const PAGE_SIZE = 25;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}T/;
const REAUTH_ACTIONS: Record<string, string> = {
  terminate_attempt: 'TERMINATE ATTEMPT',
  cancel_conversion: 'CANCEL CONVERSION',
  revoke_certificate: 'REVOKE CERTIFICATE',
  detach_members: 'DETACH MEMBERS',
};

function formatField(value: ResourceRow['fields'][string], limit?: number): string {
  if (value && typeof value === 'object') return value.label;
  if (typeof value === 'string' && ISO_DATE.test(value)) return new Date(value).toLocaleDateString();
  if (typeof value === 'boolean') return value ? '✓' : '—';
  return String(value ?? '—').slice(0, limit);
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export default function PanelResources() {
  const { t } = useLang();
  const { user } = useAuth();
  const [catalogue, setCatalogue] = useState<ResourceCatalogueItem[]>([]);
  const [resource, setResource] = useState('groups');
  const [query, setQuery] = useState('');
  const [globalSearch, setGlobalSearch] = useState(false);
  const [state, setState] = useState<'' | 'active' | 'archived'>('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<{ count: number; results: ResourceRow[] }>();
  const [selected, setSelected] = useState<number[]>([]);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const spec = useMemo(() => catalogue.find((c) => c.key === resource), [catalogue, resource]);
  const label = (key: string) => t(`rc_res_${key}`, key.replace(/_/g, ' '));

  useEffect(() => {
    Resources.catalogue().then((r) => setCatalogue(r.resources)).catch((err) => setError(errorText(err, t('error'))));
  }, [t]);

  const load = useCallback(() => {
    setError('');
    Resources.list(resource, { q: query, state, page, page_size: PAGE_SIZE })
      .then((r) => setData(r))
      .catch((err) => setError(errorText(err, t('error'))));
  }, [resource, query, state, page, t]);

  useEffect(() => {
    const timer = window.setTimeout(load, query ? 250 : 0);
    return () => window.clearTimeout(timer);
  }, [load, query]);

  function switchResource(key: string) {
    setResource(key);
    setPage(1);
    setSelected([]);
    setData(undefined);
  }

  function done(message: string) {
    setDialog(null);
    setSelected([]);
    setNotice(message);
    load();
    Resources.catalogue().then((r) => setCatalogue(r.resources)).catch(() => undefined);
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.count / PAGE_SIZE)) : 1;
  const rows = data?.results ?? [];
  const allSelected = rows.length > 0 && rows.every((r) => selected.includes(r.id));

  return (
    <div className="rc-page">
      <p className="muted small"><Link to="/panel">← {t('panel_back')}</Link></p>
      <header className="rc-head">
        <div>
          <h1>{t('rc_title', 'Resource Center')}</h1>
          <p className="muted">{t('rc_subtitle', 'Manage platform records. Every deletion is reviewed against its dependencies first.')}</p>
        </div>
        {spec?.creatable && (
          <button type="button" className="btn" onClick={() => setDialog({ kind: 'edit', row: null })}>
            {t('rc_create', 'Create')}
          </button>
        )}
      </header>

      <nav className="rc-types" aria-label={t('rc_types', 'Resource types')}>
        <Link className="btn secondary" to="/panel/users">{t('next93_account_lifecycle')}</Link>
        {catalogue.map((item) => (
          <button key={item.key} type="button" aria-pressed={item.key === resource}
            className={item.key === resource ? 'on' : ''} onClick={() => switchResource(item.key)}>
            <span>{label(item.key)}</span>
            <b>{item.count}</b>
          </button>
        ))}
      </nav>

      <div className="rc-toolbar">
        <input type="search" aria-label={t('rc_search', 'Search')} placeholder={t('rc_search', 'Search')}
          value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }} />
        {spec?.archivable && (
          <select aria-label={t('rc_state', 'State')} value={state}
            onChange={(e) => { setState(e.target.value as typeof state); setPage(1); }}>
            <option value="">{t('rc_state_all', 'All')}</option>
            <option value="active">{t('rc_state_active', 'Active')}</option>
            <option value="archived">{t('rc_state_archived', 'Archived')}</option>
          </select>
        )}
        {selected.length > 0 && spec?.archivable && <>
          <button type="button" className="btn secondary" onClick={() => setDialog({ kind: 'bulk_action', action: 'archive' })}>
            {t('rc_bulk_archive', 'Archive selected ({n})').replace('{n}', String(selected.length))}
          </button>
          <button type="button" className="btn secondary" onClick={() => setDialog({ kind: 'bulk_action', action: 'restore' })}>
            {t('rc_bulk_restore', 'Restore selected ({n})').replace('{n}', String(selected.length))}
          </button>
        </>}
        {selected.length > 0 && (
          <button type="button" className="btn danger" onClick={() => setDialog({ kind: 'bulk' })}>
            {t('rc_bulk_delete', 'Delete selected ({n})').replace('{n}', String(selected.length))}
          </button>
        )}
        <button type="button" className="btn secondary" onClick={() => setGlobalSearch(true)}>{t('next10_global_search')}</button>
        {user?.is_superuser && (
          <button type="button" className="btn secondary" onClick={() => setDialog({ kind: 'cleanup' })}>
            {t('rc_orphan_media', 'Orphan Media Cleanup')}
          </button>
        )}
      </div>

      {globalSearch && <GlobalResourceSearch onClose={() => setGlobalSearch(false)}
        onSelect={(key, row) => { setGlobalSearch(false); setDialog({ kind: 'record', row, resource: key }); }} />}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
      {error && <Alert tone="danger">{error}</Alert>}

      {data && rows.length === 0 && (
        <EmptyState icon="∅" title={t('rc_empty', 'No records match')} description={t('rc_empty_hint', 'Change the search or state filter.')} />
      )}

      {rows.length > 0 && (
        <div className="card pt-list">
          <table className="pt-table rc-table">
            <thead>
              <tr>
                <th className="pt-c-check">
                  <label className="pt-check">
                    <input type="checkbox" checked={allSelected}
                      onChange={() => setSelected(allSelected ? [] : rows.map((r) => r.id))} />
                    <span className="pt-check__label">{t('rc_select_all', 'Select all')}</span>
                  </label>
                </th>
                <th className="pt-c-title">{t('rc_col_record', 'Record')}</th>
                <th>{t('rc_col_state', 'State')}</th>
                {spec?.transferable && <th>{t('rc_col_owner', 'Owner')}</th>}
                <th className="pt-c-actions"><span className="pt-check__label">{t('rc_col_actions', 'Actions')}</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className={selected.includes(row.id) ? 'is-selected' : ''}>
                  <td className="pt-c-check">
                    <label className="pt-check">
                      <input type="checkbox" checked={selected.includes(row.id)}
                        onChange={() => setSelected((s) => s.includes(row.id) ? s.filter((x) => x !== row.id) : [...s, row.id])} />
                      <span className="pt-check__label">{row.title}</span>
                    </label>
                  </td>
                  <td className="pt-c-title" data-label={t('rc_col_record', 'Record')}>
                    {row.editor ? <Link className="pt-title" to={row.editor}>{row.title}</Link> : <span className="pt-title">{row.title}</span>}
                    <div className="pt-meta">
                      <span>#{row.id}</span>
                      {Object.entries(row.fields).filter(([k]) => !['status', 'is_active'].includes(k)).slice(0, 3).map(([k, v]) => (
                        <span key={k}>{formatField(v, 24)}</span>
                      ))}
                    </div>
                  </td>
                  <td data-label={t('rc_col_state', 'State')}>
                    <span className={`pt-status is-${row.state === 'active' ? 'published' : row.state}`}>{t(`rc_state_${row.state}`, row.state)}</span>
                  </td>
                  {spec?.transferable && <td data-label={t('rc_col_owner', 'Owner')} className="muted small">{row.owner?.label ?? '—'}</td>}
                  <td className="pt-c-actions">
                    <Dropdown trigger={<span className="btn secondary pt-more" aria-label={t('rc_col_actions', 'Actions')}>⋯</span>} items={[
                      { id: 'record', label: t('next10_record_details'), onClick: () => setDialog({ kind: 'record', row, resource }) },
                      ...(spec && spec.editable.length ? [{ id: 'edit', label: t('rc_edit', 'Edit'), onClick: () => setDialog({ kind: 'edit', row }) }] : []),
                      ...(spec?.transferable ? [{ id: 'transfer', label: t('rc_transfer', 'Transfer ownership'), onClick: () => setDialog({ kind: 'transfer', row }) }] : []),
                      ...(spec?.archivable ? [row.state === 'archived'
                        ? { id: 'restore', label: t('rc_restore', 'Restore'), onClick: () => setDialog({ kind: 'state', row, action: 'restore' }) }
                        : { id: 'archive', label: t('rc_archive', 'Archive'), onClick: () => setDialog({ kind: 'state', row, action: 'archive' }) }] : []),
                      ...(row.actions ?? []).filter((name) => user?.is_superuser || !REAUTH_ACTIONS[name]).map((name) => ({
                        id: name, label: t(`rc_action_${name}`, name), onClick: () => setDialog({ kind: 'action', row, name }),
                      })),
                      { id: 'delete', label: t('rc_delete', 'Review deletion'), danger: true, onClick: () => setDialog({ kind: 'delete', row }) },
                    ]} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && totalPages > 1 && (
        <div className="pt-pager">
          <span className="muted small">{t('rc_page', 'Page {p} of {n}').replace('{p}', String(page)).replace('{n}', String(totalPages))}</span>
          <span className="pt-actions">
            <button type="button" className="btn secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>{t('rc_prev', 'Previous')}</button>
            <button type="button" className="btn secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>{t('rc_next', 'Next')}</button>
          </span>
        </div>
      )}

      {dialog?.kind === 'record' && <ResourceDetails resource={dialog.resource} row={dialog.row} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'delete' && <DeletionDialog resource={resource} row={dialog.row} onClose={() => setDialog(null)}
        onDone={() => done(t('rc_deleted', 'Deleted permanently.'))} />}
      {dialog?.kind === 'state' && <ReasonDialog title={dialog.action === 'archive' ? t('rc_archive', 'Archive') : t('rc_restore', 'Restore')}
        subtitle={dialog.row.title} onClose={() => setDialog(null)}
        onSubmit={(reason) => Resources.setState(resource, dialog.row.id, dialog.action, reason)}
        onDone={() => done(dialog.action === 'archive' ? t('rc_archived', 'Archived.') : t('rc_restored', 'Restored.'))} />}
      {dialog?.kind === 'action' && REAUTH_ACTIONS[dialog.name] && <VerifiedActionDialog resource={resource} row={dialog.row}
        name={dialog.name} onClose={() => setDialog(null)} onDone={() => done(t('rc_action_done', 'Done.'))} />}
      {dialog?.kind === 'action' && !REAUTH_ACTIONS[dialog.name] && <ReasonDialog title={t(`rc_action_${dialog.name}`, dialog.name)} subtitle={dialog.row.title}
        onClose={() => setDialog(null)} onSubmit={(reason) => Resources.action(resource, dialog.row.id, dialog.name, reason)}
        onDone={() => done(t('rc_action_done', 'Done.'))} />}
      {dialog?.kind === 'transfer' && <TransferDialog resource={resource} row={dialog.row} onClose={() => setDialog(null)}
        onDone={() => done(t('rc_transferred', 'Ownership transferred.'))} />}
      {dialog?.kind === 'edit' && spec && <EditDialog resource={resource} fields={spec.editable} createIntegers={spec.create_integer_fields ?? []} row={dialog.row}
        onClose={() => setDialog(null)} onDone={() => done(t('rc_saved', 'Saved.'))} />}
      {dialog?.kind === 'bulk' && <BulkDialog resource={resource} ids={selected} onClose={() => setDialog(null)}
        onDone={(n) => done(t('rc_bulk_done', '{n} deleted. Retained records are listed in the review.').replace('{n}', String(n)))} />}
      {dialog?.kind === 'bulk_action' && <BulkActionDialog resource={resource} ids={selected} action={dialog.action} onClose={() => setDialog(null)}
        onDone={(n) => done(t('rc_bulk_action_done', '{n} records updated.').replace('{n}', String(n)))} />}
      {dialog?.kind === 'cleanup' && <MediaCleanupDialog onClose={() => setDialog(null)}
        onDone={(n) => done(t('rc_cleanup_done', '{n} orphaned files cleaned.').replace('{n}', String(n)))} />}
    </div>
  );
}

function useSubmit() {
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (fn: () => Promise<unknown>, after: () => void, fallback: string) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError('');
    try {
      await fn();
      after();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  };
  return { busy, error, run };
}

function ReasonField({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const { t } = useLang();
  return <>
    <label htmlFor={id}>{t('pt_delete_reason', 'Administrative reason')}</label>
    <textarea id={id} rows={3} minLength={10} maxLength={500} required value={value} onChange={(e) => onChange(e.target.value)} />
  </>;
}

function VerifiedActionDialog({ resource, row, name, onClose, onDone }: {
  resource: string; row: ResourceRow; name: string; onClose: () => void; onDone: () => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const { busy, error, run } = useSubmit();
  const title = t(`rc_action_${name}`);
  const phrase = `${REAUTH_ACTIONS[name]} ${row.id}`;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (confirmation !== phrase) return;
    void run(() => Resources.confirmAction(resource, row.id, name, { reason: reason.trim(), confirmation, password }),
      onDone, t('error')).finally(() => setPassword(''));
  };
  return <Modal open title={title} subtitle={row.title} onClose={() => !busy && onClose()} footer={<>
    <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
    <button type="submit" className="btn danger" form="rc-verified-action"
      disabled={busy || confirmation !== phrase || !password || reason.trim().length < 10}>{title}</button>
  </>}>
    <Alert tone="warning">{t(`rc_impact_${name}`)}</Alert>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="rc-verified-action" className="pt-deletion-form" onSubmit={submit}>
      <ReasonField id="rc-action-reason" value={reason} onChange={setReason} />
      <label htmlFor="rc-action-confirm">{t('pt_delete_confirmation').replace('{phrase}', phrase)}</label>
      <input id="rc-action-confirm" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} autoComplete="off" required />
      <label htmlFor="rc-action-password">{t('pt_delete_password')}</label>
      <input id="rc-action-password" value={password} onChange={(event) => setPassword(event.target.value)}
        type="password" autoComplete="current-password" required />
    </form>
  </Modal>;
}

function ReasonDialog({ title, subtitle, onClose, onSubmit, onDone }: {
  title: string; subtitle: string; onClose: () => void; onSubmit: (reason: string) => Promise<unknown>; onDone: () => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const { busy, error, run } = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); run(() => onSubmit(reason.trim()), onDone, t('error')); };
  return <Modal open title={title} subtitle={subtitle} onClose={() => !busy && onClose()} maxWidth={480}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-reason" className="btn" disabled={busy || reason.trim().length < 10}>{title}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="rc-reason" className="pt-deletion-form" onSubmit={submit}>
      <ReasonField id="rc-reason-text" value={reason} onChange={setReason} />
    </form>
  </Modal>;
}

function GlobalResourceSearch({ onClose, onSelect }: {
  onClose: () => void; onSelect: (resource: string, row: ResourceRow) => void;
}) {
  const { t } = useLang();
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<Awaited<ReturnType<typeof Resources.search>>['results']>({});
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(() => {
      if (query.trim().length < 2) { setHits({}); return; }
      Resources.search(query).then(({ results }) => {
        if (live) { setHits(results); setError(''); }
      }).catch((err) => { if (live) setError(errorText(err, t('error'))); });
    }, 260);
    return () => { live = false; window.clearTimeout(timer); };
  }, [query, t]);
  return <Modal open title={t('next10_global_search')} onClose={onClose}>
    <div className="pu-form">
      <label>{t('next10_global_search')}<input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      {error && <Alert tone="danger">{error}</Alert>}
      {Object.entries(hits).map(([resource, page]) => <section key={resource}>
        <h3>{resource === 'accounts' ? t('users') : t(`rc_res_${resource}`, resource)} · {page.count}</h3>
        <div className="pu-resolutions">
          {page.results.map((row) => resource === 'accounts' && row.editor
            ? <Link className="btn secondary" key={row.id} to={row.editor}>{row.title} · #{row.id}</Link>
            : <button type="button" className="btn secondary" key={row.id}
              onClick={() => onSelect(resource, row)}>{row.title} · #{row.id}</button>)}
        </div>
      </section>)}
    </div>
  </Modal>;
}

function ResourceDetails({ resource, row, onClose }: { resource: string; row: ResourceRow; onClose: () => void }) {
  const { t } = useLang();
  const [record, setRecord] = useState<Awaited<ReturnType<typeof Resources.detail>>>();
  const [error, setError] = useState('');
  useEffect(() => {
    let current = true;
    Resources.detail(resource, row.id).then((next) => { if (current) setRecord(next); })
      .catch((err) => { if (current) setError(errorText(err, t('error'))); });
    return () => { current = false; };
  }, [resource, row.id, t]);
  return <Modal open title={t('next10_record_details')} subtitle={row.title} onClose={onClose}
    footer={row.editor && <Link className="btn secondary" to={row.editor}>{t('next10_open_related')}</Link>}>
    {error && <Alert tone="danger">{error}</Alert>}
    {!record && !error && <p role="status">{t('loading')}</p>}
    {record && <>
      <dl className="pt-preview">{Object.entries(record.fields).map(([key, value]) =>
        <Fragment key={key}><dt>{t(`rc_field_${key}`, key.replaceAll('_', ' '))}</dt><dd>{formatField(value)}</dd></Fragment>)}</dl>
      <h3>{t('next10_audit_entries')}</h3>
      {record.audit.length ? <ol>{record.audit.map((row, i) => <li key={i}>
        <strong>{t(`next10_${row.action}`, row.action)} · #{row.actor_id}</strong>
        <p>{row.reason} · {new Date(row.created_at).toLocaleString()}</p>
      </li>)}</ol> : <p>{t('next10_no_audit')}</p>}
    </>}
  </Modal>;
}

function EditDialog({ resource, fields, createIntegers, row, onClose, onDone }: {
  resource: string; fields: string[]; createIntegers: string[]; row: ResourceRow | null; onClose: () => void; onDone: () => void;
}) {
  const { t } = useLang();
  const [values, setValues] = useState<Record<string, string | number | boolean>>(() => ({ ...(row?.editable ?? {}) }));
  const [reason, setReason] = useState('');
  const { busy, error, run } = useSubmit();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(() => row ? Resources.update(resource, row.id, values, reason.trim()) : Resources.create(resource, values, reason.trim()), onDone, t('error'));
  };
  return <Modal open title={row ? t('rc_edit', 'Edit') : t('rc_create', 'Create')} subtitle={row?.title} onClose={() => !busy && onClose()} maxWidth={520}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-edit" className="btn" disabled={busy || reason.trim().length < 10}>{t('rc_save', 'Save')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="rc-edit" className="pt-deletion-form" onSubmit={submit}>
      {(row ? fields : [...fields, ...createIntegers]).map((name) => {
        const value = values[name];
        const id = `rc-field-${name}`;
        if (typeof value === 'boolean') {
          return <label key={name} className="rc-check"><input id={id} type="checkbox" checked={value}
            onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.checked }))} /> {t(`rc_field_${name}`, name)}</label>;
        }
        const numeric = typeof value === 'number' || createIntegers.includes(name) || ['position', 'max_students', 'student_seat_limit', 'time_limit_minutes'].includes(name);
        const manual = resource === 'manual_results';
        const optionalReference = manual && ['profile_id', 'test_id'].includes(name);
        const decimal = manual && ['score', 'max_score'].includes(name);
        const date = name === 'assessed_on' || name === 'lesson_date';
        return <div key={name} className="rc-field">
          <label htmlFor={id}>{t(`rc_field_${name}`, name.replace(/_/g, ' '))}</label>
          {name === 'criteria' ? <>
            <textarea id={id} rows={4} maxLength={5000} aria-describedby="rc-criteria-hint" value={String(value ?? '')}
              onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))} />
            <small id="rc-criteria-hint">{t('next10_criteria_hint')}</small>
          </> : name === 'description'
            ? <textarea id={id} rows={3} value={String(value ?? '')} onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))} />
            : <input id={id} type={date ? 'date' : numeric || decimal ? 'number' : 'text'}
              min={createIntegers.includes(name) ? 1 : 0} step={decimal ? '0.01' : undefined}
              required={date || (createIntegers.includes(name) && !optionalReference) || Boolean(manual && !optionalReference)}
              value={String(value ?? '')} onChange={(e) => setValues((v) => ({
                ...v, [name]: numeric && e.target.value ? Number(e.target.value) : e.target.value,
              }))} />}
        </div>;
      })}
      <ReasonField id="rc-edit-reason" value={reason} onChange={setReason} />
    </form>
  </Modal>;
}

function TransferDialog({ resource, row, onClose, onDone }: { resource: string; row: ResourceRow; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [search, setSearch] = useState('');
  const [owners, setOwners] = useState<{ id: number; label: string; role: string }[]>([]);
  const [ownerId, setOwnerId] = useState<number>();
  const [reason, setReason] = useState('');
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    const timer = window.setTimeout(() => {
      Resources.owners(resource, row.id, search).then((r) => setOwners(r.owners)).catch(() => setOwners([]));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [resource, row.id, search]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ownerId) run(() => Resources.transfer(resource, row.id, ownerId, reason.trim()), onDone, t('error'));
  };
  return <Modal open title={t('rc_transfer', 'Transfer ownership')} subtitle={row.title} onClose={() => !busy && onClose()} maxWidth={520}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-transfer" className="btn" disabled={busy || !ownerId || reason.trim().length < 10}>{t('rc_transfer', 'Transfer ownership')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <p className="muted small">{t('rc_transfer_hint', 'History, results and assignments stay with the record. Only eligible accounts from the same center are listed.')}</p>
    <form id="rc-transfer" className="pt-deletion-form" onSubmit={submit}>
      <label htmlFor="rc-owner-search">{t('rc_owner_search', 'Find a new owner')}</label>
      <input id="rc-owner-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
      <div className="rc-owner-list" role="radiogroup" aria-label={t('rc_col_owner', 'Owner')}>
        {owners.map((o) => (
          <label key={o.id} className="rc-check">
            <input type="radio" name="rc-owner" checked={ownerId === o.id} onChange={() => setOwnerId(o.id)} />
            <span>{o.label}</span> <span className="muted small">{o.role}</span>
          </label>
        ))}
        {owners.length === 0 && <p className="muted small">{t('rc_owner_none', 'No eligible accounts.')}</p>}
      </div>
      <ReasonField id="rc-transfer-reason" value={reason} onChange={setReason} />
    </form>
  </Modal>;
}

function DependencyList({ plan }: { plan: Pick<ResourceDeletionPlan, 'dependencies' | 'blockers' | 'effects'> }) {
  const { t } = useLang();
  if (!plan.dependencies.length && !plan.blockers.length && !Object.keys(plan.effects ?? {}).length) return <p className="muted small">{t('rc_no_dependencies', 'No dependent records.')}</p>;
  return <ul className="rc-deps">
    {plan.dependencies.map((d) => (
      <li key={`${d.category}-${d.model}-${d.name}`} className={`rc-dep is-${d.category}`}>
        <span className="rc-dep__cat">{t(`rc_cat_${d.category}`, d.category)}</span>
        <span className="rc-dep__name">{d.links ? t('rc_model_links', 'Membership and link rows (the linked accounts are kept)') : t(`rc_model_${d.model.replace('.', '_')}`, d.name)}</span>
        <b>{d.count}</b>
        {d.samples.length > 0 && <span className="rc-dep__samples muted small">{d.samples.map((s) => s.label).join(', ')}</span>}
      </li>
    ))}
    {Object.entries(plan.effects ?? {}).map(([effect, count]) => <li className="rc-dep is-detached" key={effect}>
      <span className="rc-dep__cat">{t('next10_effect')}</span>
      <span className="rc-dep__name">{t(`next10_effect_${effect}`, effect.replaceAll('_', ' '))}</span><b>{count}</b>
    </li>)}
    {plan.blockers.filter((b) => b.category === 'guard').map((b) => (
      <li key={b.name} className="rc-dep is-guard"><span className="rc-dep__cat">{t('rc_cat_guard', 'Rule')}</span>
        <span className="rc-dep__name">{t(`rc_guard_${b.name}`, b.detail ?? b.name)}</span></li>
    ))}
  </ul>;
}

function DeletionDialog({ resource, row, onClose, onDone }: { resource: string; row: ResourceRow; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [plan, setPlan] = useState<ResourceDeletionPlan>();
  const [loadError, setLoadError] = useState('');
  const [examRecords, setExamRecords] = useState(false);
  const [assignments, setAssignments] = useState(false);
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    let active = true;
    Resources.deletionPlan(resource, row.id, examRecords, assignments).then((next) => {
      if (active) { setPlan(next); setLoadError(''); }
    }).catch((err) => { if (active) setLoadError(errorText(err, t('error'))); });
    return () => { active = false; };
  }, [resource, row.id, t, examRecords, assignments]);
  const ready = plan?.eligible && Boolean(plan.exam_records) === examRecords && Boolean(plan.remove_assignments) === assignments
    && confirmation === plan.confirmation && password && reason.trim().length >= 10;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) run(() => Resources.remove(resource, row.id, {
      reason: reason.trim(), confirmation, password, exam_records: examRecords, remove_assignments: assignments,
      review_token: plan?.review_token,
    }), onDone, t('error'))
      .finally(() => setPassword(''));
  };
  return <Modal open title={t('pt_delete_review', 'Review permanent deletion')} subtitle={row.title} onClose={() => !busy && onClose()} maxWidth={600}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      {plan?.eligible && <button type="submit" form="rc-delete" className="btn danger" disabled={busy || !ready}>
        {busy ? t('pt_processing') : t('pt_delete_permanently', 'Permanently delete')}</button>}
    </>}>
    {!plan && !loadError && <p role="status">{t('loading')}</p>}
    {(loadError || error) && <Alert tone="danger">{loadError || error}</Alert>}
    {plan && <>
      {plan.can_select_exam_records && <label className="rc-check">
        <input type="checkbox" checked={examRecords} disabled={busy} onChange={(e) => {
          setExamRecords(e.target.checked); setAssignments(false); setConfirmation('');
        }} />
        {t('next10_exam_records')}
      </label>}
      {examRecords && plan.can_remove_assignments && <label className="rc-check">
        <input type="checkbox" checked={assignments} disabled={busy} onChange={(e) => {
          setAssignments(e.target.checked); setConfirmation('');
        }} />
        {t('next10_remove_assignments')}
      </label>}
      {examRecords && <p className="muted small">{t('next10_exam_effects')}</p>}
      <DependencyList plan={plan} />
      {plan.eligible
        ? <Alert tone="warning">{t('rc_eligible', 'Records marked “removed” are deleted with this item. Detached records stay without the link. Payments and audit history are never deleted.')}</Alert>
        : <Alert tone="info">
          <p>{t('rc_blocked', 'This record must be kept for now.')}</p>
          {plan.retention.map((r) => <p key={r} className="small">{t(`rc_retention_${r}`, r)}</p>)}
          {plan.remedies.length > 0 && <p className="small"><b>{t('rc_remedies', 'Available instead:')}</b> {plan.remedies.map((r) => t(`rc_remedy_${r}`, r)).join(' · ')}</p>}
        </Alert>}
      {plan.eligible && <form id="rc-delete" className="pt-deletion-form" onSubmit={submit}>
        <ReasonField id="rc-delete-reason" value={reason} onChange={setReason} />
        <label htmlFor="rc-delete-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', plan.confirmation)}</label>
        <input id="rc-delete-confirm" type="text" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
        <label htmlFor="rc-delete-password">{t('pt_delete_password', 'Current password')}</label>
        <input id="rc-delete-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </form>}
    </>}
  </Modal>;
}

function BulkDialog({ resource, ids, onClose, onDone }: { resource: string; ids: number[]; onClose: () => void; onDone: (n: number) => void }) {
  const { t } = useLang();
  const { user } = useAuth();
  const [examRecords, setExamRecords] = useState(false);
  const [removeAssignments, setRemoveAssignments] = useState(false);
  const canSelectRecords = user?.is_superuser && ['attempts', 'results', 'tests', 'groups'].includes(resource);
  const canSelectAssignments = canSelectRecords && ['tests', 'groups'].includes(resource);
  const [review, setReview] = useState<Awaited<ReturnType<typeof Resources.bulkReview>>>();
  const [archivedOnly, setArchivedOnly] = useState(true);
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [loadError, setLoadError] = useState('');
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    let active = true;
    Resources.bulkReview(resource, ids, examRecords, removeAssignments).then((next) => {
      if (active) { setReview(next); setLoadError(''); }
    }).catch((err) => { if (active) setLoadError(errorText(err, t('error'))); });
    return () => { active = false; };
  }, [resource, ids, t, examRecords, removeAssignments]);
  const ready = review && review.eligible.length > 0 && Boolean(review.exam_records) === examRecords
    && Boolean(review.remove_assignments) === removeAssignments && (!examRecords || review.eligible.length === ids.length)
    && confirmation === review.confirmation && password && reason.trim().length >= 10;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    let deleted = 0;
    run(async () => {
      const outcome = await Resources.bulkDelete(resource, { ids, archived_only: archivedOnly, reason: reason.trim(), confirmation,
        password, exam_records: examRecords, remove_assignments: removeAssignments, review_tokens: review.review_tokens });
      deleted = outcome.deleted;
    }, () => onDone(deleted), t('error')).finally(() => setPassword(''));
  };
  return <Modal open title={t('rc_bulk_title', 'Review bulk deletion')} subtitle={t('rc_bulk_selected', '{n} selected').replace('{n}', String(ids.length))}
    onClose={() => !busy && onClose()} maxWidth={600}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-bulk" className="btn danger" disabled={busy || !ready}>{busy ? t('pt_processing') : t('pt_delete_permanently', 'Permanently delete')}</button>
    </>}>
    {!review && !loadError && <p role="status">{t('loading')}</p>}
    {(loadError || error) && <Alert tone="danger">{loadError || error}</Alert>}
    {canSelectRecords && <label className="rc-check">
      <input type="checkbox" checked={examRecords} disabled={busy} onChange={(e) => {
        setExamRecords(e.target.checked); setRemoveAssignments(false); setConfirmation('');
      }} />
      {t('next10_exam_records')}
    </label>}
    {examRecords && canSelectAssignments && <label className="rc-check">
      <input type="checkbox" checked={removeAssignments} disabled={busy} onChange={(e) => {
        setRemoveAssignments(e.target.checked); setConfirmation('');
      }} />
      {t('next10_remove_assignments')}
    </label>}
    {review && <>
      <dl className="pt-preview">
        <dt>{t('rc_bulk_eligible', 'Eligible for deletion')}</dt><dd className="is-safe">{review.eligible.length}</dd>
        <dt>{t('rc_bulk_retained', 'Retained')}</dt><dd>{review.retained.length}</dd>
      </dl>
      {review.retained.length > 0 && <ul className="rc-deps">
        {review.retained.slice(0, 20).map((item) => (
          <li key={item.id} className="rc-dep is-history"><span className="rc-dep__name">{item.title}</span>
            <span className="muted small">{item.blockers.map((b) => b.detail || `${t(`rc_cat_${b.category}`, b.category)}: ${b.name} (${b.count})`).join('; ')}</span></li>
        ))}
      </ul>}
      {review.reviews?.map((item) => <details key={item.id}><summary>{item.title} · #{item.id}</summary>
        <DependencyList plan={item} />
      </details>)}
      <form id="rc-bulk" className="pt-deletion-form" onSubmit={submit}>
        {!examRecords && <label className="rc-check"><input type="checkbox" checked={archivedOnly} onChange={(e) => setArchivedOnly(e.target.checked)} />
          {t('rc_archived_only', 'Only delete records that are already archived')}</label>}
        <ReasonField id="rc-bulk-reason" value={reason} onChange={setReason} />
        <label htmlFor="rc-bulk-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', review.confirmation)}</label>
        <input id="rc-bulk-confirm" type="text" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
        <label htmlFor="rc-bulk-password">{t('pt_delete_password', 'Current password')}</label>
        <input id="rc-bulk-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </form>
    </>}
  </Modal>;
}

function BulkActionDialog({ resource, ids, action, onClose, onDone }: {
  resource: string; ids: number[]; action: 'archive' | 'restore'; onClose: () => void; onDone: (n: number) => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const { busy, error, run } = useSubmit();
  const title = action === 'archive' ? t('rc_archive', 'Archive') : t('rc_restore', 'Restore');
  const ready = reason.trim().length >= 10 && !busy;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    let updated = 0;
    run(async () => {
      const res = await Resources.bulkAction(resource, { ids, action, reason: reason.trim() });
      updated = res.count;
    }, () => onDone(updated), t('error'));
  };
  return <Modal open title={title} subtitle={t('rc_bulk_selected', '{n} selected').replace('{n}', String(ids.length))}
    onClose={() => !busy && onClose()} maxWidth={480}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-bulk-action" className="btn primary" disabled={!ready}>{busy ? t('pt_processing') : title}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="rc-bulk-action" className="pt-deletion-form" onSubmit={submit}>
      <ReasonField id="rc-bulk-action-reason" value={reason} onChange={setReason} />
    </form>
  </Modal>;
}

function MediaCleanupDialog({ onClose, onDone }: { onClose: () => void; onDone: (n: number) => void }) {
  const { t } = useLang();
  const [scan, setScan] = useState<Awaited<ReturnType<typeof Resources.mediaCleanupScan>>>();
  const [loadError, setLoadError] = useState('');
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const { busy, error, run } = useSubmit();
  const phrase = 'CLEANUP ORPHAN MEDIA';

  useEffect(() => {
    let active = true;
    Resources.mediaCleanupScan()
      .then((res) => { if (active) { setScan(res); setLoadError(''); } })
      .catch((err) => { if (active) setLoadError(errorText(err, t('error'))); });
    return () => { active = false; };
  }, [t]);

  const ready = Boolean(scan && scan.eligible > 0 && confirmation === phrase && password && reason.trim().length >= 10 && !busy);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    let deleted = 0;
    run(async () => {
      const res = await Resources.mediaCleanupExecute({ reason: reason.trim(), confirmation, password });
      deleted = res.deleted;
    }, () => onDone(deleted), t('error')).finally(() => setPassword(''));
  };

  return <Modal open title={t('rc_orphan_media', 'Orphan Media Cleanup')} onClose={() => !busy && onClose()} maxWidth={600}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button type="submit" form="rc-media-cleanup" className="btn danger" disabled={!ready}>
        {busy ? t('pt_processing') : t('rc_cleanup_execute', 'Delete orphan media')}
      </button>
    </>}>
    {!scan && !loadError && <p role="status">{t('loading')}</p>}
    {(loadError || error) && <Alert tone="danger">{loadError || error}</Alert>}
    {scan && <>
      <dl className="pt-preview">
        <dt>{t('rc_cleanup_scanned', 'Scanned files')}</dt><dd>{scan.scanned}</dd>
        <dt>{t('rc_cleanup_eligible', 'Eligible orphans')}</dt><dd className="is-safe">{scan.eligible} ({Math.round(scan.eligible_bytes / 1024)} KB)</dd>
        <dt>{t('rc_cleanup_referenced', 'Referenced in DB')}</dt><dd>{scan.referenced}</dd>
        <dt>{t('rc_cleanup_protected', 'Protected (grace window)')}</dt><dd>{scan.protected}</dd>
        <dt>{t('rc_cleanup_uncertain', 'Uncertain (skipped)')}</dt><dd>{scan.uncertain}</dd>
      </dl>
      {scan.samples.eligible.length > 0 && <ul className="rc-deps">
        {scan.samples.eligible.slice(0, 15).map((path) => (
          <li key={path} className="rc-dep"><span className="rc-dep__name small">{path}</span></li>
        ))}
      </ul>}
      {scan.eligible > 0 ? (
        <form id="rc-media-cleanup" className="pt-deletion-form" onSubmit={submit}>
          <ReasonField id="rc-cleanup-reason" value={reason} onChange={setReason} />
          <label htmlFor="rc-cleanup-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}</label>
          <input id="rc-cleanup-confirm" type="text" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
          <label htmlFor="rc-cleanup-password">{t('pt_delete_password', 'Current password')}</label>
          <input id="rc-cleanup-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </form>
      ) : (
        <Alert tone="info">{t('rc_cleanup_none', 'No eligible orphaned media files found.')}</Alert>
      )}
    </>}
  </Modal>;
}

