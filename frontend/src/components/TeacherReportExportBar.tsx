import { useState } from 'react';
import { CheckCircle2, FileSpreadsheet, FileText, Loader2, Send } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { api, downloadPrivateFile } from '../lib/api';

interface TeacherReportExportBarProps {
  testId: number | string;
  groupId?: number | null;
  sessionId?: number | null;
}

export default function TeacherReportExportBar({
  testId,
  groupId = null,
  sessionId = null,
}: TeacherReportExportBarProps) {
  const { t } = useLang();
  const [busyKind, setBusyKind] = useState<'xlsx' | 'pdf' | 'telegram' | null>(null);
  const [toast, setToast] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null);

  const buildQuery = (format: 'xlsx' | 'pdf') => {
    const params = new URLSearchParams({ format });
    if (groupId) params.set('group_id', String(groupId));
    if (sessionId) params.set('session_id', String(sessionId));
    return `/api/v1/teacher/tests/${testId}/export/?${params.toString()}`;
  };

  const handleDownload = async (format: 'xlsx' | 'pdf') => {
    setBusyKind(format);
    setToast(null);
    try {
      await downloadPrivateFile(buildQuery(format), `grandec_report_${testId}.${format}`);
      setToast({
        tone: 'ok',
        text: format === 'pdf' ? t('export_pdf_ready') : t('export_xlsx_ready'),
      });
    } catch (e) {
      setToast({
        tone: 'err',
        text: e instanceof Error ? e.message : t('err_retry_js'),
      });
    } finally {
      setBusyKind(null);
    }
  };

  const handleSendTelegram = async () => {
    setBusyKind('telegram');
    setToast(null);
    try {
      const res = await api<{ sent: boolean; message?: string }>(
        `/api/v1/teacher/tests/${testId}/send-report-telegram/`,
        {
          method: 'POST',
          body: JSON.stringify({
            format: 'both',
            group_id: groupId || undefined,
            session_id: sessionId || undefined,
          }),
        },
      );
      setToast({
        tone: res.sent ? 'ok' : 'err',
        text: res.message || t('export_telegram_sent_ok'),
      });
    } catch (e) {
      setToast({
        tone: 'err',
        text: e instanceof Error ? e.message : t('export_telegram_err'),
      });
    } finally {
      setBusyKind(null);
    }
  };

  return (
    <div data-testid="teacher-report-export-bar" style={{ display: 'grid', gap: 8 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        <button
          type="button"
          className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
          disabled={busyKind !== null}
          onClick={() => void handleDownload('xlsx')}
          style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
        >
          {busyKind === 'xlsx' ? <Loader2 size={15} className="animate-spin" aria-hidden /> : <FileSpreadsheet size={15} aria-hidden />}
          <span>{t('export_excel_btn')}</span>
        </button>

        <button
          type="button"
          className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
          disabled={busyKind !== null}
          onClick={() => void handleDownload('pdf')}
          style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
        >
          {busyKind === 'pdf' ? <Loader2 size={15} className="animate-spin" aria-hidden /> : <FileText size={15} aria-hidden />}
          <span>{t('export_pdf_btn')}</span>
        </button>

        <button
          type="button"
          className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
          disabled={busyKind !== null}
          onClick={() => void handleSendTelegram()}
          style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
        >
          {busyKind === 'telegram' ? <Loader2 size={15} className="animate-spin" aria-hidden /> : <Send size={15} aria-hidden />}
          <span>{t('export_send_telegram_btn')}</span>
        </button>
      </div>

      {toast && (
        <div
          role={toast.tone === 'err' ? 'alert' : 'status'}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            fontSize: 13,
            fontWeight: 700,
            color: toast.tone === 'ok' ? 'var(--success-text)' : 'var(--danger-text)',
          }}
        >
          {toast.tone === 'ok' && <CheckCircle2 size={15} aria-hidden />}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
