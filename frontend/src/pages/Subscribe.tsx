import { ProtectedImageLink } from '../components/ProtectedMedia';
import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import { PaymentsApi, type PaymentReceiptItem } from '../lib/api';
import UZSPaymentTabs from '../components/UZSPaymentTabs';

type PlanId = 'starter' | 'pro' | 'premium';

export default function Subscribe() {
  const { planId } = useParams();
  const [searchParams] = useSearchParams();
  const planQuery = searchParams.get('plan');
  const { t, lang } = useLang();

  const isPlan = (v: string | null): v is PlanId =>
    v === 'starter' || v === 'pro' || v === 'premium';

  // Selected plan slug: 'starter' | 'pro' | 'premium'
  const routePlan = planId ?? null;
  const initialPlan: PlanId = isPlan(planQuery)
    ? planQuery
    : planQuery === 'start'
      ? 'starter'
      : isPlan(routePlan)
        ? routePlan
        : 'pro';

  // User receipts history (Step 4)
  const [receipts, setReceipts] = useState<PaymentReceiptItem[]>([]);
  const [loadingReceipts, setLoadingReceipts] = useState(true);

  const loadReceipts = async () => {
    setLoadingReceipts(true);
    try {
      const res = await PaymentsApi.myReceipts();
      setReceipts(Array.isArray(res?.results) ? res.results : []);
    } catch {
      setReceipts([]);
    } finally {
      setLoadingReceipts(false);
    }
  };

  // Initial load via effect using the Promise pattern (avoids
  // react/set-state-in-effect: setState runs in callbacks, not synchronously).
  useEffect(() => {
    let active = true;
    PaymentsApi.myReceipts()
      .then((res) => {
        if (active) setReceipts(Array.isArray(res?.results) ? res.results : []);
      })
      .catch(() => {
        if (active) setReceipts([]);
      })
      .finally(() => {
        if (active) setLoadingReceipts(false);
      });
    return () => { active = false; };
  }, []);

  const handlePaymentSuccess = (_plan: string) => {
    void loadReceipts();
  };

  return (
    <div style={{ maxWidth: 920, margin: '0 auto', paddingBottom: 60 }}>
      <p style={{ marginBottom: 16 }}>
        <Link to="/plans" className="muted" style={{ textDecoration: 'none' }}>
          ← {t('pay_back_to_plans')}
        </Link>
      </p>

      <header className="gx-page-header">
        <div>
          <h1>{t('sub_page_title')}</h1>
          <p>{t('sub_page_subtitle')}</p>
        </div>
      </header>

      {/* Steps 1-3: plan select + card details + cheque upload / voucher redemption */}
      <UZSPaymentTabs initialPlan={initialPlan} onSuccess={handlePaymentSuccess} />

      {/* Step 4: User's Receipt History */}
      <div className="card" style={{ padding: 24, marginTop: 30 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <h2 style={{ fontSize: 18, margin: 0 }}>{t('sub_step4_title')}</h2>
          <button
            type="button"
            className="btn sm ghost"
            onClick={() => { setLoadingReceipts(true); void loadReceipts(); }}
            disabled={loadingReceipts}
          >
            {t('sub_refresh_btn')} 🔄
          </button>
        </div>

        {loadingReceipts && <p className="muted small">{t('sub_loading_receipts')}</p>}

        {!loadingReceipts && receipts.length === 0 && (
          <div
            style={{
              padding: '20px 16px',
              borderRadius: 12,
              background: 'var(--card-2)',
              border: '1px dashed var(--border)',
              textAlign: 'center',
            }}
          >
            <p className="muted small" style={{ margin: 0 }}>
              {t('sub_no_receipts')}
            </p>
          </div>
        )}

        {!loadingReceipts && receipts.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {receipts.map((r) => {
              const statusColor =
                r.status === 'approved' ? '#10b981' : r.status === 'rejected' ? '#ef4444' : '#fbbf24';
              const statusBg =
                r.status === 'approved'
                  ? 'rgba(16, 185, 129, 0.15)'
                  : r.status === 'rejected'
                    ? 'rgba(239, 68, 68, 0.15)'
                    : 'rgba(245, 158, 11, 0.15)';
              const statusText =
                r.status === 'approved' ? t('sub_status_approved') : r.status === 'rejected' ? t('sub_status_rejected') : t('sub_status_pending');

              return (
                <div
                  key={r.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: 14,
                    borderRadius: 10,
                    background: 'var(--card-2)',
                    border: '1px solid var(--border)',
                    flexWrap: 'wrap',
                    gap: 10,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    {r.receipt_image_url && <ProtectedImageLink path={r.receipt_image_url} alt={t('file_receipt_alt')} />}
                    <div>
                      <strong style={{ fontSize: 14, textTransform: 'capitalize' }}>
                        {r.plan} {t('sub_tariff_label')} — {Number(r.amount).toLocaleString()} {t('sub_per_month').split('/')[0].trim()}
                      </strong>
                      <span className="muted small" style={{ display: 'block' }}>
                        {new Date(r.created_at).toLocaleDateString(lang === 'ru' ? 'ru-RU' : lang === 'en' ? 'en-US' : 'uz-UZ', {
                          day: 'numeric',
                          month: 'short',
                          year: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                        · {t('sub_source_label')} {r.source.toUpperCase()}
                      </span>
                      {r.admin_note && (
                        <span style={{ fontSize: 12, color: 'var(--danger-text)', display: 'block', marginTop: 2 }}>
                          {t('sub_admin_note')} {r.admin_note}
                        </span>
                      )}
                    </div>
                  </div>

                  <span
                    style={{
                      fontSize: 12,
                      fontWeight: 700,
                      padding: '4px 10px',
                      borderRadius: 20,
                      color: statusColor,
                      background: statusBg,
                      border: `1px solid ${statusColor}40`,
                    }}
                  >
                    {statusText}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
