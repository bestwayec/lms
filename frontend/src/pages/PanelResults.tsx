import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Eye, RotateCcw, Search, ShieldOff, Trash2 } from 'lucide-react';
import { Alert, EmptyState, Modal } from '../components/ui';
import { useAuth } from '../auth/authState';
import { useToast } from '../context/toastState';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { formatDisplayEmail } from '../lib/displayIdentity';

interface UserLabel {
  id: number;
  display_name: string;
  email: string;
  username?: string;
  is_telegram_placeholder?: boolean;
}

interface ResultRow {
  id: number;
  attempt_id: number | null;
  student: UserLabel | null;
  test: { id: number; title: string; subject: string };
  score: number;
  max_score: number;
  percentage: number;
  rasch_score: number | null;
  rasch_grade: string;
  grading_status: string;
  is_voided: boolean;
  void_reason: string;
  calculated_at: string | null;
  correct_answers: number;
  wrong_answers: number;
  unanswered: number;
  total_questions: number;
}

export default function PanelResults() {
  const { t } = useLang();
  const { user } = useAuth();
  const toast = useToast();
  const [params] = useSearchParams();
  const isSuper = Boolean(user?.is_superuser);

  const [q, setQ] = useState('');
  const [studentId, setStudentId] = useState(params.get('student_id') || '');
  const [testId, setTestId] = useState(params.get('test_id') || '');
  const [statusFilter, setStatusFilter] = useState('');
  const [raschGrade, setRaschGrade] = useState('');
  const [rows, setRows] = useState<ResultRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [detail, setDetail] = useState<ResultRow | null>(null);
  const [confirmScope, setConfirmScope] = useState<{ kind: 'bulk' | 'student' | 'test'; id?: number; label: string } | null>(null);
  const [confirmText, setConfirmText] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const sp = new URLSearchParams();
      if (q.trim()) sp.set('q', q.trim());
      if (studentId.trim()) sp.set('student_id', studentId.trim());
      if (testId.trim()) sp.set('test_id', testId.trim());
      if (statusFilter) sp.set('status', statusFilter);
      if (raschGrade.trim()) sp.set('rasch_grade', raschGrade.trim());
      const res = await api<{ results: ResultRow[]; total: number }>(`/api/v1/panel/results/?${sp.toString()}`);
      setRows(res.results || []);
      setTotal(res.total || 0);
      setSelectedIds([]);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('error'));
    } finally {
      setLoading(false);
    }
  }, [q, studentId, testId, statusFilter, raschGrade, t]);

  useEffect(() => {
    const timer = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  function toggleSelect(id: number) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function toggleVoid(row: ResultRow) {
    try {
      await api(`/api/v1/panel/results/${row.id}/void/`, {
        method: 'POST',
        body: JSON.stringify({
          action: row.is_voided ? 'reopen' : 'void',
          reason: row.is_voided ? 'Reopened by superadmin' : 'Voided by superadmin',
        }),
      });
      toast.success(row.is_voided ? t('s2_reopen') : t('s2_revoke'));
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    }
  }

  async function deleteSingle(row: ResultRow) {
    try {
      await api(`/api/v1/panel/results/${row.id}/`, { method: 'DELETE' });
      toast.success(t('s2_hard_delete'));
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    }
  }

  async function runConfirmedDelete() {
    if (!confirmScope) return;
    if (confirmScope.kind !== 'bulk' || selectedIds.length > 5) {
      if (confirmText.trim() !== 'OCHIRISH') return;
    }
    setBusy(true);
    try {
      const payload =
        confirmScope.kind === 'student'
          ? { student_id: confirmScope.id, reason: 'Delete all student results' }
          : confirmScope.kind === 'test'
            ? { test_id: confirmScope.id, reason: 'Delete all test attempts' }
            : { result_ids: selectedIds, delete_attempts: true, reason: 'Bulk delete results' };
      await api('/api/v1/panel/results/bulk-delete/', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      toast.success(t('s2_hard_delete'));
      setConfirmScope(null);
      setConfirmText('');
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="st-page">
      <div className="st-page-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <h1 className="st-page-title">{t('nav_panel_results')} <span className="muted tabular-nums" style={{ fontSize: 16 }}>({total})</span></h1>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {isSuper && studentId.trim() && (
            <button
              type="button"
              className="btn danger sm"
              style={{ minHeight: 44 }}
              onClick={() => setConfirmScope({ kind: 'student', id: Number(studentId), label: `#${studentId}` })}
            >
              <Trash2 size={14} aria-hidden /> {t('s2_delete_student_results')}
            </button>
          )}
          {isSuper && testId.trim() && (
            <button
              type="button"
              className="btn danger sm"
              style={{ minHeight: 44 }}
              onClick={() => setConfirmScope({ kind: 'test', id: Number(testId), label: `#${testId}` })}
            >
              <Trash2 size={14} aria-hidden /> {t('s2_delete_test_attempts')}
            </button>
          )}
        </div>
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
        <div style={{ position: 'relative', flex: '1 1 200px' }}>
          <Search size={16} aria-hidden style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', opacity: 0.5 }} />
          <input className="input" style={{ width: '100%', paddingLeft: 36, minHeight: 44 }} placeholder={t('search')} value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <input className="input" style={{ width: 120, minHeight: 44 }} placeholder="Student ID" value={studentId} onChange={(e) => setStudentId(e.target.value)} />
        <input className="input" style={{ width: 110, minHeight: 44 }} placeholder="Test ID" value={testId} onChange={(e) => setTestId(e.target.value)} />
        <input className="input" style={{ width: 96, minHeight: 44 }} placeholder="RASH (A+)" value={raschGrade} onChange={(e) => setRaschGrade(e.target.value)} />
        <select className="input" style={{ minHeight: 44 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">{t('all')}</option>
          <option value="active">{t('panel_active')}</option>
          <option value="voided">Voided</option>
        </select>
      </div>

      {selectedIds.length > 0 && isSuper && (
        <div className="card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 14px', marginBottom: 12 }}>
          <strong className="tabular-nums">{selectedIds.length}</strong>
          <button
            type="button"
            className="btn danger sm"
            style={{ minHeight: 44 }}
            onClick={() => setConfirmScope({ kind: 'bulk', label: `${selectedIds.length} rows` })}
          >
            <Trash2 size={14} aria-hidden /> {t('s2_hard_delete')}
          </button>
        </div>
      )}

      {error && <Alert tone="danger" onClose={() => setError('')}>{error}</Alert>}

      {loading ? (
        <p role="status">{t('loading')}</p>
      ) : rows.length === 0 ? (
        <EmptyState title={t('s2_empty')} />
      ) : (
        <div className="card" style={{ overflowX: 'auto' }}>
          <table className="table tabular-nums" style={{ width: '100%', minWidth: 740 }}>
            <thead>
              <tr>
                <th style={{ width: 40 }} />
                <th>O'quvchi</th>
                <th>Test</th>
                <th>Ball</th>
                <th>RASH</th>
                <th>Holat</th>
                <th>Amallar</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><input type="checkbox" checked={selectedIds.includes(r.id)} onChange={() => toggleSelect(r.id)} aria-label={`Select ${r.id}`} /></td>
                  <td>
                    <div><strong>{r.student?.display_name || '—'}</strong></div>
                    <small className="muted">
                      {r.student?.is_telegram_placeholder
                        ? (r.student?.username ? `@${r.student.username}` : t('tg_user_badge'))
                        : formatDisplayEmail(r.student?.email, t('tg_user_badge'))}
                    </small>
                  </td>
                  <td>{r.test.title}</td>
                  <td>{r.percentage.toFixed(1)}% ({r.score}/{r.max_score})</td>
                  <td>{r.rasch_grade || '—'}</td>
                  <td>
                    <span className={`badge ${r.is_voided ? 'rose' : 'green'}`}>
                      {r.is_voided ? 'voided' : r.grading_status}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" className="btn secondary sm" style={{ minHeight: 38 }} onClick={() => setDetail(r)} aria-label="View"><Eye size={14} aria-hidden /></button>
                      {isSuper && (
                        <>
                          <button type="button" className="btn secondary sm" style={{ minHeight: 38 }} onClick={() => void toggleVoid(r)}>
                            {r.is_voided ? <RotateCcw size={14} aria-hidden /> : <ShieldOff size={14} aria-hidden />}
                          </button>
                          <button type="button" className="btn danger sm" style={{ minHeight: 38 }} onClick={() => void deleteSingle(r)}>
                            <Trash2 size={14} aria-hidden />
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {detail && (
        <Modal open title={detail.test.title} subtitle={detail.student?.display_name || ''} onClose={() => setDetail(null)}>
          <dl className="pt-preview tabular-nums">
            <dt>ID</dt><dd>#{detail.id}</dd>
            <dt>Attempt</dt><dd>{detail.attempt_id ? `#${detail.attempt_id}` : '—'}</dd>
            <dt>Correct / Wrong / Empty</dt><dd>{detail.correct_answers} / {detail.wrong_answers} / {detail.unanswered}</dd>
            <dt>Percentage</dt><dd>{detail.percentage.toFixed(1)}%</dd>
            <dt>RASH</dt><dd>{detail.rasch_grade || '—'} {detail.rasch_score != null ? `(${detail.rasch_score})` : ''}</dd>
            {detail.is_voided && <><dt>Void reason</dt><dd>{detail.void_reason || '—'}</dd></>}
          </dl>
        </Modal>
      )}

      {confirmScope && (
        <Modal
          open
          title={t('s2_hard_delete')}
          subtitle={confirmScope.label}
          onClose={() => !busy && setConfirmScope(null)}
          footer={
            <>
              <button type="button" className="btn secondary" onClick={() => setConfirmScope(null)}>{t('pt_cancel')}</button>
              <button
                type="button"
                className="btn danger"
                style={{ minHeight: 44 }}
                disabled={busy || ((confirmScope.kind !== 'bulk' || selectedIds.length > 5) && confirmText.trim() !== 'OCHIRISH')}
                onClick={() => void runConfirmedDelete()}
              >
                {t('s2_hard_delete')}
              </button>
            </>
          }
        >
          {(confirmScope.kind !== 'bulk' || selectedIds.length > 5) && (
            <>
              <p><strong>OCHIRISH</strong></p>
              <input className="input" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} placeholder="OCHIRISH" style={{ width: '100%', minHeight: 44 }} />
            </>
          )}
          {confirmScope.kind === 'bulk' && selectedIds.length <= 5 && <p>{selectedIds.length}</p>}
        </Modal>
      )}
    </div>
  );
}
