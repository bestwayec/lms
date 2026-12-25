import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, FlaskConical, RefreshCw } from 'lucide-react';
import { Alert } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { EcosystemApi } from './api';
import LiveTimeControlBar from './LiveTimeControlBar';
import type { ExamDiagnosticsDTO } from './types';

export interface PanelExamOption {
  id: number;
  title: string;
  subject?: string;
}

/**
 * Superadmin Platform-Wide Exam Control & Broken-Key Regrade panel
 * mounted as a clean tab inside `/panel/tests`.
 */
export default function PanelExamControlTab({
  exams,
  initialTestId,
}: {
  exams: PanelExamOption[];
  initialTestId?: number | null;
}) {
  const { t } = useLang();
  const [selectedTestId, setSelectedTestId] = useState<number | ''>(
    initialTestId ?? exams[0]?.id ?? '',
  );
  const [diag, setDiag] = useState<ExamDiagnosticsDTO | null>(null);
  const [keyDrafts, setKeyDrafts] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(false);
  const [regrading, setRegrading] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    if (initialTestId) {
      setSelectedTestId(initialTestId);
    } else if (!selectedTestId && exams[0]?.id) {
      setSelectedTestId(exams[0].id);
    }
  }, [initialTestId, exams, selectedTestId]);

  const loadDiagnostics = useCallback(
    async (testId: number) => {
      setLoading(true);
      setErr('');
      try {
        const res = await EcosystemApi.getExamDiagnostics(testId);
        setDiag(res);
        setKeyDrafts({});
      } catch (e: unknown) {
        setErr(e instanceof Error ? e.message : t('error', 'Xato'));
        setDiag(null);
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    if (!selectedTestId) return;
    void loadDiagnostics(Number(selectedTestId));
  }, [selectedTestId, loadDiagnostics]);

  const handleRegrade = async () => {
    if (!selectedTestId) return;
    setRegrading(true);
    setErr('');
    setNotice('');
    try {
      const updates = Object.entries(keyDrafts)
        .filter(([, val]) => val.trim() !== '')
        .map(([qid, val]) => ({ question_id: Number(qid), correct_answer: val.trim() }));
      const res = await EcosystemApi.regradeExam(Number(selectedTestId), {
        key_updates: updates.length > 0 ? updates : undefined,
      });
      setNotice(
        t('eco_diag_regrade_ok', 'Qayta hisoblandi: {count} ta urinish, {keys} ta kalit yangilandi.')
          .replace('{count}', String(res.regraded_count))
          .replace('{keys}', String(res.updated_keys.length)),
      );
      await loadDiagnostics(Number(selectedTestId));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setRegrading(false);
    }
  };

  const dirtyCount = Object.keys(keyDrafts).length;

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <div className="st-card" style={{ padding: 16, display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <label style={{ display: 'grid', gap: 6, minWidth: 260, flex: '1 1 280px' }}>
          <span className="small" style={{ fontWeight: 700 }}>
            {t('eco_pt_select_exam', 'Imtihonni tanlang')}
          </span>
          <select
            value={selectedTestId}
            onChange={(e) => setSelectedTestId(e.target.value ? Number(e.target.value) : '')}
            className="input"
          >
            {exams.map((ex) => (
              <option key={ex.id} value={ex.id}>
                #{ex.id} · {ex.title}
              </option>
            ))}
          </select>
        </label>

        {selectedTestId ? (
          <button
            type="button"
            className="btn secondary sm"
            style={{ gap: 6 }}
            disabled={loading}
            onClick={() => void loadDiagnostics(Number(selectedTestId))}
          >
            <RefreshCw size={14} aria-hidden />
            <span>{t('refresh', 'Yangilash')}</span>
          </button>
        ) : null}
      </div>

      {selectedTestId ? (
        <LiveTimeControlBar
          testId={Number(selectedTestId)}
          alwaysShow
          onChanged={() => void loadDiagnostics(Number(selectedTestId))}
        />
      ) : null}

      {err && <Alert tone="danger" onClose={() => setErr('')}>{err}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}

      {selectedTestId ? (
        <section className="st-card" style={{ padding: 18, display: 'grid', gap: 14 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <FlaskConical size={18} className="text-indigo-500" aria-hidden />
                <h2 style={{ margin: 0, fontSize: '1.02rem', fontWeight: 800 }}>
                  {t('eco_diag_title', 'Kalit diagnostikasi (Infit / Outfit / r_pb) va Regrade')}
                </h2>
                {diag && (
                  <span className={`badge ${diag.broken_key_items.length > 0 ? 'amber' : 'green'} tabular-nums`}>
                    {diag.broken_key_items.length}
                  </span>
                )}
              </div>
              <p className="muted small" style={{ margin: '4px 0 0' }}>
                {t(
                  'eco_diag_subtitle',
                  'Shubhali kalitlarni tekshiring, to‘g‘ri javobni joyida tahrirlang va barcha natijalarni 1 bosishda qayta hisoblang.',
                )}
              </p>
            </div>

            <button
              type="button"
              className="btn primary sm"
              style={{ gap: 6 }}
              disabled={regrading || loading}
              onClick={() => void handleRegrade()}
            >
              <FlaskConical size={14} aria-hidden />
              <span>
                {regrading
                  ? t('loading', 'Yuklanmoqda...')
                  : `${t('eco_diag_regrade_btn', 'Kalitlarni saqlab Regrade qilish')}${dirtyCount > 0 ? ` (${dirtyCount})` : ''}`}
              </span>
            </button>
          </div>

          {loading ? (
            <div style={{ display: 'grid', gap: 8 }} aria-busy="true">
              <div className="g-skeleton" style={{ height: 42 }} />
              <div className="g-skeleton" style={{ height: 42 }} />
            </div>
          ) : !diag || diag.item_diagnostics.length === 0 ? (
            <p className="muted small" style={{ margin: 0 }}>
              {t('eco_diag_no_questions', 'Ushbu imtihonda savollar topilmadi.')}
            </p>
          ) : (
            <div className="table-wrap" style={{ overflowX: 'auto' }}>
              <table className="data tabular-nums">
                <thead>
                  <tr>
                    <th>{t('eco_diag_col_q', 'Savol')}</th>
                    <th>{t('eco_diag_col_key', 'To‘g‘ri kalit')}</th>
                    <th>{t('eco_diag_col_infit', 'Infit')}</th>
                    <th>{t('eco_diag_col_outfit', 'Outfit')}</th>
                    <th>{t('eco_diag_col_rpb', 'r_pb')}</th>
                    <th>{t('eco_diag_col_flag', 'Holat')}</th>
                  </tr>
                </thead>
                <tbody>
                  {diag.item_diagnostics.map((item) => {
                    const qid = item.question_id;
                    const currentVal = qid !== undefined && qid in keyDrafts
                      ? keyDrafts[qid]
                      : (item.current_correct_answer || '');
                    return (
                      <tr key={qid ?? item.item_index}>
                        <td>
                          <strong>#{item.label}</strong>
                          {item.text && (
                            <div className="muted small" style={{ maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {item.text}
                            </div>
                          )}
                        </td>
                        <td>
                          {qid !== undefined ? (
                            item.has_choices && item.choices && item.choices.length > 0 ? (
                              <select
                                value={currentVal}
                                aria-label={`${t('eco_diag_col_key', 'To‘g‘ri kalit')} #${item.label}`}
                                onChange={(e) =>
                                  setKeyDrafts((prev) => ({ ...prev, [qid]: e.target.value }))
                                }
                                className="input"
                                style={{ minWidth: 86, minHeight: 32, padding: '2px 8px', fontSize: 12 }}
                              >
                                {item.choices.map((ch) => (
                                  <option key={ch.id} value={ch.letter}>
                                    {ch.letter}
                                  </option>
                                ))}
                              </select>
                            ) : (
                              <input
                                type="text"
                                value={currentVal}
                                aria-label={`${t('eco_diag_col_key', 'To‘g‘ri kalit')} #${item.label}`}
                                onChange={(e) =>
                                  setKeyDrafts((prev) => ({ ...prev, [qid]: e.target.value }))
                                }
                                className="input"
                                style={{ width: 120, minHeight: 32, padding: '2px 8px', fontSize: 12 }}
                              />
                            )
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{item.infit_mnsq.toFixed(2)}</td>
                        <td>{item.outfit_mnsq.toFixed(2)}</td>
                        <td>{item.r_pb.toFixed(2)}</td>
                        <td>
                          {item.broken_key_suspected ? (
                            <span className="badge amber" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                              <AlertTriangle size={12} aria-hidden />
                              <span>{t('eco_diag_flag_broken', 'Kalit xatosi ehtimoli')}</span>
                            </span>
                          ) : (
                            <span className="badge green" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                              <CheckCircle2 size={12} aria-hidden />
                              <span>{t('eco_diag_flag_ok', 'Me’yorda')}</span>
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : null}
    </div>
  );
}
