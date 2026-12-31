import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import TelegramRoster from '../components/TelegramRoster';
import TelegramConnectionCheck from '../components/TelegramConnectionCheck';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { Alert, Dropdown, Modal } from '../components/ui';
import ImpactPreviewDeleteModal from '../components/panel/ImpactPreviewDeleteModal';
import { useLang } from '../i18n/LangContext';
import { School, WhiteLabelApi, ClassroomApi, api, isPlatformAdmin, Panel } from '../lib/api';
import { formatDateDMY, formatDateTimeDMY } from '../lib/dateFormat';
import { formatDisplayEmail, isSyntheticTelegramEmail } from '../lib/displayIdentity';
import { buildGroupInviteUrl, buildTelegramShareUrl } from '../lib/shareHelpers';
import ClassroomShareCard from '../components/ClassroomShareCard';
import { useAuth } from '../auth/authState';
import { makeRequestId } from '../lib/httpClient';
import { FolderOpenIcon, SettingsIcon, UsersIcon, XIcon } from '../components/icons';
import { Bell, Check, Copy, Eye, Send, ShieldCheck } from 'lucide-react';
import HomeworkLiveBoard from '../components/HomeworkLiveBoard';
import GroupQuickActionsBar from '../components/GroupQuickActionsBar';
import GroupRaschPanel from '../components/teacher/GroupRaschPanel';
import AssignDialog from '../components/studio/AssignDialog';
import { StudioApi, type RashLibraryEntry, type StudioListItem } from '../lib/studio';
import { RashApi } from '../lib/rash';
import { formatTelegramDeepLinks } from '../lib/assignmentHub';
import type {
  GroupMember,
  GroupMembershipHistoryItem,
  GroupStudentResults,
  SchoolGroup,
} from '../lib/school';
import {
  HomeworkAPI,
  broadcastGroupVedomost,
  errMessage,
  getGroupMembershipHistory,
  getGroupStudentResults,
} from '../lib/school';

export default function Groups() {
  const { managedGroupId } = useParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const overview = pathname.startsWith('/panel/') ? '/panel/groups' : '/groups';
  const [subModal, setSubModal] = useState<{ groupId: number; student: GroupMember } | null>(null);
  const [subPlan, setSubPlan] = useState<'start' | 'pro' | 'premium'>('pro');
  const [subDays, setSubDays] = useState<number>(30);
  const [subBusy, setSubBusy] = useState(false);

  const { t } = useLang();
  const { user } = useAuth();
  const [transferGroup, setTransferGroup] = useState<SchoolGroup | null>(null);
  const [groups, setGroups] = useState<SchoolGroup[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [showCreateForm, setShowCreateForm] = useState(false);

  // White-Label B2B Branding Modal State
  const [brandingOpen, setBrandingOpen] = useState(false);
  const [centerName, setCenterName] = useState('');
  const [headerTitle, setHeaderTitle] = useState('');
  const [brandColor, setBrandColor] = useState('#1e3a8a');
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [stampFile, setStampFile] = useState<File | null>(null);
  const [currentLogoUrl, setCurrentLogoUrl] = useState<string | null>(null);
  const [currentStampUrl, setCurrentStampUrl] = useState<string | null>(null);
  const [savingBranding, setSavingBranding] = useState(false);

  // Inline edit state (PATCH /api/v1/school/groups/<id>/).
  const [editing, setEditing] = useState<number | null>(null);
  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');

  // Detail / members / history / analytics / attendance state.
  const [groupQuery, setGroupQuery] = useState('');
  const [groupStatus, setGroupStatus] = useState('');
  const [groupSubject, setGroupSubject] = useState('');
  const [groupTabs, setGroupTabs] = useState<Record<number, 'rasch' | 'members' | 'history' | 'analytics' | 'attendance' | 'telegram' | 'tests' | 'lessons' | 'assignments' | 'reports' | 'settings'>>({});
  const [groupAttendance, setGroupAttendance] = useState<Record<string, 'present' | 'absent' | 'late' | 'excused'>>({});
  const [analyticsData, setAnalyticsData] = useState<Record<number, import('../lib/api').GroupFullAnalyticsResponse>>({});
  const [analyticsLoading, setAnalyticsLoading] = useState<number | null>(null);
  const [historyData, setHistoryData] = useState<Record<number, GroupMembershipHistoryItem[]>>({});
  const [historyLoading, setHistoryLoading] = useState<number | null>(null);
  const [studentResults, setStudentResults] = useState<GroupStudentResults | null>(null);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [memberBusy, setMemberBusy] = useState(false);
  const searchVersion = useRef(0);
  const [search, setSearch] = useState('');
  const [found, setFound] = useState<GroupMember[]>([]);
  const [searching, setSearching] = useState(false);
  const [loadingGroups, setLoadingGroups] = useState(true);
  const searchTimer = useRef<number | null>(null);
  const createIdemKey = useRef<{ name: string; key: string } | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  // Student join by invite code (optional secondary collapse for teachers/staff)
  const [joinCode, setJoinCode] = useState('');
  const [joinBusy, setJoinBusy] = useState(false);
  const [showJoinForm, setShowJoinForm] = useState(false);
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [lifecycleBusyId, setLifecycleBusyId] = useState<number | null>(null);
  const [copiedCodeGroupId, setCopiedCodeGroupId] = useState<number | null>(null);

  const copyGroupCodePill = (groupId: number, rawCode: string) => {
    const clean = rawCode.startsWith('#') ? rawCode : `#${rawCode}`;
    void navigator.clipboard.writeText(clean);
    setCopiedCodeGroupId(groupId);
    window.setTimeout(() => {
      setCopiedCodeGroupId((prev) => (prev === groupId ? null : prev));
    }, 2000);
  };
  const [broadcastingId, setBroadcastingId] = useState<number | null>(null);

  const handleBroadcastVedomost = async (group: SchoolGroup) => {
    setBroadcastingId(group.id);
    setErr(null);
    setOk(null);
    try {
      const res = await broadcastGroupVedomost(group.id);
      flash(res?.message || res?.detail || `✅ "${group.name}" guruhining reytingi va PDF vedomosti Telegram guruhga yuborildi!`);
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setBroadcastingId(null);
    }
  };

  const quickMarkStudent = async (
    groupId: number,
    studentId: number,
    status: 'present' | 'absent' | 'late' | 'excused',
    studentName: string,
  ) => {
    const key = `${groupId}_${studentId}`;
    setGroupAttendance((prev) => ({ ...prev, [key]: status }));
    try {
      const res = await School.attendanceQuickMark({
        group_id: groupId,
        student_id: studentId,
        status,
      });
      if (res.parent_alert_scheduled) {
        flash(`⚠️ ${studentName}: "Kelmadi" saqlandi. 15 daqiqadan so'ng ota-onaga Telegram orqali xabar boradi.`);
      } else {
        flash(`✓ ${studentName}: ${status === 'present' ? 'Keldi' : status === 'late' ? 'Kechikdi' : 'Sababli'} darhol saqlandi.`);
      }
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    }
  };

  const load = useCallback(async () => {
    try {
      // GET /api/v1/school/groups/
      const list = (await School.groups()) as unknown as SchoolGroup[];
      setGroups(list);
      setLoadFailed(false);
    } catch (e: unknown) {
      setErr(errMessage(e));
      setLoadFailed(true);
    } finally {
      setLoadingGroups(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    School.groups()
      .then((list) => { if (active) setGroups(list as unknown as SchoolGroup[]); })
      .catch((error: unknown) => { if (active) { setErr(errMessage(error)); setLoadFailed(true); } })
      .finally(() => { if (active) setLoadingGroups(false); });
    return () => { active = false; };
  }, []);

  useEffect(
    () => () => {
      if (searchTimer.current !== null) window.clearTimeout(searchTimer.current);
    },
    [],
  );

  const flash = (msg: string) => {
    setOk(msg);
    setErr(null);
  };

  const handleJoin = async (e: FormEvent) => {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setJoinBusy(true);
    setErr(null);
    setOk(null);
    try {
      const res = await School.joinGroup(joinCode.trim());
      flash(res.message || 'Guruhga muvaffaqiyatli qo‘shildingiz!');
      setJoinCode('');
      await load();
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setJoinBusy(false);
    }
  };

  const loadAnalytics = async (groupId: number) => {
    setAnalyticsLoading(groupId);
    try {
      const res = await School.groupAnalytics(groupId);
      setAnalyticsData((prev) => ({ ...prev, [groupId]: res }));
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setAnalyticsLoading(null);
    }
  };

  const copyInviteLink = (group: SchoolGroup) => {
    const link = buildGroupInviteUrl(group.invite_token || group.invite_code || group.id);
    void navigator.clipboard.writeText(link);
    flash(t('group_invite_copied', 'Invitation link copied.'));
  };

  const shareToTelegram = (group: SchoolGroup) => {
    const link = buildGroupInviteUrl(group.invite_token || group.invite_code || group.id);
    const text = t('share_group_tg_text')
      .replace('{group}', group.name)
      .replace('{link}', link);
    window.open(buildTelegramShareUrl(link, text), '_blank', 'noopener,noreferrer');
  };

  const openBrandingModal = async () => {
    setBrandingOpen(true);
    try {
      const res = await WhiteLabelApi.get();
      setCenterName(res.center_name || '');
      setHeaderTitle(res.header_title || '');
      setBrandColor(res.brand_color || '#1e3a8a');
      setCurrentLogoUrl(res.center_logo_url || null);
      setCurrentStampUrl(res.stamp_signature_url || null);
    } catch {
      // fallback
    }
  };

  const saveBranding = async (e: FormEvent) => {
    e.preventDefault();
    setSavingBranding(true);
    try {
      const fd = new FormData();
      fd.append('center_name', centerName);
      fd.append('header_title', headerTitle);
      fd.append('brand_color', brandColor);
      if (logoFile) fd.append('center_logo', logoFile);
      if (stampFile) fd.append('stamp_signature', stampFile);
      const res = await WhiteLabelApi.update(fd);
      flash('Markaz brendi va hisobot sozlamalari muvaffaqiyatli saqlandi!');
      setCurrentLogoUrl(res.center_logo_url || null);
      setCurrentStampUrl(res.stamp_signature_url || null);
      setBrandingOpen(false);
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setSavingBranding(false);
    }
  };

  // POST /api/v1/school/groups/ — parity with group_form.html create.
  const create = async (e: FormEvent) => {
    e.preventDefault();
    const cleanName = name.trim();
    if (!cleanName || creatingGroup) return;
    setCreatingGroup(true);
    setErr(null);
    setOk(null);
    try {
      // One idempotency key per submitted form: a retry after a lost/garbled
      // response reuses it, so the server never creates a duplicate group.
      if (!createIdemKey.current || createIdemKey.current.name !== cleanName) {
        createIdemKey.current = { name: cleanName, key: makeRequestId() };
      }
      await School.createGroup({ name: cleanName, description: desc.trim() }, createIdemKey.current.key);
      createIdemKey.current = null;
      setName('');
      setDesc('');
      flash(t('gf_created'));
      await load();
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setCreatingGroup(false);
    }
  };

  const startEdit = (g: SchoolGroup) => {
    setEditing(g.id);
    setEditName(g.name);
    setEditDesc(g.description ?? '');
  };

  // PATCH /api/v1/school/groups/<id>/ — parity with group_form.html edit.
  const saveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (editing === null || savingEdit || !editName.trim()) return;
    setSavingEdit(true);
    try {
      await School.updateGroup(editing, { name: editName.trim(), description: editDesc.trim() });
      setEditing(null);
      flash(t('grp_updated'));
      await load();
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setSavingEdit(false);
    }
  };

  const [depGroup, setDepGroup] = useState<SchoolGroup | null>(null);
  const [forceDeleteGroup, setForceDeleteGroup] = useState<{ id: number; name: string } | null>(null);
  const [depData, setDepData] = useState<{
    can_delete: boolean;
    reasons: string[];
    dependencies: {
      students_count: number;
      homeworks_count: number;
      homework_submissions_count: number;
      attendance_sessions_count: number;
      essay_assignments_count: number;
      academic_records_count: number;
    };
  } | null>(null);
  const [depLoading, setDepLoading] = useState(false);

  const checkDependencies = async (g: SchoolGroup) => {
    setDepGroup(g);
    setDepLoading(true);
    setDepData(null);
    try {
      const res = await ClassroomApi.groupDependencies(g.id);
      setDepData(res);
    } catch (e: unknown) {
      setErr(errMessage(e));
      setDepGroup(null);
    } finally {
      setDepLoading(false);
    }
  };

  const handleArchive = async (id: number) => {
    if (lifecycleBusyId === id) return;
    setLifecycleBusyId(id);
    try {
      const res = await ClassroomApi.archiveGroup(id);
      flash(res?.message || 'Guruh muvaffaqiyatli arxivlandi!');
      setDepGroup(null);
      await load();
    } catch (e: unknown) {
      setErr(errMessage(e));
    } finally {
      setLifecycleBusyId(null);
    }
  };

  const handleRestore = async (id: number) => {
    if (lifecycleBusyId === id) return;
    setLifecycleBusyId(id);
    try {
      const res = await ClassroomApi.restoreGroup(id);
      flash(res?.message || 'Guruh qayta faollashtirildi!');
      await load();
    } catch (e: unknown) {
      setErr(errMessage(e));
    } finally {
      setLifecycleBusyId(null);
    }
  };

  const handleSafeDelete = async (id: number) => {
    if (lifecycleBusyId === id) return;
    if (!window.confirm("Haqiqatan ham ushbu guruhni butunlay o'chirmoqchimisiz?")) return;
    setLifecycleBusyId(id);
    try {
      const res = await ClassroomApi.deleteGroup(id);
      flash(res?.message || "Guruh muvaffaqiyatli o'chirildi.");
      setDepGroup(null);
      if (Number(managedGroupId) === id) navigate(overview, { replace: true });
      await load();
    } catch (e: unknown) {
      setErr(errMessage(e));
    } finally {
      setLifecycleBusyId(null);
    }
  };

  const loadHistory = async (groupId: number) => {
    setHistoryLoading(groupId);
    try {
      const items = await getGroupMembershipHistory(groupId);
      setHistoryData((prev) => ({ ...prev, [groupId]: items }));
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setHistoryLoading(null);
    }
  };

  const openStudentResults = async (groupId: number, studentId: number) => {
    setResultsLoading(true);
    setStudentResults(null);
    try {
      const data = await getGroupStudentResults(groupId, studentId);
      setStudentResults(data);
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setResultsLoading(false);
    }
  };

  // GET /api/v1/school/students/?q=&group_id= — debounced member search.
  const onSearch = (groupId: number, qq: string) => {
    setSearch(qq);
    if (searchTimer.current !== null) window.clearTimeout(searchTimer.current);
    const version = ++searchVersion.current;
    if (qq.trim().length < 2) {
      setFound([]);
      setSearching(false);
      return;
    }
    setSearching(true);
    searchTimer.current = window.setTimeout(async () => {
      try {
        const res = (await School.studentSearch(qq.trim(), groupId)) as unknown as GroupMember[];
        if (version === searchVersion.current) setFound(res);
      } catch (e2: unknown) {
        if (version === searchVersion.current) setErr(errMessage(e2));
      } finally {
        if (version === searchVersion.current) setSearching(false);
      }
    }, 300);
  };

  // POST /api/v1/school/groups/<id>/members/ {add, remove}.
  const addMember = async (groupId: number, userId: number) => {
    setMemberBusy(true);
    try {
      const fresh = (await School.members(groupId, { add: [userId] })) as unknown as SchoolGroup;
      setGroups((prev) => prev.map((g) => (g.id === groupId ? fresh : g)));
      setHistoryData((prev) => {
        const next = { ...prev };
        delete next[groupId];
        return next;
      });
      setAnalyticsData((prev) => {
        const next = { ...prev };
        delete next[groupId];
        return next;
      });
      setFound((prev) => prev.filter((s) => s.id !== userId));
      flash(t('grp_member_added'));
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setMemberBusy(false);
    }
  };

  const removeMember = async (groupId: number, student: GroupMember) => {
    const studentLabel = student.full_name || student.email;
    if (!window.confirm(`${studentLabel}: ${t('grp_confirm_remove')}`)) return;
    setMemberBusy(true);
    try {
      const fresh = (await School.members(groupId, { remove: [student.id] })) as unknown as SchoolGroup;
      setGroups((prev) => prev.map((g) => (g.id === groupId ? fresh : g)));
      setHistoryData((prev) => {
        const next = { ...prev };
        delete next[groupId];
        return next;
      });
      setAnalyticsData((prev) => {
        const next = { ...prev };
        delete next[groupId];
        return next;
      });
      if (studentResults && studentResults.student.id === student.id) {
        setStudentResults(null);
      }
      flash(t('grp_member_removed'));
    } catch (e2: unknown) {
      setErr(errMessage(e2));
    } finally {
      setMemberBusy(false);
    }
  };

  const visibleGroups = managedGroupId
    ? groups.filter((group) => group.id === Number(managedGroupId))
    : groups.filter((group) => (
      (!groupStatus || (group.status || 'active') === groupStatus)
      && (!groupSubject || group.subject === groupSubject)
      && `${group.name} ${group.teacher_name || ''}`.toLocaleLowerCase().includes(groupQuery.trim().toLocaleLowerCase())
    ));

  return (
    <div className="group-workspace">
      {transferGroup && <ClassroomTransfer key={transferGroup.id} group={transferGroup}
        onClose={() => setTransferGroup(null)} onTransferred={(message) => { setTransferGroup(null); flash(message); void load(); }} />}

      <header className="gx-page-header">
        <div>
          <h1 style={{ margin: 0 }}>
            <FolderOpenIcon size={24} className="ico" /> {managedGroupId ? visibleGroups[0]?.name || t('groups') : t('groups')}
          </h1>
          {managedGroupId && <Link to={overview} className="muted small">{t('groups')}</Link>}
        </div>
        {!managedGroupId && <div className="gx-page-actions"><button
          type="button"
          onClick={openBrandingModal}
          className="btn sm"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            background: 'var(--info-bg)',
            borderColor: 'var(--info-border)',
            color: 'var(--info-text)',
            fontWeight: 600,
          }}
        >
          <SettingsIcon size={14} />
          <span>Markaz brendi va muhri</span>
        </button>
        <button
          type="button"
          onClick={() => setShowJoinForm((prev) => !prev)}
          className="btn sm ghost"
        >
          {showJoinForm ? t('cancel') : t('jg_page_title')}
        </button></div>}
      </header>

      {err && (
        <div style={{ marginBottom: 14 }}>
          <Alert tone="danger" onClose={() => setErr(null)}>
            {err}
            {loadFailed && (
              <button
                type="button"
                className="btn sm"
                style={{ marginInlineStart: 10 }}
                onClick={() => { setErr(null); setLoadingGroups(true); void load(); }}
              >
                {t('error_retry')}
              </button>
            )}
          </Alert>
        </div>
      )}
      {ok && (
        <div style={{ marginBottom: 14 }}>
          <Alert tone="success" onClose={() => setOk(null)}>
            {ok}
          </Alert>
        </div>
      )}

      {/* Primary Group Create + Optional Join Code Form (toggled cleanly above the fold) */}
      {!managedGroupId && (
        <div style={{ marginBottom: 14 }}>
          {!showCreateForm && (
            <button
              type="button"
              className="btn primary"
              style={{ minHeight: 44 }}
              onClick={() => setShowCreateForm(true)}
            >
              + {t('gf_new_short')}
            </button>
          )}
          {showCreateForm && (
            <div style={{ display: 'grid', gridTemplateColumns: showJoinForm ? 'repeat(auto-fit, minmax(min(320px, 100%), 1fr))' : '1fr', gap: 16 }}>
              <form onSubmit={create} className="card form" style={{ maxWidth: '100%', margin: 0 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <h2 style={{ margin: 0 }}>{t('gf_new_short')}</h2>
                  <button type="button" className="btn secondary sm" onClick={() => setShowCreateForm(false)}>{t('pt_cancel')}</button>
                </div>
          <div className="row">
            <label>
              {t('gf_name_label')}
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t('gf_name_ph')}
                required
                disabled={creatingGroup}
              />
            </label>
            <label>
              {t('gf_desc_label')}
              <input
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
                placeholder={t('gf_desc_ph')}
                disabled={creatingGroup}
              />
            </label>
          </div>
          <button
            type="submit"
            className="btn primary sm"
            disabled={creatingGroup || !name.trim()}
            style={{ alignSelf: 'flex-start' }}
          >
            {creatingGroup ? 'Yaratilmoqda…' : t('gf_create')}
          </button>
        </form>

        {showJoinForm && (
          <form onSubmit={handleJoin} className="card form" style={{ maxWidth: '100%', margin: 0 }}>
            <h2>🎯 Guruhga Taklif Kodi Orqali Qo‘shilish</h2>
            <p className="muted small">Hamkasb ustoz taqdim etgan unikal guruh kodi (#GR-...) orqali guruhga qo‘shiling:</p>
            <div className="row">
              <label style={{ flex: 1 }}>
                Taklif kodi:
                <input
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value)}
                  placeholder="#GR-104 yoki GR-104"
                  required
                  disabled={joinBusy}
                />
              </label>
            </div>
            <button type="submit" className="btn primary sm" disabled={joinBusy || !joinCode.trim()} style={{ alignSelf: 'flex-start' }}>
              {joinBusy ? 'Qo‘shilmoqda…' : '🚀 Guruhga qo‘shilish'}
            </button>
            </form>
          )}
        </div>
        )}
      </div>
      )}
      {!managedGroupId && groups.length > 0 && <div className="group-workspace__filters">
        <input type="search" placeholder={t('group_list_search', 'Search groups')} aria-label={t('group_list_search', 'Search groups')}
          value={groupQuery} onChange={(event) => setGroupQuery(event.target.value)} />
        <select aria-label={t('status_header')} value={groupStatus} onChange={(event) => setGroupStatus(event.target.value)}>
          <option value="">{t('status_header')}</option><option value="active">{t('panel_active')}</option><option value="archived">{t('pt_status_archived')}</option>
        </select>
        <select aria-label={t('subject')} value={groupSubject} onChange={(event) => setGroupSubject(event.target.value)}>
          <option value="">{t('subject')}</option>
          {[...new Set(groups.map((group) => group.subject).filter(Boolean))].map((subject) => <option key={subject} value={subject}>{t(`subject_${subject}`, subject)}</option>)}
        </select>
      </div>}
      {loadingGroups ? (
        <p className="muted" role="status" aria-live="polite">{t('loading')}</p>
      ) : visibleGroups.length === 0 ? (
        <div className="card" style={{ marginTop: 16 }}>
          <h3>{t('td_no_groups')}</h3>
          <p className="muted">{t('td_no_groups_hint')}</p>
        </div>
      ) : (
        <div className={managedGroupId ? 'group-workspace__detail' : 'group-workspace__list'}>
          {visibleGroups.map((g) => {
            const students = g.students ?? [];
            const open = Number(managedGroupId) === g.id;
            const isEditing = editing === g.id;
            const isLifecycleBusy = lifecycleBusyId === g.id;
            const tab = groupTabs[g.id] ?? 'members';
            const analytics = analyticsData[g.id];
            const isLoadingAnalytics = analyticsLoading === g.id;

            return (
              <div key={g.id} className="st-card group-workspace__card">
                {isEditing ? (
                  <form onSubmit={saveEdit} className="form">
                    <label>
                      {t('gf_name_label')}
                      <input value={editName} onChange={(e) => setEditName(e.target.value)} required disabled={savingEdit} />
                    </label>
                    <label>
                      {t('gf_desc_label')}
                      <input value={editDesc} onChange={(e) => setEditDesc(e.target.value)} disabled={savingEdit} />
                    </label>
                    <div className="row">
                      <button type="submit" className="btn primary sm" disabled={savingEdit || !editName.trim()}>
                        {savingEdit ? 'Saqlanmoqda…' : t('save')}
                      </button>
                      <button type="button" className="btn sm ghost" onClick={() => setEditing(null)}>
                        {t('cancel')}
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 8 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                        <strong style={{ fontSize: '1.05rem' }}>{g.name}</strong>
                        {g.status === 'archived' && (
                          <span className="st-pill">
                            {t('pt_status_archived', 'Arxivlangan')}
                          </span>
                        )}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        {(() => {
                          const rawInvite = g.invite_code || g.group_code || `GR-${g.id}`;
                          const inviteTag = rawInvite.startsWith('#') ? rawInvite : `#${rawInvite}`;
                          const copied = copiedCodeGroupId === g.id;
                          return (
                            <button
                              type="button"
                              className={`st-pill ${copied ? 'st-pill--emerald' : 'st-pill--gold'} st-copy-pill`}
                              onClick={() => copyGroupCodePill(g.id, inviteTag)}
                              title={t('td_copy_invite_hint', 'Taklif kodini nusxalash')}
                            >
                              {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                              <span>{copied ? t('td_copied_pill', 'Nusxalandi!') : inviteTag}</span>
                            </button>
                          );
                        })()}
                        <button
                          type="button"
                          className={`st-pill ${g.telegram_chat_id ? 'st-pill--emerald' : 'st-pill--amber'}`}
                          onClick={() => {
                            if (!open) navigate(`${overview}/manage/${g.id}`);
                            setGroupTabs((prev) => ({ ...prev, [g.id]: 'telegram' }));
                          }}
                        >
                          {g.telegram_chat_id
                            ? `Telegram: ${g.telegram_chat_title || t('td_tg_linked', 'Ulangan')}`
                            : t('td_tg_not_linked', 'Telegram ulanmagan')}
                        </button>
                      </div>
                    </div>
                    <p className="muted small">
                      <UsersIcon size={12} className="ico" /> {g.student_count ?? students.length} {t('an_talaba_full')}
                      {g.subject ? ` · ${t(`subject_${g.subject}`, g.subject)}` : ''}
                      {g.teacher_name ? ` · ${g.teacher_name}` : ''}
                    </p>
                    {g.description ? <p className="muted small">{g.description}</p> : null}
                    {/* Telegram 1-Click Link, Linking Wizard, Localized Summary & Diagnostics */}
                    {open && tab === 'telegram' && (() => {
                      const code = g.invite_code || g.group_code || String(g.id);
                      const studentJoinLink = buildGroupInviteUrl(g.invite_token || code);
                      const manualCmd = `/ulash ${code}`;
                      const isBroadcasting = broadcastingId === g.id;
                      const isTgConnected = Boolean(g.telegram_chat_id);
                      return (
                        <div className="tg-panel" style={{ display: 'grid', gap: 12 }}>
                          <ClassroomShareCard
                            compact
                            joinUrl={studentJoinLink}
                            telegramText={t('share_group_tg_text')
                              .replace('{group}', g.name)
                              .replace('{link}', studentJoinLink)}
                            codeLabel={`#${code}`}
                            heading={t('share_classroom_title')}
                            onCopied={() => flash(t('group_invite_copied', 'Invitation link copied.'))}
                          />
                          {!isTgConnected && (
                            <div className="st-card" style={{ padding: 14, borderColor: 'var(--st-streak-border)', display: 'grid', gap: 6 }}>
                              <strong style={{ fontSize: 13.5 }}>{t('tgp_wizard_title')}</strong>
                              <ol className="small" style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 3 }}>
                                <li>{t('tgp_wizard_step1')}</li>
                                <li>{t('tgp_wizard_step2').replace('{cmd}', manualCmd)}</li>
                                <li>{t('tgp_wizard_step3')}</li>
                              </ol>
                            </div>
                          )}
                          <div className="tg-panel__actions">
                            <a href={`https://t.me/grandec_uz_bot?startgroup=link_${encodeURIComponent(code)}`}
                              target="_blank" rel="noopener noreferrer" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
                              {isTgConnected ? t('tgp_replace', 'Replace the Telegram group') : t('tgp_connect', 'Connect a Telegram group')}
                            </a>
                            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={isBroadcasting || !isTgConnected}
                              title={!isTgConnected ? t('tgp_connect_first', 'Connect a Telegram group first') : undefined}
                              onClick={() => void handleBroadcastVedomost(g)}>
                              {isBroadcasting ? t('tgp_sending', 'Sending…') : t('tgp_send_report', 'Send ranking and report')}
                            </button>
                          </div>
                          <div className="tg-panel__hints">
                            <button type="button" className="tg-panel__copy" onClick={() => {
                              void navigator.clipboard.writeText(manualCmd);
                              flash(t('tgp_copied', 'Copied: {v}').replace('{v}', manualCmd));
                            }}>
                              {t('tgp_manual', 'Manual link: write in the group')} <code>{manualCmd}</code>
                            </button>
                            <button type="button" className="tg-panel__copy" onClick={() => {
                              void navigator.clipboard.writeText(studentJoinLink);
                              flash(t('tgp_copied', 'Copied: {v}').replace('{v}', studentJoinLink));
                            }}>
                              {t('tgp_student_link', 'Student link:')} <strong>{studentJoinLink}</strong>
                            </button>
                          </div>
                          <GroupTelegramSummaryBox groupId={g.id} isTgConnected={isTgConnected} />
                          <TelegramConnectionCheck groupId={g.id} />
                          <TelegramRoster groupId={g.id} />
                        </div>
                      );
                    })()}
                    <div className="row" style={{ marginTop: 12, justifyContent: 'space-between', alignItems: 'center' }}>
                      {!open && <Link className="btn sm secondary" to={`${overview}/manage/${g.id}`}>
                        {t('group_open', 'Open classroom')}
                      </Link>}

                      <Dropdown
                        trigger={
                          <span className="btn sm ghost" aria-label={`${g.name} qo'shimcha amallari`}>
                            ⋯ Boshqa
                          </span>
                        }
                        items={[
                          { id: 'edit', label: t('edit'), disabled: isLifecycleBusy, onClick: () => startEdit(g) },
                          {
                            id: 'copy-link',
                            label: t('group_copy_invite', 'Copy invite link'),
                            onClick: () => copyInviteLink(g),
                          },
                          {
                            id: 'share-tg',
                            label: t('group_share_telegram', 'Share in Telegram'),
                            onClick: () => shareToTelegram(g),
                          },
                          g.status === 'archived'
                            ? {
                                id: 'restore',
                                label: t('group_restore', 'Restore classroom'),
                                disabled: isLifecycleBusy,
                                onClick: () => void handleRestore(g.id),
                              }
                            : {
                                id: 'archive',
                                label: t('group_archive', 'Archive classroom'),
                                disabled: isLifecycleBusy,
                                onClick: () => void handleArchive(g.id),
                              },
                          {
                            id: 'delete',
                            label: t('delete'),
                            danger: true,
                            disabled: isLifecycleBusy,
                            onClick: () => void checkDependencies(g),
                          },
                          ...(user?.is_superuser ? [{
                            id: 'force_delete',
                            label: t('panel_force_delete_btn', "Majburiy o'chirish"),
                            danger: true,
                            disabled: isLifecycleBusy,
                            onClick: () => setForceDeleteGroup({ id: g.id, name: g.name }),
                          }] : []),
                        ]}
                      />
                    </div>
                  </>
                )}

                {/* Detail — Tabs for Members, History, Attendance and Analytics */}
                {open && !isEditing && (
                  <div style={{ marginTop: 14, borderTop: '1px solid var(--st-border-subtle)', paddingTop: 12 }}>
                    <GroupQuickActionsBar groupId={g.id} groupName={g.name} onFlash={flash} />
                    <div className="group-workspace__tabs st-chip-row">
                      <button
                        type="button"
                        className={`st-chip ${tab === 'rasch' ? 'is-active' : ''}`}
                        onClick={() => setGroupTabs((prev) => ({ ...prev, [g.id]: 'rasch' }))}
                      >
                        {t('grasch_tab_title', 'Guruh imtihonlari va Rasch')}
                      </button>
                      <button
                        type="button"
                        className={`st-chip ${tab === 'members' ? 'is-active' : ''}`}
                        onClick={() => setGroupTabs((prev) => ({ ...prev, [g.id]: 'members' }))}
                      >
                        {t('grp_members')} ({students.length})
                      </button>
                      <button
                        type="button"
                        className={`st-chip ${tab === 'history' ? 'is-active' : ''}`}
                        onClick={() => {
                          setGroupTabs((prev) => ({ ...prev, [g.id]: 'history' }));
                          if (!historyData[g.id]) void loadHistory(g.id);
                        }}
                      >
                        {t('grp_history')}
                      </button>
                      <button
                        type="button"
                        className={`st-chip ${tab === 'attendance' ? 'is-active' : ''}`}
                        onClick={() => setGroupTabs((prev) => ({ ...prev, [g.id]: 'attendance' }))}
                      >
                        {t('attendance', 'Attendance')}
                      </button>
                      <button
                        type="button"
                        className={`st-chip ${tab === 'analytics' ? 'is-active' : ''}`}
                        onClick={() => {
                          setGroupTabs((prev) => ({ ...prev, [g.id]: 'analytics' }));
                          if (!analyticsData[g.id]) void loadAnalytics(g.id);
                        }}
                      >
                        {t('analytics')}
                      </button>
                      <button type="button" className={`st-chip ${tab === 'telegram' ? 'is-active' : ''}`}
                        onClick={() => setGroupTabs((previous) => ({ ...previous, [g.id]: 'telegram' }))}>Telegram</button>
                      {(['tests', 'lessons', 'assignments', 'reports', 'settings'] as const).map((item) => (
                        <button key={item} type="button" className={`st-chip ${tab === item ? 'is-active' : ''}`}
                          aria-pressed={tab === item} onClick={() => setGroupTabs((previous) => ({ ...previous, [g.id]: item }))}>
                          {t(`group_workspace_${item}`, item.charAt(0).toUpperCase() + item.slice(1))}
                        </button>
                      ))}
                    </div>
                    {tab === 'rasch' && <GroupRaschPanel groupId={g.id} />}
                    {(tab === 'tests' || tab === 'lessons' || tab === 'assignments') && <ClassroomContent groupId={g.id} tab={tab} />}
                    {tab === 'reports' && <div className="group-workspace__tabs">
                      <a href={School.exportExcelUrl(g.id)} target="_blank" rel="noreferrer" className="btn sm">Excel (.xlsx)</a>
                      <a href={ClassroomApi.exportGroupReportUrl(g.id)} target="_blank" rel="noreferrer" className="btn sm">{t('grp_export_csv')}</a>
                      <a href={School.exportPdfUrl(g.id)} target="_blank" rel="noreferrer" className="btn sm">PDF</a>
                      <a href={WhiteLabelApi.monthlyReportPdfUrl(g.id)} target="_blank" rel="noreferrer" className="btn sm">{t('group_monthly_report', 'Branded monthly PDF')}</a>
                    </div>}
                    {tab === 'settings' && <div className="group-workspace__tabs">
                      <button type="button" className="btn" onClick={() => startEdit(g)}>{t('edit')}</button>
                      {isPlatformAdmin(user) && <button type="button" className="btn" onClick={() => setTransferGroup(g)}>
                        {t('group_transfer_teacher', 'Transfer classroom to another teacher')}
                      </button>}
                    </div>}

                    {tab === 'analytics' && (
                      <div>
                        {isLoadingAnalytics && <p className="muted small">Guruh tahlili yuklanmoqda…</p>}
                        {analytics && (
                          <div style={{ display: 'grid', gap: 12 }}>
                            {/* Summary stats */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 8 }}>
                              <div style={{ background: 'var(--bg-elevated)', padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border-subtle)' }}>
                                <span className="muted small">Testlar:</span>
                                <strong className="tabular-nums" style={{ display: 'block', fontSize: '1.05rem' }}>{analytics.summary.total_tests_taken}</strong>
                              </div>
                              <div style={{ background: 'var(--bg-elevated)', padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border-subtle)' }}>
                                <span className="muted small">Esselar:</span>
                                <strong style={{ display: 'block', fontSize: '1.05rem' }}>{analytics.summary.total_essays_submitted}</strong>
                              </div>
                              <div style={{ background: 'var(--bg-elevated)', padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border-subtle)' }}>
                                <span className="muted small">O‘rtacha Test:</span>
                                <strong style={{ display: 'block', fontSize: '1.05rem', color: 'var(--success-text)' }}>{analytics.summary.average_test_percentage}%</strong>
                              </div>
                              <div style={{ background: 'var(--bg-elevated)', padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border-subtle)' }}>
                                <span className="muted small">O‘rtacha Esse:</span>
                                <strong style={{ display: 'block', fontSize: '1.05rem', color: 'var(--warning-text)' }}>{analytics.summary.average_essay_score} / 20</strong>
                              </div>
                              {analytics.assignments_summary && (
                                <div style={{ background: 'var(--bg-elevated)', padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border-subtle)' }}>
                                  <span className="muted small">{t('grp_hw_completion')}:</span>
                                  <strong style={{ display: 'block', fontSize: '1.05rem', color: 'var(--info-text)' }}>
                                    {analytics.assignments_summary.completion_rate !== null
                                      ? `${analytics.assignments_summary.completion_rate}%`
                                      : '—'}
                                  </strong>
                                  {analytics.assignments_summary.overdue_count > 0 && (
                                    <span className="muted small" style={{ color: 'var(--danger-text)', fontSize: '0.72rem' }}>
                                      {t('grp_overdue')}: {analytics.assignments_summary.overdue_count}
                                    </span>
                                  )}
                                </div>
                              )}
                            </div>

                            {analytics.weak_tests && analytics.weak_tests.length > 0 && (
                              <div>
                                <span className="muted small" style={{ fontWeight: 600 }}>{t('grp_weak_tests')}:</span>
                                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                                  {analytics.weak_tests.map((wt) => (
                                    <span
                                      key={wt.test_id}
                                      style={{
                                        padding: '3px 8px',
                                        borderRadius: '4px',
                                        fontSize: '0.76rem',
                                        background: 'var(--danger-bg)',
                                        color: 'var(--danger-text)',
                                      }}
                                    >
                                      {wt.test_title} — {wt.avg_percentage}% ({wt.attempts})
                                    </span>
                                  ))}
                                </div>
                              </div>
                            )}

                            {analytics.essay_insights && analytics.essay_insights.criterion_averages.length > 0 && (
                              <div>
                                <span className="muted small" style={{ fontWeight: 600 }}>{t('grp_essay_criteria_avg')}:</span>
                                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                                  {analytics.essay_insights.criterion_averages.slice(0, 4).map((cr) => (
                                    <span
                                      key={cr.criterion_id}
                                      style={{
                                        padding: '3px 8px',
                                        borderRadius: '4px',
                                        fontSize: '0.74rem',
                                        background: 'var(--warning-bg)',
                                        color: 'var(--warning-text)',
                                      }}
                                    >
                                      #{cr.criterion_id}: {cr.avg_score} ({cr.samples})
                                    </span>
                                  ))}
                                </div>
                              </div>
                            )}

                            {/* BMB distribution */}
                            <div>
                              <span className="muted small" style={{ fontWeight: 600 }}>BMB Sertifikat Taqsimoti:</span>
                              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                                {Object.entries(analytics.summary.bmb_distribution).map(([gr, cnt]) => (
                                  <span
                                    key={gr}
                                    style={{
                                      padding: '2px 8px',
                                      borderRadius: '4px',
                                      fontSize: '0.78rem',
                                      fontWeight: 700,
                                      background: gr.startsWith('A') ? 'rgba(16, 185, 129, 0.15)' : gr.startsWith('B') ? 'rgba(59, 130, 246, 0.15)' : gr.startsWith('C') ? 'rgba(245, 158, 11, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                                      color: gr.startsWith('A') ? '#10b981' : gr.startsWith('B') ? '#3b82f6' : gr.startsWith('C') ? '#f59e0b' : '#ef4444',
                                    }}
                                  >
                                    {gr}: {cnt} ta
                                  </span>
                                ))}
                              </div>
                            </div>

                            {/* Student monitoring list */}
                            {analytics.students.length > 0 && (
                              <div style={{ overflowX: 'auto', marginTop: 4 }}>
                                <table className="data" style={{ fontSize: '0.82rem' }}>
                                  <thead>
                                    <tr>
                                      <th>Talaba</th>
                                      <th>Tarif</th>
                                      <th>To‘lov</th>
                                      <th>Testlar</th>
                                      <th>O‘rtacha</th>
                                      <th>BMB</th>
                                      <th>Esselar</th>
                                      <th>Oxirgi faollik</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {analytics.students.map((st) => (
                                      <tr key={st.student_id}>
                                        <td><strong>{st.student_name}</strong></td>
                                        <td><span className="badge green" style={{ fontWeight: 600 }}>⭐ PRO (Faol)</span></td>
                                        <td>
                                          <span className={`badge ${st.tuition_status === 'paid' ? 'green' : st.tuition_status === 'overdue' ? 'rose' : 'amber'}`}>
                                            {st.tuition_label || 'Kutilmoqda'}
                                          </span>
                                        </td>
                                        <td>{st.tests_count}</td>
                                        <td>{st.avg_test_percentage}%</td>
                                        <td>
                                          <span className={`badge ${st.latest_test_grade.startsWith('A') ? 'green' : st.latest_test_grade.startsWith('B') ? 'blue' : 'rose'}`}>
                                            {st.latest_test_grade}
                                          </span>
                                        </td>
                                        <td>{st.essays_count} ta ({st.avg_essay_score} b.)</td>
                                        <td className="muted small">{st.last_active ? formatDateDMY(st.last_active) : '—'}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}

                    {tab === 'members' && (
                      <>
                        <h4 style={{ margin: '8px 0' }}>
                          {t('grp_members')} ({students.length})
                        </h4>
                        <ul className="muted small">
                          {students.map((s) => (
                            <li key={s.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--border-subtle)', flexWrap: 'wrap', gap: 6 }}>
                              <div>
                                <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{s.full_name}</span>{' '}
                                <span className="muted" style={{ fontSize: '0.8rem' }}>
                                  ({formatDisplayEmail(s.email, t('tg_user_badge'))})
                                </span>
                              </div>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                                <button
                                  type="button"
                                  className="btn sm ghost"
                                  style={{ minHeight: 36, padding: '4px 10px', fontSize: '0.78rem' }}
                                  onClick={() => void openStudentResults(g.id, s.id)}
                                  title="Guruh testlari natijalarini ko'rish"
                                >
                                  {t('grp_results')}
                                </button>
                                <button
                                  type="button"
                                  className="btn sm secondary"
                                  style={{ minHeight: 36, padding: '4px 10px', fontSize: '0.78rem', borderColor: 'var(--st-gold-border)', color: 'var(--st-gold)' }}
                                  onClick={() => {
                                    setSubPlan(s.subscription_plan === 'premium' ? 'premium' : s.subscription_plan === 'start' ? 'start' : 'pro');
                                    setSubDays(30);
                                    setSubModal({ groupId: g.id, student: s });
                                  }}
                                  title="O'quvchiga obuna berish yoki boshqarish"
                                >
                                  ⭐ {s.has_pro ? (s.subscription_plan || 'pro').toUpperCase() : 'Obuna berish'}
                                </button>
                                <button
                                  type="button"
                                  className="btn danger sm"
                                  style={{ minHeight: 36, padding: '4px 10px', fontSize: '0.78rem' }}
                                  disabled={memberBusy}
                                  onClick={() => removeMember(g.id, s)}
                                  aria-label={`${t('delete')} ${s.full_name}`}
                                >
                                  <XIcon size={12} /> Chiqarish
                                </button>
                              </div>
                            </li>
                          ))}
                          {students.length === 0 && <li>{t('gf_no_students')}</li>}
                        </ul>

                        {resultsLoading && <p className="muted small" role="status">{t('loading')}…</p>}
                        {studentResults && (
                          <div className="card" style={{ padding: 12, margin: '12px 0', background: 'var(--bg-elevated)', borderRadius: 8, border: '1px solid var(--border-subtle)' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                              <strong style={{ fontSize: '0.9rem' }}>{studentResults.student.name} — {t('grp_results')}</strong>
                              <button type="button" className="btn sm ghost" onClick={() => setStudentResults(null)}>✕</button>
                            </div>
                            {studentResults.results.length === 0 ? (
                              <p className="muted small">{t('grp_no_results_assigned')}</p>
                            ) : (
                              <ul className="muted small" style={{ margin: 0, paddingLeft: 16 }}>
                                {studentResults.results.map((r) => (
                                  <li key={r.id} style={{ padding: '3px 0' }}>
                                    <strong>{r.test}</strong> ({r.subject}) —{' '}
                                    {r.grading_status === 'graded'
                                      ? `${r.score} / ${r.max_score} (${r.percentage}%)`
                                      : 'Baholash kutilmoqda'}{' '}
                                    <span style={{ opacity: 0.6 }}>• {formatDateDMY(r.calculated_at)}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        )}

                        <div style={{ marginTop: 14 }}>
                          <label className="small" style={{ display: 'block', fontWeight: 600, marginBottom: 4 }}>
                            {t('gf_select_students')}
                            <input
                              value={search}
                              onChange={(e) => onSearch(g.id, e.target.value)}
                              placeholder={t('mt_search_ph')}
                              style={{ marginTop: 4 }}
                            />
                          </label>
                          <p className="muted small" style={{ margin: '4px 0 8px' }}>
                            {t('grp_search_hint')}
                          </p>
                          {search.trim().length >= 2 && (
                            <p className="muted small">
                              {searching ? t('loading') : `${found.length} ${t('an_talaba_full')}`}
                            </p>
                          )}
                          <ul className="muted small">
                            {found
                              .filter((s) => !students.some((m) => m.id === s.id))
                              .map((s) => (
                                <li key={s.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '4px 0' }}>
                                  <span>
                                    {s.full_name || `${s.first_name} ${s.last_name}`.trim() || formatDisplayEmail(s.email, t('tg_user_badge'))}{' '}
                                    ({formatDisplayEmail(s.email, t('tg_user_badge'))})
                                  </span>
                                  <button
                                    className="btn sm ghost"
                                    style={{ marginLeft: 8 }}
                                    disabled={memberBusy}
                                    onClick={() => addMember(g.id, s.id)}
                                  >
                                    + {t('grp_add')}
                                  </button>
                                </li>
                              ))}
                          </ul>
                          {search.trim().length >= 2 && !searching && found.length === 0 && (
                            <p className="muted small">{t('grp_no_results')}</p>
                          )}
                        </div>
                      </>
                    )}

                    {tab === 'history' && (
                      <div style={{ marginTop: 8 }}>
                        <h4 style={{ margin: '8px 0' }}>{t('grp_history')}</h4>
                        {historyLoading === g.id && <p className="muted small">{t('loading')}…</p>}
                        {historyData[g.id] && historyData[g.id].length === 0 && (
                          <p className="muted small">{t('grp_no_history')}</p>
                        )}
                        {historyData[g.id] && historyData[g.id].length > 0 && (
                          <div style={{ overflowX: 'auto' }}>
                            <table style={{ width: '100%', fontSize: '0.85rem', borderCollapse: 'collapse' }}>
                              <thead>
                                <tr style={{ textAlign: 'left', borderBottom: '1px solid rgba(255,255,255,0.1)' }}>
                                  <th style={{ padding: '6px 8px' }}>Talaba</th>
                                  <th style={{ padding: '6px 8px' }}>Harakat</th>
                                  <th style={{ padding: '6px 8px' }}>Sana</th>
                                  <th style={{ padding: '6px 8px' }}>Tasdiqladi</th>
                                  <th style={{ padding: '6px 8px' }}>Sabab</th>
                                </tr>
                              </thead>
                              <tbody>
                                {historyData[g.id].map((h) => (
                                  <tr key={h.id} style={{ borderBottom: '1px solid var(--st-border-subtle)' }}>
                                    <td style={{ padding: '6px 8px' }}>
                                      <span style={{ fontWeight: 600 }}>{h.student_name}</span>
                                      <br />
                                      <span style={{ opacity: 0.6, fontSize: '0.75rem' }}>
                                        {formatDisplayEmail(h.student_email, t('tg_user_badge'))}
                                      </span>
                                    </td>
                                    <td style={{ padding: '6px 8px' }}>
                                      <span
                                        className="badge"
                                        style={{
                                          padding: '2px 6px',
                                          borderRadius: 4,
                                          fontSize: '0.75rem',
                                          background:
                                            h.action === 'joined' || h.action === 'rejoined'
                                              ? 'rgba(16, 185, 129, 0.2)'
                                              : 'rgba(239, 68, 68, 0.2)',
                                          color:
                                            h.action === 'joined' || h.action === 'rejoined' ? '#10b981' : '#ef4444',
                                        }}
                                      >
                                        {h.action_display || h.action}
                                      </span>
                                    </td>
                                    <td style={{ padding: '6px 8px', opacity: 0.8, fontSize: '0.8rem' }}>
                                      {formatDateTimeDMY(h.joined_at)}
                                      {h.removed_at && (
                                        <div style={{ color: 'var(--danger-text)', fontSize: '0.75rem' }}>
                                          Chiqdi: {formatDateTimeDMY(h.removed_at)}
                                        </div>
                                      )}
                                    </td>
                                    <td style={{ padding: '6px 8px', opacity: 0.8 }}>{h.actor_name || 'Tizim'}</td>
                                    <td style={{ padding: '6px 8px', opacity: 0.7 }}>{h.reason || '—'}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    )}

                    {tab === 'attendance' && (
                      <div style={{ marginTop: 8 }}>
                        {/* 1-Click Davomat Info Banner */}
                        <div
                          style={{
                            padding: '10px 14px',
                            borderRadius: 8,
                            background: 'var(--info-bg)',
                            border: '1px solid var(--info-border)',
                            marginBottom: 12,
                            fontSize: '0.84rem',
                            color: 'var(--info-text)',
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                          }}
                        >
                          <span style={{ fontSize: '1.2rem' }}>⚡</span>
                          <span>
                            <strong>1-Click Davomat:</strong> O'quvchi yonidagi tugmani bosing — davomat darhol saqlanadi. Agar <strong>❌ Kelmadi</strong> tanlansa, 15 daqiqadan so'ng ota-onasining Telegram botiga avtomatik xabar yuboriladi.
                          </span>
                        </div>

                        {students.length === 0 ? (
                          <p className="muted small">Bu guruhda hali o'quvchilar yo'q.</p>
                        ) : (
                          <div className="table-wrap">
                            <table className="data" style={{ fontSize: '0.86rem' }}>
                              <thead>
                                <tr>
                                  <th>O'quvchi</th>
                                  <th>1-Click Davomat</th>
                                </tr>
                              </thead>
                              <tbody>
                                {students.map((s) => {
                                  const key = `${g.id}_${s.id}`;
                                  const curStatus = groupAttendance[key];
                                  return (
                                    <tr key={s.id}>
                                      <td>
                                        <strong>{s.full_name}</strong>
                                        <div className="muted small">
                        {isSyntheticTelegramEmail(s.email) ? (
                          <span className="badge" style={{ background: 'rgba(56, 189, 248, 0.12)', color: 'var(--info-text)', fontSize: '0.7rem' }}>
                            {t('tg_user_badge')}
                          </span>
                        ) : (
                          formatDisplayEmail(s.email, t('tg_user_badge'))
                        )}
                      </div>
                                      </td>
                                      <td>
                                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                          <button
                                            type="button"
                                            className={`btn sm ${curStatus === 'present' ? 'primary' : 'ghost'}`}
                                            onClick={() => quickMarkStudent(g.id, s.id, 'present', s.full_name)}
                                            style={{ minHeight: 44, minWidth: 74, fontWeight: curStatus === 'present' ? 800 : 500 }}
                                          >
                                            ✅ Keldi
                                          </button>
                                          <button
                                            type="button"
                                            className={`btn sm ${curStatus === 'late' ? 'primary' : 'ghost'}`}
                                            onClick={() => quickMarkStudent(g.id, s.id, 'late', s.full_name)}
                                            style={{ minHeight: 44, minWidth: 74, fontWeight: curStatus === 'late' ? 800 : 500 }}
                                          >
                                            ⚠️ Kechikdi
                                          </button>
                                          <button
                                            type="button"
                                            className={`btn sm ${curStatus === 'absent' ? 'primary' : 'ghost'}`}
                                            onClick={() => quickMarkStudent(g.id, s.id, 'absent', s.full_name)}
                                            style={{ minHeight: 44, minWidth: 74, fontWeight: curStatus === 'absent' ? 800 : 500 }}
                                          >
                                            ❌ Kelmadi
                                          </button>
                                          <button
                                            type="button"
                                            className={`btn sm ${curStatus === 'excused' ? 'primary' : 'ghost'}`}
                                            onClick={() => quickMarkStudent(g.id, s.id, 'excused', s.full_name)}
                                            style={{ minHeight: 44, minWidth: 74, fontWeight: curStatus === 'excused' ? 800 : 500 }}
                                          >
                                            📝 Sababli
                                          </button>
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
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* White-Label B2B Branding Modal */}
      <Modal
        open={brandingOpen}
        onClose={() => {
          if (!savingBranding) setBrandingOpen(false);
        }}
        title="🎨 Markaz Brendi & White-Label Sozlamalari"
        subtitle="Ushbu ma'lumotlar ota-onalar yig'ilishi va direktorlar uchun generatsiya qilinadigan rasmiy A4 Oylik PDF hisobotlarida to'liq aks etadi."
        maxWidth={520}
      >
        <form onSubmit={saveBranding} style={{ display: 'grid', gap: 14 }}>
          <div>
            <label htmlFor="wl-center-name" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
              O'quv markazi / Maktab nomi
            </label>
            <input
              id="wl-center-name"
              type="text"
              value={centerName}
              onChange={(e) => setCenterName(e.target.value)}
              placeholder="Masalan: GRAND EDUCATION Karmana filiali"
              required
            />
          </div>

          <div>
            <label htmlFor="wl-header-title" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
              Hisobot bosh sarlavhasi (Header Title)
            </label>
            <input
              id="wl-header-title"
              type="text"
              value={headerTitle}
              onChange={(e) => setHeaderTitle(e.target.value)}
              placeholder="Masalan: OYLIK AKADEMIK VA BMB DIAGNOSTIKA HISOBOTI"
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '80px 1fr', gap: 12, alignItems: 'center' }}>
            <div>
              <label htmlFor="wl-brand-color-picker" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
                Brend rangi
              </label>
              <input
                id="wl-brand-color-picker"
                type="color"
                value={brandColor}
                onChange={(e) => setBrandColor(e.target.value)}
                style={{ height: 40, width: '100%', padding: 2, cursor: 'pointer', borderRadius: 8 }}
              />
            </div>
            <div>
              <label htmlFor="wl-brand-color-hex" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
                Rang kodi (HEX)
              </label>
              <input
                id="wl-brand-color-hex"
                type="text"
                value={brandColor}
                onChange={(e) => setBrandColor(e.target.value)}
                placeholder="#1e3a8a"
              />
            </div>
          </div>

          <div>
            <label htmlFor="wl-logo-file" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
              O'quv markazi logotipi (PNG / JPG)
            </label>
            {currentLogoUrl && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
                <img src={currentLogoUrl} alt="Logo" style={{ height: 36, objectFit: 'contain' }} />
                <span className="small muted">Joriy logotip yuklangan</span>
              </div>
            )}
            <input
              id="wl-logo-file"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => setLogoFile(e.target.files?.[0] || null)}
            />
          </div>

          <div>
            <label htmlFor="wl-stamp-file" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: 4 }}>
              Rasmiy muhr yoki rahbar imzosi (Shaffof PNG tavsiya etiladi)
            </label>
            {currentStampUrl && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
                <img src={currentStampUrl} alt="Muhr" style={{ height: 44, objectFit: 'contain' }} />
                <span className="small muted">Joriy muhr yuklangan</span>
              </div>
            )}
            <input
              id="wl-stamp-file"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => setStampFile(e.target.files?.[0] || null)}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 10 }}>
            <button
              type="button"
              className="btn ghost sm"
              onClick={() => setBrandingOpen(false)}
              disabled={savingBranding}
            >
              Bekor qilish
            </button>
            <button
              type="submit"
              className="btn primary sm"
              disabled={savingBranding}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              {savingBranding ? 'Saqlanmoqda...' : '💾 Sozlamalarni saqlash'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Dependencies & Academic History Modal */}
      <Modal
        open={Boolean(depGroup)}
        onClose={() => {
          if (depGroup && lifecycleBusyId === depGroup.id) return;
          setDepGroup(null);
        }}
        title="🛡️ Guruh xavfsizligi va akademik audit"
        subtitle={depGroup ? `Guruh: ${depGroup.name}` : undefined}
        maxWidth={520}
      >
        {depGroup && (
          <>
            {depLoading && (
              <div style={{ textAlign: 'center', padding: '24px 0' }}>
                <p className="muted">Akademik tarix tekshirilmoqda…</p>
              </div>
            )}

            {!depLoading && depData && (
              <div>
                <div
                  style={{
                    background: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    borderRadius: 12,
                    padding: 14,
                    marginBottom: 16,
                  }}
                >
                  <p style={{ margin: '0 0 8px', fontSize: 13, fontWeight: 700, color: 'var(--text-primary)' }}>
                    Bog‘liq ma‘lumotlar:
                  </p>
                  <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.6 }}>
                    <li>O‘quvchilar: <b>{depData.dependencies.students_count}</b> nafar</li>
                    <li>Uy vazifalari: <b>{depData.dependencies.homeworks_count}</b> ta</li>
                    <li>Topshirilgan vazifalar: <b>{depData.dependencies.homework_submissions_count}</b> ta</li>
                    <li>Davomat mashg‘ulotlari: <b>{depData.dependencies.attendance_sessions_count}</b> ta</li>
                    <li>Esse topshiriqlari: <b>{depData.dependencies.essay_assignments_count}</b> ta</li>
                  </ul>
                </div>

                {!depData.can_delete ? (
                  <div style={{ marginBottom: 16 }}>
                    <Alert tone="warning" title="⚠️ Guruhni o‘chirish taqiqlangan!">
                      Ushbu guruhda o‘quvchilar va akademik tarix mavjud. O‘quvchilar natijalari va baholari yo‘qolib
                      ketmasligi uchun guruhni butunlay o‘chirish o‘rniga <b>arxivlash</b> tavsiya etiladi.
                    </Alert>
                  </div>
                ) : (
                  <div style={{ marginBottom: 16 }}>
                    <Alert tone="success">
                      ✅ Ushbu guruhda hech qanday akademik tarix yoki o‘quvchilar yo‘q. Uni xavfsiz o‘chirishingiz mumkin.
                    </Alert>
                  </div>
                )}

                <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn ghost sm"
                    disabled={lifecycleBusyId === depGroup.id}
                    onClick={() => setDepGroup(null)}
                  >
                    Bekor qilish
                  </button>
                  <button
                    type="button"
                    className="btn secondary sm"
                    disabled={lifecycleBusyId === depGroup.id}
                    onClick={() => void handleArchive(depGroup.id)}
                  >
                    {lifecycleBusyId === depGroup.id ? 'Bajarilmoqda…' : '📦 Guruhni arxivlash'}
                  </button>
                  {depData.can_delete && (
                    <button
                      type="button"
                      className="btn danger sm"
                      disabled={lifecycleBusyId === depGroup.id}
                      onClick={() => void handleSafeDelete(depGroup.id)}
                    >
                      {lifecycleBusyId === depGroup.id ? 'O‘chirilmoqda…' : '🗑 Butunlay o‘chirish'}
                    </button>
                  )}
                  {user?.is_superuser && !depData.can_delete && (
                    <button
                      type="button"
                      className="btn danger sm"
                      onClick={() => {
                        const target = { id: depGroup.id, name: depGroup.name };
                        setDepGroup(null);
                        setForceDeleteGroup(target);
                      }}
                    >
                      🛡 Majburiy o‘chirish
                    </button>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </Modal>
      {forceDeleteGroup && (
        <ImpactPreviewDeleteModal
          resource="groups"
          row={{ id: forceDeleteGroup.id, title: forceDeleteGroup.name }}
          onClose={() => setForceDeleteGroup(null)}
          onDeleted={() => {
            const deletedId = forceDeleteGroup.id;
            setForceDeleteGroup(null);
            flash("Guruh butunlay o'chirildi.");
            if (Number(managedGroupId) === deletedId) navigate(overview, { replace: true });
            void load();
          }}
        />
      )}
      {subModal && (
        <Modal
          open
          title="O'quvchiga obuna berish"
          subtitle={subModal.student.full_name || subModal.student.email}
          onClose={() => { if (!subBusy) setSubModal(null); }}
          footer={
            <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              {subModal.student.has_pro ? (
                <button
                  type="button"
                  className="btn danger"
                  style={{ minHeight: 44 }}
                  disabled={subBusy}
                  onClick={async () => {
                    setSubBusy(true);
                    setErr(null);
                    try {
                      const res = await ClassroomApi.manageStudentSubscription(subModal.groupId, subModal.student.id, { action: 'revoke' });
                      flash(res.message);
                      setSubModal(null);
                      await load();
                    } catch (e2: unknown) {
                      setErr(errMessage(e2));
                    } finally {
                      setSubBusy(false);
                    }
                  }}
                >
                  Obunani bekor qilish
                </button>
              ) : <span />}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn secondary" style={{ minHeight: 44 }} disabled={subBusy} onClick={() => setSubModal(null)}>
                  {t('cancel')}
                </button>
                <button
                  type="button"
                  className="btn primary"
                  style={{ minHeight: 44 }}
                  disabled={subBusy}
                  onClick={async () => {
                    setSubBusy(true);
                    setErr(null);
                    try {
                      const res = await ClassroomApi.manageStudentSubscription(subModal.groupId, subModal.student.id, {
                        action: 'grant',
                        plan_type: subPlan,
                        days: subDays,
                      });
                      flash(res.message);
                      setSubModal(null);
                      await load();
                    } catch (e2: unknown) {
                      setErr(errMessage(e2));
                    } finally {
                      setSubBusy(false);
                    }
                  }}
                >
                  {subBusy ? t('loading') : 'Obunani faollashtirish'}
                </button>
              </div>
            </div>
          }
        >
          <div className="pu-form">
            {subModal.student.has_pro && subModal.student.subscription_expires_at && (
              <p className="muted small">
                Joriy tarif: <strong>{(subModal.student.subscription_plan || 'PRO').toUpperCase()}</strong> ({formatDateDMY(subModal.student.subscription_expires_at)} gacha)
              </p>
            )}
            <label>
              <span>Tarif</span>
              <select value={subPlan} onChange={(e) => setSubPlan(e.target.value as 'start' | 'pro' | 'premium')}>
                <option value="pro">PRO</option>
                <option value="premium">PREMIUM</option>
                <option value="start">START</option>
              </select>
            </label>
            <label>
              <span>Muddat</span>
              <select value={subDays} onChange={(e) => setSubDays(Number(e.target.value))}>
                <option value={7}>7 kun</option>
                <option value={30}>30 kun (1 oy)</option>
                <option value={90}>90 kun (3 oy)</option>
                <option value={365}>365 kun (1 yil)</option>
              </select>
            </label>
          </div>
        </Modal>
      )}
    </div>
  );
}


type ContentTab = 'tests' | 'lessons' | 'assignments';
type ClassroomItem = {
  id: number;
  title?: string;
  lesson_id?: number;
  test_id?: number | null;
  essay_topic_id?: number | null;
  content_type?: string;
  lesson__title?: string;
  lesson__content_body?: string;
  lesson__content_url?: string;
  has_attachment?: boolean;
  status: string;
  due_date?: string;
  start_date?: string | null;
};

function GroupTelegramSummaryBox({ groupId, isTgConnected }: { groupId: number; isTgConnected: boolean }) {
  const { t, lang } = useLang();
  const [assignments, setAssignments] = useState<ClassroomItem[]>([]);
  const [selectedHwId, setSelectedHwId] = useState<number | ''>('');
  const [summaryLang, setSummaryLang] = useState<'uz' | 'ru' | 'en'>(
    lang === 'ru' || lang === 'en' ? lang : 'uz',
  );
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    api<{ assignments?: ClassroomItem[] }>(`/api/v1/school/groups/${groupId}/content/`)
      .then((res) => {
        if (!active) return;
        const testAssigns = (res.assignments || []).filter((a) => a.test_id);
        setAssignments(testAssigns);
        if (testAssigns.length > 0) setSelectedHwId(testAssigns[0].id);
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, [groupId]);

  const sendSummary = async () => {
    if (!selectedHwId) return;
    setBusy(true);
    setFeedback(null);
    try {
      await RashApi.queueGroupSummary(Number(selectedHwId), true, true, {
        language: summaryLang,
        allowAllSubjects: true,
      });
      setFeedback({ ok: true, text: t('rash_group_summary_queued') });
    } catch (e) {
      const code = (e as { code?: string }).code;
      setFeedback({
        ok: false,
        text: code === 'group_privacy_blocked'
          ? t('tgp_privacy_blocked_err')
          : t('rash_group_summary_unavailable'),
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="st-card" style={{ padding: 14, display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <strong className="small">{t('tgp_summary_dispatch_title')}</strong>
        <span className="st-pill st-pill--emerald" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <ShieldCheck size={12} aria-hidden="true" />
          <span>{t('tgp_privacy_badge')}</span>
        </span>
      </div>
      {assignments.length === 0 ? (
        <p className="muted small" style={{ margin: 0 }}>{t('tgp_summary_no_assignments')}</p>
      ) : (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select
            value={selectedHwId}
            onChange={(e) => setSelectedHwId(Number(e.target.value))}
            style={{ minHeight: 36, borderRadius: 10, padding: '0 10px', flex: '1 1 200px' }}
          >
            {assignments.map((a) => (
              <option key={a.id} value={a.id}>{a.title}</option>
            ))}
          </select>
          <select
            value={summaryLang}
            onChange={(e) => setSummaryLang(e.target.value as 'uz' | 'ru' | 'en')}
            aria-label={t('tgp_summary_lang')}
            style={{ minHeight: 36, borderRadius: 10, padding: '0 10px' }}
          >
            <option value="uz">UZ (O‘zbekcha)</option>
            <option value="ru">RU (Русский)</option>
            <option value="en">EN (English)</option>
          </select>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            disabled={busy || !isTgConnected || !selectedHwId}
            onClick={() => void sendSummary()}
          >
            <Send size={13} aria-hidden="true" />{' '}
            {busy ? t('tgp_sending') : t('tgp_dispatch_summary_btn')}
          </button>
        </div>
      )}
      {feedback && (
        <p className="small" role="status" style={{ margin: 0, color: feedback.ok ? 'var(--st-emerald)' : 'var(--st-danger)', fontWeight: 700 }}>
          {feedback.text}
        </p>
      )}
    </section>
  );
}

function ClassroomContent({ groupId, tab }: { groupId: number; tab: ContentTab }) {
  const { t } = useLang();
  const [data, setData] = useState<Record<ContentTab, ClassroomItem[]>>();
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [editor, setEditor] = useState<ClassroomItem | 'new' | null>(null);
  const [notice, setNotice] = useState('');
  const [liveHwId, setLiveHwId] = useState<number | null>(null);
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [remindBusyId, setRemindBusyId] = useState<number | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [publishedTests, setPublishedTests] = useState<StudioListItem[] | null>(null);
  const [assignFor, setAssignFor] = useState<RashLibraryEntry | null>(null);

  useEffect(() => {
    let current = true;
    api<Record<ContentTab, ClassroomItem[]>>(`/api/v1/school/groups/${groupId}/content/`).then((result) => {
      if (current) setData(result);
    }).catch((err: unknown) => { if (current) setError(errMessage(err)); });
    return () => { current = false; };
  }, [groupId, reload]);
  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!data) return <p role="status">{t('loading')}</p>;
  const items = data[tab];

  const openAssignPicker = () => {
    setPickerOpen((v) => !v);
    if (publishedTests === null) {
      void StudioApi.list({ status: 'published' }).then(setPublishedTests).catch(() => setPublishedTests([]));
    }
  };

  return <div className="group-workspace__lessons">
    {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
    {tab === 'lessons' && <div className="group-workspace__toolbar">
      <button type="button" className="btn primary sm" onClick={() => setEditor('new')}>{t('lesson_new')}</button>
    </div>}
    {(tab === 'tests' || tab === 'assignments') && (
      <div className="group-workspace__toolbar" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
        <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={openAssignPicker}>
          <Send size={13} aria-hidden="true" /> {t('studio_assign')}
        </button>
      </div>
    )}
    {pickerOpen && (
      <div className="st-card" style={{ padding: 12, marginBottom: 10, display: 'grid', gap: 8 }}>
        <strong className="small">{t('assign_pick_published_test')}</strong>
        {publishedTests === null ? (
          <p className="muted small" style={{ margin: 0 }}>{t('loading')}</p>
        ) : publishedTests.length === 0 ? (
          <p className="muted small" style={{ margin: 0 }}>{t('studio_no_tests')}</p>
        ) : (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {publishedTests.slice(0, 12).map((tst) => (
              <button
                key={tst.id}
                type="button"
                className="st-chip"
                onClick={() => {
                  void StudioApi.detail(tst.id).then((d) => {
                    setAssignFor({ id: d.test.id, title: d.test.title, links: d.links, assignments: d.assignments });
                    setPickerOpen(false);
                  });
                }}
              >
                <span>{tst.title}</span>
                <span className="st-pill">{t(`subject_${tst.subject}`, tst.subject)}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    )}
    {!items.length ? <p className="muted">{t(tab === 'lessons' ? 'lesson_empty' : 'group_content_empty', 'No items have been assigned.')}</p>
      : <ul className="group-workspace__content">{items.map((item) => {
        const deep = tab === 'assignments'
          ? (item.test_id
            ? formatTelegramDeepLinks('test', item.test_id)
            : item.essay_topic_id
              ? formatTelegramDeepLinks('essay', item.essay_topic_id)
              : formatTelegramDeepLinks('hw', item.id))
          : null;
        return (
          <li key={item.id}>
            <div className="group-workspace__item-main">
              <strong>{item.lesson__title || item.title}</strong>
              <span className="muted small">{t(`pt_status_${item.status}`, item.status)}
                {item.start_date && ` · ${t('lesson_opens')} ${formatDateDMY(item.start_date)}`}
                {item.due_date && ` · ${formatDateDMY(item.due_date)}`}
                {item.has_attachment && ` · ${t('lesson_has_file')}`}</span>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {tab === 'lessons' && item.lesson_id && <button type="button" className="btn ghost sm" onClick={() => setEditor(item)}>{t('edit')}</button>}
              {tab === 'assignments' && (
                <>
                  <button type="button" className="btn sm" onClick={() => setLiveHwId(item.id)}>
                    <Eye size={13} aria-hidden="true" /> {t('hw_live_open')}
                  </button>
                  {deep && (
                    <button
                      type="button"
                      className="btn sm"
                      onClick={() => {
                        void navigator.clipboard.writeText(deep.startCommand);
                        setCopiedId(item.id);
                        window.setTimeout(() => setCopiedId((p) => (p === item.id ? null : p)), 2000);
                      }}
                    >
                      {copiedId === item.id ? <Check size={13} /> : <Copy size={13} />}{' '}
                      <span className="st-font-mono">{copiedId === item.id ? t('studio_copied') : deep.startCommand}</span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn sm"
                    disabled={remindBusyId === item.id}
                    onClick={() => {
                      setRemindBusyId(item.id);
                      void HomeworkAPI.remindPending(item.id)
                        .then((r) => setNotice(
                          t('assign_remind_sent_summary')
                            .replace('{queued}', String(r.queued_count))
                            .replace('{pending}', String(r.pending_count)),
                        ))
                        .catch((e) => setError(errMessage(e)))
                        .finally(() => setRemindBusyId(null));
                    }}
                  >
                    <Bell size={13} aria-hidden="true" /> {t('assign_send_tg_reminder')}
                  </button>
                </>
              )}
            </div>
          </li>
        );
      })}</ul>}
    {editor && <LessonEditor groupId={groupId} item={editor === 'new' ? null : editor}
      onClose={() => setEditor(null)}
      onSaved={(message) => { setEditor(null); setNotice(message); setReload((n) => n + 1); }} />}
    {liveHwId !== null && <HomeworkLiveBoard homeworkId={liveHwId} onClose={() => setLiveHwId(null)} />}
    {assignFor && (
      <AssignDialog
        testId={assignFor.id}
        testTitle={assignFor.title}
        links={assignFor.links}
        assignments={assignFor.assignments}
        initialGroupId={groupId}
        onClose={() => setAssignFor(null)}
        onAssigned={() => setReload((n) => n + 1)}
      />
    )}
  </div>;
}

function LessonEditor({ groupId, item, onClose, onSaved }: {
  groupId: number; item: ClassroomItem | null; onClose: () => void; onSaved: (message: string) => void;
}) {
  const { t } = useLang();
  const [title, setTitle] = useState(item?.lesson__title ?? '');
  const [body, setBody] = useState(item?.lesson__content_body ?? '');
  const [url, setUrl] = useState(item?.lesson__content_url ?? '');
  const [due, setDue] = useState(() => {
    const next = new Date(Date.now() + 7 * 86400000);
    next.setMinutes(next.getMinutes() - next.getTimezoneOffset());
    return next.toISOString().slice(0, 16);
  });
  const [start, setStart] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [removeFile, setRemoveFile] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const requestId = useRef(makeRequestId());
  const formId = `lesson-editor-${groupId}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    const form = new FormData();
    form.set('title', title);
    form.set('body', body);
    form.set('url', url);
    if (file) form.set('attachment', file);
    try {
      if (item?.lesson_id) {
        if (removeFile) form.set('remove_attachment', 'true');
        await api(`/api/v1/school/lessons/${item.lesson_id}/`, { method: 'PATCH', body: form });
        onSaved(t('lesson_saved'));
      } else {
        form.set('due_date', new Date(due).toISOString());
        if (start) form.set('start_date', new Date(start).toISOString());
        form.set('idempotency_key', requestId.current);
        await api(`/api/v1/school/groups/${groupId}/lessons/`, { method: 'POST', body: form });
        onSaved(t('lesson_published'));
      }
    } catch (err: unknown) {
      setError(errMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return <Modal open title={t(item ? 'lesson_edit' : 'lesson_new')} maxWidth={620}
    onClose={() => { if (!busy) onClose(); }}
    footer={<><button className="btn" type="button" disabled={busy} onClick={onClose}>{t('cancel')}</button>
      <button className="btn primary" type="submit" form={formId} disabled={busy || !title.trim()}>
        {busy ? t('loading') : t(item ? 'save' : 'lesson_publish')}</button></>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <form id={formId} className="pu-form lesson-editor" onSubmit={submit}>
      <label>{t('lesson_title')}
        <input required maxLength={255} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <label>{t('lesson_body')}
        <textarea rows={6} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)} /></label>
      <label>{t('lesson_link')}
        <input type="url" inputMode="url" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
      <label>{t('lesson_file')}
        <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <p className="muted small">{t('lesson_file_private')}</p>
      {item?.has_attachment && <label className="lesson-editor__check">
        <input type="checkbox" checked={removeFile} onChange={(e) => setRemoveFile(e.target.checked)} /> {t('lesson_remove_file')}</label>}
      {!item && <div className="lesson-editor__dates">
        <label>{t('lesson_opens')}
          <input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label>{t('lesson_due')}
          <input type="datetime-local" required value={due} onChange={(e) => setDue(e.target.value)} /></label>
      </div>}
    </form>
  </Modal>;
}

function ClassroomTransfer({ group, onClose, onTransferred }: {
  group: SchoolGroup; onClose: () => void; onTransferred: (message: string) => void;
}) {
  const { t } = useLang();
  const [teachers, setTeachers] = useState<Awaited<ReturnType<typeof Panel.teachers>>['results']>([]);
  const [teacher, setTeacher] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let current = true;
    Panel.teachers().then((data) => { if (current) setTeachers(data.results.filter((item) => item.id !== group.teacher && item.role === 'teacher')); })
      .catch((err: unknown) => { if (current) setError(errMessage(err)); });
    return () => { current = false; };
  }, [group.teacher]);
  return <Modal open title={t('group_transfer_teacher', 'Transfer classroom to another teacher')} subtitle={group.name}
    onClose={() => { if (!busy) onClose(); }}
    footer={<><button className="btn" type="button" disabled={busy} onClick={onClose}>{t('cancel')}</button>
      <button className="btn primary" type="submit" form="classroom-transfer" disabled={busy || !teacher}>{t('save')}</button></>}>
    {error && <Alert tone="danger">{error}</Alert>}
    <p>{t('group_transfer_effect', 'The new teacher will manage this group. Student memberships, results, and assignments stay with the classroom.')}</p>
    <form id="classroom-transfer" className="pu-form" onSubmit={async (event) => {
      event.preventDefault();
      if (busy || !teacher) return;
      setBusy(true);
      try {
        const result = await api<{ message: string }>(`/api/classroom/teacher/groups/${group.id}/transfer/`, {
          method: 'POST', body: JSON.stringify({ new_teacher_id: Number(teacher) }),
        });
        onTransferred(result.message);
      } catch (err) { setError(errMessage(err)); }
      finally { setBusy(false); }
    }}>
      <label>{t('workspace_mode_teacher', 'Teacher')}<select value={teacher} onChange={(event) => setTeacher(event.target.value)}>
        <option value="">{t('select_teacher', 'Select a teacher')}</option>
        {teachers.map((item) => <option key={item.id} value={item.id}>{item.full_name || item.email}</option>)}
      </select></label>
    </form>
  </Modal>;
}
