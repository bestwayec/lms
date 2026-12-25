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
import { useLang } from '../../i18n/LangContext';
import { EcosystemApi } from '../../ecosystem/api';
import LiveTimeControlBar from '../../ecosystem/LiveTimeControlBar';
import PostExamInsightsCard from '../../ecosystem/PostExamInsightsCard';
import type { ItemDiagnosticDTO } from '../../ecosystem/types';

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
  dtm_scores?: Record<string, number>;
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
  item_diagnostics?: ItemDiagnosticDTO[];
  broken_key_items?: ItemDiagnosticDTO[];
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
  const { t, lang } = useLang();
  const [exams, setExams] = useState<GroupExamSummary[]>([]);
  const [selectedTestId, setSelectedTestId] = useState<number | ''>('');
  const [report, setReport] = useState<GroupRaschReport | null>(null);
  const [loadingExams, setLoadingExams] = useState(true);
  const [loadingReport, setLoadingReport] = useState(false);
  const [calibrating, setCalibrating] = useState(false);
  const [regrading, setRegrading] = useState(false);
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
      setErr(e instanceof Error ? e.message : t('grasch_load_err', "Rasch natijalarini yuklab bo'lmadi."));
    } finally {
      setLoadingReport(false);
    }
  }, [groupId, t]);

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
        if (active) setErr(e instanceof Error ? e.message : t('grasch_exams_err', "Guruh imtihonlarini yuklab bo'lmadi."));
      })
      .finally(() => {
        if (active) setLoadingExams(false);
      });
    return () => {
      active = false;
    };
  }, [groupId, t]);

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
        if (active) setErr(e instanceof Error ? e.message : t('grasch_load_err', "Rasch natijalarini yuklab bo'lmadi."));
      })
      .finally(() => {
        if (active) setLoadingReport(false);
      });
    return () => {
      active = false;
    };
  }, [groupId, selectedTestId, lang, t]);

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
      setNotice(t('grasch_opened_ok', 'Imtihon guruhga ochildi! Havola va Telegram taklifini ulashishingiz mumkin.'));
      await loadReport(Number(selectedTestId));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('grasch_open_err', "Imtihonni ochib bo'lmadi."));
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
        t('grasch_calibrated_ok', '1PL Rasch tekshiruvi tugadi ({count} ta urinish yangilandi — {mode}).')
          .replace('{count}', String(updated.stats.submitted_count))
          .replace('{mode}', updated.stats.calibration_mode),
      );
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('grasch_calibrate_err', 'Rasch hisoblashda xatolik yuz berdi.'));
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
      const headers: Record<string, string> = { 'Accept-Language': lang };
      if (tokens?.access) headers.Authorization = `Bearer ${tokens.access}`;
      const resp = await fetch(`/api/v1/teacher/groups/${groupId}/exams/${selectedTestId}/export-excel/`, {
        headers,
      });
      if (!resp.ok) throw new Error(t('grasch_excel_err', 'Excel yuklab olishda xatolik yuz berdi.'));
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `rasch_guruh_${groupId}_test_${selectedTestId}.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('grasch_excel_err', 'Excel yuklab olishda xatolik yuz berdi.'));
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
            <span>{t('grasch_select_exam', 'Imtihonni tanlang')}</span>
            <select
              value={selectedTestId}
              onChange={(e) => setSelectedTestId(e.target.value ? Number(e.target.value) : '')}
              disabled={loadingExams || exams.length === 0}
              style={{ minHeight: 40 }}
            >
              {exams.length === 0 && <option value="">{t('grasch_no_exams', 'Nashr etilgan test topilmadi')}</option>}
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {t('grasch_exam_option', '{title} ({q} savol · {done}/{total} topshirdi)')
                    .replace('{title}', ex.title)
                    .replace('{q}', String(ex.question_count))
                    .replace('{done}', String(ex.submitted_count))
                    .replace('{total}', String(ex.total_students))}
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
            <span>{openingExam ? t('grasch_opening', 'Ochilmoqda...') : t('grasch_open_btn', 'Guruhga imtihon ochish')}</span>
          </button>

          {caps?.can_use_titul_omr === true && (
            <Link
              to="/teacher/titul"
              className="btn secondary sm"
              style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 6, textDecoration: 'none' }}
            >
              <Camera size={15} aria-hidden />
              <span>{t('nav_teacher_titul', 'Titul (OMR)')}</span>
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
              <span>{copiedKey === 'web' ? t('copied', 'Nusxa olindi') : t('grasch_copy_web', 'Web havolani nusxa olish')}</span>
            </button>
            <button
              type="button"
              className="btn ghost sm"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              onClick={() => copyLink('tg', report.group.telegram_url)}
            >
              {copiedKey === 'tg' ? <Check size={14} aria-hidden /> : <Send size={14} aria-hidden />}
              <span>{copiedKey === 'tg' ? t('copied', 'Nusxa olindi') : t('grasch_copy_tg', 'Telegram havolani nusxa olish')}</span>
            </button>
          </div>
        )}
      </div>

      {/* Post-Exam Weak Topics, Growth Delta & 1-Click Homework */}
      <PostExamInsightsCard groupId={groupId} testId={selectedTestId ? Number(selectedTestId) : undefined} />

      {/* Live Time Control Bar for Active Attempts */}
      {selectedTestId && (
        <LiveTimeControlBar
          testId={Number(selectedTestId)}
          groupId={groupId}
          onChanged={() => void loadReport(Number(selectedTestId))}
        />
      )}

      {/* Automatic Broken-Key Alert + One-Click Regrade */}
      {report && (report.broken_key_items?.length ?? 0) > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/35 bg-rose-500/10 p-3.5 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="space-y-1 text-xs text-rose-800 dark:text-rose-200">
            <div className="font-extrabold">
              {t('eco_broken_key_title', 'Kalit xatoligi gumoni')} ({report.broken_key_items!.length})
            </div>
            <div className="flex flex-wrap gap-1.5 tabular-nums">
              {report.broken_key_items!.map((item) => (
                <span key={item.label} className="px-2 py-0.5 rounded-md bg-rose-500/15 font-bold">
                  #{item.label} (Outfit {item.outfit_mnsq.toFixed(2)}, r_pb {item.r_pb.toFixed(2)})
                </span>
              ))}
            </div>
          </div>
          <button
            type="button"
            disabled={regrading}
            onClick={async () => {
              if (!selectedTestId) return;
              setRegrading(true);
              setErr('');
              try {
                const res = await EcosystemApi.regradeExam(Number(selectedTestId), { group_id: groupId });
                setNotice(`${t('eco_regrade_done', 'Qayta hisoblandi')}: ${res.regraded_count}`);
                await loadReport(Number(selectedTestId));
              } catch (e) {
                setErr(e instanceof Error ? e.message : t('error', 'Xato'));
              } finally {
                setRegrading(false);
              }
            }}
            className="rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white text-xs font-bold px-3.5 py-2 cursor-pointer"
          >
            {regrading ? t('saving', 'Saqlanmoqda...') : t('eco_regrade_btn', 'Qayta hisoblash (Regrade)')}
          </button>
        </div>
      )}

      {/* Live Progress Bar & One-Click Rasch Actions */}
      {stats && (
        <div className="st-card" style={{ padding: 14, display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
            <div>
              <div style={{ fontSize: 13.5, fontWeight: 800 }}>
                {t('grasch_submitted_label', 'Topshirdi')}:{' '}
                <span className="tabular-nums">
                  {t('grasch_submitted_count', '{done} / {total} o‘quvchi')
                    .replace('{done}', String(stats.submitted_count))
                    .replace('{total}', String(stats.total_students))}
                </span>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                <span className={`st-pill ${stats.is_calibrated ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                  {stats.calibration_mode}
                </span>
                <span className="st-pill tabular-nums">{t('grasch_avg_pct', 'O‘rtacha ball')}: {stats.average_pct}%</span>
                <span className="st-pill tabular-nums">{t('grasch_avg_rasch', 'O‘rtacha Rasch')}: {stats.average_rasch}</span>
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
                <span>{calibrating ? t('grasch_calibrating', 'Hisoblanmoqda...') : t('grasch_calibrate_btn', 'Hammasini Rasch bilan tekshirish')}</span>
              </button>

              <button
                type="button"
                className="btn secondary sm"
                disabled={downloading || !report}
                onClick={() => void handleDownloadExcel()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
              >
                <Download size={15} aria-hidden />
                <span>{downloading ? t('grasch_downloading', 'Yuklanmoqda...') : t('grasch_excel_btn', 'Excel (.xlsx) yuklab olish')}</span>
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
        <div className="g-skeleton" style={{ height: 120 }} aria-busy="true" />
      ) : report && report.students.length === 0 ? (
        <p className="muted small">{t('grasch_empty_students', 'Guruhda hali o‘quvchilar yo‘q.')}</p>
      ) : report ? (
        <div style={{ overflowX: 'auto' }}>
          <table className="data" style={{ fontSize: 13 }}>
            <thead>
              <tr>
                <th>№</th>
                <th>{t('grasch_col_name', 'Ism')}</th>
                <th>{t('grasch_col_source', 'Manba')}</th>
                <th>{t('grasch_col_raw', 'Xom ball')}</th>
                <th>{t('grasch_col_pct', 'Ball %')}</th>
                <th>{t('grasch_col_acc', 'Aniqlik %')}</th>
                <th>{t('grasch_col_rasch', 'Rasch ball')}</th>
                <th>{t('grasch_col_grade', 'Daraja')}</th>
                <th>{t('grasch_col_missed', 'Xato savollar')}</th>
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
                          {st.submitted ? t('grasch_expand_hint', 'Batafsil tushuntirish') : t('grasch_pending', 'Kutilmoqda')}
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
                            : t('grasch_all_correct', 'Hammasi to‘g‘ri')
                          : '—'}
                      </td>
                    </tr>
                    {isOpen && st.submitted && (
                      <tr>
                        <td colSpan={9} style={{ background: 'var(--bg-elevated)', padding: '12px 14px' }}>
                          <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
                            <div>
                              <strong>{t('grasch_why_title', 'Nega shu daraja chiqdi?')}</strong>{' '}
                              {st.grade_reason}{' '}
                              {st.rasch_theta != null && <span className="badge tabular-nums">θ = {st.rasch_theta.toFixed(2)}</span>}
                            </div>
                            {st.next_grade_hint && <div className="muted small">{st.next_grade_hint}</div>}
                            {st.dtm_scores && (
                              <div className="small tabular-nums flex flex-wrap gap-2">
                                <strong>{t('eco_dtm_label', 'DTM (T × max / 65)')}:</strong>
                                <span className="badge">93 → {st.dtm_scores['93'] ?? 0}</span>
                                <span className="badge">63 → {st.dtm_scores['63'] ?? 0}</span>
                                <span className="badge">11 → {st.dtm_scores['11'] ?? 0}</span>
                              </div>
                            )}
                            {st.missed_questions.length > 0 && (
                              <div className="small">
                                <strong>
                                  {t('grasch_missed_count', 'Xato qilingan savollar ({count} ta):').replace('{count}', String(st.missed_questions.length))}
                                </strong>{' '}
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
