import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import {
  Panel,
  type PanelDashboardResponse,
  type PanelGroupItem,
  type PanelTeacherItem,
  type PanelAttendanceItem,
} from '../lib/api';
import { num, str } from '../lib/billingPanelGames';
import {
  CheckIcon,
  CopyIcon,
  CreditCardIcon,
  DownloadIcon,
  FileTextIcon,
  FolderOpenIcon,
  PenLineIcon,
  ScrollTextIcon,
  TargetIcon,
  UsersIcon,
} from '../components/icons';

/**
 * Admin control panel home — deliberately distinct from the student
 * Dashboard: admin hero banner, platform-wide live stats, quick actions
 * for every management area, then inventory tables.
 * Backend: GET /api/v1/panel/dashboard/ → { tests{...}, questions,
 * essay_topics, users{...}, new_users_today, attempts{total,today},
 * essays{total,awaiting_review}, pending_payments, active_subscriptions,
 * role_breakdown[], recent_tests[], recent_topics[] }.
 */
export default function PanelDashboard() {
  const { t } = useLang();
  const [d, setD] = useState<PanelDashboardResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Groups, Teachers, and Attendance Management
  const [groups, setGroups] = useState<PanelGroupItem[]>([]);
  const [teachers, setTeachers] = useState<PanelTeacherItem[]>([]);
  const [attendance, setAttendance] = useState<PanelAttendanceItem[]>([]);
  const [groupsLoading, setGroupsLoading] = useState(true);
  const [groupsLoadErr, setGroupsLoadErr] = useState<string | null>(null);

  // Group Create Modal State
  const [isGroupModalOpen, setIsGroupModalOpen] = useState(false);
  const [groupName, setGroupName] = useState('');
  const [groupSubject, setGroupSubject] = useState<'uzbek' | 'chemistry' | 'biology' | 'law' | 'english'>('uzbek');
  const [groupTeacherId, setGroupTeacherId] = useState<number | ''>('');
  const [groupMonthlyFee, setGroupMonthlyFee] = useState(400000);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [groupSuccessMsg, setGroupSuccessMsg] = useState<string | null>(null);
  const [groupErrorMsg, setGroupErrorMsg] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);

  const loadGroupsAndAttendance = useCallback(() => {
    setGroupsLoading(true);
    setGroupsLoadErr(null);
    Promise.allSettled([
      Panel.groups(),
      Panel.teachers(),
      Panel.attendance(),
    ]).then(([gRes, tRes, aRes]) => {
      if (gRes.status === 'fulfilled') {
        setGroups(gRes.value.results || []);
      } else {
        setGroupsLoadErr(
          gRes.reason instanceof Error
            ? gRes.reason.message
            : 'Guruhlar ro‘yxatini yuklab bo‘lmadi.',
        );
      }
      if (tRes.status === 'fulfilled') {
        const tList = tRes.value.results || [];
        setTeachers(tList);
        if (tList.length > 0) {
          setGroupTeacherId((prev) => (prev ? prev : tList[0].id));
        }
      }
      if (aRes.status === 'fulfilled') setAttendance(aRes.value.results || []);
      setGroupsLoading(false);
    });
  }, []);

  useEffect(() => {
    let active = true;
    Promise.allSettled([Panel.groups(), Panel.teachers(), Panel.attendance()])
      .then(([gRes, tRes, aRes]) => {
        if (!active) return;
        if (gRes.status === 'fulfilled') {
          setGroups(gRes.value.results || []);
        } else {
          setGroupsLoadErr(
            gRes.reason instanceof Error
              ? gRes.reason.message
              : 'Guruhlar ro‘yxatini yuklab bo‘lmadi.',
          );
        }
        if (tRes.status === 'fulfilled') {
          const list = tRes.value.results || [];
          setTeachers(list);
          if (list.length) setGroupTeacherId((prev) => prev || list[0].id);
        }
        if (aRes.status === 'fulfilled') setAttendance(aRes.value.results || []);
        setGroupsLoading(false);
      });
    return () => { active = false; };
  }, []);

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!groupName.trim()) {
      setGroupErrorMsg(t('panel_dash_group_name_required'));
      return;
    }
    if (!groupTeacherId) {
      setGroupErrorMsg(t('panel_dash_group_teacher_required'));
      return;
    }
    setCreatingGroup(true);
    setGroupErrorMsg(null);
    setGroupSuccessMsg(null);
    try {
      const res = await Panel.createGroup({
        name: groupName.trim(),
        subject: groupSubject,
        teacher_id: Number(groupTeacherId),
        monthly_fee: groupMonthlyFee,
      });
      setGroupSuccessMsg(res.message || `${t('panel_dash_group_created')}: #${res.invite_code}`);
      setGroupName('');
      loadGroupsAndAttendance();
    } catch (createErr) {
      setGroupErrorMsg(createErr instanceof Error ? createErr.message : t('error'));
    } finally {
      setCreatingGroup(false);
    }
  };

  const handleCopyCode = (code: string) => {
    void navigator.clipboard?.writeText(code).catch(() => {});
    setCopiedCode(code);
    setTimeout(() => setCopiedCode(null), 2500);
  };

  useEffect(() => {
    Panel.dashboard()
      .then((r) => setD(r))
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : 'Failed.'));
  }, []);

  if (err) return <p className="error" role="alert">{err}</p>;
  if (!d) return <p className="muted" role="status" aria-live="polite">{t('loading')}</p>;

  const tests = d.tests ?? { total: 0, published: 0, draft: 0, archived: 0 };
  const users = d.users ?? { total: 0, active: 0, blocked: 0 };
  const attempts = d.attempts ?? { total: 0, today: 0 };
  const essays = d.essays ?? { total: 0, pending_ai: 0, awaiting_review: 0 };
  const roles = (d.role_breakdown ?? []).filter((r) => r && typeof r.key === 'string');
  const recentTests = (d.recent_tests ?? []).slice(0, 5);
  const recentTopics = (d.recent_topics ?? []).slice(0, 5);

  return (
    <div className="st-panel-page gx-admin-page">
      <header className="st-panel-header">
        <div>
          <h1>{t('panel_dashboard')}</h1>
          <p>{t('panel_admin_hero_sub')}</p>
        </div>
        <div className="gx-page-actions">
          <Link className="btn secondary sm" to="/panel/resources"><FolderOpenIcon size={16} /> {t('rc_title')}</Link>
          <Link className="btn secondary sm" to="/panel/users"><UsersIcon size={16} /> {t('users')}</Link>
          <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to="/panel/tests/new"><FileTextIcon size={16} /> {t('panel_action_new_test')}</Link>
        </div>
      </header>
      <div className="gx-admin-metrics" aria-label={t('panel_platform')}>
        <Link to="/panel/tuition">
          <span className="stat-value">{num(d.pending_payments)}</span>
          <span className="stat-label">{t('panel_payments_pending')}</span>
        </Link>
        <Link to="/teacher/essays">
          <span className="stat-value">{num(essays.awaiting_review)}</span>
          <span className="stat-label">{t('panel_essays_awaiting_review')}</span>
        </Link>
        <div>
          <span className="stat-value">{num(essays.pending_ai)}</span>
          <span className="stat-label">{t('panel_essays_pending_ai')}</span>
        </div>
        <Link to="/panel/users">
          <span className="stat-value">{num(d.new_users_today)}</span>
          <span className="stat-label">{t('panel_new_users')}</span>
        </Link>
        <div>
          <span className="stat-value">{num(attempts.today)}</span>
          <span className="stat-label">{t('panel_attempts_today')}</span>
        </div>
      </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 16 }}>
          <h2 style={{ margin: 0 }}>{t('panel_quick_actions')}</h2>
        </div>
      <div className="gx-operation-links">
        <Link className="card stat admin-action" to="/panel/tests/new">
          <span className="stat-label"><FileTextIcon size={15} className="ico" /> {t('panel_action_new_test')}</span>
          <span className="muted small">{t('panel_action_new_test_hint')}</span>
        </Link>
        <Link className="card stat admin-action" to="/panel/topics">
          <span className="stat-label"><PenLineIcon size={15} className="ico" /> {t('panel_action_new_topic')}</span>
          <span className="muted small">{t('panel_action_new_topic_hint')}</span>
        </Link>
        <Link className="card stat admin-action" to="/panel/feedback">
          <span className="stat-label"><PenLineIcon size={15} className="ico" /> {t('fbi_title')}</span>
          <span className="muted small">{t('fbi_hint')}</span>
        </Link>
        <Link className="card stat admin-action" to="/teacher/essays">
          <span className="stat-label"><ScrollTextIcon size={15} className="ico" /> {t('panel_action_review_essays')}</span>
          <span className="muted small">
            {t('panel_essays_pending')}: {num(essays.awaiting_review)}
          </span>
        </Link>
        <Link className="card stat admin-action" to="/panel/tuition">
          <span className="stat-label"><CreditCardIcon size={15} className="ico" /> {t('tuition_title')}</span>
          <span className="muted small">
            {t('panel_payments_pending')}: {num(d.pending_payments)} · {t('tuition_admin_sub')}
          </span>
        </Link>
        <Link className="card stat admin-action" to="/panel/users">
          <span className="stat-label"><UsersIcon size={15} className="ico" /> {t('panel_action_manage_users')}</span>
          <span className="muted small">
            {t('panel_active')}: {num(users.active)} · {t('panel_blocked')}: {num(users.blocked)}
          </span>
        </Link>
        <Link className="st-card stat admin-action" to="/panel/resources">
          <span className="stat-label"><FolderOpenIcon size={15} className="ico" /> {t('rc_title')}</span>
          <span className="muted small">{t('panel_dash_rc_hint')}</span>
        </Link>
        <button
          type="button"
          className="st-card stat admin-action"
          style={{ cursor: 'pointer', textAlign: 'left', borderColor: 'var(--st-streak-border)' }}
          onClick={() => {
            setIsGroupModalOpen(true);
            setGroupSuccessMsg(null);
            setGroupErrorMsg(null);
          }}
        >
          <span className="stat-label" style={{ color: 'var(--st-streak)', fontWeight: 700 }}>
            <FolderOpenIcon size={15} className="ico" /> + {t('panel_dash_new_group')}
          </span>
          <span className="muted small">{t('panel_dash_new_group_hint')}</span>
        </button>
      </div>

      <h2>{t('panel_platform')}</h2>
      <div className="grid grid-4-xl">
        <div className="card stat admin-stat-gradient-blue">
          <span className="stat-label">{t('tests')}</span>
          <span className="stat-value">{num(tests.total)}</span>
          <span className="muted small">
            {t('status_published')}: {num(tests.published)} · {t('status_draft')}:{' '}
            {num(tests.draft)} · {t('status_archived')}: {num(tests.archived)}
          </span>
          <Link to="/panel/tests">{t('view_all')} →</Link>
        </div>
        <div className="card stat admin-stat-gradient-green">
          <span className="stat-label">{t('questions')}</span>
          <span className="stat-value">{num(d.questions)}</span>
          <span className="muted small">{t('panel_all_questions_hint')}</span>
        </div>
        <div className="card stat admin-stat-gradient-amber">
          <span className="stat-label">{t('essay_topics')}</span>
          <span className="stat-value">{num(d.essay_topics)}</span>
          <span className="muted small">
            {t('panel_essays_total')}: {num(essays.total)}
          </span>
          <Link to="/panel/topics">{t('view_all')} →</Link>
        </div>
        <div className="card stat admin-stat-gradient-purple">
          <span className="stat-label">{t('users')}</span>
          <span className="stat-value">{num(users.total)}</span>
          <span className="muted small">
            {t('panel_active')}: {num(users.active)} · {t('panel_blocked')}: {num(users.blocked)}
          </span>
          <Link to="/panel/users">{t('view_all')} →</Link>
        </div>
        <div className="card stat admin-stat-gradient-green">
          <span className="stat-label"><TargetIcon size={15} className="ico" /> {t('panel_attempts_total')}</span>
          <span className="stat-value">{num(attempts.total)}</span>
          <span className="muted small">
            {t('panel_attempts_today')}: {num(attempts.today)}
          </span>
          <Link to="/analytics">{t('view_all')} →</Link>
        </div>
        <div className="card stat admin-stat-gradient-purple">
          <span className="stat-label"><CreditCardIcon size={15} className="ico" /> {t('panel_subscriptions')}</span>
          <span className="stat-value">{num(d.active_subscriptions)}</span>
          <span className="muted small">
            {t('panel_payments_pending')}: {num(d.pending_payments)}
          </span>
        </div>
      </div>

      <h2>{t('panel_users_by_role')}</h2>
      <div className="grid">
        {roles.map((r) => (
          <div key={r.key} className="card stat">
            <span className="stat-label">{t(`role_${r.key}`) !== `role_${r.key}` ? t(`role_${r.key}`) : r.key}</span>
            <span className="stat-value">{r.count}</span>
          </div>
        ))}
      </div>

      {/* Groups and Attendance Monitoring Section */}
      <section style={{ marginTop: 24, marginBottom: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 16 }}>
          <div>
            <h2 style={{ margin: 0 }}>{t('panel_dash_groups_attendance')}</h2>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              {t('panel_dash_groups_attendance_sub')}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <a
              href="/api/v1/panel/attendance/export/"
              download
              className="btn sm secondary"
            >
              <DownloadIcon size={14} />
              <span>{t('panel_dash_attendance_excel')}</span>
            </a>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              onClick={() => {
                setIsGroupModalOpen(true);
                setGroupSuccessMsg(null);
                setGroupErrorMsg(null);
              }}
            >
              + {t('panel_dash_new_group')}
            </button>
          </div>
        </div>

        {groupsLoading ? (
          <p className="muted">{t('loading')}</p>
        ) : groupsLoadErr ? (
          <Alert tone="danger" title={t('error')}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
              <span>{groupsLoadErr}</span>
              <button type="button" className="btn sm secondary" onClick={loadGroupsAndAttendance}>
                {t('retry')}
              </button>
            </div>
          </Alert>
        ) : groups.length === 0 ? (
          <div className="st-card" style={{ textAlign: 'center', padding: '32px 20px' }}>
            <h3>{t('panel_dash_no_groups')}</h3>
            <p className="muted" style={{ maxWidth: 440, margin: '8px auto 16px' }}>
              {t('panel_dash_no_groups_hint')}
            </p>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              onClick={() => setIsGroupModalOpen(true)}
            >
              + {t('panel_dash_new_group')}
            </button>
          </div>
        ) : (
          <div className="st-card" style={{ padding: 0, overflow: 'hidden' }}>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>{t('panel_dash_col_group')}</th>
                    <th>{t('subject')}</th>
                    <th>{t('panel_dash_col_teacher')}</th>
                    <th>{t('panel_dash_col_invite')}</th>
                    <th>{t('students')}</th>
                    <th>{t('panel_dash_col_attendance')}</th>
                    <th>{t('panel_dash_col_recent_lessons')}</th>
                    <th>{t('panel_dash_col_monthly_fee')}</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((g) => {
                    const att = attendance.find((a) => a.group_id === g.id);
                    const subj = g.subject || 'uzbek';
                    const isEng = subj === 'english';
                    return (
                      <tr key={g.id}>
                        <td>
                          <strong>{g.name}</strong>
                        </td>
                        <td>
                          <span className={`st-pill ${isEng ? 'st-pill--indigo' : 'st-pill--gold'}`}>
                            {t(`subject_${subj}`, subj)}
                          </span>
                        </td>
                        <td>
                          <div>
                            <strong>{g.teacher_name}</strong>
                            {g.teacher_email && (
                              g.teacher_email.startsWith('tg_') || g.teacher_email.includes('@tma') ? (
                                <span className="st-pill st-pill--indigo" style={{ marginTop: 2 }}>
                                  Telegram
                                </span>
                              ) : (
                                <span className="muted small" style={{ display: 'block' }}>{g.teacher_email}</span>
                              )
                            )}
                          </div>
                        </td>
                        <td>
                          <button
                            type="button"
                            className={`st-pill ${copiedCode === g.invite_code ? 'st-pill--emerald' : 'st-pill--amber'}`}
                            style={{ cursor: 'pointer', fontWeight: 800, letterSpacing: '0.5px' }}
                            onClick={() => handleCopyCode(g.invite_code)}
                            title={t('panel_copy_phrase')}
                          >
                            {copiedCode === g.invite_code ? <CheckIcon size={12} /> : <CopyIcon size={12} />}
                            <span>#{g.invite_code}</span>
                          </button>
                        </td>
                        <td>
                          <span className="tabular-nums" style={{ fontWeight: 700 }}>{g.student_count}</span>
                        </td>
                        <td>
                          {att ? (
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <div style={{ width: 60, height: 6, background: 'var(--st-bg-elevated)', border: '1px solid var(--st-border-subtle)', borderRadius: 3, overflow: 'hidden' }}>
                                <div
                                  style={{
                                    width: `${Math.min(100, Math.max(0, att.attendance_rate))}%`,
                                    height: '100%',
                                    background: att.attendance_rate >= 80 ? 'var(--st-emerald)' : att.attendance_rate >= 60 ? 'var(--st-streak)' : 'var(--st-danger)',
                                    borderRadius: 3,
                                  }}
                                />
                              </div>
                              <span className="tabular-nums" style={{ fontWeight: 800, fontSize: '0.85rem' }}>{att.attendance_rate}%</span>
                            </div>
                          ) : (
                            <span className="muted small">—</span>
                          )}
                        </td>
                        <td>
                          {att && att.recent_sessions && att.recent_sessions.length > 0 ? (
                            <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                              {att.recent_sessions.map((s) => (
                                <span key={s.id} className="st-pill" title={`${s.lesson_date}: +${s.present} / -${s.absent}`}>
                                  {s.lesson_date.slice(0, 5)}: +{s.present} / -{s.absent}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <span className="muted small">—</span>
                          )}
                        </td>
                        <td>
                          <span style={{ fontWeight: 700, color: 'var(--st-text-primary)' }}>
                            {Number(g.monthly_fee || 400000).toLocaleString()} UZS
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* Create Group Modal (3-part fixed header / scrollable body / sticky footer) */}
      <Modal
        open={isGroupModalOpen}
        onClose={() => {
          if (!creatingGroup) setIsGroupModalOpen(false);
        }}
        title={t('panel_dash_new_group')}
        subtitle={t('panel_dash_new_group_hint')}
        maxWidth={540}
        footer={
          <>
            <button
              type="button"
              className="btn secondary"
              onClick={() => setIsGroupModalOpen(false)}
              disabled={creatingGroup}
            >
              {t('pt_cancel')}
            </button>
            <button
              type="submit"
              form="panel-create-group"
              className="btn primary"
              disabled={creatingGroup || !groupName.trim() || !groupTeacherId}
            >
              {creatingGroup ? t('pt_processing') : t('panel_dash_create_group_btn')}
            </button>
          </>
        }
      >
        {groupSuccessMsg && (
          <div style={{ marginBottom: 14 }}>
            <Alert tone="success" onClose={() => setGroupSuccessMsg(null)}>
              {groupSuccessMsg}
            </Alert>
          </div>
        )}

        {groupErrorMsg && (
          <div style={{ marginBottom: 14 }}>
            <Alert tone="danger" onClose={() => setGroupErrorMsg(null)}>
              {groupErrorMsg}
            </Alert>
          </div>
        )}

        <form id="panel-create-group" className="pu-form" onSubmit={handleCreateGroup}>
          <label htmlFor="panel-group-name">
            <span>{t('panel_dash_col_group')} *</span>
            <input
              id="panel-group-name"
              type="text"
              required
              placeholder={t('panel_dash_group_name_placeholder')}
              value={groupName}
              onChange={(e) => setGroupName(e.target.value)}
            />
          </label>

          <label htmlFor="panel-group-subject">
            <span>{t('subject')} *</span>
            <select
              id="panel-group-subject"
              value={groupSubject}
              onChange={(e) => setGroupSubject(e.target.value as typeof groupSubject)}
            >
              {(['uzbek', 'chemistry', 'biology', 'law', 'english'] as const).map((subj) => (
                <option key={subj} value={subj}>
                  {t(`subject_${subj}`, subj)}
                </option>
              ))}
            </select>
          </label>

          <label htmlFor="panel-group-teacher">
            <span>{t('panel_dash_col_teacher')} *</span>
            <select
              id="panel-group-teacher"
              required
              value={groupTeacherId}
              onChange={(e) => setGroupTeacherId(e.target.value ? Number(e.target.value) : '')}
            >
              <option value="">{t('tm_choose_owner')}</option>
              {teachers.map((teacherItem) => (
                <option key={teacherItem.id} value={teacherItem.id}>
                  {teacherItem.full_name} ({teacherItem.email}) — {teacherItem.role}
                </option>
              ))}
            </select>
          </label>

          <label htmlFor="panel-group-fee">
            <span>{t('panel_dash_col_monthly_fee')} (UZS)</span>
            <input
              id="panel-group-fee"
              type="number"
              min="0"
              step="10000"
              placeholder="400000"
              value={groupMonthlyFee}
              onChange={(e) => setGroupMonthlyFee(Number(e.target.value))}
            />
          </label>
        </form>
      </Modal>

      <h2>{t('panel_recent_tests')}</h2>
      {recentTests.length === 0 ? (
        <p className="muted">{t('no_tests_yet')}</p>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('th_test_name')}</th>
                <th>{t('th_course')}</th>
                <th>{t('th_questions')}</th>
                <th>{t('status')}</th>
              </tr>
            </thead>
            <tbody>
              {recentTests.map((x) => (
                <tr key={str(x.id)}>
                  <td>
                    <Link to={`/panel/tests/${str(x.id)}/questions`}>{str(x.title)}</Link>
                  </td>
                  <td>{str(x.course_title)}</td>
                  <td>{str(x.q_count ?? '', '—')}</td>
                  <td>
                    <span className="badge">{str(x.status)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>{t('panel_recent_topics')}</h2>
      {recentTopics.length === 0 ? (
        <div className="card">
          <p>
            <strong>{t('panel_no_topics')}</strong>
          </p>
          <p className="muted small">{t('panel_no_topics_hint')}</p>
          <Link className="btn primary sm" to="/panel/topics">
            {t('panel_new_topic')}
          </Link>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('th_topic')}</th>
                <th>{t('panel_category')}</th>
                <th>{t('words')}</th>
              </tr>
            </thead>
            <tbody>
              {recentTopics.map((x) => (
                <tr key={str(x.id)}>
                  <td>{str(x.title)}</td>
                  <td>
                    <span className="badge">{str(x.category)}</span>
                  </td>
                  <td className="muted small">
                    {str(x.word_limit_min)}-{str(x.word_limit_max)} {t('words')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
