import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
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

export default function RashWorkspace() {
  const { t } = useLang();
  const [data, setData] = useState<RashTeacherWorkspace | null>(null);
  const [certs, setCerts] = useState<RashCertificateRow[]>([]);
  const [liveHwId, setLiveHwId] = useState<number | null>(null);
  const [liveBoard, setLiveBoard] = useState<LiveClassroomBoard | null>(null);
  const [claimAttemptId, setClaimAttemptId] = useState<number | null>(null);
  const [includeTopics, setIncludeTopics] = useState(true);
  const [includePending, setIncludePending] = useState(true);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const loadWorkspace = useCallback(() => {
    RashApi.teacherWorkspace()
      .then((ws) => {
        setData(ws);
        if (ws.assigned_exams.length > 0) {
          setLiveHwId((prev) => prev ?? ws.assigned_exams[0].assignment_id);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : t('error')));
    RashApi.certificates()
      .then((r) => setCerts(r.results))
      .catch(() => {});
  }, [t]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  // Efficient Live Classroom polling
  useEffect(() => {
    if (!liveHwId) return;
    let active = true;
    const poll = () => {
      RashApi.liveClassroom(liveHwId)
        .then((board) => { if (active) setLiveBoard(board); })
        .catch(() => {});
    };
    poll();
    const timer = window.setInterval(poll, 12000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [liveHwId]);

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

  return (
    <div className="studio-page" style={{ maxWidth: 1200, margin: '0 auto', padding: '16px' }}>
      <header className="studio-hub__head" style={{ marginBottom: 16 }}>
        <div>
          <p className="muted small">
            <Link to="/teacher/studio">← {t('studio_title', 'Ustoz Studiyasi')}</Link>
          </p>
          <h1 className="studio-h1">{t('rash_workspace_title', 'RASH Ustoz Kabineti & Jonli Sinf')}</h1>
          <p className="muted small">
            {t('rash_workspace_subtitle', 'RASH imtihonlari, biriktirilgan guruhlar, jonli jarayon, esse va tashqi ball tekshiruvi, sertifikatlar va Telegram hisobotlari.')}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/teacher/rash-builder" className="btn primary sm">
            + {t('rash_builder_open', 'Smart RASH Builder 2.0')}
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

          {/* Live Classroom 6-State Monitor */}
          <section className="card" style={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
              <h2>{t('rash_live_classroom_title', 'Jonli sinf monitoringi (Live Classroom)')}</h2>
              {data.assigned_exams.length > 0 && (
                <select
                  aria-label={t('rash_select_assignment', 'Topshiriqni tanlang')}
                  value={liveHwId ?? ''}
                  onChange={(e) => setLiveHwId(Number(e.target.value))}
                >
                  {data.assigned_exams.map((a) => (
                    <option key={a.assignment_id} value={a.assignment_id}>
                      {a.title} — {a.group_name}
                    </option>
                  ))}
                </select>
              )}
            </div>

            {liveBoard ? (
              <>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
                  {LIVE_STATES.map((st) => (
                    <span key={st} className="pt-status" style={{ padding: '4px 10px' }}>
                      {t(`rash_live_${st}`, st)}: <strong>{liveBoard.rash_live_counts[st] ?? 0}</strong>
                    </span>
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
                      {liveBoard.students.map((st) => (
                        <tr key={st.student_id}>
                          <td>{st.student_name || st.name || `#${st.student_id}`}</td>
                          <td>{t(`rash_live_${st.rash_live_state}`, st.rash_live_state)}</td>
                          <td>
                            {st.answered}/{liveBoard.total_questions ?? '—'} ({st.progress_percent}%)
                          </td>
                          <td>{st.last_activity_at ? new Date(st.last_activity_at).toLocaleString() : '—'}</td>
                        </tr>
                      ))}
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
