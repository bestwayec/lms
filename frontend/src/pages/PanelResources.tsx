import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { Alert, Dropdown, EmptyState, Modal } from '../components/ui';
import ImpactPreviewDeleteModal from '../components/panel/ImpactPreviewDeleteModal';
import PanelConfirmationSection from '../components/panel/PanelConfirmationSection';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  Resources,
  type ResourceCatalogueItem,
  type ResourceRow,
} from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';
import { formatOwnerLabel } from '../lib/displayIdentity';
import {
  REVIEW_TOKEN_TTL_SECONDS,
  computeTokenRemainingSeconds,
  formatCountdown,
  formatModelLabel,
  isReviewTokenStaleError,
  requiresPasswordReauth,
  validateDestructiveConfirmation,
  type DependencyMode,
} from '../lib/panelGovernance';

type Dialog =
  | { kind: 'record'; row: ResourceRow; resource: string }
  | { kind: 'delete'; row: ResourceRow }
  | { kind: 'state'; row: ResourceRow; action: 'archive' | 'restore' }
  | { kind: 'transfer'; row: ResourceRow }
  | { kind: 'action'; row: ResourceRow; name: string }
  | { kind: 'edit'; row: ResourceRow | null }
  | { kind: 'bulk' }
  | { kind: 'bulk_action'; action: 'archive' | 'restore' | 'transfer' }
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
  if (typeof value === 'string' && ISO_DATE.test(value)) return formatDateDMY(value);
  if (typeof value === 'boolean') return value ? '✓' : '—';
  return String(value ?? '—').slice(0, limit);
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

const CORE_RESOURCE_KEYS = new Set<string>([
  'groups',
  'tests',
  'questions',
  'attempts',
  'results',
  'certificates',
  'plans',
  'payment_receipts',
]);

export default function PanelResources() {
  const { t } = useLang();
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [catalogue, setCatalogue] = useState<ResourceCatalogueItem[]>([]);
  const paramResource = searchParams.get('resource') || '';
  const [selectedResource, setSelectedResource] = useState(() => paramResource || 'groups');
  const resource = paramResource || selectedResource;
  const [query, setQuery] = useState('');
  const [globalSearch, setGlobalSearch] = useState(false);
  const [state, setState] = useState<'' | 'active' | 'archived'>('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<{ count: number; results: ResourceRow[] }>();
  const [selected, setSelected] = useState<number[]>([]);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const dedupedCatalogue = useMemo(() => {
    const seen = new Set<string>();
    return catalogue.filter((item) => {
      if (seen.has(item.key)) return false;
      seen.add(item.key);
      return true;
    });
  }, [catalogue]);

  const coreCatalogue = useMemo(
    () => dedupedCatalogue.filter((item) => CORE_RESOURCE_KEYS.has(item.key)),
    [dedupedCatalogue],
  );
  const advancedCatalogue = useMemo(
    () => dedupedCatalogue.filter((item) => !CORE_RESOURCE_KEYS.has(item.key)),
    [dedupedCatalogue],
  );
  const isAdvancedSelected = useMemo(
    () => advancedCatalogue.some((item) => item.key === resource),
    [advancedCatalogue, resource],
  );

  const spec = useMemo(() => dedupedCatalogue.find((c) => c.key === resource), [dedupedCatalogue, resource]);
  const label = (key: string) => t(`rc_res_${key}`, key.replace(/_/g, ' '));

  useEffect(() => {
    Resources.catalogue().then((r) => setCatalogue(r.resources)).catch((err) => setError(errorText(err, t('error'))));
  }, [t]);

  const load = useCallback(() => {
    Resources.list(resource, { q: query, state, page, page_size: PAGE_SIZE })
      .then((r) => { setData(r); setError(''); })
      .catch((err) => setError(errorText(err, t('error'))));
  }, [resource, query, state, page, t]);

  useEffect(() => {
    const timer = window.setTimeout(load, query ? 250 : 0);
    return () => window.clearTimeout(timer);
  }, [load, query]);

  function switchResource(key: string) {
    setSelectedResource(key);
    setPage(1);
    setSelected([]);
    setData(undefined);
    setSearchParams(key === 'groups' ? {} : { resource: key }, { replace: true });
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
    <div className="st-panel-page rc-page">
      <p className="muted small" style={{ margin: 0 }}><Link to="/panel">← {t('panel_back')}</Link></p>
      <header className="st-panel-header">
        <div>
          <h1>{t('rc_title')}</h1>
          <p>{t('rc_subtitle')}</p>
        </div>
        <div className="gx-page-actions">
          <Link className="btn secondary sm" to="/panel/users">{t('next93_account_lifecycle')}</Link>
          {spec?.creatable && (
            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => setDialog({ kind: 'edit', row: null })}>
              + {t('rc_create')}
            </button>
          )}
        </div>
      </header>

      <nav className="rc-types" aria-label={t('rc_types')} data-testid="rc-core-resources">
        {coreCatalogue.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={item.key === resource}
            className={`st-chip${item.key === resource ? ' is-active' : ''}`}
            onClick={() => switchResource(item.key)}
          >
            <span>{label(item.key)}</span>
            <span className="st-chip__count">{item.count}</span>
          </button>
        ))}
      </nav>

      {advancedCatalogue.length > 0 && (
        <details
          className="st-card"
          data-testid="rc-advanced-accordion"
          open={isAdvancedSelected || undefined}
          style={{ padding: '10px 14px', marginTop: 8, marginBottom: 8 }}
        >
          <summary
            style={{
              cursor: 'pointer',
              fontWeight: 700,
              fontSize: 13,
              color: 'var(--text-secondary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              minHeight: 36,
            }}
          >
            <span>
              {t('rc_advanced_tables_toggle')} ({advancedCatalogue.length})
            </span>
          </summary>
          <nav
            className="rc-types"
            aria-label={t('rc_advanced_tables_toggle')}
            style={{ marginTop: 10 }}
          >
            {advancedCatalogue.map((item) => (
              <button
                key={item.key}
                type="button"
                aria-pressed={item.key === resource}
                className={`st-chip${item.key === resource ? ' is-active' : ''}`}
                onClick={() => switchResource(item.key)}
              >
                <span>{label(item.key)}</span>
                <span className="st-chip__count">{item.count}</span>
              </button>
            ))}
          </nav>
        </details>
      )}

      <div className="st-card" style={{ padding: 14 }}>
        <div className="rc-toolbar">
          <input
            type="search"
            aria-label={t('rc_search')}
            placeholder={t('rc_search')}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setPage(1); }}
          />
          {spec?.archivable && (
            <select
              aria-label={t('rc_state')}
              value={state}
              onChange={(e) => { setState(e.target.value as typeof state); setPage(1); }}
            >
              <option value="">{t('rc_state_all')}</option>
              <option value="active">{t('rc_state_active')}</option>
              <option value="archived">{t('rc_state_archived')}</option>
            </select>
          )}
          <button type="button" className="btn secondary sm" onClick={() => setGlobalSearch(true)}>
            {t('next10_global_search')}
          </button>
          {user?.is_superuser && (
            <button type="button" className="btn secondary sm" onClick={() => setDialog({ kind: 'cleanup' })}>
              {t('rc_orphan_media')}
            </button>
          )}
        </div>

        {selected.length > 0 && (
          <div className="pu-bulk" style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--st-border-subtle)' }}>
            <strong>{t('next93_selected').replace('{n}', String(selected.length))}</strong>
            {spec?.archivable && (
              <>
                <button type="button" className="btn secondary sm" onClick={() => setDialog({ kind: 'bulk_action', action: 'archive' })}>
                  {t('rc_bulk_archive').replace('{n}', String(selected.length))}
                </button>
                <button type="button" className="btn secondary sm" onClick={() => setDialog({ kind: 'bulk_action', action: 'restore' })}>
                  {t('rc_bulk_restore').replace('{n}', String(selected.length))}
                </button>
              </>
            )}
            {spec?.transferable && (
              <button type="button" className="btn secondary sm" onClick={() => setDialog({ kind: 'bulk_action', action: 'transfer' })}>
                {t('panel_bulk_transfer').replace('{n}', String(selected.length))}
              </button>
            )}
            <button type="button" className="btn danger sm" style={{ minHeight: 40 }} onClick={() => setDialog({ kind: 'bulk' })}>
              {t('rc_bulk_delete').replace('{n}', String(selected.length))}
            </button>
            <button type="button" className="btn ghost sm" onClick={() => setSelected([])}>
              {t('next93_clear_selection')}
            </button>
          </div>
        )}
      </div>

      {globalSearch && (
        <GlobalResourceSearch
          onClose={() => setGlobalSearch(false)}
          onSelect={(key, row) => { setGlobalSearch(false); setDialog({ kind: 'record', row, resource: key }); }}
        />
      )}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
      {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}

      {resource === 'manual_results' && (
        <Alert tone="info">{t('panel_manual_result_provenance_hint')}</Alert>
      )}
      {resource === 'student_answers' && (
        <Alert tone="warning">{t('panel_grade_correction_reconcile_hint')}</Alert>
      )}
      {resource === 'certificates' && (
        <Alert tone="info">{t('panel_certificates_governance_hint')}</Alert>
      )}
      {resource === 'rash_calibrations' && (
        <Alert tone="info">{t('panel_rash_calibration_gov_hint')}</Alert>
      )}

      {data && rows.length === 0 && (
        <EmptyState icon="∅" title={t('rc_empty')} description={t('rc_empty_hint')} />
      )}

      {rows.length > 0 && (
        <div className="st-card pt-list" style={{ padding: 0 }}>
          <table className="pt-table rc-table">
            <thead>
              <tr>
                <th className="pt-c-check">
                  <label className="pt-check">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={() => setSelected(allSelected ? [] : rows.map((r) => r.id))}
                    />
                    <span className="pt-check__label">{t('rc_select_all')}</span>
                  </label>
                </th>
                <th className="pt-c-title">{t('rc_col_record')}</th>
                <th>{t('rc_col_state')}</th>
                {spec?.transferable && <th>{t('rc_col_owner')}</th>}
                <th className="pt-c-actions"><span className="pt-check__label">{t('rc_col_actions')}</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className={selected.includes(row.id) ? 'is-selected' : ''}>
                  <td className="pt-c-check">
                    <label className="pt-check">
                      <input
                        type="checkbox"
                        checked={selected.includes(row.id)}
                        onChange={() => setSelected((s) => s.includes(row.id) ? s.filter((x) => x !== row.id) : [...s, row.id])}
                      />
                      <span className="pt-check__label">{row.title}</span>
                    </label>
                  </td>
                  <td className="pt-c-title" data-label={t('rc_col_record')}>
                    {row.editor ? <Link className="pt-title" to={row.editor}>{row.title}</Link> : <span className="pt-title">{row.title}</span>}
                    <div className="pt-meta">
                      <span className="st-pill st-pill--indigo tabular-nums">#{row.id}</span>
                      {Object.entries(row.fields).filter(([k]) => !['status', 'is_active'].includes(k)).slice(0, 3).map(([k, v]) => (
                        <span key={k}>{formatField(v, 24)}</span>
                      ))}
                    </div>
                  </td>
                  <td data-label={t('rc_col_state')}>
                    <span className={`st-pill ${row.state === 'active' ? 'st-pill--emerald' : row.state === 'draft' ? 'st-pill--amber' : ''}`}>
                      {t(`rc_state_${row.state}`, row.state)}
                    </span>
                  </td>
                  {spec?.transferable && (
                    <td data-label={t('rc_col_owner')} className="muted small">
                      {formatOwnerLabel(row.owner?.label, t('tg_user_badge'))}
                    </td>
                  )}
                  <td className="pt-c-actions">
                    <Dropdown
                      trigger={<span className="btn secondary pt-more" aria-label={t('rc_col_actions')}>⋯</span>}
                      items={[
                        { id: 'record', label: t('next10_record_details'), onClick: () => setDialog({ kind: 'record', row, resource }) },
                        ...(spec && spec.editable.length ? [{ id: 'edit', label: t('rc_edit'), onClick: () => setDialog({ kind: 'edit', row }) }] : []),
                        ...(spec?.transferable ? [{ id: 'transfer', label: t('rc_transfer'), onClick: () => setDialog({ kind: 'transfer', row }) }] : []),
                        ...(spec?.archivable ? [row.state === 'archived'
                          ? { id: 'restore', label: t('rc_restore'), onClick: () => setDialog({ kind: 'state', row, action: 'restore' }) }
                          : { id: 'archive', label: t('rc_archive'), onClick: () => setDialog({ kind: 'state', row, action: 'archive' }) }] : []),
                        ...(row.actions ?? []).filter((name) => user?.is_superuser || !REAUTH_ACTIONS[name]).map((name) => ({
                          id: name, label: t(`rc_action_${name}`, name), onClick: () => setDialog({ kind: 'action', row, name }),
                        })),
                        { id: 'delete', label: t('rc_delete'), danger: true, onClick: () => setDialog({ kind: 'delete', row }) },
                      ]}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && totalPages > 1 && (
        <div className="pt-pager">
          <span className="muted small">{t('rc_page').replace('{p}', String(page)).replace('{n}', String(totalPages))}</span>
          <span className="pt-actions">
            <button type="button" className="btn secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>{t('rc_prev')}</button>
            <button type="button" className="btn secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>{t('rc_next')}</button>
          </span>
        </div>
      )}

      {dialog?.kind === 'record' && <ResourceDetails resource={dialog.resource} row={dialog.row} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'delete' && (
        <ImpactPreviewDeleteModal
          resource={resource}
          row={dialog.row}
          onClose={() => setDialog(null)}
          onDeleted={() => done(t('rc_deleted'))}
        />
      )}
      {dialog?.kind === 'state' && (
        <ReasonDialog
          title={dialog.action === 'archive' ? t('rc_archive') : t('rc_restore')}
          subtitle={dialog.row.title}
          onClose={() => setDialog(null)}
          onSubmit={(reason) => Resources.setState(resource, dialog.row.id, dialog.action, reason)}
          onDone={() => done(dialog.action === 'archive' ? t('rc_archived') : t('rc_restored'))}
        />
      )}
      {dialog?.kind === 'action' && REAUTH_ACTIONS[dialog.name] && (
        <VerifiedActionDialog
          resource={resource}
          row={dialog.row}
          name={dialog.name}
          onClose={() => setDialog(null)}
          onDone={() => done(t('rc_action_done'))}
        />
      )}
      {dialog?.kind === 'action' && !REAUTH_ACTIONS[dialog.name] && (
        <ReasonDialog
          title={t(`rc_action_${dialog.name}`, dialog.name)}
          subtitle={dialog.row.title}
          onClose={() => setDialog(null)}
          onSubmit={(reason) => Resources.action(resource, dialog.row.id, dialog.name, reason)}
          onDone={() => done(t('rc_action_done'))}
        />
      )}
      {dialog?.kind === 'transfer' && (
        <TransferDialog
          resource={resource}
          row={dialog.row}
          onClose={() => setDialog(null)}
          onDone={() => done(t('rc_transferred'))}
        />
      )}
      {dialog?.kind === 'edit' && spec && (
        <EditDialog
          resource={resource}
          fields={spec.editable}
          createIntegers={spec.create_integer_fields ?? []}
          row={dialog.row}
          onClose={() => setDialog(null)}
          onDone={() => done(t('rc_saved'))}
        />
      )}
      {dialog?.kind === 'bulk' && (
        <BulkDialog
          resource={resource}
          ids={selected}
          onClose={() => setDialog(null)}
          onDone={(n) => done(t('rc_bulk_done').replace('{n}', String(n)))}
        />
      )}
      {dialog?.kind === 'bulk_action' && (
        <BulkActionDialog
          resource={resource}
          ids={selected}
          action={dialog.action}
          onClose={() => setDialog(null)}
          onDone={(n) => done(t('rc_bulk_action_done').replace('{n}', String(n)))}
        />
      )}
      {dialog?.kind === 'cleanup' && (
        <MediaCleanupDialog
          onClose={() => setDialog(null)}
          onDone={(n) => done(t('rc_cleanup_done').replace('{n}', String(n)))}
        />
      )}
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
  return { busy, error, setError, run };
}

function ReasonField({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const { t } = useLang();
  return (
    <>
      <label htmlFor={id}>{t('pt_delete_reason')}</label>
      <textarea id={id} rows={3} minLength={10} maxLength={500} required value={value} onChange={(e) => onChange(e.target.value)} />
    </>
  );
}

function VerifiedActionDialog({ resource, row, name, onClose, onDone }: {
  resource: string; row: ResourceRow; name: string; onClose: () => void; onDone: () => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const { busy, error, run } = useSubmit();
  const title = t(`rc_action_${name}`, name);
  const phrase = `${REAUTH_ACTIONS[name]} ${row.id}`;
  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired: true,
  });
  const ready = validation.valid && !busy;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!ready) return;
    void run(() => Resources.confirmAction(resource, row.id, name, { reason: reason.trim(), confirmation, password }),
      onDone, t('error')).finally(() => setPassword(''));
  };

  return (
    <Modal
      open
      title={title}
      subtitle={`${row.title} · #${row.id}`}
      onClose={() => !busy && onClose()}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" className="btn danger" form="rc-verified-action" disabled={!ready}>
            {busy ? t('pt_processing') : title}
          </button>
        </>
      }
    >
      <div style={{ marginBottom: 12 }}>
        <Alert tone="warning">{t(`rc_impact_${name}`, title)}</Alert>
      </div>
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <PanelConfirmationSection
        formId="rc-verified-action"
        targetLabel={`${row.title} (#${row.id})`}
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
    </Modal>
  );
}

function ReasonDialog({ title, subtitle, onClose, onSubmit, onDone }: {
  title: string; subtitle: string; onClose: () => void; onSubmit: (reason: string) => Promise<unknown>; onDone: () => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const { busy, error, run } = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); run(() => onSubmit(reason.trim()), onDone, t('error')); };
  return (
    <Modal
      open
      title={title}
      subtitle={subtitle}
      onClose={() => !busy && onClose()}
      maxWidth={480}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" form="rc-reason" className="btn primary" disabled={busy || reason.trim().length < 10}>{title}</button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <form id="rc-reason" className="pt-deletion-form" onSubmit={submit}>
        <ReasonField id="rc-reason-text" value={reason} onChange={setReason} />
      </form>
    </Modal>
  );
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
  return (
    <Modal open title={t('next10_global_search')} onClose={onClose}>
      <div className="pu-form">
        <label><span>{t('next10_global_search')}</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        {error && <Alert tone="danger">{error}</Alert>}
        {Object.entries(hits).map(([resource, page]) => (
          <section key={resource}>
            <h3>{resource === 'accounts' ? t('users') : t(`rc_res_${resource}`, resource)} · {page.count}</h3>
            <div className="pu-resolutions">
              {page.results.map((row) => resource === 'accounts' && row.editor
                ? <Link className="btn secondary" key={row.id} to={row.editor}>{row.title} · #{row.id}</Link>
                : <button type="button" className="btn secondary" key={row.id} onClick={() => onSelect(resource, row)}>{row.title} · #{row.id}</button>)}
            </div>
          </section>
        ))}
      </div>
    </Modal>
  );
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
  return (
    <Modal
      open
      title={t('next10_record_details')}
      subtitle={row.title}
      onClose={onClose}
      footer={row.editor && <Link className="btn secondary" to={row.editor}>{t('next10_open_related')}</Link>}
    >
      {error && <Alert tone="danger">{error}</Alert>}
      {!record && !error && <p role="status">{t('loading')}</p>}
      {record && (
        <>
          <dl className="pt-preview">
            {Object.entries(record.fields).map(([key, value]) => (
              <Fragment key={key}><dt>{t(`rc_field_${key}`, key.replaceAll('_', ' '))}</dt><dd>{formatField(value)}</dd></Fragment>
            ))}
          </dl>
          <h3>{t('next10_audit_entries')}</h3>
          {record.audit.length ? (
            <ol>
              {record.audit.map((entry, i) => (
                <li key={i}>
                  <strong>{t(`next10_${entry.action}`, entry.action)} · #{entry.actor_id}</strong>
                  <p>{entry.reason} · {new Date(entry.created_at).toLocaleString()}</p>
                </li>
              ))}
            </ol>
          ) : (
            <p>{t('next10_no_audit')}</p>
          )}
        </>
      )}
    </Modal>
  );
}

const BOOLEAN_EDIT_FIELDS = new Set([
  'is_active',
  'is_verified',
  'is_enabled',
  'is_approved',
  'is_correct',
  'distribution_confirmed',
  'classroom_distribution_confirmed',
]);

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
  return (
    <Modal
      open
      title={row ? t('rc_edit') : t('rc_create')}
      subtitle={row?.title}
      onClose={() => !busy && onClose()}
      maxWidth={540}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" form="rc-edit" className="btn primary" disabled={busy || reason.trim().length < 10}>{t('rc_save')}</button>
        </>
      }
    >
      {resource === 'manual_results' && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="info">{t('panel_manual_result_provenance_hint')}</Alert>
        </div>
      )}
      {resource === 'student_answers' && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="warning">{t('panel_grade_correction_reconcile_hint')}</Alert>
        </div>
      )}
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <form id="rc-edit" className="pt-deletion-form" onSubmit={submit}>
        {(row ? fields : [...fields, ...createIntegers]).map((name) => {
          const value = values[name];
          const id = `rc-field-${name}`;
          if (typeof value === 'boolean' || BOOLEAN_EDIT_FIELDS.has(name)) {
            return (
              <label key={name} className="rc-check">
                <input id={id} type="checkbox" checked={Boolean(value)}
                  onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.checked }))} />
                {t(`rc_field_${name}`, name)}
              </label>
            );
          }
          const numeric = typeof value === 'number' || createIntegers.includes(name) || ['position', 'max_students', 'student_seat_limit', 'time_limit_minutes'].includes(name);
          const manual = resource === 'manual_results';
          const optionalReference = manual && ['profile_id', 'test_id'].includes(name);
          const decimal = manual && ['score', 'max_score'].includes(name);
          const date = name === 'assessed_on' || name === 'lesson_date';
          return (
            <div key={name} className="rc-field">
              <label htmlFor={id}>{t(`rc_field_${name}`, name.replace(/_/g, ' '))}</label>
              {name === 'criteria' ? (
                <>
                  <textarea id={id} rows={4} maxLength={5000} aria-describedby="rc-criteria-hint" value={String(value ?? '')}
                    onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))} />
                  <small id="rc-criteria-hint">{t('next10_criteria_hint')}</small>
                </>
              ) : name === 'description' ? (
                <textarea id={id} rows={3} value={String(value ?? '')} onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))} />
              ) : (
                <input
                  id={id}
                  type={date ? 'date' : numeric || decimal ? 'number' : 'text'}
                  min={createIntegers.includes(name) ? 1 : 0}
                  step={decimal ? '0.01' : undefined}
                  required={date || (createIntegers.includes(name) && !optionalReference) || Boolean(manual && !optionalReference)}
                  value={String(value ?? '')}
                  onChange={(e) => setValues((v) => ({
                    ...v, [name]: numeric && e.target.value ? Number(e.target.value) : e.target.value,
                  }))}
                />
              )}
            </div>
          );
        })}
        <ReasonField id="rc-edit-reason" value={reason} onChange={setReason} />
      </form>
    </Modal>
  );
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
  return (
    <Modal
      open
      title={t('rc_transfer')}
      subtitle={row.title}
      onClose={() => !busy && onClose()}
      maxWidth={520}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" form="rc-transfer" className="btn primary" disabled={busy || !ownerId || reason.trim().length < 10}>{t('rc_transfer')}</button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <p className="muted small">{t('rc_transfer_hint')}</p>
      <form id="rc-transfer" className="pt-deletion-form" onSubmit={submit}>
        <label htmlFor="rc-owner-search">{t('rc_owner_search')}</label>
        <input id="rc-owner-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        <div className="rc-owner-list" role="radiogroup" aria-label={t('rc_col_owner')}>
          {owners.map((o) => (
            <label key={o.id} className="rc-check">
              <input type="radio" name="rc-owner" checked={ownerId === o.id} onChange={() => setOwnerId(o.id)} />
              <span>{o.label}</span> <span className="muted small">{o.role}</span>
            </label>
          ))}
          {owners.length === 0 && <p className="muted small">{t('rc_owner_none')}</p>}
        </div>
        <ReasonField id="rc-transfer-reason" value={reason} onChange={setReason} />
      </form>
    </Modal>
  );
}

function DependencyList({ plan }: { plan: Pick<{ dependencies: ResourceRow[] | never[]; blockers: never[]; effects?: Record<string, number> }, never> & {
  dependencies: { category: string; model: string; name: string; links?: boolean; count: number; samples: { id: number; label: string }[] }[];
  blockers: { category: string; model: string; name: string; count: number; detail?: string }[];
  effects?: Record<string, number>;
} }) {
  const { t, lang } = useLang();
  if (!plan.dependencies.length && !plan.blockers.length && !Object.keys(plan.effects ?? {}).length) {
    return <p className="muted small">{t('rc_no_dependencies')}</p>;
  }
  return (
    <ul className="rc-deps">
      {plan.dependencies.map((d) => (
        <li key={`${d.category}-${d.model}-${d.name}`} className={`rc-dep is-${d.category}`}>
          <span className="rc-dep__cat">{t(`rc_cat_${d.category}`, d.category)}</span>
          <span className="rc-dep__name">{d.links ? t('rc_model_links') : formatModelLabel(d.model, lang, t(`rc_model_${d.model.replace('.', '_')}`, d.name))}</span>
          <b>{d.count}</b>
          {d.samples.length > 0 && <span className="rc-dep__samples muted small">{d.samples.map((s) => s.label).join(', ')}</span>}
        </li>
      ))}
      {Object.entries(plan.effects ?? {}).map(([effect, count]) => (
        <li className="rc-dep is-detached" key={effect}>
          <span className="rc-dep__cat">{t('next10_effect')}</span>
          <span className="rc-dep__name">{t(`next10_effect_${effect}`, effect.replaceAll('_', ' '))}</span><b>{count}</b>
        </li>
      ))}
      {plan.blockers.filter((b) => b.category === 'guard').map((b) => (
        <li key={b.name} className="rc-dep is-guard">
          <span className="rc-dep__cat">{t('rc_cat_guard')}</span>
          <span className="rc-dep__name">{t(`rc_guard_${b.name}`, b.detail ?? b.name)}</span>
        </li>
      ))}
    </ul>
  );
}

function BulkDialog({ resource, ids, onClose, onDone }: { resource: string; ids: number[]; onClose: () => void; onDone: (n: number) => void }) {
  const { t } = useLang();
  const { user } = useAuth();
  const [dependencyMode, setDependencyMode] = useState<DependencyMode>('default');
  const [examRecords, setExamRecords] = useState(false);
  const [removeAssignments, setRemoveAssignments] = useState(false);
  const canSelectRecords = user?.is_superuser && ['attempts', 'results', 'tests', 'groups'].includes(resource);
  const canSelectAssignments = canSelectRecords && ['tests', 'groups'].includes(resource);
  const [review, setReview] = useState<Awaited<ReturnType<typeof Resources.bulkReview>>>();
  const [issuedAt, setIssuedAt] = useState<number>(() => Date.now());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [archivedOnly, setArchivedOnly] = useState(true);
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [loadError, setLoadError] = useState('');
  const [reviewNonce, setReviewNonce] = useState(0);
  const { busy, error, setError, run } = useSubmit();

  const triggerReviewRefresh = useCallback(() => {
    setReviewNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    let live = true;
    Resources.bulkReview(resource, ids, {
      examRecords: examRecords || dependencyMode === 'cascade',
      removeAssignments,
      dependencyMode,
    })
      .then((next) => {
        if (!live) return;
        setReview(next);
        setIssuedAt(Date.now());
        setNowMs(Date.now());
        setLoadError('');
      })
      .catch((err) => {
        if (live) setLoadError(errorText(err, t('error')));
      });
    return () => {
      live = false;
    };
  }, [resource, ids, examRecords, removeAssignments, dependencyMode, reviewNonce, t]);

  useEffect(() => {
    if (!review?.review_tokens || Object.keys(review.review_tokens).length === 0) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [review?.review_tokens]);

  const hasTokens = Boolean(review?.review_tokens && Object.keys(review.review_tokens).length > 0);
  const remainingTtl = hasTokens ? computeTokenRemainingSeconds(issuedAt, nowMs, REVIEW_TOKEN_TTL_SECONDS) : REVIEW_TOKEN_TTL_SECONDS;
  const tokenExpired = hasTokens && remainingTtl <= 0;

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: review?.confirmation ?? '',
    password,
    passwordRequired: true,
    tokenExpired,
  });

  const expectedExamRecords =
    (examRecords || dependencyMode === 'cascade') &&
    ['attempts', 'results', 'tests', 'groups'].includes(resource);
  const expectedRemoveAssignments =
    (removeAssignments || dependencyMode === 'cascade') &&
    ['tests', 'groups'].includes(resource);

  const ready = Boolean(
    review &&
      review.eligible.length > 0 &&
      Boolean(review.exam_records) === expectedExamRecords &&
      Boolean(review.remove_assignments) === expectedRemoveAssignments &&
      (!expectedExamRecords || review.eligible.length === ids.length) &&
      validation.valid &&
      !busy,
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready || !review) return;
    let deleted = 0;
    run(async () => {
      try {
        const outcome = await Resources.bulkDelete(resource, {
          ids,
          archived_only: dependencyMode === 'cascade' ? false : archivedOnly,
          reason: reason.trim(),
          confirmation,
          password,
          exam_records: expectedExamRecords,
          remove_assignments: expectedRemoveAssignments,
          review_tokens: review.review_tokens,
          dependency_mode: dependencyMode,
        });
        deleted = outcome.deleted;
      } catch (err) {
        if (isReviewTokenStaleError(err)) {
          triggerReviewRefresh();
        }
        throw err;
      }
    }, () => onDone(deleted), t('error')).finally(() => setPassword(''));
  };

  return (
    <Modal
      open
      title={t('rc_bulk_title')}
      subtitle={t('rc_bulk_selected').replace('{n}', String(ids.length))}
      onClose={() => !busy && onClose()}
      maxWidth={640}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="button" className="btn secondary" onClick={triggerReviewRefresh} disabled={busy}>
            <RefreshCw size={14} aria-hidden />
            <span>{t('panel_refresh_preview')}</span>
          </button>
          <button type="submit" form="rc-bulk" className="btn danger" disabled={!ready}>
            {busy ? t('pt_processing') : t('pt_delete_permanently')}
          </button>
        </>
      }
    >
      {!review && !loadError && <p role="status">{t('loading')}</p>}
      {(loadError || error) && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="danger" onClose={() => { setError(''); setLoadError(''); }}>{loadError || error}</Alert>
        </div>
      )}

      {hasTokens && (
        <div className={`st-ttl-bar${tokenExpired ? ' is-expired' : ''}`}>
          <span>
            {tokenExpired ? t('panel_token_expired') : t('panel_token_ttl')}:{' '}
            <strong className="st-font-mono">{formatCountdown(remainingTtl)}</strong>
          </span>
          <button type="button" className="btn secondary sm" onClick={triggerReviewRefresh} disabled={busy}>
            <RefreshCw size={13} aria-hidden />
            <span>{t('panel_refresh_preview')}</span>
          </button>
        </div>
      )}

      {user?.is_superuser && (
        <div className="st-mode-grid">
          {(['default', 'detach', 'cascade'] as DependencyMode[]).map((mode) => (
            <button
              key={mode}
              type="button"
              disabled={busy}
              className={`st-mode-card${dependencyMode === mode ? ' is-active' : ''}`}
              onClick={() => {
                setDependencyMode(mode);
                setConfirmation('');
                if (mode === 'cascade') {
                  setExamRecords(true);
                  setRemoveAssignments(true);
                }
              }}
            >
              <strong>{t(`panel_mode_${mode}`)}</strong>
              <span>{t(`panel_mode_${mode}_desc`)}</span>
            </button>
          ))}
        </div>
      )}

      {canSelectRecords && (
        <label className="rc-check">
          <input type="checkbox" checked={examRecords || dependencyMode === 'cascade'} disabled={busy || dependencyMode === 'cascade'}
            onChange={(e) => { setExamRecords(e.target.checked); setRemoveAssignments(false); setConfirmation(''); }} />
          {t('next10_exam_records')}
        </label>
      )}
      {(examRecords || dependencyMode === 'cascade') && canSelectAssignments && (
        <label className="rc-check">
          <input type="checkbox" checked={removeAssignments} disabled={busy}
            onChange={(e) => { setRemoveAssignments(e.target.checked); setConfirmation(''); }} />
          {t('next10_remove_assignments')}
        </label>
      )}

      {review && (
        <>
          <dl className="pt-preview">
            <dt>{t('rc_bulk_eligible')}</dt><dd className="is-safe">{review.eligible.length}</dd>
            <dt>{t('rc_bulk_retained')}</dt><dd>{review.retained.length}</dd>
          </dl>
          {review.retained.length > 0 && (
            <ul className="rc-deps">
              {review.retained.slice(0, 20).map((item) => (
                <li key={item.id} className="rc-dep is-history">
                  <span className="rc-dep__name">{item.title}</span>
                  <span className="muted small">
                    {item.blockers.map((b) => b.detail || `${t(`rc_cat_${b.category}`, b.category)}: ${b.name} (${b.count})`).join('; ')}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {review.reviews?.map((item) => (
            <details key={item.id} style={{ marginBottom: 6 }}>
              <summary>{item.title} · #{item.id}</summary>
              <DependencyList plan={item} />
            </details>
          ))}
          {review.eligible.length > 0 && (
            <PanelConfirmationSection
              formId="rc-bulk"
              targetLabel={t('rc_bulk_selected').replace('{n}', String(review.eligible.length))}
              phrase={review.confirmation}
              reason={reason}
              onReasonChange={setReason}
              confirmation={confirmation}
              onConfirmationChange={setConfirmation}
              password={password}
              onPasswordChange={setPassword}
              passwordRequired
              busy={busy}
              extraFields={
                !examRecords && dependencyMode !== 'cascade' ? (
                  <label className="rc-check">
                    <input type="checkbox" checked={archivedOnly} onChange={(e) => setArchivedOnly(e.target.checked)} />
                    {t('rc_archived_only')}
                  </label>
                ) : null
              }
              onSubmit={submit}
            />
          )}
        </>
      )}
    </Modal>
  );
}

function BulkActionDialog({ resource, ids, action, onClose, onDone }: {
  resource: string; ids: number[]; action: 'archive' | 'restore' | 'transfer'; onClose: () => void; onDone: (n: number) => void;
}) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const [ownerId, setOwnerId] = useState<string>('');
  const [owners, setOwners] = useState<{ id: number; label: string; role: string }[]>([]);
  const { busy, error, run } = useSubmit();

  useEffect(() => {
    if (action !== 'transfer' || ids.length === 0) return;
    Resources.owners(resource, ids[0], '')
      .then((r) => setOwners(r.owners || []))
      .catch(() => setOwners([]));
  }, [action, resource, ids]);

  const title = action === 'archive' ? t('rc_archive') : action === 'restore' ? t('rc_restore') : t('rc_transfer');
  const ready = reason.trim().length >= 10 && (action !== 'transfer' || Boolean(ownerId)) && !busy;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    let updated = 0;
    run(async () => {
      const res = await Resources.bulkAction(resource, {
        ids,
        action,
        ...(action === 'transfer' ? { owner_id: Number(ownerId) } : {}),
        reason: reason.trim(),
      });
      updated = res.count;
    }, () => onDone(updated), t('error'));
  };

  return (
    <Modal
      open
      title={title}
      subtitle={t('rc_bulk_selected').replace('{n}', String(ids.length))}
      onClose={() => !busy && onClose()}
      maxWidth={500}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="submit" form="rc-bulk-action" className="btn primary" disabled={!ready}>{busy ? t('pt_processing') : title}</button>
        </>
      }
    >
      {error && <div style={{ marginBottom: 12 }}><Alert tone="danger">{error}</Alert></div>}
      <form id="rc-bulk-action" className="pt-deletion-form" onSubmit={submit}>
        {action === 'transfer' && (
          <label htmlFor="rc-bulk-owner">
            <span>{t('tm_new_owner')}</span>
            <select id="rc-bulk-owner" required value={ownerId} onChange={(e) => setOwnerId(e.target.value)} disabled={busy}>
              <option value="">{t('tm_choose_owner')}</option>
              {owners.map((o) => <option key={o.id} value={o.id}>{o.label} · {o.role}</option>)}
            </select>
          </label>
        )}
        <ReasonField id="rc-bulk-action-reason" value={reason} onChange={setReason} />
      </form>
    </Modal>
  );
}

function MediaCleanupDialog({ onClose, onDone }: { onClose: () => void; onDone: (n: number) => void }) {
  const { t } = useLang();
  const [scan, setScan] = useState<Awaited<ReturnType<typeof Resources.mediaCleanupScan>>>();
  const [issuedAt, setIssuedAt] = useState<number>(() => Date.now());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [loadError, setLoadError] = useState('');
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [scanNonce, setScanNonce] = useState(0);
  const { busy, error, setError, run } = useSubmit();
  const phrase = 'CLEANUP ORPHAN MEDIA';

  const triggerScanRefresh = useCallback(() => {
    setScanNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    let live = true;
    Resources.mediaCleanupScan()
      .then((res) => {
        if (!live) return;
        setScan(res);
        setIssuedAt(Date.now());
        setNowMs(Date.now());
        setLoadError('');
      })
      .catch((err) => {
        if (live) setLoadError(errorText(err, t('error')));
      });
    return () => {
      live = false;
    };
  }, [scanNonce, t]);

  useEffect(() => {
    if (!scan?.review_token) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [scan?.review_token]);

  const remainingTtl = scan?.review_token
    ? computeTokenRemainingSeconds(issuedAt, nowMs, REVIEW_TOKEN_TTL_SECONDS)
    : REVIEW_TOKEN_TTL_SECONDS;
  const tokenExpired = Boolean(scan?.review_token) && remainingTtl <= 0;
  const passwordRequired = requiresPasswordReauth(scan);

  const validation = validateDestructiveConfirmation({
    reason,
    confirmation,
    expectedPhrase: phrase,
    password,
    passwordRequired,
    tokenExpired,
  });
  const ready = Boolean(scan && scan.eligible > 0 && validation.valid && !busy);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready || !scan) return;
    let deleted = 0;
    run(async () => {
      try {
        const res = await Resources.mediaCleanupExecute({
          reason: reason.trim(),
          confirmation,
          password,
          review_token: scan.review_token,
          require_review_token: Boolean(scan.review_token),
        });
        deleted = res.deleted;
      } catch (err) {
        if (isReviewTokenStaleError(err)) triggerScanRefresh();
        throw err;
      }
    }, () => onDone(deleted), t('error')).finally(() => setPassword(''));
  };

  return (
    <Modal
      open
      title={t('rc_orphan_media')}
      onClose={() => !busy && onClose()}
      maxWidth={620}
      footer={
        <>
          <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
          <button type="button" className="btn secondary" onClick={triggerScanRefresh} disabled={busy}>
            <RefreshCw size={14} aria-hidden />
            <span>{t('panel_refresh_preview')}</span>
          </button>
          <button type="submit" form="rc-media-cleanup" className="btn danger" disabled={!ready}>
            {busy ? t('pt_processing') : t('rc_cleanup_execute')}
          </button>
        </>
      }
    >
      {!scan && !loadError && <p role="status">{t('loading')}</p>}
      {(loadError || error) && (
        <div style={{ marginBottom: 12 }}>
          <Alert tone="danger" onClose={() => { setError(''); setLoadError(''); }}>{loadError || error}</Alert>
        </div>
      )}
      {scan && (
        <>
          <div className="st-protection-row" style={{ marginBottom: 10 }}>
            <span className="st-pill st-pill--emerald">
              <ShieldCheck size={12} aria-hidden />
              {t('panel_prot_shared_media')}
            </span>
          </div>

          {scan.review_token && (
            <div className={`st-ttl-bar${tokenExpired ? ' is-expired' : ''}`}>
              <span>
                {tokenExpired ? t('panel_token_expired') : t('panel_token_ttl')}:{' '}
                <strong className="st-font-mono">{formatCountdown(remainingTtl)}</strong>
              </span>
              <button type="button" className="btn secondary sm" onClick={triggerScanRefresh} disabled={busy}>
                <RefreshCw size={13} aria-hidden />
                <span>{t('panel_refresh_preview')}</span>
              </button>
            </div>
          )}

          <dl className="pt-preview">
            <dt>{t('rc_cleanup_scanned')}</dt><dd>{scan.scanned}</dd>
            <dt>{t('rc_cleanup_eligible')}</dt><dd className="is-safe">{scan.eligible} ({Math.round(scan.eligible_bytes / 1024)} KB)</dd>
            <dt>{t('rc_cleanup_referenced')}</dt><dd>{scan.referenced}</dd>
            <dt>{t('rc_cleanup_protected')}</dt><dd>{scan.protected}</dd>
            <dt>{t('rc_cleanup_uncertain')}</dt><dd>{scan.uncertain}</dd>
          </dl>

          {scan.samples.eligible.length > 0 && (
            <ul className="rc-deps">
              {scan.samples.eligible.slice(0, 15).map((path) => (
                <li key={path} className="rc-dep"><span className="rc-dep__name small">{path}</span></li>
              ))}
            </ul>
          )}

          {scan.eligible > 0 ? (
            <PanelConfirmationSection
              formId="rc-media-cleanup"
              targetLabel={`${scan.eligible} ${t('rc_cleanup_eligible')}`}
              phrase={phrase}
              reason={reason}
              onReasonChange={setReason}
              confirmation={confirmation}
              onConfirmationChange={setConfirmation}
              password={password}
              onPasswordChange={setPassword}
              passwordRequired={passwordRequired}
              busy={busy}
              onSubmit={submit}
            />
          ) : (
            <Alert tone="info">{t('rc_cleanup_none')}</Alert>
          )}
        </>
      )}
    </Modal>
  );
}
