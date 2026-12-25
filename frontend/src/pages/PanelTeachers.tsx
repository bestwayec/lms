import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Building2, Ellipsis, GraduationCap, Plus, Search, Users } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { Dropdown, Modal } from '../components/ui';
import PermanentDeletionReview from './PermanentDeletionReview';
import { useToast } from '../context/toastState';
import { useLang } from '../i18n/LangContext';
import { isPlatformAdmin, TeacherManagementApi, type TeacherManagementItem } from '../lib/api';
import { STUDIO_SUBJECTS } from '../lib/studio';
import PanelTeacherTitulToggle from '../components/panel/PanelTeacherTitulToggle';

type Teacher = TeacherManagementItem;
type Branch = NonNullable<Teacher['branch']>;
type CenterOption = { id: number; name: string; slug: string };
type Dialog = { kind: 'new' } | { kind: 'edit' | 'details' | 'status' | 'delete'; teacher: Teacher };

export default function PanelTeachers() {
  const { t } = useLang();
  const { user: actor } = useAuth();
  const { error: showError, success: showSuccess } = useToast();
  const navigate = useNavigate();
  const platformAdmin = isPlatformAdmin(actor);
  const [data, setData] = useState<{ results: Teacher[]; branches: Branch[]; centers?: CenterOption[] }>();
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [branch, setBranch] = useState('');
  const [subject, setSubject] = useState('');
  const [dialog, setDialog] = useState<Dialog>();
  const [temporaryPassword, setTemporaryPassword] = useState('');
  const [saving, setSaving] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let current = true;
    TeacherManagementApi.list().then((result) => {
      if (current) { setData(result); setError(''); }
    }).catch((err: unknown) => {
      if (current) setError(err instanceof Error ? err.message : t('error'));
    });
    return () => { current = false; };
  }, [revision, t]);

  const save = useCallback(async (payload: Parameters<typeof TeacherManagementApi.assign>[0]) => {
    setSaving(true);
    try {
      const response = await TeacherManagementApi.assign(payload);
      if (response.temporary_password) setTemporaryPassword(response.temporary_password);
      setDialog(undefined);
      setRevision((value) => value + 1);
      showSuccess(t('pu_saved', 'Changes saved.'));
    } catch (err: unknown) {
      showError(err instanceof Error ? err.message : t('error'));
    } finally {
      setSaving(false);
    }
  }, [showError, showSuccess, t]);

  const query = search.trim().toLocaleLowerCase();
  const teachers = (data?.results || []).filter((teacher) => {
    // Hide pure Admin accounts unless explicitly active teachers or leading groups.
    const isPureAdmin = (teacher.role === 'admin' || teacher.role === 'superadmin') && teacher.groups_count === 0;
    if (isPureAdmin) return false;
    return (
      (!query || [teacher.name, teacher.email, teacher.branch?.name, teacher.center_name].some((name) => name?.toLocaleLowerCase().includes(query))) &&
      (!branch || String(teacher.branch?.id) === branch) && (!subject || teacher.subject === subject)
    );
  });
  const labelSubject = (value: string) => t(`studio_subject_${value}`, value);
  const statusLabel = (teacher: Teacher) => t(teacher.is_active ? 'panel_active' : 'panel_blocked');
  const current = dialog && 'teacher' in dialog ? dialog.teacher : undefined;
  const userRoute = (teacher: Teacher) => `/panel/users?q=${encodeURIComponent(teacher.email)}`;
  const groupRoute = (id: number) => platformAdmin ? `/panel/groups/manage/${id}` : `/groups/manage/${id}`;
  const close = () => { if (!saving) setDialog(undefined); };

  return <div className="pu-page gx-teachers-page">
    <header className="gx-page-header">
      <h1>{t('manage_teachers')}</h1>
      <button type="button" className="btn primary" onClick={() => setDialog({ kind: 'new' })}>
        <Plus size={17} aria-hidden />{t('next92_add_teacher')}
      </button>
    </header>
    <div className="gx-management-filters gx-teacher-filters" role="group" aria-label={t('next92_filters')}>
      <label className="gx-management-filters__search">{t('converter_teacher_search')}
        <span><Search size={16} aria-hidden /><input type="search" placeholder={t('converter_teacher_search_hint')}
          value={search} onChange={(event) => setSearch(event.target.value)} /></span>
      </label>
      <label>{t('next93_branch')}
        <select value={branch} onChange={(event) => setBranch(event.target.value)}>
          <option value="">{t('next93_all_branches')}</option>
          {data?.branches.map((item) => <option key={item.id} value={String(item.id)}>{item.name} [{item.branch_code}]</option>)}
        </select>
      </label>
      <label>{t('subject')}
        <select value={subject} onChange={(event) => setSubject(event.target.value)}>
          <option value="">{t('next93_all_subjects')}</option>
          {STUDIO_SUBJECTS.map((key) => <option value={key} key={key}>{labelSubject(key)}</option>)}
        </select>
      </label>
    </div>
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">{t('loading')}</p>
      : !teachers.length ? <p className="g-empty">{t('next93_no_teachers')}</p>
      : <div className="gx-teacher-roster">
        {teachers.map((teacher) => {
          const editable = teacher.role === 'teacher' && !teacher.is_system_account;
          return <article key={teacher.id} className="gx-teacher-record">
            <div className="gx-teacher-record__identity">
              <span className="gx-teacher-record__icon"><GraduationCap size={19} aria-hidden /></span>
              <div>
                <h2><button type="button" onClick={() => setDialog({ kind: 'details', teacher })}>{teacher.name}</button></h2>
                <small>{teacher.email}</small>
              </div>
            </div>
            <div className="gx-teacher-record__branch">
              <strong>{labelSubject(teacher.subject)}</strong>
              <small>
                <Building2 size={13} aria-hidden />
                {teacher.center_name ? `${teacher.center_name} · ` : ''}
                {teacher.branch?.name || t('next93_no_branch')}
              </small>
            </div>
            <dl className="gx-teacher-record__metrics tabular-nums">
              <div><dt>{t('groups')}</dt><dd>{teacher.groups_count}</dd></div>
              <div><dt>{t('panel_total_students', 'Students')}</dt><dd>{teacher.students_count}</dd></div>
            </dl>
            <span className={`badge ${teacher.is_active ? 'green' : 'rose'}`}>{statusLabel(teacher)}</span>
            {platformAdmin && teacher.is_active && <PanelTeacherTitulToggle teacherId={teacher.id} />}
            <Dropdown trigger={<span className="btn sm" aria-label={t('pt_col_actions')}><Ellipsis size={17} aria-hidden /></span>}
              items={[
                { id: 'details', label: t('next93_teacher_details'), onClick: () => setDialog({ kind: 'details', teacher }) },
                ...(editable ? [
                  { id: 'edit', label: t('next93_edit_teacher'), onClick: () => setDialog({ kind: 'edit', teacher }) },
                  { id: 'status', label: t(teacher.is_active ? 'panel_block' : 'panel_unblock'), danger: teacher.is_active,
                    onClick: () => setDialog({ kind: 'status', teacher }) },
                ] : []),
                ...(platformAdmin ? [{ id: 'lifecycle', label: t('next93_account_lifecycle'), onClick: () => navigate(userRoute(teacher)) }] : []),
                ...(actor?.is_superuser && actor.id !== teacher.id && !teacher.is_system_account
                  ? [{ id: 'delete', label: t('delete', 'O‘chirish'), danger: true, onClick: () => setDialog({ kind: 'delete', teacher }) }]
                  : []),
              ]} />
          </article>;
        })}
      </div>}
    {dialog?.kind === 'details' && current && <Modal open title={t('next93_teacher_details')} subtitle={current.name} onClose={close}
      footer={platformAdmin && <Link className="btn secondary" to={userRoute(current)}>{t('next93_account_lifecycle')}</Link>}>
      <dl className="pt-preview">
        <dt>{t('email')}</dt><dd>{current.email}</dd>
        {current.phone && <><dt>{t('tf_phone')}</dt><dd>{current.phone}</dd></>}
        <dt>{t('eco_teacher_center', 'O‘quv markazi')}</dt><dd>{current.center_name || t('eco_teacher_no_center', 'Markaz biriktirilmagan')}</dd>
        <dt>{t('status_header')}</dt><dd>{statusLabel(current)}</dd>
        <dt>{t('panel_total_students', 'Students')}</dt><dd>{current.students_count}</dd>
      </dl>
      <h3>{t('groups')}</h3>
      {current.groups.length ? <ul className="gx-teacher-groups">{current.groups.map((group) => <li key={group.id}>
        <Link to={groupRoute(group.id)}>{group.name}</Link>
        <span><Users size={15} aria-hidden />{group.student_count}<span className="sr-only">{t('panel_total_students', 'Students')}</span></span>
      </li>)}</ul> : <p className="muted">{t('tma_no_hw_yet')}</p>}
    </Modal>}
    {dialog?.kind === 'status' && current && <Modal open title={t(current.is_active ? 'panel_block' : 'panel_unblock')} subtitle={current.name}
      onClose={close} footer={<>
        <button className="btn secondary" type="button" onClick={close}>{t('pt_cancel')}</button>
        <button className={`btn ${current.is_active ? 'danger' : 'primary'}`} type="button" disabled={saving}
          onClick={() => void save({
            teacher_id: current.id, branch_id: null, subject: '',
            can_create_test: current.can_create_test, can_create_essay_topic: current.can_create_essay_topic, is_active: !current.is_active,
          })}>{t(current.is_active ? 'panel_block' : 'panel_unblock')}</button>
      </>}>
      <p>{t(current.is_active ? 'panel_confirm_block' : 'panel_confirm_unblock')}</p>
    </Modal>}
    {(dialog?.kind === 'new' || dialog?.kind === 'edit') && <TeacherEditor teacher={current}
      branches={data?.branches ?? []} centers={data?.centers ?? []} global={platformAdmin} busy={saving} onClose={close} save={save} />}
    {dialog?.kind === 'delete' && current && (
      <PermanentDeletionReview
        resource="account"
        target={{ id: current.id, title: current.name || current.email }}
        onClose={close}
        onDeleted={() => {
          setDialog(undefined);
          setRevision((value) => value + 1);
          showSuccess(t('pu_deleted', "O'chirildi"));
        }}
      />
    )}
    {temporaryPassword && <Modal open title={t('next93_temporary_password')} onClose={() => setTemporaryPassword('')}
      footer={<button className="btn primary" type="button" onClick={() => setTemporaryPassword('')}>{t('close')}</button>}>
      <p>{t('next93_password_hint')}</p><code className="gx-teacher-password">{temporaryPassword}</code>
    </Modal>}
  </div>;
}

function TeacherEditor({ teacher, branches, centers, global, busy, onClose, save }: {
  teacher?: Teacher; branches: Branch[]; centers: CenterOption[]; global: boolean; busy: boolean; onClose: () => void;
  save: (payload: Parameters<typeof TeacherManagementApi.assign>[0]) => Promise<void>;
}) {
  const { t } = useLang();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (key: string) => String(form.get(key) || '').trim();
    const branch = field('branch');
    const center = field('center_id');
    void save({
      teacher_id: teacher?.id, name: field('name'), email: field('email'), phone: field('phone'),
      password: teacher ? undefined : field('password') || undefined,
      branch_id: branch ? Number(branch) : teacher?.branch && global ? 0 : null,
      ...(global ? { center_id: center ? Number(center) : 0 } : {}),
      subject: field('subject'), can_create_test: form.has('tests'), can_create_essay_topic: form.has('essays'),
      is_active: form.has('active'),
    });
  }
  return <Modal open title={t(teacher ? 'next93_edit_teacher' : 'next92_add_teacher')} onClose={onClose}
    footer={<>
      <button className="btn secondary" type="button" onClick={onClose} disabled={busy}>{t('pt_cancel')}</button>
      <button className="btn primary" type="submit" form="teacher-settings" disabled={busy}>{busy ? t('loading') : t('save')}</button>
    </>}>
    <form className="pu-form" id="teacher-settings" onSubmit={submit}>
      <label>{t('email')}<input name="email" type="email" required readOnly={Boolean(teacher)} defaultValue={teacher?.email} /></label>
      <label>{t('name', 'Name')}<input name="name" defaultValue={teacher?.name === teacher?.email ? undefined : teacher?.name} /></label>
      <label>{t('tf_phone')}<input name="phone" type="tel" defaultValue={teacher?.phone} /></label>
      {!teacher && <label>{t('password')}<input name="password" type="password" autoComplete="new-password"
        placeholder={t('next93_password_optional')} /></label>}
      {global && (
        <label>{t('eco_teacher_center', 'O‘quv markazi')}
          <select name="center_id" defaultValue={teacher?.center_id ? String(teacher.center_id) : ''}>
            <option value="">{t('eco_teacher_no_center', 'Markaz biriktirilmagan')}</option>
            {centers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
      )}
      <label>{t('next93_branch')}<select name="branch" required={!global} defaultValue={teacher?.branch?.id ?? (global ? '' : branches[0]?.id)}>
        {global && <option value="">{t('next93_no_branch')}</option>}
        {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>{t('subject')}<select name="subject" defaultValue={teacher?.subject || 'uzbek'}>
        {STUDIO_SUBJECTS.map((key) => <option key={key} value={key}>{t(`studio_subject_${key}`, key)}</option>)}
      </select></label>
      <label className="gx-check"><input name="tests" type="checkbox" defaultChecked={teacher?.can_create_test ?? true} />{t('next93_teacher_test_permission')}</label>
      <label className="gx-check"><input name="essays" type="checkbox" defaultChecked={teacher?.can_create_essay_topic ?? true} />{t('next93_teacher_essay_permission')}</label>
      <label className="gx-check"><input name="active" type="checkbox" defaultChecked={teacher?.is_active ?? true} />{t('panel_active')}</label>
    </form>
  </Modal>;
}
