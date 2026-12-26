import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { api, BillingApi, type PaymentReceiptItem } from '../lib/api';
import { formatDate } from '../lib/billingPanelGames';
import { formatDisplayEmail } from '../lib/displayIdentity';
import PanelSubscriptions from './PanelSubscriptions';

type Plan = {
  id: number; name: string; plan_type: string; description: string; price_monthly: string; price_yearly: string;
  is_active: boolean; sort_order: number; premium_test_subjects: string[]; max_tests_per_day: number;
  max_essays_per_week: number; active_subscribers: number | null;
};
type Payment = {
  id: number; user: { id: number; name: string; email: string }; plan: string | null; amount: string; currency: string;
  method: string; payment_id: string; status: string; created_at: string; completed_at: string | null; refundable: boolean;
};
type PaymentPage = { results: Payment[]; methods: string[]; completed_totals: Record<string, string>; page: number; total_pages: number; total: number };

type Tab = 'subscriptions' | 'plans' | 'payments' | 'receipts' | 'vouchers';

type VoucherItem = {
  id: number; code_suffix: string; plan_code: string; duration_days: number | null;
  batch_id: string; status: string; expires_at: string | null;
  redeemed_by: number | null; redeemed_by_email: string; redeemed_at: string | null;
  created_at: string;
};

/** Platform billing: subscriptions/sponsorships, plan catalogue, verified payment history, UZS receipts, and promo vouchers. */
export default function PanelBilling() {
  const { t } = useLang();
  const [tab, setTab] = useState<Tab>('subscriptions');
  return (
    <div className="pu-page">
      <header className="gx-page-header">
        <h1>{t('bl_title')}</h1>
        <div className="gx-page-actions">
          <Link className="btn" to="/panel/users?role=teacher">{t('pu_teacher_licenses')}</Link>
          <Link className="btn" to="/panel/tuition">{t('tuition_title')}</Link>
        </div>
      </header>
      <div className="g-tabs" role="tablist" aria-label={t('bl_title')}>
        {(['subscriptions', 'plans', 'payments', 'receipts', 'vouchers'] as const).map((key) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            className={`g-tab${tab === key ? ' is-active' : ''}`} onClick={() => setTab(key)}
          >{key === 'subscriptions' ? 'Obunalar va homiylik' : t(`bl_tab_${key}`)}</button>
        ))}
      </div>
      {tab === 'subscriptions' ? <PanelSubscriptions embedded /> : tab === 'plans' ? <Plans /> : tab === 'payments' ? <Payments /> : tab === 'receipts' ? <Receipts /> : <Vouchers />}
    </div>
  );
}

function Plans() {
  const { t } = useLang();
  const [plans, setPlans] = useState<Plan[]>();
  const [subjects, setSubjects] = useState<{ value: string; label: string }[]>([]);
  const [editing, setEditing] = useState<Plan | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const load = useCallback(() => {
    api<{ results: Plan[]; subjects: { value: string; label: string }[] }>('/api/v1/panel/billing/plans/')
      .then((r) => { setPlans(r.results); setSubjects(r.subjects); })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : t('error')));
  }, [t]);
  useEffect(() => { load(); }, [load]);
  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!plans) return <p role="status">{t('loading')}</p>;
  return <>
    {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
    <p className="muted small">{t('bl_plans_hint')}</p>
    {!plans.length ? <p className="muted">{t('bl_no_plans')}</p> : <div className="bl-plans">
      {plans.map((p) => <article key={p.id} className="bl-plan">
        <header><strong>{p.name}</strong> <span className={`badge ${p.is_active ? 'green' : 'rose'}`}>{t(p.is_active ? 'panel_active' : 'bl_inactive')}</span></header>
        <dl className="pt-preview">
          <dt>{t('bl_price_monthly')}</dt><dd>{p.price_monthly}</dd>
          <dt>{t('bl_price_yearly')}</dt><dd>{p.price_yearly}</dd>
          <dt>{t('bl_subjects')}</dt><dd>{p.premium_test_subjects.length ? p.premium_test_subjects.map((s) => t(`subject_${s}`, s)).join(', ') : t('bl_all_subjects')}</dd>
          <dt>{t('bl_tests_per_day')}</dt><dd>{p.max_tests_per_day}</dd>
          <dt>{t('bl_subscribers')}</dt><dd>{p.active_subscribers ?? '—'}</dd>
        </dl>
        <button type="button" className="btn sm" onClick={() => setEditing(p)}>{t('edit')}</button>
      </article>)}
    </div>}
    {editing && <PlanEditor plan={editing} subjects={subjects} onClose={() => setEditing(null)}
      onSaved={() => { setEditing(null); setNotice(t('bl_saved')); load(); }} />}
  </>;
}

function PlanEditor({ plan, subjects, onClose, onSaved }: {
  plan: Plan; subjects: { value: string; label: string }[]; onClose: () => void; onSaved: () => void;
}) {
  const { t } = useLang();
  const [form, setForm] = useState({ ...plan });
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = <K extends keyof Plan>(key: K, value: Plan[K]) => setForm((f) => ({ ...f, [key]: value }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || reason.trim().length < 10) return;
    setBusy(true);
    setError('');
    try {
      await api(`/api/v1/panel/billing/plans/${plan.id}/`, { method: 'PATCH', body: JSON.stringify({
        name: form.name, description: form.description, price_monthly: form.price_monthly, price_yearly: form.price_yearly,
        is_active: form.is_active, premium_test_subjects: form.premium_test_subjects,
        max_tests_per_day: Number(form.max_tests_per_day), max_essays_per_week: Number(form.max_essays_per_week), reason,
      }) });
      onSaved();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  return <Modal open title={t('bl_edit_plan')} subtitle={plan.name} maxWidth={620} onClose={() => { if (!busy) onClose(); }}
    footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('cancel')}</button>
      <button type="submit" form="plan-editor" className="btn primary" disabled={busy || reason.trim().length < 10}>{t('save')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="plan-editor" className="lesson-editor" onSubmit={submit}>
      <label>{t('bl_name')}<input required maxLength={100} value={form.name} onChange={(e) => set('name', e.target.value)} /></label>
      <label>{t('bl_description')}<textarea rows={2} value={form.description} onChange={(e) => set('description', e.target.value)} /></label>
      <div className="lesson-editor__dates">
        <label>{t('bl_price_monthly')}<input inputMode="decimal" value={form.price_monthly} onChange={(e) => set('price_monthly', e.target.value)} /></label>
        <label>{t('bl_price_yearly')}<input inputMode="decimal" value={form.price_yearly} onChange={(e) => set('price_yearly', e.target.value)} /></label>
        <label>{t('bl_tests_per_day')}<input type="number" min={0} value={form.max_tests_per_day} onChange={(e) => set('max_tests_per_day', Number(e.target.value))} /></label>
        <label>{t('bl_essays_per_week')}<input type="number" min={0} value={form.max_essays_per_week} onChange={(e) => set('max_essays_per_week', Number(e.target.value))} /></label>
      </div>
      <fieldset className="kc-choices">
        <legend>{t('bl_subjects')} — {t('bl_subjects_hint')}</legend>
        {subjects.map((s) => <label key={s.value} className="lesson-editor__check">
          <input type="checkbox" checked={form.premium_test_subjects.includes(s.value)}
            onChange={(e) => set('premium_test_subjects', e.target.checked
              ? [...form.premium_test_subjects, s.value] : form.premium_test_subjects.filter((x) => x !== s.value))} />
          {t(`subject_${s.value}`, s.label)}
        </label>)}
      </fieldset>
      <label className="lesson-editor__check"><input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} /> {t('bl_active_for_sale')}</label>
      <p className="muted small">{t('bl_price_effect')}</p>
      <label>{t('pt_delete_reason', 'Administrative reason')}<textarea rows={2} minLength={10} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} /></label>
    </form>
  </Modal>;
}

function Payments() {
  const { t } = useLang();
  const [data, setData] = useState<PaymentPage>();
  const [filters, setFilters] = useState({ q: '', status: '', method: '' });
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');
  const [refund, setRefund] = useState<Payment | null>(null);
  const [notice, setNotice] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      const sp = new URLSearchParams({ ...filters, page: String(page) });
      api<PaymentPage>(`/api/v1/panel/billing/payments/?${sp.toString()}`).then((r) => { if (current) setData(r); })
        .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    }, 200);
    return () => { current = false; window.clearTimeout(timer); };
  }, [filters, page, reload, t]);
  const change = (key: keyof typeof filters, value: string) => { setFilters((f) => ({ ...f, [key]: value })); setPage(1); };
  return <>
    {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
    <div className="pu-filters">
      <input type="search" placeholder={t('bl_search')} aria-label={t('bl_search')} value={filters.q} onChange={(e) => change('q', e.target.value)} />
      <select aria-label={t('status_header')} value={filters.status} onChange={(e) => change('status', e.target.value)}>
        <option value="">{t('status_header')}</option>
        {['completed', 'pending', 'failed', 'refunded'].map((s) => <option key={s} value={s}>{t(`bl_status_${s}`)}</option>)}
      </select>
      <select aria-label={t('bl_method')} value={filters.method} onChange={(e) => change('method', e.target.value)}>
        <option value="">{t('bl_method')}</option>
        {(data?.methods ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
      </select>
    </div>
    {data && Object.keys(data.completed_totals).length > 0 && <p className="muted small">{t('bl_totals')}: {
      Object.entries(data.completed_totals).map(([c, v]) => `${v} ${c}`).join(' · ')}</p>}
    {!data ? <p role="status">{t('loading')}</p> : !data.results.length ? <p className="muted">{t('pu_no_payments')}</p> : <div className="pu-list">
      {data.results.map((p) => <article key={p.id} className="ta-row">
        <div className="pu-row__identity">
          <strong>{p.user.name}</strong>
          <small>{formatDisplayEmail(p.user.email, t('tg_user_badge'))}</small>
        </div>
        <span className={`badge ${p.status === 'completed' ? 'green' : p.status === 'refunded' ? 'rose' : 'amber'}`}>{t(`bl_status_${p.status}`, p.status)}</span>
        <span>{p.amount} {p.currency}{p.plan ? ` · ${p.plan}` : ''}<small className="muted"> · {p.method}</small></span>
        <small>{formatDate(p.completed_at || p.created_at)}</small>
        {p.refundable ? <button type="button" className="btn sm" onClick={() => setRefund(p)}>{t('bl_refund')}</button> : <span />}
      </article>)}
    </div>}
    {data && data.total_pages > 1 && <nav className="pt-pager" aria-label={t('bl_tab_payments')}>
      <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('pt_prev')}</button>
      <span>{data.page} / {data.total_pages} · {data.total}</span>
      <button type="button" className="btn" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{t('pt_next')}</button>
    </nav>}
    {refund && <RefundDialog payment={refund} onClose={() => setRefund(null)}
      onDone={() => { setRefund(null); setNotice(t('bl_refund_done')); setReload((n) => n + 1); }} />}
  </>;
}

function RefundDialog({ payment, onClose, onDone }: { payment: Payment; onClose: () => void; onDone: () => void }) {
  const { t } = useLang();
  const [reason, setReason] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const [revoke, setRevoke] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const sending = useRef(false);
  const phrase = `REFUND ${payment.id}`;
  const ready = reason.trim().length >= 10 && confirmation === phrase && password;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`/api/v1/panel/billing/payments/${payment.id}/refund/`, {
        method: 'POST', body: JSON.stringify({ reason, confirmation, password, revoke }),
      });
      onDone();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
      setPassword('');
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  return <Modal open title={t('bl_refund')} subtitle={`${payment.user.name} · ${payment.amount} ${payment.currency}`} maxWidth={540}
    onClose={() => { if (!busy) onClose(); }} footer={<>
      <button type="button" className="btn secondary" onClick={onClose} disabled={busy}>{t('cancel')}</button>
      <button type="submit" form="refund-form" className="btn danger" disabled={busy || !ready}>{busy ? t('pt_processing') : t('bl_refund_submit')}</button>
    </>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id="refund-form" className="pt-deletion-form" onSubmit={submit}>
      <Alert tone="warning">{t('bl_refund_hint')}</Alert>
      <label className="lesson-editor__check"><input type="checkbox" checked={revoke} onChange={(e) => setRevoke(e.target.checked)} /> {t('bl_refund_revoke')}</label>
      <label htmlFor="rf-reason">{t('pt_delete_reason', 'Administrative reason')}</label>
      <textarea id="rf-reason" rows={2} minLength={10} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} />
      <label htmlFor="rf-confirm">{t('pt_delete_confirmation', 'Type {phrase} to confirm').replace('{phrase}', phrase)}</label>
      <input id="rf-confirm" autoComplete="off" required value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
      <label htmlFor="rf-password">{t('pt_delete_password', 'Current password')}</label>
      <input id="rf-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
    </form>
  </Modal>;
}

/* ─── Tab 3: Manual UZS Receipts (superadmin) ────────────────────────── */

function Receipts() {
  const { t } = useLang();
  const [data, setData] = useState<{ results: PaymentReceiptItem[]; page: number; page_size: number; total: number; total_pages: number } | null>(null);
  const [filters, setFilters] = useState({ status: '', q: '' });
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');
  const [reviewing, setReviewing] = useState<{ id: number; action: 'approve' | 'reject' } | null>(null);
  const [rejectNote, setRejectNote] = useState('');

  useEffect(() => {
    let current = true;
    BillingApi.panelReceipts({ status: filters.status || undefined, q: filters.q || undefined, page, page_size: 50 })
      .then((r) => { if (current) setData(r); })
      .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    return () => { current = false; };
  }, [filters, page, t]);

  const change = (key: keyof typeof filters, value: string) => { setFilters((f) => ({ ...f, [key]: value })); setPage(1); };

  const handleReview = async (receipt: PaymentReceiptItem, action: 'approve' | 'reject') => {
    setReviewing({ id: receipt.id, action });
    if (action === 'reject') {
      setRejectNote('');
      return;
    }
    try {
      await BillingApi.reviewReceipt(receipt.id, 'approve');
      setReviewing(null);
      setPage(1);
      void BillingApi.panelReceipts({ status: filters.status || undefined, q: filters.q || undefined, page: 1, page_size: 50 }).then((r) => setData(r));
    } catch (e: unknown) {
      setReviewing(null);
      setError(e instanceof Error ? e.message : t('error'));
    }
  };

  const handleRejectSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!reviewing) return;
    try {
      await BillingApi.reviewReceipt(reviewing.id, 'reject', rejectNote.trim());
      setReviewing(null);
      setRejectNote('');
      setPage(1);
      void BillingApi.panelReceipts({ status: filters.status || undefined, q: filters.q || undefined, page: 1, page_size: 50 }).then((r) => setData(r));
    } catch (e: unknown) {
      setReviewing(null);
      setError(e instanceof Error ? e.message : t('error'));
    }
  };

  const statusColor = (s: string) => s === 'approved' ? '#10b981' : s === 'rejected' ? '#ef4444' : '#fbbf24';
  const statusBg = (s: string) => s === 'approved' ? 'rgba(16, 185, 129, 0.15)' : s === 'rejected' ? 'rgba(239, 68, 68, 0.15)' : 'rgba(245, 158, 11, 0.15)';
  const statusLabel = (s: string) => s === 'approved' ? t('bl_status_approved') : s === 'rejected' ? t('bl_status_rejected') : t('bl_status_pending');

  return <>
    {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
    <div className="pu-filters">
      <input type="search" placeholder={t('bl_search')} aria-label={t('bl_search')} value={filters.q} onChange={(e) => change('q', e.target.value)} />
      <select aria-label={t('status_header')} value={filters.status} onChange={(e) => change('status', e.target.value)}>
        <option value="">{t('status_header')}</option>
        <option value="pending">{t('bl_status_pending')}</option>
        <option value="approved">{t('bl_status_approved')}</option>
        <option value="rejected">{t('bl_status_rejected')}</option>
      </select>
    </div>
    {!data ? <p role="status">{t('loading')}</p> : !data.results.length ? <p className="muted">{t('pu_no_receipts')}</p> : <>
      <p className="muted small">{t('bl_receipts_total')}: {data.total}</p>
      <div className="pu-list">
        {data.results.map((r) => (
          <article key={r.id} className="ta-row">
            <div className="pu-row__identity">
              <strong>{r.user_name}</strong>
              <small>{formatDisplayEmail(r.user_email, t('tg_user_badge'))}</small>
            </div>
            <span className={`badge ${statusColor(r.status)}`} style={{ background: statusBg(r.status) }}>{statusLabel(r.status)}</span>
            <span>{r.amount} UZS{r.reference_code ? ` · ${r.reference_code}` : ''}</span>
            <small>{formatDate(r.created_at)}</small>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {r.receipt_image_url && (
                <a href={r.receipt_image_url} target="_blank" rel="noopener noreferrer" className="btn sm" style={{ padding: '4px 10px', fontSize: 12 }}>{t('bl_receipt_preview')}</a>
              )}
              {r.status === 'pending' && (
                <>
                  <button type="button" className="btn sm" disabled={reviewing?.id === r.id}
                    onClick={() => handleReview(r, 'approve')}
                  >{reviewing?.id === r.id && reviewing.action === 'approve' ? t('pt_processing') : t('bl_receipt_approve')}</button>
                  <button type="button" className="btn sm danger" disabled={reviewing?.id === r.id}
                    onClick={() => handleReview(r, 'reject')}
                  >{reviewing?.id === r.id && reviewing.action === 'reject' ? t('pt_processing') : t('bl_receipt_reject')}</button>
                </>
              )}
            </div>
          </article>
        ))}
      </div>
      {data.total_pages > 1 && <nav className="pt-pager" aria-label={t('bl_tab_receipts')}>
        <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('pt_prev')}</button>
        <span>{data.page} / {data.total_pages} · {data.total}</span>
        <button type="button" className="btn" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{t('pt_next')}</button>
      </nav>}
    </>}
    {reviewing && reviewing.action === 'reject' && (
      <Modal open title={t('bl_receipt_reject')} subtitle={`#${reviewing.id}`} maxWidth={520} onClose={() => setReviewing(null)}
        footer={<>
          <button type="button" className="btn secondary" onClick={() => setReviewing(null)}>{t('cancel')}</button>
          <button type="submit" form="reject-form" className="btn danger" disabled={!rejectNote.trim()}>{t('bl_receipt_reject')}</button>
        </>}>
        <form id="reject-form" className="pt-deletion-form" onSubmit={handleRejectSubmit}>
          <label htmlFor="reject-note">{t('pt_delete_reason', 'Administrative reason')}</label>
          <textarea id="reject-note" rows={2} minLength={1} maxLength={500} required value={rejectNote} onChange={(e) => setRejectNote(e.target.value)} />
        </form>
      </Modal>
    )}
  </>;
}

/* ─── Tab 4: Promo Vouchers (superadmin) ─────────────────────────────── */

function Vouchers() {
  const { t } = useLang();
  const [data, setData] = useState<{ results: VoucherItem[] } | null>(null);
  const [filterStatus, setFilterStatus] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [generating, setGenerating] = useState(false);
  const [genForm, setGenForm] = useState<{ plan: string; count: string; duration_days: string; expires_at: string }>({ plan: 'pro', count: '5', duration_days: '30', expires_at: '' });
  const [justGenerated, setJustGenerated] = useState<string[]>([]);
  const [revoking, setRevoking] = useState<number | null>(null);

  useEffect(() => {
    let current = true;
    BillingApi.voucherList({ status: filterStatus || undefined })
      .then((r) => { if (current) setData(r); })
      .catch((e: unknown) => { if (current) setError(e instanceof Error ? e.message : t('error')); });
    return () => { current = false; };
  }, [filterStatus, t]);

  const load = () => void BillingApi.voucherList({ status: filterStatus || undefined }).then((r) => setData(r));

  const handleGenerate = async (event: FormEvent) => {
    event.preventDefault();
    setGenerating(true);
    setError('');
    try {
      const res = await BillingApi.voucherGenerate({
        plan: genForm.plan,
        count: parseInt(genForm.count, 10) || 1,
        duration_days: genForm.duration_days ? parseInt(genForm.duration_days, 10) : undefined,
        expires_at: genForm.expires_at || undefined,
      });
      setJustGenerated(res.codes);
      setNotice(`${t('bl_voucher_generated')} (${res.count})`);
      load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setGenerating(false);
    }
  };

  const handleRevoke = async (id: number, codeSuffix: string) => {
    if (!window.confirm(t('bl_voucher_revoke_confirm'))) return;
    setRevoking(id);
    try {
      await BillingApi.voucherRevoke(`GRANDEC-${codeSuffix}`);
      setRevoking(null);
      load();
    } catch (e: unknown) {
      setRevoking(null);
      setError(e instanceof Error ? e.message : t('error'));
    }
  };

  const statusColor = (s: string) => s === 'active' ? '#10b981' : s === 'redeemed' ? '#ef4444' : s === 'revoked' ? '#9ca3af' : '#fbbf24';
  const statusBg = (s: string) => s === 'active' ? 'rgba(16, 185, 129, 0.15)' : s === 'redeemed' ? 'rgba(239, 68, 68, 0.15)' : s === 'revoked' ? 'rgba(156, 163, 175, 0.15)' : 'rgba(245, 158, 11, 0.15)';
  const statusLabel = (s: string) => s === 'active' ? t('bl_voucher_status_active') : s === 'redeemed' ? t('bl_voucher_status_redeemed') : s === 'revoked' ? t('bl_voucher_status_revoked') : t('bl_voucher_status_expired');

  return <>
    {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
    <div className="pu-filters" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 16 }}>
      <select aria-label={t('status_header')} value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
        <option value="">{t('status_header')}</option>
        <option value="active">{t('bl_voucher_status_active')}</option>
        <option value="redeemed">{t('bl_voucher_status_redeemed')}</option>
        <option value="revoked">{t('bl_voucher_status_revoked')}</option>
        <option value="expired">{t('bl_voucher_status_expired')}</option>
      </select>
    </div>
    <div className="card" style={{ padding: 20, marginBottom: 20, maxWidth: 560 }}>
      <h2 style={{ fontSize: 18, marginBottom: 12 }}>{t('bl_voucher_generate')}</h2>
      <form onSubmit={handleGenerate} style={{ display: 'grid', gap: 10 }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          <label>{t('bl_voucher_plan')}
            <select value={genForm.plan} onChange={(e) => setGenForm((f) => ({ ...f, plan: e.target.value }))}>
              <option value="starter">{t('sub_plan_starter')}</option>
              <option value="pro">{t('sub_plan_pro')}</option>
              <option value="premium">{t('sub_plan_premium')}</option>
            </select>
          </label>
          <label>{t('bl_voucher_count')}
            <input type="number" min="1" max="500" value={genForm.count} onChange={(e) => setGenForm((f) => ({ ...f, count: e.target.value }))} />
          </label>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          <label>{t('bl_voucher_duration')}
            <input type="number" min="1" value={genForm.duration_days} onChange={(e) => setGenForm((f) => ({ ...f, duration_days: e.target.value }))} />
          </label>
          <label>{t('bl_voucher_expires')}
            <input type="datetime-local" value={genForm.expires_at} onChange={(e) => setGenForm((f) => ({ ...f, expires_at: e.target.value }))} />
          </label>
        </div>
        <button type="submit" className="btn primary" disabled={generating} style={{ width: '100%', padding: 12 }}>
          {generating ? t('pt_processing') : t('bl_voucher_generate_btn')}
        </button>
      </form>
      {justGenerated.length > 0 && (
        <div style={{ marginTop: 16, padding: 12, background: 'rgba(16, 185, 129, 0.1)', border: '1px solid rgba(16, 185, 129, 0.3)', borderRadius: 8 }}>
          <strong>{t('bl_voucher_codes_generated')}</strong>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
            {justGenerated.map((code) => (
              <span key={code} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '4px 8px', background: '#fff', border: '1px solid #d1d5db', borderRadius: 6, fontFamily: 'monospace', fontSize: 12 }}>
                {code}
                <button type="button" onClick={() => {
                  navigator.clipboard.writeText(code);
                }} style={{ padding: 2, border: '1px solid #d1d5db', background: '#f9fafb', borderRadius: 4, cursor: 'pointer' }}>{t('sub_copy_card')}</button>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
    {!data ? <p role="status">{t('loading')}</p> : !data.results.length ? <p className="muted">{t('bl_voucher_none')}</p> : (
      <div className="pu-list">
        {data.results.map((v) => (
          <article key={v.id} className="ta-row">
            <div className="pu-row__identity">
              <strong style={{ fontFamily: 'monospace', fontSize: 12 }}>GRANDEC-{v.code_suffix}</strong>
              <small>{v.plan_code}</small>
            </div>
            <span className={`badge ${statusColor(v.status)}`} style={{ background: statusBg(v.status) }}>{statusLabel(v.status)}</span>
            <span>{v.duration_days ?? 30} kun{v.redeemed_by_email ? ` · ${v.redeemed_by_email}` : ''}</span>
            <small>{formatDate(v.created_at)}</small>
            {v.status === 'active' && (
              <button type="button" className="btn sm danger" disabled={revoking === v.id}
                onClick={() => handleRevoke(v.id, v.code_suffix)}
              >{revoking === v.id ? t('pt_processing') : t('bl_voucher_revoke')}</button>
            )}
          </article>
        ))}
      </div>
    )}
  </>;
}
