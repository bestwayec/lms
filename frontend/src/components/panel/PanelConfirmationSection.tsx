import { useState, type ReactNode } from 'react';
import { Check, Copy, ShieldCheck } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';

export interface PanelConfirmationSectionProps {
  formId: string;
  targetLabel?: string;
  phrase: string;
  reason: string;
  onReasonChange: (value: string) => void;
  confirmation: string;
  onConfirmationChange: (value: string) => void;
  password: string;
  onPasswordChange: (value: string) => void;
  passwordRequired: boolean;
  busy?: boolean;
  extraFields?: ReactNode;
  onSubmit: (event: React.FormEvent) => void;
}

export default function PanelConfirmationSection({
  formId,
  targetLabel,
  phrase,
  reason,
  onReasonChange,
  confirmation,
  onConfirmationChange,
  password,
  onPasswordChange,
  passwordRequired,
  busy = false,
  extraFields,
  onSubmit,
}: PanelConfirmationSectionProps) {
  const { t } = useLang();
  const [copied, setCopied] = useState(false);

  const reasonLen = reason.trim().length;
  const reasonOk = reasonLen >= 10 && reasonLen <= 500;
  const phraseMatches = Boolean(phrase) && confirmation === phrase;
  const passwordOk = !passwordRequired || password.length > 0;
  const missingItems: string[] = [];
  if (!reasonOk) missingItems.push(t('panel_missing_reason'));
  if (!phraseMatches) missingItems.push(t('panel_missing_phrase').replace('{phrase}', phrase));
  if (!passwordOk) missingItems.push(t('panel_missing_password'));

  const handleCopyPhrase = () => {
    if (!phrase) return;
    navigator.clipboard?.writeText(phrase).catch(() => undefined);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  return (
    <form id={formId} className="pt-deletion-form" onSubmit={onSubmit}>
      {extraFields}

      <div className="st-phrase-box">
        <div style={{ minWidth: 0 }}>
          {targetLabel && (
            <div className="st-phrase-box__target">
              {t('panel_target_label')}: <strong>{targetLabel}</strong>
            </div>
          )}
          <div className="small muted" style={{ marginTop: 2 }}>
            {t('panel_copy_phrase_hint')}
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <code className="st-phrase-pill">{phrase}</code>
          <button
            type="button"
            className="btn secondary sm"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            onClick={handleCopyPhrase}
            disabled={busy}
            aria-label={t('panel_copy_phrase')}
          >
            {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
            <span>{copied ? t('panel_phrase_copied') : t('panel_copy_phrase')}</span>
          </button>
        </div>
      </div>

      <label htmlFor={`${formId}-reason`}>
        <span>
          {t('pt_delete_reason')} <span className="muted small">({reasonLen}/500)</span>
        </span>
        <textarea
          id={`${formId}-reason`}
          minLength={10}
          maxLength={500}
          rows={3}
          required
          disabled={busy}
          placeholder={t('panel_reason_placeholder')}
          value={reason}
          onChange={(e) => onReasonChange(e.target.value)}
        />
      </label>

      <label htmlFor={`${formId}-confirm`}>
        <span>
          {t('pt_delete_confirmation').replace('{phrase}', phrase)}
          {phraseMatches && (
            <span className="st-pill st-pill--emerald" style={{ marginLeft: 8 }}>
              ✓ {t('panel_phrase_matched')}
            </span>
          )}
        </span>
        <input
          id={`${formId}-confirm`}
          name="confirm_phrase_token"
          type="text"
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          data-lpignore="true"
          data-1p-ignore="true"
          data-form-type="other"
          required
          disabled={busy}
          placeholder={phrase}
          value={confirmation}
          onChange={(e) => onConfirmationChange(e.target.value)}
        />
      </label>

      {passwordRequired ? (
        <label htmlFor={`${formId}-password`}>
          <span>{t('pt_delete_password')}</span>
          <input
            id={`${formId}-password`}
            name="reauth_admin_password"
            type="password"
            autoComplete="new-password"
            data-lpignore="true"
            data-1p-ignore="true"
            data-form-type="other"
            required
            disabled={busy}
            value={password}
            onChange={(e) => onPasswordChange(e.target.value)}
          />
        </label>
      ) : (
        <div className="st-reauth-verified" role="status">
          <ShieldCheck size={15} aria-hidden />
          <span>{t('panel_recent_auth_verified')}</span>
        </div>
      )}

      {missingItems.length > 0 && (
        <div
          role="status"
          aria-live="polite"
          style={{
            padding: '10px 12px',
            borderRadius: 10,
            border: '1px solid var(--border-subtle)',
            background: 'var(--bg-elevated)',
            fontSize: 12,
            color: 'var(--text-secondary)',
          }}
        >
          <strong style={{ display: 'block', marginBottom: 4 }}>{t('panel_delete_checklist_title')}</strong>
          <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 2 }}>
            {missingItems.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}
