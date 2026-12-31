import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Trash2, X } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { Panel, type ForceDeleteResponse } from '../../lib/api';

export interface AdminForceDeleteModalProps {
  isOpen: boolean;
  entityType: string;
  entityId: number;
  entityTitle: string;
  onClose: () => void;
  onDeleted: (res: ForceDeleteResponse) => void;
}

/**
 * Superadmin / Admin Safe Force-Delete confirmation modal.
 * Warns that all linked records (attempts, results, certificates, error notebook,
 * AI caches, access codes, subscriptions) will be permanently deleted, invokes
 * `?force=true`, and surfaces errors (such as CANNOT_DELETE_SELF) cleanly.
 */
export default function AdminForceDeleteModal({
  isOpen,
  entityType,
  entityId,
  entityTitle,
  onClose,
  onDeleted,
}: AdminForceDeleteModalProps) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submitting = useRef(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, busy, onClose]);

  if (!isOpen) return null;

  const handleConfirm = async () => {
    if (submitting.current || busy) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      const res = await Panel.forceDelete(entityType, entityId);
      onDeleted(res);
      onClose();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : t('error');
      setError(msg || t('error'));
    } finally {
      setBusy(false);
      submitting.current = false;
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="afd-modal-title"
      onClick={() => !busy && onClose()}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1100,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
        backgroundColor: 'var(--modal-backdrop)',
      }}
    >
      <div
        className="st-card"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: 480,
          padding: 22,
          borderRadius: 18,
          background: 'var(--modal-bg)',
          color: 'var(--text-primary)',
          border: '1px solid var(--st-danger-border)',
          display: 'grid',
          gap: 16,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                width: 40,
                height: 40,
                borderRadius: 12,
                display: 'inline-grid',
                placeItems: 'center',
                background: 'rgba(239, 68, 68, 0.14)',
                color: 'var(--st-danger)',
                flexShrink: 0,
              }}
            >
              <AlertTriangle size={20} aria-hidden="true" />
            </span>
            <div>
              <h2 id="afd-modal-title" style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
                {t('afd_title')}
              </h2>
              <p className="muted small" style={{ margin: '2px 0 0', wordBreak: 'break-word' }}>
                {entityTitle} (#{entityId})
              </p>
            </div>
          </div>
          <button
            type="button"
            className="btn ghost sm"
            onClick={() => !busy && onClose()}
            disabled={busy}
            aria-label={t('close')}
            style={{ minWidth: 44, minHeight: 44, padding: 0, display: 'inline-grid', placeItems: 'center' }}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div
          style={{
            padding: '12px 14px',
            borderRadius: 12,
            background: 'rgba(239, 68, 68, 0.08)',
            border: '1px solid var(--st-danger-border)',
            fontSize: 13.5,
            lineHeight: 1.55,
          }}
        >
          {t('afd_warning').replace('{title}', entityTitle)}
        </div>

        {error && (
          <p className="error small" role="alert" style={{ margin: 0 }}>
            {error}
          </p>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn secondary"
            disabled={busy}
            onClick={onClose}
            style={{ minHeight: 44 }}
          >
            {t('cancel')}
          </button>
          <button
            type="button"
            className="btn danger"
            disabled={busy}
            onClick={() => void handleConfirm()}
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
          >
            <Trash2 size={15} aria-hidden="true" />
            <span>{busy ? t('loading') : t('afd_confirm_btn')}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
