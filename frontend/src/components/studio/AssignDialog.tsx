import { useEffect, useMemo, useRef, useState } from 'react';
import { Bell, Check, Copy, Eye, QrCode, Send, ShieldCheck, Users, UserCheck, X } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { api } from '../../lib/api';
import { RashApi } from '../../lib/rash';
import { HomeworkAPI } from '../../lib/school';
import { StudioApi, type StudioAssignment, type StudioLinks } from '../../lib/studio';
import {
  formatTelegramDeepLinks,
  validateAssignmentSchedule,
  type DeepLinkKind,
} from '../../lib/assignmentHub';
import ClassroomQrModal from '../ClassroomQrModal';
import HomeworkLiveBoard from '../HomeworkLiveBoard';

interface GroupStudent {
  id: number;
  full_name: string;
  email?: string;
}

interface Group {
  id: number;
  name: string;
  subject?: string;
  student_count?: number;
  telegram_chat_id?: number | null;
  telegram_chat_title?: string;
  students?: GroupStudent[];
}

interface Props {
  testId: number;
  testTitle: string;
  links: StudioLinks;
  assignments: StudioAssignment[];
  rash?: boolean;
  initialGroupId?: number;
  onClose: () => void;
  onAssigned?: (a: StudioAssignment) => void;
}

/** Local "YYYY-MM-DDTHH:mm" for <input type="datetime-local">. */
function localInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function CopyField({ label, value }: { label: string; value: string }) {
  const { t } = useLang();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard blocked: the value stays selectable */
    }
  };
  return (
    <div className="studio-copy">
      <span className="studio-copy__label">{label}</span>
      <div className="studio-copy__row">
        <code className="studio-copy__value">{value}</code>
        <button type="button" className="btn sm" onClick={() => void copy()} aria-label={`${t('studio_copy')}: ${label}`}>
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}{' '}
          {copied ? t('studio_copied') : t('studio_copy')}
        </button>
      </div>
    </div>
  );
}

/** Unified Assignment Hub 2.0 dialog: multi-group, individual students, Telegram link, schedule & tracking. */
export default function AssignDialog({
  testId,
  testTitle,
  links,
  assignments,
  rash = false,
  initialGroupId,
  onClose,
  onAssigned,
}: Props) {
  const { t, lang } = useLang();
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [targetMode, setTargetMode] = useState<'groups' | 'students'>('groups');
  const [selectedGroupIds, setSelectedGroupIds] = useState<number[]>(initialGroupId ? [initialGroupId] : []);
  const [selectedStudentIds, setSelectedStudentIds] = useState<number[]>([]);
  const [studentSearch, setStudentSearch] = useState('');

  const [availableFrom, setAvailableFrom] = useState('');
  const [due, setDue] = useState(() => {
    const d = new Date(Date.now() + 7 * 86_400_000);
    d.setHours(23, 59, 0, 0);
    return localInput(d);
  });
  const [timeLimitMinutes, setTimeLimitMinutes] = useState<string>('');
  const [maxAttempts, setMaxAttempts] = useState<number>(1);
  const [showResultsImmediately, setShowResultsImmediately] = useState<boolean>(true);
  const [unlockRetake, setUnlockRetake] = useState<boolean>(false);

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [list, setList] = useState<StudioAssignment[]>(assignments);
  const [current, setCurrent] = useState<StudioLinks>(links);
  const [qrOpen, setQrOpen] = useState(false);
  const [trackingHomeworkId, setTrackingHomeworkId] = useState<number | null>(null);
  const [summaryPending, setSummaryPending] = useState<number | null>(null);
  const [summaryLang, setSummaryLang] = useState<'uz' | 'ru' | 'en'>(
    lang === 'ru' || lang === 'en' ? lang : 'uz',
  );
  const [summariesSent, setSummariesSent] = useState<number[]>([]);
  const [remindedIds, setRemindedIds] = useState<number[]>([]);
  const [remindPending, setRemindPending] = useState<number | null>(null);
  const [copiedDeepKey, setCopiedDeepKey] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const [minDate] = useState(() => localInput(new Date()));

  useEffect(() => {
    api
      .get<Group[]>('/api/v1/school/groups/')
      .then((g) => {
        const arr = Array.isArray(g) ? g : [];
        setGroups(arr);
        if (arr.length && !initialGroupId) {
          setSelectedGroupIds((prev) => (prev.length === 0 ? [arr[0].id] : prev));
        }
      })
      .catch(() => setGroups([]));
  }, [initialGroupId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && trackingHomeworkId === null) onClose();
    };
    window.addEventListener('keydown', onKey);
    dialogRef.current?.focus();
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, trackingHomeworkId]);

  const allStudents = useMemo(() => {
    const map = new Map<number, GroupStudent & { groupNames: string[] }>();
    for (const g of groups ?? []) {
      for (const st of g.students ?? []) {
        const existing = map.get(st.id);
        if (existing) {
          existing.groupNames.push(g.name);
        } else {
          map.set(st.id, { ...st, groupNames: [g.name] });
        }
      }
    }
    const q = studentSearch.trim().toLowerCase();
    return Array.from(map.values())
      .filter((s) => !q || s.full_name.toLowerCase().includes(q) || (s.email || '').toLowerCase().includes(q))
      .sort((a, b) => a.full_name.localeCompare(b.full_name));
  }, [groups, studentSearch]);

  const toggleGroup = (id: number) => {
    setSelectedGroupIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const toggleStudent = (id: number) => {
    setSelectedStudentIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const queueSummary = async (id: number) => {
    setSummaryPending(id);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.queueGroupSummary(id, true, true, { language: summaryLang, allowAllSubjects: true });
      setSummariesSent((cur) => [...cur, id]);
      setNotice(t('rash_group_summary_queued'));
    } catch {
      setErr(t('rash_group_summary_unavailable'));
    } finally {
      setSummaryPending(null);
    }
  };

  const sendReminder = async (id: number) => {
    setRemindPending(id);
    setErr(null);
    setNotice(null);
    try {
      const res = await HomeworkAPI.remindPending(id);
      setRemindedIds((cur) => [...cur, id]);
      setNotice(
        t('assign_remind_sent_summary')
          .replace('{queued}', String(res.queued_count))
          .replace('{pending}', String(res.pending_count)),
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setRemindPending(null);
    }
  };

  const copyDeepLink = async (kind: DeepLinkKind, id: number) => {
    const deep = formatTelegramDeepLinks(kind, id);
    try {
      await navigator.clipboard.writeText(deep.startCommand);
      setCopiedDeepKey(`${kind}_${id}`);
      window.setTimeout(() => setCopiedDeepKey((p) => (p === `${kind}_${id}` ? null : p)), 2000);
    } catch {
      /* ignore */
    }
  };

  const assign = async () => {
    const groupTargets = targetMode === 'groups' ? selectedGroupIds : [];
    const studentTargets = targetMode === 'students' ? selectedStudentIds : [];
    const parsedLimit = timeLimitMinutes.trim() === '' ? 0 : Number(timeLimitMinutes);

    const validation = validateAssignmentSchedule({
      availableFrom: availableFrom ? new Date(availableFrom).toISOString() : null,
      dueAt: due ? new Date(due).toISOString() : '',
      maxAttempts: Number(maxAttempts),
      timeLimitMinutes: Number.isFinite(parsedLimit) ? Math.floor(parsedLimit) : 0,
      groupIds: groupTargets,
      studentIds: studentTargets,
    });

    if (!validation.valid) {
      setErr(t(`studio_err_${validation.code}`, t('err_retry_js')));
      return;
    }

    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await StudioApi.assign(testId, {
        group_ids: groupTargets,
        student_ids: studentTargets,
        available_from: availableFrom ? new Date(availableFrom).toISOString() : null,
        due_at: new Date(due).toISOString(),
        time_limit_minutes: timeLimitMinutes.trim() === '' ? undefined : Math.max(0, Math.floor(Number(timeLimitMinutes))),
        max_attempts: maxAttempts,
        show_results_immediately: showResultsImmediately,
        unlock_retake: unlockRetake,
      });
      const added = res.assignments && res.assignments.length > 0 ? res.assignments : [res.assignment];
      setList((prev) => {
        const next = [...prev];
        for (const item of added) {
          const idx = next.findIndex((x) => x.id === item.id || (item.group_id && x.group_id === item.group_id && !x.student_id));
          if (idx >= 0) next[idx] = item;
          else next.push(item);
        }
        return next;
      });
      setCurrent({ join_code: res.join_code, access_pin: res.access_pin, tma_link: res.tma_link, web_path: res.web_path });
      setNotice(t('assign_saved_ok'));
      added.forEach((a) => onAssigned?.(a));
    } catch (e) {
      const code = (e as { code?: string }).code;
      setErr(code ? t(`studio_err_${code}`, e instanceof Error ? e.message : undefined) : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const webLink = `${window.location.origin}${current.web_path}`;
  const testCmd = formatTelegramDeepLinks('test', testId);
  const examCmd = formatTelegramDeepLinks('exam', testId);

  return (
    <div className="studio-modal" role="presentation" onClick={onClose}>
      <div
        ref={dialogRef}
        className="studio-modal__card st-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="studio-assign-title"
        tabIndex={-1}
        style={{ maxWidth: 680, padding: 20 }}
        onClick={(e) => e.stopPropagation()}
      >
        <header className="studio-modal__head">
          <div>
            <span className="st-pill st-pill--indigo" style={{ marginBottom: 4 }}>
              {t('assign_hub_badge')}
            </span>
            <h2 id="studio-assign-title">{t('studio_assign_title')}</h2>
            <p className="muted small">{testTitle}</p>
          </div>
          <button type="button" className="studio-icon" onClick={onClose} aria-label={t('close')}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        {groups === null ? (
          <p className="muted">{t('loading')}</p>
        ) : groups.length === 0 ? (
          <p className="muted">{t('studio_no_groups')}</p>
        ) : (
          <div className="studio-assign" style={{ gap: 12 }}>
            {/* Target Mode Switcher: Groups vs Individual Students */}
            <div className="st-chip-row" role="tablist" aria-label={t('assign_target_mode')}>
              <button
                type="button"
                role="tab"
                aria-selected={targetMode === 'groups'}
                className={`st-chip ${targetMode === 'groups' ? 'is-active' : ''}`}
                onClick={() => setTargetMode('groups')}
              >
                <Users size={14} aria-hidden="true" /> {t('assign_target_groups')} ({selectedGroupIds.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={targetMode === 'students'}
                className={`st-chip ${targetMode === 'students' ? 'is-active' : ''}`}
                onClick={() => setTargetMode('students')}
              >
                <UserCheck size={14} aria-hidden="true" /> {t('assign_target_students')} ({selectedStudentIds.length})
              </button>
            </div>

            {targetMode === 'groups' ? (
              <div style={{ display: 'grid', gap: 6 }}>
                <span className="small" style={{ fontWeight: 700 }}>{t('assign_select_groups')}</span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 140, overflowY: 'auto' }}>
                  {groups.map((g) => {
                    const checked = selectedGroupIds.includes(g.id);
                    return (
                      <button
                        key={g.id}
                        type="button"
                        aria-pressed={checked}
                        onClick={() => toggleGroup(g.id)}
                        className={`st-chip ${checked ? 'is-active' : ''}`}
                        style={{ minHeight: 34, padding: '4px 10px', fontSize: 12.5 }}
                      >
                        <span>{checked ? '✓ ' : ''}{g.name}</span>
                        {g.student_count != null && <span className="muted">({g.student_count})</span>}
                        {Boolean(g.telegram_chat_id) && (
                          <span className="st-pill st-pill--emerald" style={{ padding: '1px 6px', fontSize: 10 }}>
                            TG
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div style={{ display: 'grid', gap: 8 }}>
                <input
                  type="search"
                  value={studentSearch}
                  onChange={(e) => setStudentSearch(e.target.value)}
                  placeholder={t('assign_search_student_ph')}
                  style={{ minHeight: 38, borderRadius: 10, padding: '0 12px', border: '1px solid var(--st-border-strong)' }}
                />
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 140, overflowY: 'auto' }}>
                  {allStudents.length === 0 ? (
                    <span className="muted small">{t('assign_no_students_found')}</span>
                  ) : (
                    allStudents.map((st) => {
                      const checked = selectedStudentIds.includes(st.id);
                      return (
                        <button
                          key={st.id}
                          type="button"
                          aria-pressed={checked}
                          onClick={() => toggleStudent(st.id)}
                          className={`st-chip ${checked ? 'is-active' : ''}`}
                          style={{ minHeight: 34, padding: '4px 10px', fontSize: 12.5 }}
                        >
                          {checked ? '✓ ' : ''}{st.full_name}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            )}

            {/* Scheduling & Attempt Controls */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
              <label className="studio-field">
                <span>{t('assign_available_from')}</span>
                <input type="datetime-local" value={availableFrom} onChange={(e) => setAvailableFrom(e.target.value)} />
              </label>
              <label className="studio-field">
                <span>{t('studio_deadline')}</span>
                <input type="datetime-local" value={due} min={minDate} onChange={(e) => setDue(e.target.value)} />
              </label>
              <label className="studio-field">
                <span>{t('assign_time_limit_min')}</span>
                <input
                  type="number"
                  min={0}
                  max={1440}
                  placeholder={t('assign_time_limit_default')}
                  value={timeLimitMinutes}
                  onChange={(e) => setTimeLimitMinutes(e.target.value)}
                />
              </label>
              <label className="studio-field">
                <span>{t('assign_max_attempts')}</span>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={maxAttempts}
                  onChange={(e) => setMaxAttempts(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
                />
              </label>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'center' }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={showResultsImmediately}
                  onChange={(e) => setShowResultsImmediately(e.target.checked)}
                />
                <span>{t('assign_show_results')}</span>
              </label>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={unlockRetake}
                  onChange={(e) => setUnlockRetake(e.target.checked)}
                />
                <span>{t('assign_unlock_retake')}</span>
              </label>
            </div>

            <button
              type="button"
              className="st-btn-3d st-btn-3d--emerald"
              onClick={() => void assign()}
              disabled={
                busy ||
                !due ||
                (targetMode === 'groups' ? selectedGroupIds.length === 0 : selectedStudentIds.length === 0)
              }
            >
              <Send size={16} aria-hidden="true" /> {busy ? t('studio_assigning') : t('studio_assign_btn')}
            </button>
          </div>
        )}

        {err && (
          <p className="studio-err-text" role="alert" style={{ marginTop: 8 }}>
            {err}
          </p>
        )}
        {notice && (
          <p className="small" role="status" style={{ color: 'var(--st-emerald)', fontWeight: 700, marginTop: 8 }}>
            ✓ {notice}
          </p>
        )}

        {list.length > 0 && (
          <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <strong style={{ fontSize: 13.5 }}>{t('assign_active_list')} ({list.length})</strong>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                <span className="muted">{t('tgp_summary_lang')}:</span>
                <select
                  value={summaryLang}
                  onChange={(e) => setSummaryLang(e.target.value as 'uz' | 'ru' | 'en')}
                  style={{ minHeight: 28, borderRadius: 8, padding: '0 6px', fontSize: 12 }}
                >
                  <option value="uz">UZ</option>
                  <option value="ru">RU</option>
                  <option value="en">EN</option>
                </select>
              </label>
            </div>

            <ul className="studio-assigned" style={{ gap: 8 }}>
              {list.map((a) => (
                <li key={a.id} style={{ display: 'grid', gap: 6, padding: '10px 12px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div>
                      <strong>{a.group_name || a.student_name || `#${a.id}`}</strong>
                      <div className="muted small">
                        {t('studio_due_at').replace('{date}', new Date(a.due_at).toLocaleString())} ·{' '}
                        {t('studio_students_n').replace('{n}', String(a.student_count))}
                        {a.max_attempts ? ` · ${a.max_attempts}x` : ''}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="btn sm"
                        onClick={() => setTrackingHomeworkId(a.id)}
                      >
                        <Eye size={13} aria-hidden="true" /> {t('hw_live_open')}
                      </button>
                      <button
                        type="button"
                        className="btn sm"
                        disabled={remindPending !== null || remindedIds.includes(a.id)}
                        onClick={() => void sendReminder(a.id)}
                      >
                        <Bell size={13} aria-hidden="true" />{' '}
                        {remindedIds.includes(a.id) ? t('assign_reminded') : t('assign_send_tg_reminder')}
                      </button>
                      {(rash || a.telegram_linked) && a.group_id && (
                        <button
                          className="btn sm"
                          type="button"
                          disabled={summaryPending !== null || summariesSent.includes(a.id)}
                          onClick={() => void queueSummary(a.id)}
                        >
                          {t(summariesSent.includes(a.id) ? 'rash_group_summary_queued' : 'rash_group_summary')}
                        </button>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <ShieldCheck size={13} aria-hidden="true" style={{ color: 'var(--st-emerald)' }} />
              {t('tgp_privacy_badge')}
            </span>
          </div>
        )}

        <div className="studio-share">
          {current.join_code && <CopyField label={t('studio_join_code')} value={current.join_code} />}
          {current.access_pin && <CopyField label={t('studio_pin')} value={current.access_pin} />}
          <CopyField label={t('studio_tma_link')} value={current.tma_link} />
          <CopyField label={t('studio_web_link')} value={webLink} />
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 6 }}>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
              onClick={() => setQrOpen(true)}
            >
              <QrCode size={15} aria-hidden="true" />
              <span>{t('x_class_qr')}</span>
            </button>
            <button
              type="button"
              className="btn sm"
              onClick={() => void copyDeepLink('test', testId)}
            >
              {copiedDeepKey === `test_${testId}` ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}{' '}
              <span className="st-font-mono">{testCmd.startCommand}</span>
            </button>
            <button
              type="button"
              className="btn sm"
              onClick={() => void copyDeepLink('exam', testId)}
            >
              {copiedDeepKey === `exam_${testId}` ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}{' '}
              <span className="st-font-mono">{examCmd.startCommand}</span>
            </button>
            <a className="btn sm" href={current.tma_link} target="_blank" rel="noreferrer">
              {t('studio_open_telegram')}
            </a>
          </div>
        </div>

        <ClassroomQrModal
          isOpen={qrOpen}
          onClose={() => setQrOpen(false)}
          title={testTitle}
          code={current.join_code || current.access_pin}
          webUrl={webLink}
          tmaUrl={current.tma_link}
        />

        {trackingHomeworkId !== null && (
          <HomeworkLiveBoard homeworkId={trackingHomeworkId} onClose={() => setTrackingHomeworkId(null)} />
        )}
      </div>
    </div>
  );
}
