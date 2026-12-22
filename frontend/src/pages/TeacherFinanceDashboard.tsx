import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { BellRing, CreditCard, Sparkles, Users, Wallet } from 'lucide-react';

import { useToast } from '../context/toastState';
import { useLang } from '../i18n/LangContext';
import { apiFetch } from '../lib/api';
import { ConfirmDialog } from '../components/ui';

interface StudentFinanceRow {
  id: number;
  student_id: number;
  full_name: string;
  email: string;
  phone: string;
  parent_phone: string;
  parent_telegram_id: string;
  monthly_fee: number;
  billing_cycle_day: number;
  last_payment_date: string | null;
  next_payment_due: string | null;
  payment_status: 'paid' | 'due_soon' | 'overdue' | 'grace_period';
  days_left: number;
  has_pro: boolean;
}

interface GroupFinanceData {
  group_id: number;
  group_name: string;
  teacher_name: string;
  pro_quota_balance: number;
  premium_quota_balance: number;
  total_students: number;
  paid_count: number;
  overdue_count: number;
  due_soon_count: number;
  collected_amount: number;
  pending_amount: number;
  students: StudentFinanceRow[];
}

interface TeacherGroup {
  id: number;
  name: string;
}

const STATUS_TONE: Record<StudentFinanceRow['payment_status'], string> = {
  paid: 'ok',
  due_soon: 'warn',
  grace_period: 'warn',
  overdue: 'bad',
};

/** Teacher tuition tracking: per group totals, debtors, one-click reminders, manual payments, quota licences. */
export default function TeacherFinanceDashboard() {
  const { t, lang } = useLang();
  const toast = useToast();
  const [groups, setGroups] = useState<TeacherGroup[] | null>(null);
  const [groupsFailed, setGroupsFailed] = useState(false);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [financeData, setFinanceData] = useState<GroupFinanceData | null>(null);
  const [financeLoadedKey, setFinanceLoadedKey] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState<number | null>(null);
  const [confirmation, setConfirmation] = useState<{ student: StudentFinanceRow; action: 'tuition' | 'pro' | 'premium'; requestId: string }>();
  const submitting = useRef(false);
  const [reload, setReload] = useState(0);
  const financeKey = `${selectedGroupId}:${reload}`;
  const loading = selectedGroupId !== null && financeLoadedKey !== financeKey;

  const money = (n: number) => `${Number(n || 0).toLocaleString(lang)} ${t('tf_sum')}`;
  const errText = (err: unknown, key: string) => (err instanceof Error && err.message ? err.message : t(key));

  const loadGroups = useCallback(() => {
    setGroupsFailed(false);
    setGroups(null);
    apiFetch<unknown>('/api/v1/school/groups/')
      .then((res) => {
        const list = (Array.isArray(res) ? res : []).map((g: { id: number; name: string }) => ({ id: g.id, name: g.name }));
        setGroups(list);
        setSelectedGroupId((cur) => cur ?? list[0]?.id ?? null);
      })
      .catch(() => setGroupsFailed(true));
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch<unknown>('/api/v1/school/groups/')
      .then((res) => {
        if (!active) return;
        const list = (Array.isArray(res) ? res : []).map((g: { id: number; name: string }) => ({ id: g.id, name: g.name }));
        setGroups(list);
        setSelectedGroupId((current) => current ?? list[0]?.id ?? null);
      })
      .catch(() => { if (active) setGroupsFailed(true); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedGroupId) return;
    let alive = true;
    apiFetch<GroupFinanceData>(`/api/v1/courses/groups/${selectedGroupId}/finance-summary/`)
      .then((data) => { if (alive) { setFinanceData(data); setFailed(false); } })
      .catch(() => { if (alive) setFailed(true); })
      .finally(() => { if (alive) setFinanceLoadedKey(financeKey); });
    return () => {
      alive = false;
    };
  }, [selectedGroupId, financeKey]);

  const handleSendReminders = async () => {
    if (!selectedGroupId) return;
    setActionBusy(true);
    try {
      const res = await apiFetch<{ status: string; message: string }>(
        `/api/v1/courses/groups/${selectedGroupId}/send-payment-reminders/`,
        { method: 'POST' },
      );
      toast.success(res.message || t('tf_remind_sent'));
    } catch (err) {
      toast.error(errText(err, 'tf_remind_failed'));
    } finally {
      setActionBusy(false);
    }
  };

  const handleFinanceAction = async () => {
    if (!selectedGroupId || !confirmation || submitting.current) return;
    const studentId = confirmation.student.student_id;
    const tuition = confirmation.action === 'tuition';
    const path = `/api/v1/courses/groups/${selectedGroupId}`;
    submitting.current = true;
    setRowBusy(studentId);
    try {
      const res = await apiFetch<{ status: string; message: string }>(
        tuition ? `${path}/record-payment/` : `${path}/students/${studentId}/activate-quota/`,
        { method: 'POST', body: JSON.stringify(tuition
          ? { student_id: studentId, extend_days: 30, request_id: confirmation.requestId }
          : { plan_type: confirmation.action, request_id: confirmation.requestId }) },
      );
      toast.success(res.message || t(tuition ? 'tf_paid_saved' : 'tf_quota_done'));
      setConfirmation(undefined);
      setReload((current) => current + 1);
    } catch (err) {
      toast.error(errText(err, tuition ? 'tf_paid_failed' : 'tf_quota_failed'));
    } finally {
      submitting.current = false;
      setRowBusy(null);
    }
  };

  const confirmFinanceAction = (student: StudentFinanceRow, action: 'tuition' | 'pro' | 'premium') => {
    setConfirmation({ student, action, requestId: crypto.randomUUID() });
  };

  const debtors = financeData ? financeData.overdue_count + financeData.due_soon_count : 0;

  const statusLabel = (st: StudentFinanceRow) => {
    if (st.payment_status === 'paid') return t('tf_st_paid');
    if (st.payment_status === 'overdue') return t('tf_st_overdue');
    return t('tf_st_due').replace('{n}', String(st.days_left));
  };

  return (
    <div className="tf">
      <header className="tf-head">
        <div className="tf-head__text">
          <h1>{t('tf_title')}</h1>
          <p>{t('tf_sub')}</p>
        </div>
        <div className="tf-head__actions">
          {groups && groups.length > 0 && (
            <select
              className="ui-input tf-select"
              value={selectedGroupId ?? ''}
              onChange={(e) => setSelectedGroupId(Number(e.target.value))}
              aria-label={t('tf_group')}
            >
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          )}
          <Link to="/teacher/vocab-generator" className="ui-btn ui-btn--sm">
            <Sparkles size={16} aria-hidden="true" /> {t('tf_vocab')}
          </Link>
          <Link to="/groups" className="ui-btn ui-btn--sm">
            <Users size={16} aria-hidden="true" /> {t('tf_groups')}
          </Link>
        </div>
      </header>

      {groupsFailed ? (
        <div className="ui-state" role="alert">
          <h3>{t('tf_error')}</h3>
          <button type="button" className="ui-btn" onClick={loadGroups}>
            {t('error_retry')}
          </button>
        </div>
      ) : groups === null ? (
        <div className="tf-kpis" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="ui-skel" style={{ height: 96, borderRadius: 16 }} />
          ))}
        </div>
      ) : groups.length === 0 ? (
        <div className="ui-state">
          <span className="ic-chip">
            <Users size={24} aria-hidden="true" />
          </span>
          <h3>{t('tf_no_groups')}</h3>
          <p>{t('tf_no_groups_text')}</p>
          <Link to="/groups" className="ui-btn ui-btn--primary">
            {t('tf_groups')}
          </Link>
        </div>
      ) : (
        <>
          {financeData && !failed && (
            <section className="tf-kpis" aria-label={t('tf_title')}>
              <div className="ui-card tf-kpi tf-kpi--ok">
                <span className="tf-kpi__label">{t('tf_collected')}</span>
                <strong className="tf-kpi__value">{money(financeData.collected_amount)}</strong>
                <span className="tf-kpi__note">{t('tf_paid_count').replace('{n}', String(financeData.paid_count))}</span>
              </div>
              <div className="ui-card tf-kpi tf-kpi--bad">
                <span className="tf-kpi__label">{t('tf_pending')}</span>
                <strong className="tf-kpi__value">{money(financeData.pending_amount)}</strong>
                <span className="tf-kpi__note">{t('tf_debtors').replace('{n}', String(debtors))}</span>
              </div>
              <div className="ui-card tf-kpi">
                <span className="tf-kpi__label">{t('tf_students')}</span>
                <strong className="tf-kpi__value">{financeData.total_students}</strong>
              </div>
              <div className="ui-card tf-kpi">
                <span className="tf-kpi__label">{t('tf_quota')}</span>
                <strong className="tf-kpi__value">
                  {financeData.pro_quota_balance} PRO · {financeData.premium_quota_balance} PREMIUM
                </strong>
                <span className="tf-kpi__note">{t('tf_quota_note')}</span>
              </div>
            </section>
          )}

          {financeData && !failed && debtors > 0 && (
            <div className="ui-card tf-remind">
              <span className="ic-chip">
                <BellRing size={22} aria-hidden="true" />
              </span>
              <div className="tf-remind__text">
                <strong>{t('tf_remind_title').replace('{n}', String(debtors))}</strong>
                <p>{t('tf_remind_text')}</p>
              </div>
              <button type="button" className="ui-btn ui-btn--primary" onClick={() => void handleSendReminders()} disabled={actionBusy}>
                {actionBusy ? t('tf_sending') : t('tf_remind_btn')}
              </button>
            </div>
          )}

          <section className="ui-card tf-list">
            <div className="tf-list__head">
              <h2>{t('tf_list_title')}</h2>
              {financeData && <small>{t('tf_total').replace('{n}', String(financeData.students.length))}</small>}
            </div>

            {loading ? (
              <div className="tf-rows" aria-busy="true">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="ui-skel" style={{ height: 88, borderRadius: 12 }} />
                ))}
              </div>
            ) : failed ? (
              <div className="ui-state" role="alert" style={{ border: 0 }}>
                <h3>{t('tf_error')}</h3>
                <button type="button" className="ui-btn" onClick={() => setReload((n) => n + 1)}>
                  {t('error_retry')}
                </button>
              </div>
            ) : financeData && financeData.students.length > 0 ? (
              <ul className="tf-rows">
                {financeData.students.map((st) => (
                  <li key={st.id} className="tf-row">
                    <div className="tf-row__who">
                      <strong className="clamp-1">{st.full_name}</strong>
                      <span className="clamp-1">{st.email}</span>
                    </div>
                    <span className={`tf-status tf-status--${STATUS_TONE[st.payment_status] || 'warn'}`}>{statusLabel(st)}</span>
                    <dl className="tf-row__facts">
                      <div>
                        <dt>{t('tf_phone')}</dt>
                        <dd>{st.phone || '—'}</dd>
                      </div>
                      <div>
                        <dt>{t('tf_parent')}</dt>
                        <dd>
                          {st.parent_phone || t('tf_not_set')}
                          {st.parent_telegram_id && <span className="tf-tg">{t('tf_tg_linked')}</span>}
                        </dd>
                      </div>
                      <div>
                        <dt>{t('tf_fee')}</dt>
                        <dd>{money(st.monthly_fee)}</dd>
                      </div>
                      <div>
                        <dt>{t('tf_due')}</dt>
                        <dd>
                          {st.next_payment_due || '—'}
                          {st.last_payment_date && (
                            <small>{t('tf_last').replace('{d}', st.last_payment_date)}</small>
                          )}
                        </dd>
                      </div>
                    </dl>
                    <div className="tf-row__actions">
                      <button
                        type="button"
                        className="ui-btn ui-btn--sm"
                        onClick={() => confirmFinanceAction(st, 'tuition')}
                        disabled={rowBusy === st.student_id}
                        title={t('tf_mark_paid_hint')}
                      >
                        <CreditCard size={14} aria-hidden="true" /> {t('tf_mark_paid')}
                      </button>
                      <button
                        type="button"
                        className="ui-btn ui-btn--sm"
                        onClick={() => confirmFinanceAction(st, 'pro')}
                        disabled={financeData.pro_quota_balance <= 0 || rowBusy === st.student_id}
                        title={t('tf_give_hint').replace('{plan}', 'PRO')}
                      >
                        <Wallet size={14} aria-hidden="true" /> PRO
                      </button>
                      <button
                        type="button"
                        className="ui-btn ui-btn--sm"
                        onClick={() => confirmFinanceAction(st, 'premium')}
                        disabled={financeData.premium_quota_balance <= 0 || rowBusy === st.student_id}
                        title={t('tf_give_hint').replace('{plan}', 'PREMIUM')}
                      >
                        <Wallet size={14} aria-hidden="true" /> PREMIUM
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="tf-empty">{t('tf_empty')}</p>
            )}
          </section>
        </>
      )}
      <ConfirmDialog open={Boolean(confirmation)} loading={rowBusy !== null}
        title={confirmation?.action === 'tuition' ? t('tf_mark_paid') : t('pu_subscription', 'Subscription')}
        message={confirmation?.action === 'tuition'
          ? t('tf_confirm_tuition', 'Record tuition for {student} and extend the tuition due date by 30 days.').replace('{student}', confirmation.student.full_name)
          : t('tf_confirm_license', 'Use one {plan} license to grant {student} 30 days of platform access.')
            .replace('{plan}', confirmation?.action.toUpperCase() ?? '').replace('{student}', confirmation?.student.full_name ?? '')}
        onClose={() => { if (!submitting.current) setConfirmation(undefined); }} onConfirm={() => void handleFinanceAction()} />
    </div>
  );
}
