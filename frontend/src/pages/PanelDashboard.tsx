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
  BarChart3,
  Check as CheckIcon,
  Copy as CopyIcon,
  CreditCard,
  Download as DownloadIcon,
  FilePlus2,
  FileText as FileTextIcon,
  FlaskConical,
  FolderKanban as FolderOpenIcon,
  FolderOpen,
  MessageSquare,
  PenLine as PenLineIcon,
  ReceiptText,
  ScrollText as ScrollTextIcon,
  Settings,
  Target as TargetIcon,
  Users as UsersIcon,
} from 'lucide-react';
import { isFeatureEnabled } from '../lib/featureFlags';

const SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law', 'english'] as const;
const EXAM_TARGET_KEYS = ['national_certificate', 'attestation', 'ielts', 'multilevel', 'undecided'] as const;

const SUBJECT_ACCENT: Record<string, string> = {
  uzbek: 'linear-gradient(135deg, #0ea5e9, #2563eb)',
  chemistry: 'linear-gradient(135deg, #10b981, #059669)',
  biology: 'linear-gradient(135deg, #14b8a6, #0d9488)',
  law: 'linear-gradient(135deg, #8b5cf6, #6d28d9)',
  english: 'linear-gradient(135deg, #6366f1, #4338ca)',
};

/**
 * Admin Command Center — the landing page of the unified /panel/* shell.
 * Backend: GET /api/v1/panel/dashboard/ → KPI totals, role breakdown,
 * per-subject slice (5 equal subjects), recent tests & essay topics.
 * Groups, teachers and attendance come from /api/v1/panel/{groups,teachers,attendance}/.
 */
export default function PanelDashboard() {
  const { t } = useLang();
  const [d, setD] = useState<PanelDashboardResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Groups, Teachers, and Attendance quick management
  const [groups, setGroups] = useState<PanelGroupItem[]>([]);
  const [teachers, setTeachers] = useState<PanelTeacherItem[]>([]);
  const [attendance, setAttendance] = useState<PanelAttendanceItem[]>([]);
  const [groupsLoading, setGroupsLoading] = useState(true);
  const [groupsLoadErr, setGroupsLoadErr] = useState<string | null>(null);

  // Create-group modal state
  const [isGroupModalOpen, setIsGroupModalOpen] = useState(false);
  const [groupName, setGroupName] = useState('');
  const [groupSubject, setGroupSubject] = useState<'uzbek' | 'chemistry' | 'biology' | 'law' | 'english'>('uzbek');
  const [groupTeacherId, setGroupTeacherId] = useState<number | ''>('');
  const [groupMonthlyFee, setGroupMonthlyFee] = useState(400000);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [groupSuccessMsg, setGroupSuccessMsg] = useState<string | null>(null);
  const [groupErrorMsg, setGroupErrorMsg] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);

  const applyGroupsPayload = useCallback(
    ([gRes, tRes, aRes]: [
      PromiseSettledResult<Awaited<ReturnType<typeof Panel.groups>>>,
      PromiseSettledResult<Awaited<ReturnType<typeof Panel.teachers>>>,
      PromiseSettledResult<Awaited<ReturnType<typeof Panel.attendance>>>,
    ]) => {
      if (gRes.status === 'fulfilled') {
        setGroups(gRes.value.results || []);
        setGroupsLoadErr(null);
      } else {
        setGroupsLoadErr(
          gRes.reason instanceof Error ? gRes.reason.message : 'Guruhlar ro‘yxatini yuklab bo‘lmadi.',
        );
      }
      if (tRes.status === 'fulfilled') {
        const list = tRes.value.results || [];
        setTeachers(list);
        if (list.length) setGroupTeacherId((prev) => prev || list[0].id);
      }
      if (aRes.status === 'fulfilled') setAttendance(aRes.value.results || []);
      setGroupsLoading(false);
    },
    [],
  );

  const loadGroupsAndAttendance = useCallback(() => {
    setGroupsLoading(true);
    setGroupsLoadErr(null);
    Promise.allSettled([Panel.groups(), Panel.teachers(), Panel.attendance()]).then(applyGroupsPayload);
  }, [applyGroupsPayload]);

  useEffect(() => {
    let active = true;
    Promise.allSettled([Panel.groups(), Panel.teachers(), Panel.attendance()]).then((res) => {
      if (active) applyGroupsPayload(res);
    });
    return () => {
      active = false;
    };
  }, [applyGroupsPayload]);

  useEffect(() => {
    let active = true;
    Panel.dashboard()
      .then((r) => {
        if (active) setD(r);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : 'Failed.');
      });
    return () => {
      active = false;
    };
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

  const openGroupModal = () => {
    setGroupSuccessMsg(null);
    setGroupErrorMsg(null);
    setIsGroupModalOpen(true);
  };

  if (err) {
    return (
      <Alert tone="danger" title={t('error')}>
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <span>{err}</span>
          <button type="button" className="btn sm secondary" onClick={() => window.location.reload()}>
            {t('retry')}
          </button>
        </div>
      </Alert>
    );
  }
  if (!d) {
    return (
      <div className="pc-center" aria-busy="true" aria-label={t('loading')}>
        <div className="pc-kpis">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="pc-kpi" style={{ minHeight: 112 }}>
              <span className="pc-kpi__label">{t('loading')}</span>
            </div>
          ))}
        </div>
        <p className="muted" role="status" aria-live="polite">{t('loading')}</p>
      </div>
    );
  }

  const tests = d.tests ?? { total: 0, published: 0, draft: 0, archived: 0 };
  const users = d.users ?? { total: 0, active: 0, blocked: 0 };
  const attempts = d.attempts ?? { total: 0, today: 0 };
  const essays = d.essays ?? { total: 0, pending_ai: 0, awaiting_review: 0 };
  const roles = (d.role_breakdown ?? []).filter((r) => r && typeof r.key === 'string');
  const recentTests = (d.recent_tests ?? []).slice(0, 5);
  const recentTopics = (d.recent_topics ?? []).slice(0, 5);
  const breakdown = d.subject_breakdown ?? [];

  const ns = (v: unknown) => String(num(v));

  const kpis = [
    {
      key: 'users',
      to: '/panel/users',
      label: t('panel_kpi_users', 'Foydalanuvchilar'),
      value: num(users.total),
      sub: t('panel_kpi_users_sub', '{active} faol · {new} bugun yangi')
        .replace('{active}', ns(users.active))
        .replace('{new}', ns(d.new_users_today)),
      Icon: UsersIcon,
    },
    {
      key: 'attempts',
      to: '/panel/results',
      label: t('panel_kpi_attempts', 'Test urinishlari'),
      value: num(attempts.total),
      sub: `${t('panel_attempts_today')}: ${num(attempts.today)} · ${t('panel_kpi_tests_sub', '{published}/{total} nashr etilgan')
        .replace('{published}', ns(tests.published))
        .replace('{total}', ns(tests.total))}`,
      Icon: TargetIcon,
    },
    {
      key: 'payments',
      to: '/panel/tuition',
      label: t('panel_kpi_payments', "Kutilayotgan to'lovlar"),
      value: num(d.pending_payments),
      sub: t('panel_kpi_payments_sub', '{subs} faol obuna').replace('{subs}', ns(d.active_subscriptions)),
      Icon: ReceiptText,
    },
    {
      key: 'reviews',
      to: '/panel/topics',
      label: t('panel_kpi_reviews', 'Tekshiruv kutilmoqda'),
      value: num(essays.awaiting_review),
      sub: t('panel_kpi_reviews_sub', '{ai} AI baholayapti · {essays} esse')
        .replace('{ai}', ns(essays.pending_ai))
        .replace('{essays}', ns(essays.total)),
      Icon: ScrollTextIcon,
    },
  ];

  const showEnterprise = isFeatureEnabled('enterpriseOrg');
  const quickActions = [
    { to: '/panel/tests/new', label: t('panel_action_new_test'), Icon: FilePlus2 },
    { to: '/panel/tests', label: t('panel_nav_tests', 'Barcha testlar'), Icon: FileTextIcon },
    { to: '/panel/topics', label: t('panel_nav_essays_rubrics', 'Esse va rubrikalar'), Icon: PenLineIcon },
    { to: '/panel/billing', label: t('panel_nav_billing', "Obuna va to'lovlar"), Icon: CreditCard },
    { to: '/panel/settings', label: t('panel_nav_ai_system', 'AI va tizim'), Icon: Settings },
    { to: '/panel/rash-admin', label: t('panel_nav_rash_admin', 'RASH Admin'), Icon: FlaskConical },
    ...(showEnterprise
      ? [
          { to: '/panel/resources', label: t('rc_title'), Icon: FolderOpen },
          { to: '/panel/branches', label: t('branches'), Icon: FolderOpenIcon },
          { to: '/panel/tuition', label: t('tuition_title'), Icon: CreditCard },
        ]
      : []),
    { to: '/panel/feedback', label: t('fbi_title'), Icon: MessageSquare },
  ];

  return (
    <div className="pc-center">
      {/* Page intro + primary actions */}
      <header className="st-panel-header" style={{ marginBottom: 0 }}>
        <div>
          <h1>{t('panel_cmd_title', 'Command Center')}</h1>
          <p>{t('panel_cmd_subtitle', 'Platforma boshqaruvi: KPI, 5 fan kesimi, guruhlar va kontent bir joyda.')}</p>
        </div>
        <div className="gx-page-actions">
          <Link className="btn secondary sm" to="/panel/users">
            <UsersIcon size={16} /> {t('users')}
          </Link>
          <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to="/panel/tests/new">
            <FilePlus2 size={16} /> {t('panel_action_new_test')}
          </Link>
        </div>
      </header>

      {/* 1) Four live KPI cards */}
      <section className="pc-kpis" aria-label={t('panel_platform')}>
        {kpis.map(({ key, to, label, value, sub, Icon }) => (
          <Link key={key} to={to} className="pc-kpi">
            <div className="pc-kpi__top">
              <span className="pc-kpi__label">{label}</span>
              <span className="pc-kpi__icon" aria-hidden="true"><Icon size={17} /></span>
            </div>
            <span className="pc-kpi__value">{value}</span>
            <span className="pc-kpi__sub">{sub}</span>
          </Link>
        ))}
      </section>

      {/* 2) Five equal subjects: learners, exam targets, groups, tests, attempts */}
      <section className="pc-card" aria-labelledby="pc-subjects-title">
        <div className="pc-card__head">
          <div>
            <h2 id="pc-subjects-title">{t('panel_subject_slice', '5 fan kesimi')}</h2>
            <p>{t('panel_subject_slice_sub', "O'quvchilar, maqsadlar, guruhlar va testlar fanlar bo'yicha teng ko'rsatiladi.")}</p>
          </div>
          <Link className="btn secondary sm" to="/panel/groups">
            <FolderOpenIcon size={15} /> {t('groups')}
          </Link>
        </div>
        {breakdown.length === 0 ? (
          <p className="muted small">{t('panel_subject_slice_empty', "Hozircha fan kesimida ma'lumot yo'q.")}</p>
        ) : (
          <div className="pc-subject-grid">
            {breakdown.map((row) => {
              const subj = row.subject;
              const targets = row.exam_targets.filter((x) => x.count > 0);
              return (
                <article key={subj} className="pc-subject">
                  <div className="pc-subject__head">
                    <span className="pc-subject__name">
                      <span
                        aria-hidden="true"
                        style={{
                          display: 'inline-block',
                          width: 8,
                          height: 8,
                          borderRadius: 99,
                          marginRight: 6,
                          background: SUBJECT_ACCENT[subj] || SUBJECT_ACCENT.uzbek,
                        }}
                      />
                      {t(`subject_${subj}`, subj)}
                    </span>
                  </div>
                  <div className="pc-subject__students">
                    {num(row.students)}
                    <small>{t('panel_slice_students', "o'quvchi")}</small>
                  </div>
                  <div className="pc-subject__stats">
                    <div className="pc-subject__stat">
                      <b>{num(row.groups)}</b>
                      <span>{t('panel_slice_groups', 'Guruh')}</span>
                    </div>
                    <div className="pc-subject__stat">
                      <b>{num(row.published_tests)}/{num(row.tests)}</b>
                      <span>{t('panel_slice_tests', 'Test')}</span>
                    </div>
                    <div className="pc-subject__stat">
                      <b>{num(row.attempts)}</b>
                      <span>{t('panel_slice_attempts', 'Urinish')}</span>
                    </div>
                  </div>
                  {targets.length > 0 ? (
                    <ul className="pc-subject__targets" aria-label={t('panel_slice_targets', 'Imtihon maqsadlari')}>
                      {EXAM_TARGET_KEYS.map((tk) => {
                        const found = row.exam_targets.find((x) => x.key === tk);
                        if (!found || found.count <= 0) return null;
                        return (
                          <li key={tk}>
                            {t(`exam_target_${tk}`, tk)}: {num(found.count)}
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p className="muted small" style={{ margin: 0 }}>{t('panel_slice_targets_empty', 'Maqsad tanlanmagan')}</p>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      <div className="pc-two-col">
        {/* 3) Groups / teachers / attendance quick management */}
        <section className="pc-card" aria-labelledby="pc-groups-title">
          <div className="pc-card__head">
            <div>
              <h2 id="pc-groups-title">{t('panel_dash_groups_attendance')}</h2>
              <p>{t('panel_dash_groups_attendance_sub')}</p>
            </div>
            <div className="flex gap-2 flex-wrap">
              {groups.length > 0 && (
                <a href="/api/v1/panel/attendance/export/" download className="btn sm secondary">
                  <DownloadIcon size={14} />
                  <span>{t('panel_dash_attendance_excel')}</span>
                </a>
              )}
              <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={openGroupModal}>
                + {t('panel_dash_new_group')}
              </button>
            </div>
          </div>

          {groupsLoading ? (
            <p className="muted">{t('loading')}</p>
          ) : groupsLoadErr ? (
            <Alert tone="danger" title={t('error')}>
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <span>{groupsLoadErr}</span>
                <button type="button" className="btn sm secondary" onClick={loadGroupsAndAttendance}>
                  {t('retry')}
                </button>
              </div>
            </Alert>
          ) : groups.length === 0 ? (
            <div className="text-center py-6">
              <h3 style={{ marginTop: 0 }}>{t('panel_dash_no_groups')}</h3>
              <p className="muted" style={{ maxWidth: 440, margin: '8px auto 0' }}>
                {t('panel_dash_no_groups_hint')}
              </p>
            </div>
          ) : (
            <div className="table-wrap" style={{ overflowX: 'auto' }}>
              <table className="data">
                <thead>
                  <tr>
                    <th>{t('panel_dash_col_group')}</th>
                    <th>{t('subject')}</th>
                    <th>{t('panel_dash_col_teacher')}</th>
                    <th>{t('panel_dash_col_invite')}</th>
                    <th>{t('students')}</th>
                    <th>{t('panel_dash_col_attendance')}</th>
                    <th>{t('panel_dash_col_monthly_fee')}</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((g) => {
                    const att = attendance.find((a) => a.group_id === g.id);
                    const subj = g.subject || 'uzbek';
                    return (
                      <tr key={g.id}>
                        <td>
                          <Link to={`/panel/groups/manage/${g.id}`}><strong>{g.name}</strong></Link>
                        </td>
                        <td>
                          <span className={`st-pill ${subj === 'english' ? 'st-pill--indigo' : 'st-pill--gold'}`}>
                            {t(`subject_${subj}`, subj)}
                          </span>
                        </td>
                        <td>
                          <strong>{g.teacher_name}</strong>
                          {g.teacher_email && !(g.teacher_email.startsWith('tg_') || g.teacher_email.includes('@tma')) && (
                            <span className="muted small" style={{ display: 'block' }}>{g.teacher_email}</span>
                          )}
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
                            <div className="flex items-center gap-2">
                              <div style={{ width: 56, height: 6, background: 'var(--st-bg-elevated, var(--bg-elevated))', border: '1px solid var(--border-subtle, var(--border))', borderRadius: 3, overflow: 'hidden' }}>
                                <div
                                  style={{
                                    width: `${Math.min(100, Math.max(0, att.attendance_rate))}%`,
                                    height: '100%',
                                    background: att.attendance_rate >= 80 ? 'var(--st-emerald, #10b981)' : att.attendance_rate >= 60 ? 'var(--st-streak, #f59e0b)' : 'var(--st-danger, #ef4444)',
                                  }}
                                />
                              </div>
                              <span className="tabular-nums" style={{ fontWeight: 800, fontSize: '0.82rem' }}>{att.attendance_rate}%</span>
                            </div>
                          ) : (
                            <span className="muted small">—</span>
                          )}
                        </td>
                        <td>
                          <span style={{ fontWeight: 700 }}>
                            {String(Math.round(Number(g.monthly_fee || 400000))).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')} UZS
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* 4) Quick actions + role breakdown */}
        <div className="flex flex-col gap-5">
          <section className="pc-card" aria-labelledby="pc-quick-title">
            <div className="pc-card__head">
              <h2 id="pc-quick-title">{t('panel_dash_quick_manage', 'Tezkor boshqaruv')}</h2>
            </div>
            <div className="pc-quick-grid">
              {quickActions.map(({ to, label, Icon }) => (
                <Link key={to} to={to} className="pc-quick">
                  <Icon size={15} aria-hidden="true" />
                  <span>{label}</span>
                </Link>
              ))}
            </div>
          </section>

          <section className="pc-card" aria-labelledby="pc-role-title">
            <div className="pc-card__head">
              <h2 id="pc-role-title">{t('panel_users_by_role')}</h2>
            </div>
            <div className="pc-role-chips">
              {roles.length === 0 ? (
                <span className="muted small">—</span>
              ) : (
                <>
                  {roles.map((r) => (
                    <span key={r.key} className="pc-role-chip">
                      {t(`role_${r.key}`, r.key) !== `role_${r.key}` ? t(`role_${r.key}`, r.key) : r.key}
                      <b>{r.count}</b>
                    </span>
                  ))}
                  <span className="pc-role-chip" style={{ opacity: 0.85 }}>
                    Bloklangan <b>{num(users.blocked)}</b>
                  </span>
                </>
              )}
            </div>
            <p className="muted small" style={{ margin: '8px 0 0' }}>
              Faol: <strong>{num(users.active)}</strong> · Bloklangan: <strong>{num(users.blocked)}</strong> · Jami: <strong>{num(users.total)}</strong>
            </p>
            <dl className="grid grid-cols-2 gap-2 mt-4 mb-0" style={{ fontSize: '0.8rem' }}>
              <div className="rounded-lg border px-3 py-2" style={{ borderColor: 'var(--border-subtle, var(--border))' }}>
                <dt className="muted small">{t('panel_platform')} · {t('tests')}</dt>
                <dd className="m-0 font-extrabold tabular-nums">
                  {num(tests.total)} <span className="muted small">({t('status_published')}: {num(tests.published)} · {t('status_draft')}: {num(tests.draft)})</span>
                </dd>
              </div>
              <div className="rounded-lg border px-3 py-2" style={{ borderColor: 'var(--border-subtle, var(--border))' }}>
                <dt className="muted small">{t('questions')} · {t('essay_topics')}</dt>
                <dd className="m-0 font-extrabold tabular-nums">
                  {num(d.questions)} <span className="muted small">· {num(d.essay_topics)}</span>
                </dd>
              </div>
            </dl>
          </section>
        </div>
      </div>

      {/* 5) Recent content quick management */}
      <section className="pc-card" aria-labelledby="pc-recent-title">
        <div className="pc-card__head">
          <div>
            <h2 id="pc-recent-title">{t('panel_dash_recent_content', 'So‘nggi kontent')}</h2>
            <p>{t('panel_dash_recent_content_sub', "Oxirgi qo'shilgan testlar va esse mavzulari — tezkor tahrirga o'tish.")}</p>
          </div>
          <div className="flex gap-2 flex-wrap">
            <Link className="btn secondary sm" to="/panel/tests"><FileTextIcon size={15} /> {t('panel_nav_tests', 'Testlar')}</Link>
            <Link className="btn secondary sm" to="/panel/topics"><PenLineIcon size={15} /> {t('essay_topics')}</Link>
          </div>
        </div>

        <div className="grid gap-5" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
          <div>
            <h3 className="text-sm font-extrabold mb-2 flex items-center gap-2">
              <FileTextIcon size={15} /> {t('panel_recent_tests')}
            </h3>
            {recentTests.length === 0 ? (
              <p className="muted small">{t('no_tests_yet')}</p>
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>{t('th_test_name')}</th>
                      <th>{t('subject')}</th>
                      <th>{t('th_questions')}</th>
                      <th>{t('status')}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {recentTests.map((x) => {
                      const id = str(x.id);
                      const subj = str(x.subject, 'uzbek');
                      return (
                        <tr key={id}>
                          <td>
                            <Link to={`/panel/tests/${id}/questions`}><strong>{str(x.title)}</strong></Link>
                            <span className="muted small" style={{ display: 'block' }}>{str(x.course_title)}</span>
                          </td>
                          <td><span className="badge">{t(`subject_${subj}`, subj)}</span></td>
                          <td className="tabular-nums">{str(x.q_count ?? '', '—')}</td>
                          <td>
                            <span className="badge">
                              {str(x.status) === 'draft'
                                ? 'Qoralama'
                                : str(x.status) === 'review'
                                  ? 'Tekshiruvda'
                                  : str(x.status) === 'published'
                                    ? 'Nashr qilingan'
                                    : str(x.status) === 'archived'
                                      ? 'Arxivlangan'
                                      : str(x.status)}
                            </span>
                          </td>
                          <td>
                            <div className="flex gap-1 flex-wrap">
                              <Link className="btn sm ghost" to={`/panel/tests/${id}/edit`}>{t('edit', 'Tahrirlash')}</Link>
                              <Link className="btn sm ghost" to={`/panel/tests/${id}/attempts`} aria-label={t('panel_nav_results', 'Natijalar')}><BarChart3 size={13} /></Link>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div>
            <h3 className="text-sm font-extrabold mb-2 flex items-center gap-2">
              <PenLineIcon size={15} /> {t('panel_recent_topics')}
            </h3>
            {recentTopics.length === 0 ? (
              <div className="card">
                <p><strong>{t('panel_no_topics')}</strong></p>
                <p className="muted small">{t('panel_no_topics_hint')}</p>
                <Link className="btn primary sm" to="/panel/topics">{t('panel_new_topic')}</Link>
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
                        <td><Link to="/panel/topics"><strong>{str(x.title)}</strong></Link></td>
                        <td><span className="badge">{str(x.category)}</span></td>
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
        </div>
      </section>

      {/* Create Group Modal (fixed header / scrollable body / sticky footer) */}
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
            <button type="button" className="btn secondary" onClick={() => setIsGroupModalOpen(false)} disabled={creatingGroup}>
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
            <Alert tone="success" onClose={() => setGroupSuccessMsg(null)}>{groupSuccessMsg}</Alert>
          </div>
        )}
        {groupErrorMsg && (
          <div style={{ marginBottom: 14 }}>
            <Alert tone="danger" onClose={() => setGroupErrorMsg(null)}>{groupErrorMsg}</Alert>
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
              {SUBJECTS.map((subj) => (
                <option key={subj} value={subj}>{t(`subject_${subj}`, subj)}</option>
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
    </div>
  );
}
