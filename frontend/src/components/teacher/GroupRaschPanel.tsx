import { Fragment, useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Camera,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  FlaskConical,
  Link2,
  Send,
} from 'lucide-react';
import { Alert } from '../ui';
import { api, getTokens } from '../../lib/api';
import { useCapabilities } from '../../lib/entitlements';

interface GroupExamSummary {
  id: number;
  title: string;
  subject: string;
  status: string;
  question_count: number;
  submitted_count: number;
  total_students: number;
  invite_url: string;
  telegram_url: string;
}

interface RaschStudentRow {
  rank: number | null;
  student_id: number;
  full_name: string;
  email: string;
  submitted: boolean;
  source: string;
  attempt_id: number | null;
  result_id: number | null;
  raw_score: number;
  max_raw_score: number;
  score_pct: number;
  accuracy_pct: number;
  rasch_theta: number | null;
  rasch_score: number | null;
  rasch_grade: string;
  grade_reason: string;
  next_grade_hint: string;
  missed_questions: string[];
}

interface GroupRaschReport {
  group: {
    id: number;
    name: string;
    subject: string;
    invite_code: string;
    invite_url: string;
    telegram_url: string;
    total_students: number;
  };
  exam: {
    id: number;
    title: string;
    subject: string;
    total_items: number;
    item_keys: string[];
  };
  stats: {
    total_students: number;
    submitted_count: number;
    pending_count: number;
    calibration_threshold: number;
    calibration_mode: string;
    is_calibrated: boolean;
    average_pct: number;
    average_rasch: number;
    grade_distribution: Record<string, number>;
  };
  students: RaschStudentRow[];
  recalibrated?: boolean;
}

const GRADE_TONE: Record<string, string> = {
  'A+': 'st-pill--emerald',
  A: 'st-pill--emerald',
  'B+': 'st-pill--indigo',
  B: 'st-pill--indigo',
  'C+': 'st-pill--amber',
  C: 'st-pill--amber',
  NC: 'st-pill--danger',
};

export default function GroupRaschPanel({ groupId }: { groupId: number }) {
  const { caps } = useCapabilities();
  const [exams, setExams] = useState<GroupExamSummary[]>([]);
  const [selectedTestId, setSelectedTestId] = useState<number | ''>('');
  const [report, setReport] = useState<GroupRaschReport | null>(null);
  const [loadingExams, setLoadingExams] = useState(true);
  const [loadingReport, setLoadingReport] = useState(false);
  const [calibrating, setCalibrating] = useState(false);
  const [openingExam, setOpeningExam] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [expandedStudentId, setExpandedStudentId] = useState<number | null>(null);
  const [copiedKey, setCopiedKey] = useState<'web' | 'tg' | null>(null);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');

  const loadReport = useCallback(async (testId: number) => {
    setLoadingReport(true);
    setErr('');
    try {
      const data = await api<GroupRaschReport>(
        `/api/v1/teacher/groups/${groupId}/exams/${testId}/rasch-results/`,
      );
      setReport(data);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Rasch natijalarini yuklab bo'lmadi.");
    } finally {
      setLoadingReport(false);
    }
  }, [groupId]);

  useEffect(() => {
    let active = true;
    api<{ results: GroupExamSummary[] }>(`/api/v1/teacher/groups/${groupId}/exams/`)
      .then((res) => {
        if (!active) return;
        const list = res.results || [];
        setExams(list);
        setSelectedTestId((prev) => prev || list[0]?.id || '');
        setErr('');
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : "Guruh imtihonlarini yuklab bo'lmadi.");
      })
      .finally(() => {
        if (active) setLoadingExams(false);
      });
    return () => {
      active = false;
    };
  }, [groupId]);

  useEffect(() => {
    if (!selectedTestId) return;
    let active = true;
    api<GroupRaschReport>(
      `/api/v1/teacher/groups/${groupId}/exams/${selectedTestId}/rasch-results/`,
    )
      .then((data) => {
        if (active) {
          setReport(data);
          setErr('');
        }
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : "Rasch natijalarini yuklab bo'lmadi.");
      })
      .finally(() => {
        if (active) setLoadingReport(false);
      });
    return () => {
      active = false;
    };
  }, [groupId, selectedTestId]);

  const handleOpenExam = async () => {
    if (!selectedTestId) return;
    setOpeningExam(true);
    setErr('');
    setNotice('');
    try {
      await api(`/api/v1/teacher/groups/${groupId}/exams/open/`, {
        method: 'POST',
        body: JSON.stringify({ test_id: Number(selectedTestId) }),
      });
      setNotice('Imtihon guruhga ochildi! Havola va Telegram taklifini ulashishingiz mumkin.');
      await loadReport(Number(selectedTestId));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Imtihonni ochib bo'lmadi.");
    } finally {
      setOpeningExam(false);
    }
  };

  const handleCalibrateAll = async () => {
    if (!selectedTestId) return;
    setCalibrating(true);
    setErr('');
    setNotice('');
    try {
      const updated = await api<GroupRaschReport>(
        `/api/v1/teacher/groups/${groupId}/exams/${selectedTestId}/recalculate-rasch/`,
        { method: 'POST' },
      );
      setReport(updated);
      setNotice(
        `1PL Rasch tekshiruvi tugadi (${updated.stats.submitted_count} ta urinish yangilandi — ${updated.stats.calibration_mode}).`,
      );
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Rasch hisoblashda xatolik yuz berdi.");
    } finally {
      setCalibrating(false);
    }
  };

  const handleDownloadExcel = async () => {
    if (!selectedTestId) return;
    setDownloading(true);
    setErr('');
    try {
      const tokens = getTokens();
      const resp = await fetch(`/api/v1/teacher/groups/${groupId}/exams/${selectedTestId}/export-excel/`, {
        headers: tokens?.access ? { Authorization: `Bearer ${tokens.access}` } : {},
      });
      if (!resp.ok) throw new Error('Excel yuklab olishda xatolik yuz berdi.');
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `rasch_guruh_${groupId}_test_${selectedTestId}.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Excel yuklab olishda xatolik yuz berdi.');
    } finally {
      setDownloading(false);
    }
  };

  const copyLink = (kind: 'web' | 'tg', url: string) => {
    void navigator.clipboard?.writeText(url).catch(() => {});
    setCopiedKey(kind);
    window.setTimeout(() => setCopiedKey(null), 2000);
  };

  const stats = report?.stats;
  const pctDone = stats && stats.total_students > 0
    ? Math.min(100, Math.round((stats.submitted_count / stats.total_students) * 100))
    : 0;

  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {err && <Alert tone="danger" onClose={() => setErr('')}>{err}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}

      {/* Exam selector & Open for Group */}
      <div
        className="st-card"
        style={{
          padding: 14,
          display: 'grid',
          gap: 10,
          background: 'var(--bg-elevated)',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
          <label style={{ display: 'grid', gap: 4, flex: '1 1 240px', minWidth: 0, fontSize: 12.5, fontWeight: 700 }}>
            <span>Imtihonni tanlang</span>
            <select
              value={selectedTestId}
              onChange={(e) => setSelectedTestId(e.target.value ? Number(e.target.value) : '')}
              disabled={loadingExams || exams.length === 0}
              style={{ minHeight: 40 }}
            >
              {exams.length === 0 && <option value="">Nashr etilgan test topilmadi</option>}
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.title} ({ex.question_count} savol · {ex.submitted_count}/{ex.total_students} topshirdi)
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            disabled={!selectedTestId || openingExam}
            onClick={() => void handleOpenExam()}
          >
            <Link2 size={15} aria-hidden />
            <span>{openingExam ? 'Ochilmoqda...' : 'Guruhga imtihon ochish'}</span>
          </button>

          {caps?.can_use_titul_omr === true && (
            <Link
              to="/teacher/titul"
              className="btn secondary sm"
              style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 6, textDecoration: 'none' }}
            >
              <Camera size={15} aria-hidden />
              <span>Titul (OMR)</span>
            </Link>
          )}
        </div>

        {report && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            <button
              type="button"
              className="btn ghost sm"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              onClick={() => copyLink('web', report.group.invite_url)}
            >
              {copiedKey === 'web' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
              <span>{copiedKey === 'web' ? 'Nusxa olindi' : 'Web havolani nusxa olish'}</span>
            </button>
            <button
              type="button"
              className="btn ghost sm"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              onClick={() => copyLink('tg', report.group.telegram_url)}
            >
              {copiedKey === 'tg' ? <Check size={14} aria-hidden /> : <Send size={14} aria-hidden />}
              <span>{copiedKey === 'tg' ? 'Nusxa olindi' : 'Telegram havolani nusxa olish'}</span>
            </button>
          </div>
        )}
      </div>

      {/* Live Progress Bar & One-Click Rasch Actions */}
      {stats && (
        <div className="st-card" style={{ padding: 14, display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
            <div>
              <div style={{ fontSize: 13.5, fontWeight: 800 }}>
                Topshirdi: <span className="tabular-nums">{stats.submitted_count} / {stats.total_students} o‘quvchi</span>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                <span className={`st-pill ${stats.is_calibrated ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                  {stats.calibration_mode}
                </span>
                <span className="st-pill">O‘rtacha ball: {stats.average_pct}%</span>
                <span className="st-pill">O‘rtacha Rasch: {stats.average_rasch}</span>
              </div>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                disabled={calibrating || stats.submitted_count === 0}
                onClick={() => void handleCalibrateAll()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              >
                <FlaskConical size={15} aria-hidden />
                <span>{calibrating ? 'Hisoblanmoqda...' : 'Hammasini Rasch bilan tekshirish'}</span>
              </button>

              <button
                type="button"
                className="btn secondary sm"
                disabled={downloading || !report}
                onClick={() => void handleDownloadExcel()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              >
                <Download size={15} aria-hidden />
                <span>{downloading ? 'Yuklanmoqda...' : 'Excel (.xlsx) yuklab olish'}</span>
              </button>
            </div>
          </div>

          <div
            role="progressbar"
            aria-valuenow={pctDone}
            aria-valuemin={0}
            aria-valuemax={100}
            style={{
              height: 10,
              borderRadius: 999,
              background: 'var(--bg-elevated)',
              overflow: 'hidden',
              border: '1px solid var(--border-subtle)',
            }}
          >
            <div
              style={{
                width: `${pctDone}%`,
                height: '100%',
                background: 'linear-gradient(90deg, #10b981, #059669)',
                transition: 'width 250ms ease',
              }}
            />
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {Object.entries(stats.grade_distribution).map(([grade, count]) => (
              <span key={grade} className={`st-pill ${GRADE_TONE[grade] || ''}`}>
                {grade}: <strong>{count}</strong>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Ranked Rasch Table */}
      {loadingReport ? (
        <p className="muted small">Rasch jadvali yuklanmoqda...</p>
      ) : report && report.students.length === 0 ? (
        <p className="muted small">Guruhda hali o‘quvchilar yo‘q.</p>
      ) : report ? (
        <div style={{ overflowX: 'auto' }}>
          <table className="data" style={{ fontSize: 13 }}>
            <thead>
              <tr>
                <th>№</th>
                <th>Ism</th>
                <th>Manba</th>
                <th>Xom ball</th>
                <th>Ball %</th>
                <th>Aniqlik %</th>
                <th>Rasch ball</th>
                <th>Daraja</th>
                <th>Xato savollar</th>
              </tr>
            </thead>
            <tbody>
              {report.students.map((st) => {
                const isOpen = expandedStudentId === st.student_id;
                return (
                  <Fragment key={st.student_id}>
                    <tr
                      onClick={() => st.submitted && setExpandedStudentId(isOpen ? null : st.student_id)}
                      style={{ cursor: st.submitted ? 'pointer' : 'default', opacity: st.submitted ? 1 : 0.65 }}
                    >
                      <td className="tabular-nums">{st.rank ?? '—'}</td>
                      <td>
                        <strong>{st.full_name}</strong>
                        <span className="muted small" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                          {st.submitted ? (isOpen ? <ChevronUp size={12} /> : <ChevronDown size={12} />) : null}
                          {st.submitted ? 'Batafsil tushuntirish' : 'Kutilmoqda'}
                        </span>
                      </td>
                      <td><span className="badge">{st.source}</span></td>
                      <td className="tabular-nums">{st.submitted ? `${st.raw_score}/${st.max_raw_score}` : '—'}</td>
                      <td className="tabular-nums">{st.submitted ? `${st.score_pct}%` : '—'}</td>
                      <td className="tabular-nums">{st.submitted ? `${st.accuracy_pct}%` : '—'}</td>
                      <td className="tabular-nums">
                        <strong>{st.rasch_score != null ? st.rasch_score.toFixed(1) : '—'}</strong>
                      </td>
                      <td>
                        {st.rasch_grade ? (
                          <span className={`st-pill ${GRADE_TONE[st.rasch_grade] || ''}`}>{st.rasch_grade}</span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="small" style={{ maxWidth: 200 }}>
                        {st.submitted
                          ? st.missed_questions.length > 0
                            ? st.missed_questions.slice(0, 8).join(', ') + (st.missed_questions.length > 8 ? ` (+${st.missed_questions.length - 8})` : '')
                            : 'Hammasi to‘g‘ri'
                          : '—'}
                      </td>
                    </tr>
                    {isOpen && st.submitted && (
                      <tr>
                        <td colSpan={9} style={{ background: 'var(--bg-elevated)', padding: '12px 14px' }}>
                          <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
                            <div>
                              <strong>Nega shu daraja chiqdi?</strong>{' '}
                              {st.grade_reason}{' '}
                              {st.rasch_theta != null && <span className="badge">θ = {st.rasch_theta.toFixed(2)}</span>}
                            </div>
                            {st.next_grade_hint && <div className="muted small">{st.next_grade_hint}</div>}
                            {st.missed_questions.length > 0 && (
                              <div className="small">
                                <strong>Xato qilingan savollar ({st.missed_questions.length} ta):</strong>{' '}
                                {st.missed_questions.join(', ')}
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
