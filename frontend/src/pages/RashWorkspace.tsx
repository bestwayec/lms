import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type ExamReportData,
  type ExamReportMatrixRow,
  type LiveClassroomBoard,
  type LiveState,
  type RashCertificateRow,
  type RashTeacherWorkspace,
} from '../lib/rash';
import RashEssayReview from '../components/RashEssayReview';

const LIVE_STATES: LiveState[] = [
  'not_started',
  'in_progress',
  'submitted',
  'essay_pending',
  'awaiting_score_verification',
  'finalized',
];

const CELL_STYLE: Record<string, { bg: string; color: string; symbol: string }> = {
  correct: { bg: 'var(--green-bg, #dcfce7)', color: 'var(--green-text, #166534)', symbol: '✓' },
  incorrect: { bg: 'var(--red-bg, #fee2e2)', color: 'var(--red-text, #991b1b)', symbol: '✗' },
  partial_multipart: { bg: 'var(--amber-bg, #fef3c7)', color: 'var(--amber-text, #92400e)', symbol: '½' },
  unanswered: { bg: 'var(--surface-2, #f3f4f6)', color: 'var(--muted, #6b7280)', symbol: '·' },
};

export default function RashWorkspace() {
  const { t } = useLang();
  const [data, setData] = useState<RashTeacherWorkspace | null>(null);
  const [certs, setCerts] = useState<RashCertificateRow[]>([]);
  const [liveHwId, setLiveHwId] = useState<number | null>(null);
  const [liveBoard, setLiveBoard] = useState<LiveClassroomBoard | null>(null);
  const [liveStateFilter, setLiveStateFilter] = useState<LiveState | 'all'>('all');
  const [autoPoll, setAutoPoll] = useState(true);
  const [claimAttemptId, setClaimAttemptId] = useState<number | null>(null);
  const [includeTopics, setIncludeTopics] = useState(true);
  const [includePending, setIncludePending] = useState(true);

  // Teacher Analytics 2.0: Student-by-Question Matrix & Drill-down
  const [reportTestId, setReportTestId] = useState<number | null>(null);
  const [reportGroupId, setReportGroupId] = useState<number | null>(null);
  const [report, setReport] = useState<ExamReportData | null>(null);
  const [loadedReportKey, setLoadedReportKey] = useState<string | null>(null);
  const [drillStudent, setDrillStudent] = useState<ExamReportMatrixRow | null>(null);
  const activeReportKey = reportTestId ? `${reportTestId}:${reportGroupId ?? ''}` : null;
  const reportLoading = Boolean(activeReportKey && loadedReportKey !== activeReportKey);

  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    RashApi.teacherWorkspace()
      .then((ws) => {
        if (!active) return;
        setData(ws);
        if (ws.assigned_exams.length > 0) {
          setLiveHwId((prev) => prev ?? ws.assigned_exams[0].assignment_id);
          setReportTestId((prev) => prev ?? ws.assigned_exams[0].test_id);
          setReportGroupId((prev) => prev ?? ws.assigned_exams[0].group_id);
        } else if (ws.my_exams.length > 0) {
          setReportTestId((prev) => prev ?? ws.my_exams[0].id);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : t('error'));
      });
    RashApi.certificates()
      .then((r) => {
        if (active) setCerts(r.results);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [t]);

  const fetchLive = useCallback((hwId: number) => {
    RashApi.liveClassroom(hwId)
      .then((board) => setLiveBoard(board))
      .catch(() => {});
  }, []);

  // Efficient Live Classroom polling with toggle
  useEffect(() => {
    if (!liveHwId) return;
    let active = true;
    const poll = () => {
      RashApi.liveClassroom(liveHwId)
        .then((board) => {
          if (active) setLiveBoard(board);
        })
        .catch(() => {});
    };
    poll();
    if (!autoPoll) {
      return () => {
        active = false;
      };
    }
    const timer = window.setInterval(poll, 12000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [liveHwId, autoPoll]);

  // Load Student-by-Question Matrix Analytics
  useEffect(() => {
    if (!reportTestId) return;
    let active = true;
    const key = `${reportTestId}:${reportGroupId ?? ''}`;
    RashApi.examReport(reportTestId, reportGroupId)
      .then((rep) => {
        if (active) {
          setReport(rep);
          setDrillStudent(null);
          setLoadedReportKey(key);
        }
      })
      .catch(() => {
        if (active) {
          setReport(null);
          setLoadedReportKey(key);
        }
      });
    return () => {
      active = false;
    };
  }, [reportTestId, reportGroupId]);

  const queueTelegramSummary = async (assignmentId: number) => {
    setError('');
    setNotice('');
    try {
      const res = await RashApi.queueGroupSummary(assignmentId, includeTopics, includePending);
      setNotice(
        res.queued
          ? t('rash_tg_summary_queued', 'Guruh hisoboti Telegram navbatiga qo‘shildi.')
          : t('rash_tg_summary_already', 'Ushbu topshiriq hisoboti allaqachon navbatda.'),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    }
  };

  const selectedAssignment = data?.assigned_exams.find((a) => a.assignment_id === liveHwId) ?? null;
  const visibleLiveStudents = (liveBoard?.students ?? []).filter(
    (st) => liveStateFilter === 'all' || st.rash_live_state === liveStateFilter,
  );

  return (
    <div className="studio-page" style={{ maxWidth: 1200, margin: '0 auto', padding: '16px' }}>
      <header className="studio-hub__head" style={{ marginBottom: 16 }}>
        <div>
          <p className="muted small">
            <Link to="/teacher/studio">← {t('studio_title', 'Ustoz Studiyasi')}</Link>
          </p>
          <h1 className="studio-h1">{t('rash_workspace_title', 'RASH Ustoz Kabineti & Jonli Sinf')}</h1>
          <p className="muted small">
            {t(
              'rash_workspace_subtitle',
              'RASH imtihonlari, biriktirilgan guruhlar, jonli jarayon, o‘quvchi×savol matritsasi, esse tekshiruvi, sertifikatlar va Telegram hisobotlari.',
            )}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/teacher/rash-builder" className="btn primary sm">
            + {t('rash_builder_open', 'Smart RASH Builder 2.1')}
          </Link>
        </div>
      </header>

      {error && <div className="studio-alert is-bad" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
      {notice && <div className="studio-alert" role="status" style={{ marginBottom: 12 }}>{notice}</div>}
      {!data && !error && <p role="status">{t('loading', 'Yuklanmoqda...')}</p>}

      {data && (
        <div style={{ display: 'grid', gap: 16 }}>
          {/* KPI Summary Strip */}
          <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10 }}>
            {[
              ['rash_kpi_exams', data.counts.my_exams, 'Mening RASH'],
              ['rash_kpi_assigned', data.counts.assigned_exams, 'Biriktirilgan'],
              ['rash_kpi_active', data.counts.active_attempts, 'Faol urinishlar'],
              ['rash_kpi_completed', data.counts.completed_attempts, 'Yakunlangan'],
              ['rash_kpi_online_essays', data.counts.pending_online_essays, 'Kutilayotgan esselar'],
              ['rash_kpi_ext_claims', data.counts.pending_external_claims, 'Tashqi ball so‘rovlari'],
              ['rash_kpi_certs', data.counts.certificates, 'Sertifikatlar'],
            ].map(([key, val, fallback]) => (
              <div key={String(key)} className="card" style={{ padding: 12 }}>
                <div className="muted small">{t(String(key), String(fallback))}</div>
                <strong style={{ fontSize: '1.35rem' }}>{val}</strong>
              </div>
            ))}
          </section>

          {/* My RASH Examinations Table (F-11 fix) */}
          <section className="card" style={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
              <h2>{t('rash_my_exams_title', 'Mening RASH imtihonlarim')}</h2>
              <Link to="/teacher/rash-builder" className="btn sm secondary">
                + {t('rash_new_exam', 'Yangi RASH imtihon')}
              </Link>
            </div>
            {data.my_exams.length === 0 ? (
              <p className="muted small">{t('rash_no_my_exams', 'Hozircha yaratilgan RASH imtihonlari yo‘q.')}</p>
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>{t('title', 'Nomi')}</th>
                      <th>{t('rash_mode', 'Rejim')}</th>
                      <th>{t('rash_revision', 'Versiya')}</th>
                      <th>{t('status', 'Holat')}</th>
                      <th>{t('questions', 'Savollar')}</th>
                      <th>{t('actions', 'Amallar')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.my_exams.map((ex) => (
                      <tr key={ex.id}>
                        <td><strong>{ex.title}</strong></td>
                        <td>{ex.mode || 'rash'}</td>
                        <td>{ex.revision || '—'}</td>
                        <td><span className="pt-status">{ex.status}</span></td>
                        <td>{ex.questions_count}</td>
                        <td style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <Link to={`/teacher/rash-builder/${ex.id}`} className="btn sm secondary">
                            {t('edit', 'Tahrirlash')}
                          </Link>
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => {
                              setReportTestId(ex.id);
                              setReportGroupId(null);
                            }}
                          >
                            {t('rash_view_analytics', 'Tahlil')}
                          </button>
                          <a className="btn sm secondary" href={`/api/v1/teacher/studio/tests/${ex.id}/report/export/?type=xlsx`}>
                            XLSX
                          </a>
                          <a className="btn sm secondary" href={`/api/v1/teacher/studio/tests/${ex.id}/report/export/?type=pdf`}>
                            PDF
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Live Classroom 6-State Monitor */}
          <section className="card" style={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
              <div>
                <h2>{t('rash_live_classroom_title', 'Jonli sinf monitoringi (Live Classroom)')}</h2>
                {selectedAssignment?.due_date && (
                  <p className="muted small">
                    {t('rash_deadline', 'Muddat')}: {new Date(selectedAssignment.due_date).toLocaleString()}
                  </p>
                )}
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                {data.assigned_exams.length > 0 && (
                  <select
                    aria-label={t('rash_select_assignment', 'Topshiriqni tanlang')}
                    value={liveHwId ?? ''}
                    onChange={(e) => {
                      const nextHw = Number(e.target.value);
                      setLiveHwId(nextHw);
                      const found = data.assigned_exams.find((a) => a.assignment_id === nextHw);
                      if (found) {
                        setReportTestId(found.test_id);
                        setReportGroupId(found.group_id);
                      }
                    }}
                  >
                    {data.assigned_exams.map((a) => (
                      <option key={a.assignment_id} value={a.assignment_id}>
                        {a.title} — {a.group_name}
                      </option>
                    ))}
                  </select>
                )}
                <label className="small" style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                  <input type="checkbox" checked={autoPoll} onChange={(e) => setAutoPoll(e.target.checked)} />
                  {t('rash_auto_refresh', 'Avto-yangilash')}
                </label>
                {liveHwId && (
                  <button type="button" className="btn sm secondary" onClick={() => fetchLive(liveHwId)}>
                    ↻ {t('refresh', 'Yangilash')}
                  </button>
                )}
              </div>
            </div>

            {liveBoard ? (
              <>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
                  <button
                    type="button"
                    className={`btn sm ${liveStateFilter === 'all' ? 'primary' : 'secondary'}`}
                    onClick={() => setLiveStateFilter('all')}
                  >
                    {t('all', 'Barchasi')} ({liveBoard.students.length})
                  </button>
                  {LIVE_STATES.map((st) => (
                    <button
                      key={st}
                      type="button"
                      className={`btn sm ${liveStateFilter === st ? 'primary' : 'secondary'}`}
                      onClick={() => setLiveStateFilter(st)}
                    >
                      {t(`rash_live_${st}`, st)}: <strong>{liveBoard.rash_live_counts[st] ?? 0}</strong>
                    </button>
                  ))}
                </div>
                <div className="table-wrap">
                  <table className="data">
                    <thead>
                      <tr>
                        <th>{t('student', 'O‘quvchi')}</th>
                        <th>{t('status', 'Holat')}</th>
                        <th>{t('progress', 'Jarayon')}</th>
                        <th>{t('rash_last_activity', 'Oxirgi faollik')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleLiveStudents.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="muted">{t('rash_live_no_match', 'Tanlangan holat bo‘yicha o‘quvchilar yo‘q.')}</td>
                        </tr>
                      ) : (
                        visibleLiveStudents.map((st) => (
                          <tr key={st.student_id}>
                            <td>{st.student_name || st.name || `#${st.student_id}`}</td>
                            <td>{t(`rash_live_${st.rash_live_state}`, st.rash_live_state)}</td>
                            <td>
                              {st.answered}/{liveBoard.total_questions ?? '—'} ({st.progress_percent}%)
                            </td>
                            <td>{st.last_activity_at ? new Date(st.last_activity_at).toLocaleString() : '—'}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                {/* Configurable Telegram Group Aggregate Summary */}
                <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
                  <label className="small" style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <input type="checkbox" checked={includeTopics} onChange={(e) => setIncludeTopics(e.target.checked)} />
                    {t('rash_tg_include_topics', 'Ko‘p xato qilingan mavzular')}
                  </label>
                  <label className="small" style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <input type="checkbox" checked={includePending} onChange={(e) => setIncludePending(e.target.checked)} />
                    {t('rash_tg_include_pending', 'Kutilayotgan tekshiruvlar soni')}
                  </label>
                  <button type="button" className="btn sm secondary" onClick={() => void queueTelegramSummary(liveBoard.homework_id)}>
                    {t('rash_tg_queue_summary', 'Telegram guruhga umumiy hisobot yuborish')}
                  </button>
                </div>
              </>
            ) : (
              <p className="muted small">{t('rash_live_empty', 'Jonli monitoring uchun avval RASH imtihonini guruhga biriktiring.')}</p>
            )}
          </section>

          {/* Teacher Analytics 2.0: Student-by-Question Matrix & Support List */}
          <section className="card" style={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              <div>
                <h2>{t('rash_analytics_matrix_title', 'Ustoz Analitikasi 2.0 — O‘quvchi × Savol Matritsasi')}</h2>
                <p className="muted small">
                  {t(
                    'rash_analytics_matrix_hint',
                    'Har bir savol holati: ✓ to‘g‘ri · ✗ noto‘g‘ri · ½ qisman (40–44 a/b) · · javobsiz. Tafsilot uchun o‘quvchini bosing.',
                  )}
                </p>
              </div>
              {reportTestId && (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <a className="btn sm secondary" href={`/api/v1/teacher/studio/tests/${reportTestId}/report/export/?type=csv${reportGroupId ? `&group=${reportGroupId}` : ''}`}>
                    CSV
                  </a>
                  <a className="btn sm secondary" href={`/api/v1/teacher/studio/tests/${reportTestId}/report/export/?type=xlsx${reportGroupId ? `&group=${reportGroupId}` : ''}`}>
                    XLSX
                  </a>
                  <a className="btn sm secondary" href={`/api/v1/teacher/studio/tests/${reportTestId}/report/export/?type=pdf${reportGroupId ? `&group=${reportGroupId}` : ''}`}>
                    PDF
                  </a>
                </div>
              )}
            </div>

            {reportLoading && <p className="muted small">{t('loading', 'Yuklanmoqda...')}</p>}
            {!reportLoading && report && (
              <div style={{ display: 'grid', gap: 14 }}>
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }} className="small">
                  {report.title && <span><strong>{report.title}</strong></span>}
                  <span>
                    {t('students', 'O‘quvchilar')}:{' '}
                    <strong>{report.summary?.students_attempted ?? report.completion?.finished ?? report.student_question_matrix?.rows.length ?? 0}</strong>
                  </span>
                  {report.summary?.average_percentage !== undefined && (
                    <span>{t('average', 'O‘rtacha')}: <strong>{report.summary.average_percentage}%</strong></span>
                  )}
                  {report.summary?.median_percentage !== undefined && (
                    <span>{t('median', 'Mediana')}: <strong>{report.summary.median_percentage}%</strong></span>
                  )}
                </div>

                {report.students_needing_support && report.students_needing_support.length > 0 && (
                  <div className="card" style={{ padding: 12, borderLeft: '4px solid var(--amber, #d97706)' }}>
                    <strong className="small">{t('rash_students_need_support', 'Qo‘shimcha yordam talab etadigan o‘quvchilar (<60%)')}</strong>
                    <ul style={{ marginTop: 6, paddingLeft: 18 }}>
                      {report.students_needing_support.map((s) => (
                        <li key={s.attempt_id} className="small">
                          <strong>{s.student || s.student_name || `#${s.student_id}`}</strong> — {s.accuracy ?? s.percentage ?? 0}%
                          {s.weak_topics && s.weak_topics.length > 0 ? ` (${s.weak_topics.join(', ')})` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {report.student_question_matrix && report.student_question_matrix.rows.length > 0 ? (
                  <div className="table-wrap" style={{ overflowX: 'auto' }}>
                    <table className="data" style={{ fontSize: 12 }}>
                      <thead>
                        <tr>
                          <th>{t('student', 'O‘quvchi')}</th>
                          <th>{t('score', 'Ball')}</th>
                          {report.student_question_matrix.columns.map((col) => {
                            const key = typeof col === 'string' ? col : col.number;
                            return (
                              <th key={key} style={{ textAlign: 'center', padding: '4px 6px' }}>{key}</th>
                            );
                          })}
                        </tr>
                      </thead>
                      <tbody>
                        {report.student_question_matrix.rows.map((row) => {
                          const rowName = row.student || row.student_name || `#${row.student_id}`;
                          const rowCorrect = row.correct ?? row.correct_count ?? 0;
                          const rowTotal = row.total ?? row.total_questions ?? 0;
                          return (
                            <tr key={row.attempt_id}>
                              <td>
                                <button
                                  type="button"
                                  className="btn sm ghost"
                                  onClick={() => setDrillStudent(row)}
                                  style={{ padding: '2px 4px', textAlign: 'left' }}
                                >
                                  {rowName}
                                </button>
                              </td>
                              <td><strong>{rowCorrect}/{rowTotal}</strong></td>
                              {report.student_question_matrix!.columns.map((col) => {
                                const key = typeof col === 'string' ? col : col.number;
                                const st = row.cells[key] || 'unanswered';
                                const style = CELL_STYLE[st] || CELL_STYLE.unanswered;
                                return (
                                  <td
                                    key={key}
                                    title={`${rowName} · #${key}: ${st}`}
                                    style={{
                                      textAlign: 'center',
                                      background: style.bg,
                                      color: style.color,
                                      fontWeight: 700,
                                      padding: '4px 6px',
                                    }}
                                  >
                                    {style.symbol}
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="muted small">{t('rash_matrix_empty', 'Hozircha matritsa uchun yakunlangan urinishlar mavjud emas.')}</p>
                )}

                {drillStudent && (
                  <div className="card" style={{ padding: 12 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      <strong>
                        {drillStudent.student || drillStudent.student_name || `#${drillStudent.student_id}`} —{' '}
                        {drillStudent.correct ?? drillStudent.correct_count ?? 0}/{drillStudent.total ?? drillStudent.total_questions ?? 0}{' '}
                        ({drillStudent.accuracy ?? drillStudent.score ?? 0}%)
                      </strong>
                      <button type="button" className="btn sm secondary" onClick={() => setDrillStudent(null)}>
                        × {t('close', 'Yopish')}
                      </button>
                    </div>
                    <p className="small muted" style={{ marginTop: 6 }}>
                      {t('rash_drill_incorrect', 'Xato / qisman savollar')}:{' '}
                      {Object.entries(drillStudent.cells)
                        .filter(([, v]) => v === 'incorrect' || v === 'partial_multipart')
                        .map(([k, v]) => `#${k}${v === 'partial_multipart' ? '(½)' : ''}`)
                        .join(', ') || '—'}
                    </p>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Pending Online Essays & External Score Approvals */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
            <section className="card" style={{ padding: 16 }}>
              <h3>{t('rash_pending_online_essays', 'Tekshirilishi kerak bo‘lgan onlayn esselar')}</h3>
              {data.pending_online_essays.length === 0 ? (
                <p className="muted small">{t('rash_no_pending_essays', 'Kutilayotgan onlayn esselar yo‘q.')}</p>
              ) : (
                <ul className="studio-assigned">
                  {data.pending_online_essays.map((e) => (
                    <li key={e.submission_id}>
                      <div>
                        <strong>{e.student_name}</strong> · {e.test_title} ({e.word_count} {t('essay_words', 'so‘z')})
                      </div>
                      <Link className="btn sm primary" to={e.review_url}>{t('review', 'Tekshirish')}</Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="card" style={{ padding: 16 }}>
              <h3>{t('rash_pending_ext_claims', 'Tashqi esse balli tasdiqlash so‘rovlari')}</h3>
              {data.pending_external_claims.length === 0 ? (
                <p className="muted small">{t('rash_no_pending_claims', 'Kutilayotgan tashqi ball so‘rovlari yo‘q.')}</p>
              ) : (
                <ul className="studio-assigned">
                  {data.pending_external_claims.map((c) => (
                    <li key={c.attempt_id}>
                      <div>
                        <strong>{c.student_name}</strong> · {c.test_title} ({c.claim ?? '—'}/24)
                      </div>
                      <button type="button" className="btn sm primary" onClick={() => setClaimAttemptId(c.attempt_id)}>
                        {t('review', 'Tekshirish')}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {claimAttemptId && <RashEssayReview key={claimAttemptId} attemptId={claimAttemptId} />}
            </section>
          </div>

          {/* Authorized Teacher Certificate Center */}
          <section className="card" style={{ padding: 16 }}>
            <h3>{t('rash_teacher_certs', 'GRANDEC RASH Mock Sertifikatlari')}</h3>
            {certs.length === 0 ? (
              <p className="muted small">{t('rash_certs_empty', 'Hozircha tasdiqlangan GRANDEC mock sertifikatlari mavjud emas.')}</p>
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>{t('student', 'O‘quvchi')}</th>
                      <th>{t('test', 'Imtihon')}</th>
                      <th>{t('score', 'Ball')}</th>
                      <th>{t('status', 'Holat')}</th>
                      <th>{t('actions', 'Amal')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {certs.map((c) => (
                      <tr key={c.id}>
                        <td><code>{c.certificate_number}</code></td>
                        <td>{c.student_name}</td>
                        <td>{c.test_title}</td>
                        <td><strong>{c.score ?? '—'} {c.level}</strong></td>
                        <td>{c.status}</td>
                        <td>
                          <Link className="btn sm secondary" to={c.verify_url}>{t('verify', 'Tekshirish')}</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
