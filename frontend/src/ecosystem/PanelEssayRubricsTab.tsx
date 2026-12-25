import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, RefreshCw, RotateCcw } from 'lucide-react';
import PanelEssayRubricsCard from '../components/panel/PanelEssayRubricsCard';
import { Alert } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { formatDateTimeLocalized } from '../lib/dateFormat';
import { EcosystemApi } from './api';
import { localizedSubjectLabel } from './subjectState';
import type { FailedEssaySubmissionDTO } from './types';

/**
 * Superadmin Essay Rubrics CRUD + Failed AI Grading 1-Click Retry tab
 * mounted inside `/panel/essays` (`/panel/topics`).
 */
export default function PanelEssayRubricsTab() {
  const { t, lang } = useLang();
  const [failed, setFailed] = useState<FailedEssaySubmissionDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');

  const loadFailed = useCallback(async () => {
    setLoading(true);
    setErr('');
    try {
      const res = await EcosystemApi.panelListFailedEssays();
      setFailed(res.results || []);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('pset_load_err', "Ma'lumotlarni yuklab bo'lmadi."));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadFailed();
  }, [loadFailed]);

  const handleRetry = async (submissionId: number) => {
    setRetryingId(submissionId);
    setErr('');
    setNotice('');
    try {
      await EcosystemApi.panelRetryFailedEssay(submissionId);
      setNotice(t('rub_retry_ai_ok', 'Esse qayta AI baholash navbatiga yuborildi.'));
      setFailed((prev) => prev.filter((item) => item.id !== submissionId));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setRetryingId(null);
    }
  };

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <PanelEssayRubricsCard />

      <section
        className="st-card"
        style={{ padding: 20 }}
        aria-label={t('rub_failed_title', 'Xatolik bilan to‘xtagan AI esselar')}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            flexWrap: 'wrap',
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <AlertTriangle size={18} className="text-amber-500" aria-hidden />
              <h2 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800 }}>
                {t('rub_failed_title', 'Xatolik bilan to‘xtagan AI esselar')}
              </h2>
              <span className="badge amber tabular-nums">{failed.length}</span>
            </div>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              {t(
                'rub_failed_subtitle',
                'GRADING_FAILED_RETRYABLE holatidagi topshiriqlarni 1 bosishda qayta AI tekshiruviga yuboring.',
              )}
            </p>
          </div>

          <button
            type="button"
            className="btn secondary sm"
            style={{ gap: 6 }}
            disabled={loading}
            onClick={() => void loadFailed()}
          >
            <RefreshCw size={14} aria-hidden />
            <span>{t('refresh', 'Yangilash')}</span>
          </button>
        </div>

        {err && (
          <div style={{ marginTop: 12 }}>
            <Alert tone="danger" onClose={() => setErr('')}>
              {err}
            </Alert>
          </div>
        )}
        {notice && (
          <div style={{ marginTop: 12 }}>
            <Alert tone="success" onClose={() => setNotice('')}>
              {notice}
            </Alert>
          </div>
        )}

        {loading ? (
          <div style={{ display: 'grid', gap: 8, marginTop: 14 }} aria-busy="true">
            <div className="g-skeleton" style={{ height: 40 }} />
          </div>
        ) : failed.length === 0 ? (
          <p className="muted small" style={{ marginTop: 14, marginBottom: 0 }}>
            {t('rub_failed_empty', 'Hozircha qayta tekshirishni kutayotgan xatolikli esse yo‘q.')}
          </p>
        ) : (
          <div className="table-wrap" style={{ marginTop: 14, overflowX: 'auto' }}>
            <table className="data">
              <thead>
                <tr>
                  <th>{t('rub_failed_col_student', 'O‘quvchi')}</th>
                  <th>{t('th_topic', 'Mavzu')}</th>
                  <th>{t('rub_col_subject', 'Fan')}</th>
                  <th>{t('rub_failed_col_error', 'Xatolik sababi')}</th>
                  <th>{t('rub_col_updated', 'Yangilangan')}</th>
                  <th>{t('rub_col_actions', 'Amallar')}</th>
                </tr>
              </thead>
              <tbody>
                {failed.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <strong>{row.student_name}</strong>
                      <div className="muted small">{row.student_email}</div>
                    </td>
                    <td>
                      <strong>{row.topic_title}</strong>
                      <div className="muted small tabular-nums">
                        #{row.id} · {row.word_count} {t('words', 'so‘z')}
                      </div>
                    </td>
                    <td>
                      <span className="badge">{localizedSubjectLabel(row.subject, lang)}</span>
                    </td>
                    <td className="small muted">{row.error_message || row.status}</td>
                    <td className="small tabular-nums">
                      {formatDateTimeLocalized(row.updated_at, lang)}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn primary sm"
                        style={{ gap: 5, whiteSpace: 'nowrap' }}
                        disabled={retryingId === row.id}
                        onClick={() => void handleRetry(row.id)}
                      >
                        <RotateCcw size={13} aria-hidden />
                        <span>
                          {retryingId === row.id
                            ? t('loading', 'Yuklanmoqda...')
                            : t('rub_retry_ai_btn', 'AI tekshiruvni qayta urinish')}
                        </span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
