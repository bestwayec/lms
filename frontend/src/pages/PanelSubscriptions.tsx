import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { CalendarPlus, CreditCard, Gift, Plus, Search, ShieldOff, Trash2, Users } from 'lucide-react';
import { Alert, EmptyState, Modal } from '../components/ui';
import { useAuth } from '../auth/authState';
import { useToast } from '../context/toastState';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';
import { formatDisplayEmail } from '../lib/displayIdentity';

type TabKey = 'subscriptions' | 'receipts' | 'sponsorships' | 'vouchers';

interface UserLabel {
  id: number;
  display_name: string;
  email: string;
  username?: string;
  role: string;
  is_telegram_placeholder?: boolean;
}

interface SubRow {
  id: number;
  user: UserLabel | null;
  plan_type: string;
  plan_name: string;
  status: string;
  computed_state: string;
  purchase_source: string;
  payment_method: string;
  started_at: string | null;
  expires_at: string | null;
  no_expiry: boolean;
}

interface PlanOption {
  id: number;
  plan_type: string;
  name: string;
  price_monthly: number;
  duration_days: number;
  is_active: boolean;
}

interface ReceiptRow {
  id: number;
  user_email?: string;
  user_name?: string;
  plan?: string;
  amount?: number | string;
  reference_code?: string;
  status: string;
  created_at?: string;
}

interface SponsorshipRow {
  id: number;
  student: UserLabel | null;
  group: { id: number; name: string } | null;
  is_active: boolean;
  expires_at: string | null;
  note: string;
  created_at: string | null;
}

interface VoucherRow {
  id: number;
  code_suffix?: string;
  plan_name?: string;
  plan_type?: string;
  duration_days?: number;
  batch_id?: string;
  status: string;
  expires_at?: string | null;
}

function fmtDate(iso: string | null | undefined): string {
  return formatDateDMY(iso);
}

export default function PanelSubscriptions({ embedded = false }: { embedded?: boolean } = {}) {
  const { t } = useLang();
  const { user } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useState<TabKey>('subscriptions');
  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);

  const [subs, setSubs] = useState<SubRow[]>([]);
  const [plans, setPlans] = useState<PlanOption[]>([]);
  const [receipts, setReceipts] = useState<ReceiptRow[]>([]);
  const [sponsorships, setSponsorships] = useState<SponsorshipRow[]>([]);
  const [vouchers, setVouchers] = useState<VoucherRow[]>([]);

  const [grantOpen, setGrantOpen] = useState(false);
  const [grantUserId, setGrantUserId] = useState('');
  const [grantPlan, setGrantPlan] = useState('pro');
  const [grantDays, setGrantDays] = useState('30');
  const [grantExpires, setGrantExpires] = useState('');
  const [grantNoExpiry, setGrantNoExpiry] = useState(false);
  const [grantReason, setGrantReason] = useState('');
  const [busy, setBusy] = useState(false);

  const [confirmText, setConfirmText] = useState('');
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);

  const isSuper = Boolean(user?.is_superuser);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      if (tab === 'subscriptions') {
        const sp = new URLSearchParams();
        if (q.trim()) sp.set('q', q.trim());
        if (statusFilter) sp.set('status', statusFilter);
        const res = await api<{ results: SubRow[]; plans: PlanOption[] }>(
          `/api/v1/panel/subscriptions/?${sp.toString()}`,
        );
        setSubs(res.results || []);
        setPlans(res.plans || []);
      } else if (tab === 'receipts') {
        const res = await api<{ results: ReceiptRow[] }>('/api/v1/panel/billing/receipts/');
        setReceipts(res.results || []);
      } else if (tab === 'sponsorships') {
        const res = await api<{ results: SponsorshipRow[] }>('/api/v1/panel/sponsorships/');
        setSponsorships(res.results || []);
      } else {
        const res = await api<{ results?: VoucherRow[]; vouchers?: VoucherRow[] }>('/api/v1/payments/vouchers/');
        setVouchers(res.results || res.vouchers || []);
      }
      setSelectedIds([]);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      setLoading(false);
    }
  }, [tab, q, statusFilter, t]);

  useEffect(() => {
    const timer = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  function toggleSelect(id: number) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function submitGrant(e: FormEvent) {
    e.preventDefault();
    if (!grantUserId.trim()) return;
    setBusy(true);
    try {
      await api('/api/v1/panel/subscriptions/', {
        method: 'POST',
        body: JSON.stringify({
          user_id: Number(grantUserId),
          plan_type: grantPlan,
          days: grantNoExpiry ? undefined : Number(grantDays || 30),
          expires_at: !grantNoExpiry && grantExpires ? grantExpires : undefined,
          no_expiry: grantNoExpiry,
          reason: grantReason.trim() || 'Admin manual grant',
        }),
      });
      toast.success(t('s2_grant_sub'));
      setGrantOpen(false);
      setGrantUserId('');
      setGrantReason('');
      setGrantExpires('');
      setGrantNoExpiry(false);
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  async function extendSub(id: number, days = 30) {
    try {
      await api(`/api/v1/panel/subscriptions/${id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ extend_days: days, reason: `Admin extend +${days}d` }),
      });
      toast.success(`+${days}`);
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    }
  }

  async function revokeSub(id: number) {
    try {
      await api(`/api/v1/panel/subscriptions/${id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ action: 'revoke', reason: 'Admin revoke' }),
      });
      toast.success(t('s2_revoke'));
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    }
  }

  async function deleteSingle(id: number) {
    const endpoint =
      tab === 'subscriptions'
        ? `/api/v1/panel/subscriptions/${id}/`
        : tab === 'receipts'
          ? `/api/v1/panel/receipts/${id}/`
          : tab === 'sponsorships'
            ? `/api/v1/panel/sponsorships/${id}/`
            : `/api/v1/panel/vouchers/${id}/`;
    try {
      await api(endpoint, { method: 'DELETE' });
      toast.success(t('s2_hard_delete'));
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    }
  }

  async function runBulkDelete() {
    if (!selectedIds.length) return;
    if (selectedIds.length > 5 && confirmText.trim() !== 'OCHIRISH') return;
    setBusy(true);
    const endpoint =
      tab === 'subscriptions'
        ? '/api/v1/panel/subscriptions/bulk-delete/'
        : tab === 'receipts'
          ? '/api/v1/panel/receipts/bulk-delete/'
          : tab === 'sponsorships'
            ? '/api/v1/panel/sponsorships/bulk-delete/'
            : '/api/v1/panel/vouchers/bulk-delete/';
    try {
      await api(endpoint, {
        method: 'POST',
        body: JSON.stringify({ ids: selectedIds }),
      });
      toast.success(t('s2_hard_delete'));
      setBulkDeleteOpen(false);
      setConfirmText('');
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  const tabs: { key: TabKey; label: string; icon: typeof CreditCard }[] = [
    { key: 'subscriptions', label: t('s2_tab_subscriptions'), icon: CreditCard },
    { key: 'receipts', label: t('s2_tab_receipts'), icon: Users },
    { key: 'sponsorships', label: t('s2_tab_sponsorships'), icon: Gift },
    { key: 'vouchers', label: t('s2_tab_vouchers'), icon: CalendarPlus },
  ];

  return (
    <div className={embedded ? '' : 'st-page'}>
      <div className="st-page-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: embedded ? 12 : undefined }}>
        {!embedded ? (
          <div>
            <h1 className="st-page-title">{t('nav_panel_subscriptions')}</h1>
          </div>
        ) : <div />}
        {isSuper && (
          <button
            type="button"
            className="btn primary"
            style={{ minHeight: 44 }}
            onClick={() => setGrantOpen(true)}
          >
            <Plus size={16} aria-hidden /> {t('s2_grant_sub')}
          </button>
        )}
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
        {tabs.map((item) => {
          const Icon = item.icon;
          const active = tab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              className={`btn ${active ? 'primary' : 'secondary'}`}
              style={{ minHeight: 44 }}
              onClick={() => setTab(item.key)}
            >
              <Icon size={15} aria-hidden /> {item.label}
            </button>
          );
        })}
      </div>

      {tab === 'subscriptions' && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
          <div style={{ position: 'relative', flex: '1 1 220px' }}>
            <Search size={16} aria-hidden style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', opacity: 0.5 }} />
            <input
              className="input"
              style={{ width: '100%', paddingLeft: 36, minHeight: 44 }}
              placeholder={t('search')}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <select
            className="input"
            style={{ minHeight: 44 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">{t('all')}</option>
            <option value="active">{t('panel_active')}</option>
            <option value="expired">Muddati tugagan</option>
            <option value="revoked">{t('s2_revoke')}</option>
          </select>
        </div>
      )}

      {selectedIds.length > 0 && isSuper && (
        <div className="card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 12, padding: '10px 14px', flexWrap: 'wrap' }}>
          <strong className="tabular-nums">{selectedIds.length}</strong>
          <button
            type="button"
            className="btn danger sm"
            style={{ minHeight: 44 }}
            onClick={() => {
              if (selectedIds.length > 5) {
                setBulkDeleteOpen(true);
              } else {
                void runBulkDelete();
              }
            }}
          >
            <Trash2 size={15} aria-hidden /> {t('s2_hard_delete')}
          </button>
        </div>
      )}

      {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}

      {loading ? (
        <p role="status">{t('loading')}</p>
      ) : tab === 'subscriptions' ? (
        subs.length === 0 ? (
          <EmptyState title={t('s2_empty')} />
        ) : (
          <div className="card" style={{ overflowX: 'auto' }}>
            <table className="table tabular-nums" style={{ width: '100%', minWidth: 680 }}>
              <thead>
                <tr>
                  <th style={{ width: 40 }} />
                  <th>Foydalanuvchi</th>
                  <th>Tarif</th>
                  <th>Holat</th>
                  <th>Tugash sanasi</th>
                  <th>Amallar</th>
                </tr>
              </thead>
              <tbody>
                {subs.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <input type="checkbox" checked={selectedIds.includes(s.id)} onChange={() => toggleSelect(s.id)} aria-label={`Select ${s.id}`} />
                    </td>
                    <td>
                      <div><strong>{s.user?.display_name || '—'}</strong></div>
                      <small className="muted">
                        {s.user?.is_telegram_placeholder
                          ? (s.user?.username ? `@${s.user.username}` : t('tg_user_badge'))
                          : formatDisplayEmail(s.user?.email, t('tg_user_badge'))}
                      </small>
                    </td>
                    <td><span className="badge indigo">{s.plan_name || s.plan_type}</span></td>
                    <td>
                      <span className={`badge ${s.computed_state === 'active' ? 'green' : s.computed_state === 'revoked' ? 'rose' : 'amber'}`}>
                        {s.computed_state === 'active'
                          ? 'Faol'
                          : s.computed_state === 'expired'
                            ? 'Muddati tugagan'
                            : s.computed_state === 'revoked'
                              ? 'Bekor qilingan'
                              : s.computed_state}
                      </span>
                    </td>
                    <td>{s.no_expiry ? t('s2_no_expiry') : fmtDate(s.expires_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {isSuper && (
                          <>
                            <button type="button" className="btn secondary sm" style={{ minHeight: 38 }} onClick={() => void extendSub(s.id, 30)}>
                              {s.computed_state === 'expired' ? 'Uzaytirish / Qayta faollashtirish' : t('s2_extend_30')}
                            </button>
                            {s.computed_state !== 'expired' && (
                              <button type="button" className="btn secondary sm" style={{ minHeight: 38 }} onClick={() => void revokeSub(s.id)}>
                                <ShieldOff size={14} aria-hidden /> {t('s2_revoke')}
                              </button>
                            )}
                            <button type="button" className="btn danger sm" style={{ minHeight: 38 }} onClick={() => void deleteSingle(s.id)}>
                              <Trash2 size={14} aria-hidden />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : tab === 'receipts' ? (
        receipts.length === 0 ? <EmptyState title={t('s2_empty')} /> : (
          <div className="card" style={{ overflowX: 'auto' }}>
            <table className="table tabular-nums" style={{ width: '100%', minWidth: 620 }}>
              <thead><tr><th style={{ width: 40 }} /><th>Ref</th><th>Foydalanuvchi</th><th>Tarif</th><th>UZS</th><th>Holat</th><th>Sana</th><th /></tr></thead>
              <tbody>
                {receipts.map((r) => (
                  <tr key={r.id}>
                    <td><input type="checkbox" checked={selectedIds.includes(r.id)} onChange={() => toggleSelect(r.id)} aria-label={`Select ${r.id}`} /></td>
                    <td>{r.reference_code || `#${r.id}`}</td>
                    <td>{r.user_name || formatDisplayEmail(r.user_email, t('tg_user_badge'))}</td>
                    <td>{r.plan || '—'}</td>
                    <td>{r.amount ?? '—'}</td>
                    <td><span className="badge">{r.status}</span></td>
                    <td>{fmtDate(r.created_at)}</td>
                    <td>{isSuper && <button type="button" className="btn danger sm" onClick={() => void deleteSingle(r.id)}><Trash2 size={14} aria-hidden /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : tab === 'sponsorships' ? (
        sponsorships.length === 0 ? <EmptyState title={t('s2_empty')} /> : (
          <div className="card" style={{ overflowX: 'auto' }}>
            <table className="table tabular-nums" style={{ width: '100%', minWidth: 600 }}>
              <thead><tr><th style={{ width: 40 }} /><th>O'quvchi</th><th>Guruh</th><th>Faol</th><th>Tugash sanasi</th><th /></tr></thead>
              <tbody>
                {sponsorships.map((sp) => (
                  <tr key={sp.id}>
                    <td><input type="checkbox" checked={selectedIds.includes(sp.id)} onChange={() => toggleSelect(sp.id)} aria-label={`Select ${sp.id}`} /></td>
                    <td>{sp.student?.display_name || '—'}</td>
                    <td>{sp.group?.name || '—'}</td>
                    <td><span className={`badge ${sp.is_active ? 'green' : 'rose'}`}>{sp.is_active ? 'active' : 'off'}</span></td>
                    <td>{fmtDate(sp.expires_at)}</td>
                    <td>{isSuper && <button type="button" className="btn danger sm" onClick={() => void deleteSingle(sp.id)}><Trash2 size={14} aria-hidden /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : (
        vouchers.length === 0 ? <EmptyState title={t('s2_empty')} /> : (
          <div className="card" style={{ overflowX: 'auto' }}>
            <table className="table tabular-nums" style={{ width: '100%', minWidth: 580 }}>
              <thead><tr><th style={{ width: 40 }} /><th>Kod</th><th>Tarif</th><th>Kunlar</th><th>Holat</th><th>Tugash sanasi</th><th /></tr></thead>
              <tbody>
                {vouchers.map((v) => (
                  <tr key={v.id}>
                    <td><input type="checkbox" checked={selectedIds.includes(v.id)} onChange={() => toggleSelect(v.id)} aria-label={`Select ${v.id}`} /></td>
                    <td>••••{v.code_suffix || v.id}</td>
                    <td>{v.plan_name || v.plan_type || '—'}</td>
                    <td>{v.duration_days ?? '—'}</td>
                    <td><span className="badge">{v.status}</span></td>
                    <td>{fmtDate(v.expires_at)}</td>
                    <td>{isSuper && <button type="button" className="btn danger sm" onClick={() => void deleteSingle(v.id)}><Trash2 size={14} aria-hidden /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {grantOpen && (
        <Modal
          open
          title={t('s2_grant_sub')}
          onClose={() => !busy && setGrantOpen(false)}
          footer={
            <>
              <button type="button" className="btn secondary" onClick={() => setGrantOpen(false)} disabled={busy}>{t('pt_cancel')}</button>
              <button type="submit" form="s2-grant-form" className="btn primary" style={{ minHeight: 44 }} disabled={busy}>{t('s2_grant_sub')}</button>
            </>
          }
        >
          <form id="s2-grant-form" onSubmit={submitGrant} style={{ display: 'grid', gap: 12 }}>
            <label>
              <span>User ID</span>
              <input className="input" type="number" min={1} required value={grantUserId} onChange={(e) => setGrantUserId(e.target.value)} style={{ width: '100%', minHeight: 44 }} />
            </label>
            <label>
              <span>Plan</span>
              <select className="input" value={grantPlan} onChange={(e) => setGrantPlan(e.target.value)} style={{ width: '100%', minHeight: 44 }}>
                {(plans.length ? plans : [{ plan_type: 'pro', name: 'PRO' }, { plan_type: 'premium', name: 'PREMIUM' }]).map((p) => (
                  <option key={p.plan_type} value={p.plan_type}>{p.name || p.plan_type.toUpperCase()}</option>
                ))}
              </select>
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, minHeight: 44 }}>
              <input type="checkbox" checked={grantNoExpiry} onChange={(e) => setGrantNoExpiry(e.target.checked)} />
              <span>{t('s2_no_expiry')}</span>
            </label>
            {!grantNoExpiry && (
              <>
                <label>
                  <span>Days</span>
                  <input className="input" type="number" min={1} max={3650} value={grantDays} onChange={(e) => setGrantDays(e.target.value)} style={{ width: '100%', minHeight: 44 }} />
                </label>
                <label>
                  <span>Exact end date (optional)</span>
                  <input className="input" type="date" value={grantExpires} onChange={(e) => setGrantExpires(e.target.value)} style={{ width: '100%', minHeight: 44 }} />
                </label>
              </>
            )}
            <label>
              <span>Reason</span>
              <input className="input" type="text" value={grantReason} onChange={(e) => setGrantReason(e.target.value)} style={{ width: '100%', minHeight: 44 }} />
            </label>
          </form>
        </Modal>
      )}

      {bulkDeleteOpen && (
        <Modal
          open
          title={t('s2_hard_delete')}
          onClose={() => !busy && setBulkDeleteOpen(false)}
          footer={
            <>
              <button type="button" className="btn secondary" onClick={() => setBulkDeleteOpen(false)}>{t('pt_cancel')}</button>
              <button type="button" className="btn danger" style={{ minHeight: 44 }} disabled={busy || confirmText.trim() !== 'OCHIRISH'} onClick={() => void runBulkDelete()}>
                {t('s2_hard_delete')}
              </button>
            </>
          }
        >
          <p>{selectedIds.length} → <strong>OCHIRISH</strong></p>
          <input className="input" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} placeholder="OCHIRISH" style={{ width: '100%', minHeight: 44 }} />
        </Modal>
      )}
    </div>
  );
}
