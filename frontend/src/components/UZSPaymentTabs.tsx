import { useRef, useState, type FormEvent, type DragEvent, type ChangeEvent } from 'react';
import { useLang } from '../i18n/LangContext';
import { PaymentsApi } from '../lib/api';
import { useCardInfo } from '../lib/useCardInfo';
import CardGate from './CardGate';
import { CopyIcon, CheckIcon } from './icons';

type Tab = 'card' | 'voucher';

export interface UZSPaymentTabsProps {
  initialPlan?: 'starter' | 'pro' | 'premium';
  onSuccess?: (plan: string) => void;
  compact?: boolean;
}

export default function UZSPaymentTabs({
  initialPlan = 'pro',
  onSuccess,
  compact = false,
}: UZSPaymentTabsProps) {
  const { t } = useLang();
  const [activeTab, setActiveTab] = useState<Tab>('card');
  const [selectedPlan, setSelectedPlan] = useState<'starter' | 'pro' | 'premium'>(initialPlan);
  const card = useCardInfo();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const cardInfo = {
    card_number: card.info?.card_number ?? '',
    card_holder: card.info?.card_holder ?? '',
    starter_price: Number(card.info?.starter_price ?? 0),
    pro_price: Number(card.info?.pro_price ?? 0),
    premium_price: Number(card.info?.premium_price ?? 0),
  };

  const currentPrice = cardInfo[`${selectedPlan}_price`];

  const [copied, setCopied] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [voucherCode, setVoucherCode] = useState('');
  const [redeeming, setRedeeming] = useState(false);

  const handleCopyCard = async () => {
    const rawDigits = cardInfo.card_number.replace(/\s+/g, '');
    try {
      await navigator.clipboard.writeText(rawDigits);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = rawDigits;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleFileChange = (file: File | null) => {
    if (!file) return;
    if (!file.type.startsWith('image/') && file.type !== 'application/pdf') {
      setErrorMsg(t('sub_only_images_error'));
      return;
    }
    setErrorMsg(null);
    setSelectedFile(file);
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileChange(e.dataTransfer.files[0]);
    }
  };

  const handleUploadSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!currentPrice || card.status !== 'ready') {
      setErrorMsg(t('pay_card_error'));
      return;
    }
    if (!selectedFile) {
      setErrorMsg(t('sub_select_receipt_error'));
      return;
    }

    setUploading(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      await PaymentsApi.uploadReceipt(selectedPlan, selectedFile, currentPrice);
      setSuccessMsg(t('sub_upload_success'));
      setSelectedFile(null);
      setPreviewUrl(null);
      onSuccess?.(selectedPlan);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : t('sub_upload_failed_error'));
    } finally {
      setUploading(false);
    }
  };

  const handleVoucherSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const code = voucherCode.trim().toUpperCase();
    if (!code) {
      setErrorMsg(t('voucher_empty_error'));
      return;
    }

    setRedeeming(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      await PaymentsApi.redeemVoucher(code);
      setSuccessMsg(t('voucher_redeem_success'));
      setVoucherCode('');
      onSuccess?.(selectedPlan);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : t('voucher_redeem_failed'));
    } finally {
      setRedeeming(false);
    }
  };

  const planLabel = (plan: 'starter' | 'pro' | 'premium') => {
    return t(`sub_plan_${plan}`);
  };

  const tabButtonStyle = (isActive: boolean) => ({
    padding: '10px 16px',
    borderRadius: 8,
    fontWeight: 600,
    fontSize: 14,
    cursor: 'pointer',
    transition: 'all 0.2s ease',
    background: isActive ? 'var(--brand-primary)' : 'transparent',
    color: isActive ? 'var(--brand-primary-text)' : 'var(--muted)',
    border: '1px solid var(--border)',
  });

  if (card.status !== 'ready' && !compact) {
    return <CardGate status={card.status} onRetry={card.reload} />;
  }

  return (
    <div style={{ maxWidth: compact ? 400 : 920, margin: '0 auto' }}>
      <div role="tablist" style={{ display: 'flex', gap: 8, marginBottom: 20 }}>
        <button
          role="tab"
          aria-selected={activeTab === 'card'}
          onClick={() => setActiveTab('card')}
          style={tabButtonStyle(activeTab === 'card')}
        >
          💳 {t('pay_tab_card')}
        </button>
        <button
          role="tab"
          aria-selected={activeTab === 'voucher'}
          onClick={() => setActiveTab('voucher')}
          style={tabButtonStyle(activeTab === 'voucher')}
        >
          🎁 {t('pay_tab_voucher')}
        </button>
      </div>

      {activeTab === 'card' && (
        <div role="tabpanel">
          <div className="card" style={{ marginBottom: 20, padding: 20 }}>
            <h2 style={{ fontSize: 18, marginBottom: 12 }}>{t('sub_step1_title')}</h2>
            <div style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
              {(['starter', 'pro', 'premium'] as const).map((p) => {
                const priceVal = cardInfo[`${p}_price`];
                if (!priceVal) return null;
                const isSelected = selectedPlan === p;
                return (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setSelectedPlan(p)}
                    style={{
                      padding: 16,
                      borderRadius: 12,
                      border: isSelected ? '2px solid var(--brand-primary)' : '1px solid var(--border)',
                      background: isSelected ? 'rgba(var(--brand-primary-rgb), 0.1)' : 'var(--card-2)',
                      cursor: 'pointer',
                      textAlign: 'left',
                      transition: 'all 0.2s ease',
                    }}
                  >
                    <strong>{planLabel(p)}</strong>
                    <div style={{ marginTop: 8 }}>
                      <span style={{ fontSize: 20, fontWeight: 700 }}>
                        {priceVal.toLocaleString()} {t('sub_per_month').split('/')[0].trim()}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="card" style={{ marginBottom: 20, padding: 20 }}>
            <h2 style={{ fontSize: 18, marginBottom: 8 }}>{t('sub_step2_title')}</h2>
            <div style={{ background: 'var(--card-2)', borderRadius: 12, padding: 20, border: '1px solid var(--border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <span style={{ fontFamily: 'monospace', fontSize: 20, fontWeight: 700, userSelect: 'all' }}>
                  {cardInfo.card_number}
                </span>
                <button type="button" onClick={handleCopyCard} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 16px', borderRadius: 8, border: '1px solid var(--border)', background: copied ? 'var(--success)' : 'var(--card-2)' }}>
                  {copied ? <><CheckIcon size={14} /> {t('sub_card_copied')}</> : <><CopyIcon size={14} /> {t('sub_copy_card')}</>}
                </button>
              </div>
              <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-between' }}>
                <div>
                  <span style={{ fontSize: 12, color: 'var(--muted)', display: 'block' }}>{t('sub_card_holder')}</span>
                  <strong>{cardInfo.card_holder}</strong>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span style={{ fontSize: 12, color: 'var(--muted)', display: 'block' }}>{t('sub_transfer_amount')}</span>
                  <strong style={{ color: 'var(--warning-text)', fontSize: 18 }}>{currentPrice?.toLocaleString()} {t('sub_per_month').split('/')[0].trim()}</strong>
                </div>
              </div>
            </div>
          </div>

          <div className="card" style={{ padding: 20 }}>
            <h2 style={{ fontSize: 18, marginBottom: 8 }}>{t('sub_step3_title')}</h2>

            {successMsg && <div style={{ padding: '12px 16px', borderRadius: 8, marginBottom: 16, background: 'rgba(16, 185, 129, 0.15)', border: '1px solid rgba(16, 185, 129, 0.3)', color: 'var(--success-text)' }}>✅ {successMsg}</div>}
            {errorMsg && <div style={{ padding: '10px 14px', borderRadius: 8, marginBottom: 16, background: 'rgba(239, 68, 68, 0.15)', border: '1px solid rgba(239, 68, 68, 0.3)', color: 'var(--danger-text)' }}>❌ {errorMsg}</div>}

            <form onSubmit={handleUploadSubmit}>
              <div
                onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                onDragLeave={() => setDragOver(false)}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                style={{
                  border: dragOver ? '2px dashed var(--brand-primary)' : '2px dashed var(--border)',
                  borderRadius: 12,
                  padding: '32px 20px',
                  textAlign: 'center',
                  cursor: 'pointer',
                  background: dragOver ? 'rgba(var(--brand-primary-rgb), 0.05)' : 'var(--card-2)',
                  transition: 'all 0.2s ease',
                  marginBottom: 16,
                }}
              >
                <input ref={fileInputRef} type="file" accept="image/png,image/jpeg,image/jpg,application/pdf" style={{ display: 'none' }} onChange={(e) => handleFileChange(e.target.files ? e.target.files[0] : null)} />
                {previewUrl ? (
                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
                    {previewUrl.startsWith('blob:') && selectedFile?.type !== 'application/pdf' ? (
                      <img src={previewUrl} alt={t('sub_step3_title')} style={{ maxHeight: 160, maxWidth: '100%', borderRadius: 8, border: '1px solid var(--border)' }} />
                    ) : (
                      <div style={{ fontSize: 48 }}>📄</div>
                    )}
                    <span className="small muted">{t('sub_change_photo')}</span>
                  </div>
                ) : (
                  <div>
                    <span style={{ fontSize: 36, display: 'block', marginBottom: 8 }}>📸</span>
                    <strong style={{ fontSize: 16, display: 'block', marginBottom: 4 }}>{t('sub_drop_receipt')}</strong>
                    <span className="muted small">{t('sub_receipt_formats')}</span>
                  </div>
                )}
              </div>

              <button type="submit" className="btn primary" disabled={!selectedFile || uploading || card.status !== 'ready' || !currentPrice} style={{ width: '100%', padding: '12px 20px', fontWeight: 700 }}>
                {uploading ? t('sub_uploading') : t('sub_submit_btn')}
              </button>
            </form>
          </div>
        </div>
      )}

      {activeTab === 'voucher' && (
        <div role="tabpanel">
          <div className="card" style={{ padding: 24, textAlign: 'center' }}>
            <h2 style={{ fontSize: 20, marginBottom: 8 }}>{t('voucher_title')}</h2>
            <p className="muted" style={{ marginBottom: 20 }}>{t('voucher_hint')}</p>

            {successMsg && <div style={{ padding: '12px 16px', borderRadius: 8, marginBottom: 16, background: 'rgba(16, 185, 129, 0.15)', border: '1px solid rgba(16, 185, 129, 0.3)', color: 'var(--success-text)' }}>✅ {successMsg}</div>}
            {errorMsg && <div style={{ padding: '10px 14px', borderRadius: 8, marginBottom: 16, background: 'rgba(239, 68, 68, 0.15)', border: '1px solid rgba(239, 68, 68, 0.3)', color: 'var(--danger-text)' }}>❌ {errorMsg}</div>}

            <form onSubmit={handleVoucherSubmit} style={{ maxWidth: 360, margin: '0 auto' }}>
              <input
                type="text"
                value={voucherCode}
                onChange={(e: ChangeEvent<HTMLInputElement>) => setVoucherCode(e.target.value.toUpperCase())}
                placeholder="GRANDEC-XXXX-XXXX"
                style={{ width: '100%', padding: '14px 16px', fontSize: 16, fontFamily: 'monospace', letterSpacing: 1, textAlign: 'center', borderRadius: 10, border: '1px solid var(--border)', background: 'var(--card-2)', marginBottom: 16, textTransform: 'uppercase' }}
                maxLength={19}
                disabled={redeeming}
              />
              <button type="submit" className="btn primary" disabled={!voucherCode.trim() || redeeming} style={{ width: '100%', padding: '14px', fontWeight: 700, fontSize: 16 }}>
                {redeeming ? t('voucher_redeeming') : t('voucher_activate_btn')}
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}