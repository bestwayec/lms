import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { formatDate } from '../lib/billingPanelGames';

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

/** Platform billing: plan catalogue (prices, subject coverage, limits) and verified payment history. */
export default function PanelBilling() {
  const { t } = useLang();
  const [tab, setTab] = useState<'plans' | 'payments'>('plans');
  return <div className="pu-page">
    <header className="gx-page-header">
      <h1>{t('bl_title')}</h1>
      <div className="gx-page-actions">
        <Link className="btn" to="/panel/users?role=teacher">{t('pu_teacher_licenses')}</Link>
        <Link className="btn" to="/panel/tuition">{t('tuition_title')}</Link>
      </div>
    </header>
    <div className="g-tabs" role="tablist" aria-label={t('bl_title')}>
      {(['plans', 'payments'] as const).map((key) => <button key={key} type="button" role="tab" aria-selected={tab === key}
        className={`g-tab${tab === key ? ' is-active' : ''}`} onClick={() => setTab(key)}>{t(`bl_tab_${key}`)}</button>)}
    </div>
    {tab === 'plans' ? <Plans /> : <Payments />}
  </div>;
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
        <div className="pu-row__identity"><strong>{p.user.name}</strong><small>{p.user.email}</small></div>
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
    onClose={() => { if (!busy) onClose(); }}
    footer={<>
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
