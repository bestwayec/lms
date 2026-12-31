import { useCallback, useEffect, useState } from 'react';
import {
  Download,
  FlaskConical,
  Lock,
  Pause,
  Play,
  Plus,
  Radio,
  Shield,
  Square,
  Unlock,
  UserX,
} from 'lucide-react';
import ClassroomShareCard from '../components/ClassroomShareCard';
import RaschLeaderboardCard, { type RaschLeaderboardRow } from '../components/RaschLeaderboardCard';
import ExamDurationPicker from '../ecosystem/ExamDurationPicker';
import PostExamInsightsCard from '../ecosystem/PostExamInsightsCard';
import { formatCountdownLabel } from '../ecosystem/durationHelpers';
import { api, getTokens } from '../lib/api';
import { formatOwnerLabel } from '../lib/displayIdentity';
import { buildLiveJoinUrl } from '../lib/shareHelpers';
import { useLang } from '../i18n/LangContext';

interface LiveSessionRow {
  id: number;
  pin_code: string;
  title: string;
  subject_code: string;
  status: string;
  group_id?: number | null;
  group_name?: string;
  host_teacher_id?: number;
  host_teacher_name?: string;
  duration_minutes: number | null;
  is_untimed: boolean;
  participant_count: number;
}

interface HostSnapshot {
  session_id: number;
  pin_code: string;
  test_id: number;
  group_id?: number | null;
  group_name?: string;
  host_teacher_id?: number;
  host_teacher_name?: string;
  title: string;
  subject_code: string;
  status: string;
  duration_minutes: number | null;
  is_untimed: boolean;
  remaining_seconds: number | null;
  is_paused: boolean;
  reveal_answers: boolean;
  total_questions: number;
  roster: Array<{
    id: number;
    user_id: number;
    display_name: string;
    status: string;
    answered_count: number;
    total_questions: number;
  }>;
  calibration_summary: {
    calibration_mode?: string;
    has_essay?: boolean;
    date_dmy?: string;
    grade_distribution?: Record<string, number>;
    leaderboard?: RaschLeaderboardRow[];
  };
  broken_key_items: Array<{ label: string; outfit_mnsq: number; r_pb: number }>;
}

interface TestOption {
  id: number;
  title: string;
}

export default function LiveHostConsole({
  superadminMode = false,
  initialPin = null,
}: {
  superadminMode?: boolean;
  initialPin?: string | null;
}) {
  const { t, lang } = useLang();
  const [sessions, setSessions] = useState<LiveSessionRow[]>([]);
  const [tests, setTests] = useState<TestOption[]>([]);
  const [activePin, setActivePin] = useState<string | null>(() => {
    if (initialPin) return initialPin;
    try {
      const qsPin = new URLSearchParams(window.location.search).get('pin');
      return qsPin && /^\d{6}$/.test(qsPin.trim()) ? qsPin.trim() : null;
    } catch {
      return null;
    }
  });
  const [snapshot, setSnapshot] = useState<HostSnapshot | null>(null);
  const [creating, setCreating] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [newTestId, setNewTestId] = useState<number | ''>('');
  const [newTitle, setNewTitle] = useState('');
  const [durationMinutes, setDurationMinutes] = useState<number | null>(120);
  const [isUntimed, setIsUntimed] = useState(false);
  const [shuffleQ, setShuffleQ] = useState(true);
  const [shuffleO, setShuffleO] = useState(true);
  const [revealAnswers, setRevealAnswers] = useState(false);
  const [customAddMin, setCustomAddMin] = useState(15);
  const [notice, setNotice] = useState('');
  const [err, setErr] = useState('');

  useEffect(() => {
    if (initialPin) setActivePin(initialPin);
  }, [initialPin]);

  const statusLabel = (raw: string) => t(`eco_live_st_${raw}`, raw);
  const participantStatusLabel = (raw: string) => t(`eco_live_p_${raw}`, raw);

  const loadSessions = useCallback(async () => {
    try {
      const res = await api<{ results: LiveSessionRow[] }>('/api/v1/ecosystem/live/sessions/');
      setSessions(res.results || []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    }
  }, [t]);

  const loadHost = useCallback(async (pin: string) => {
    try {
      const snap = await api<HostSnapshot>(`/api/v1/ecosystem/live/sessions/${pin}/host/`);
      setSnapshot(snap);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    }
  }, [t]);

  useEffect(() => {
    let alive = true;
    api<{ results: LiveSessionRow[] }>('/api/v1/ecosystem/live/sessions/')
      .then((res) => {
        if (!alive) return;
        const list = res.results || [];
        setSessions(list);
        if (list[0]) setActivePin((prev) => prev || list[0].pin_code);
      })
      .catch(() => undefined);
    api<{ results?: TestOption[] }>('/api/tests/')
      .then((res) => {
        if (!alive) return;
        const list = res.results || [];
        setTests(list);
        if (list[0]) setNewTestId((prev) => prev || list[0].id);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!activePin) return;
    let alive = true;
    const poll = () => {
      api<HostSnapshot>(`/api/v1/ecosystem/live/sessions/${activePin}/host/`)
        .then((snap) => {
          if (alive) setSnapshot(snap);
        })
        .catch(() => undefined);
    };
    poll();
    const id = setInterval(poll, 5000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [activePin]);

  const handleCreate = async () => {
    if (!newTestId) return;
    setCreating(true);
    setErr('');
    try {
      const snap = await api<HostSnapshot>('/api/v1/ecosystem/live/sessions/', {
        method: 'POST',
        body: JSON.stringify({
          test_id: Number(newTestId),
          title: newTitle,
          duration_minutes: isUntimed ? null : durationMinutes,
          is_untimed: isUntimed,
          shuffle_questions: shuffleQ,
          shuffle_options: shuffleO,
          reveal_answers: revealAnswers,
        }),
      });
      setSnapshot(snap);
      setActivePin(snap.pin_code);
      setShowCreate(false);
      await loadSessions();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    } finally {
      setCreating(false);
    }
  };

  const runControl = async (action: string, extra?: { minutes?: number; participant_id?: number }) => {
    if (!activePin) return;
    setErr('');
    try {
      const snap = await api<HostSnapshot>(`/api/v1/ecosystem/live/sessions/${activePin}/control/`, {
        method: 'POST',
        body: JSON.stringify({ action, ...extra }),
      });
      setSnapshot(snap);
      setNotice(`${t('eco_live_action_ok', 'Amal bajarildi')} (${statusLabel(snap.status)})`);
      void loadSessions();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    }
  };

  const handleCalibrate = async () => {
    if (!activePin) return;
    setErr('');
    try {
      await api(`/api/v1/ecosystem/live/sessions/${activePin}/calibrate/`, { method: 'POST' });
      setNotice(t('eco_live_calibrated_ok', 'Rasch kalibratsiya yakunlandi'));
      await loadHost(activePin);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error', 'Xato'));
    }
  };

  const handleExport = async () => {
    if (!activePin) return;
    const { access } = getTokens();
    const headers: Record<string, string> = { 'Accept-Language': lang };
    if (access) headers.Authorization = `Bearer ${access}`;
    const res = await fetch(`/api/v1/ecosystem/live/sessions/${activePin}/export-excel/`, {
      headers,
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `grandec_live_${activePin}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className={superadminMode ? 'space-y-4' : 'max-w-5xl mx-auto px-3 sm:px-4 py-4 space-y-4'}>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <Radio size={22} className="text-amber-500" aria-hidden />
          <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-slate-100 m-0">
            {t('eco_live_host_title', 'PIN Live boshqaruv paneli')}
          </h1>
          {superadminMode && (
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-500/12 text-indigo-700 dark:text-indigo-300 border border-indigo-500/25 px-2.5 py-0.5 text-xs font-bold">
              <Shield size={12} aria-hidden />
              <span>{t('eco_live_superadmin_badge', 'Platforma nazorati (barcha ustozlar)')}</span>
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs sm:text-sm font-bold px-4 py-2 cursor-pointer"
        >
          <Plus size={15} aria-hidden /> {t('eco_live_create_btn', 'Yangi sessiya')}
        </button>
      </header>

      {err && <div role="alert" className="rounded-xl bg-rose-500/10 border border-rose-500/30 px-3 py-2 text-xs font-bold text-rose-700 dark:text-rose-300">{err}</div>}
      {notice && <div role="status" className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 px-3 py-2 text-xs font-bold text-emerald-700 dark:text-emerald-300">{notice}</div>}

      {showCreate && (
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <label className="block">
              <span className="font-bold block mb-1">{t('tests', 'Test')}</span>
              <select
                value={newTestId}
                onChange={(e) => setNewTestId(Number(e.target.value))}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              >
                {tests.map((test) => (
                  <option key={test.id} value={test.id}>{test.title}</option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="font-bold block mb-1">{t('eco_live_session_title', 'Sessiya nomi')}</span>
              <input
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
              />
            </label>
          </div>

          <ExamDurationPicker
            valueMinutes={durationMinutes}
            isUntimed={isUntimed}
            onChange={({ durationMinutes: d, isUntimed: u }) => {
              setDurationMinutes(d);
              setIsUntimed(u);
            }}
          />

          <div className="flex flex-wrap gap-4 text-xs font-semibold">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={shuffleQ} onChange={(e) => setShuffleQ(e.target.checked)} />
              <span>{t('eco_live_shuffle_q', 'Savollarni aralashtirish')}</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={shuffleO} onChange={(e) => setShuffleO(e.target.checked)} />
              <span>{t('eco_live_shuffle_o', 'Variantlarni aralashtirish')}</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={revealAnswers} onChange={(e) => setRevealAnswers(e.target.checked)} />
              <span>{t('eco_live_reveal_answers', 'Javoblarni yakunda ko‘rsatish')}</span>
            </label>
          </div>

          <button
            type="button"
            disabled={creating || !newTestId}
            onClick={() => void handleCreate()}
            className="rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold px-4 py-2 cursor-pointer"
          >
            {creating ? t('saving', 'Saqlanmoqda...') : t('eco_live_start_lobby', 'Lobi ochish')}
          </button>
        </section>
      )}

      {sessions.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400 m-0">
          {t('eco_live_no_sessions', 'Hozircha PIN Live sessiyalar yo‘q.')}
        </p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {sessions.slice(0, superadminMode ? 24 : 8).map((s) => (
            <button
              key={s.pin_code}
              type="button"
              onClick={() => setActivePin(s.pin_code)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border cursor-pointer tabular-nums ${
                activePin === s.pin_code
                  ? 'bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 border-transparent'
                  : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
              }`}
            >
              {s.pin_code} · {statusLabel(s.status)} ({s.participant_count})
              {superadminMode && s.host_teacher_name ? ` · ${formatOwnerLabel(s.host_teacher_name, t('tg_user_badge'))}` : ''}
            </button>
          ))}
        </div>
      )}

      {snapshot && (
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-xs font-bold uppercase text-slate-500">
                {statusLabel(snapshot.status)}
                {snapshot.host_teacher_name
                  ? ` · ${t('eco_live_host_teacher', 'Ustoz')}: ${formatOwnerLabel(snapshot.host_teacher_name, t('tg_user_badge'))}`
                  : ''}
                {snapshot.group_name ? ` · ${snapshot.group_name}` : ''}
              </div>
              <div className="text-4xl font-black tracking-[0.2em] tabular-nums text-emerald-600 dark:text-emerald-400">
                {snapshot.pin_code}
              </div>
            </div>
            <div className="text-right tabular-nums">
              <div className="text-xs font-bold text-slate-500">{t('eco_dur_picker_label', 'Vaqt')}</div>
              <div className="text-2xl font-black">
                {formatCountdownLabel(snapshot.remaining_seconds, snapshot.is_untimed)}
              </div>
            </div>
          </div>

          {/* Client-side SVG QRCode + 1-click Copy Link & Telegram Share */}
          <ClassroomShareCard
            joinUrl={buildLiveJoinUrl(snapshot.pin_code)}
            telegramText={t('share_live_tg_text')
              .replace('{title}', snapshot.title || t('eco_live_title'))
              .replace('{pin}', snapshot.pin_code)}
            codeLabel={`PIN ${snapshot.pin_code}`}
            heading={t('share_classroom_title')}
            onCopied={() => setNotice(t('share_copied_toast'))}
          />

          <div className="flex flex-wrap gap-2 items-center">
            {(snapshot.status === 'LOBBY_OPEN' || snapshot.status === 'LOBBY_LOCKED') && (
              <>
                <button type="button" onClick={() => void runControl('start')} className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 text-white text-xs font-bold px-3.5 py-2 cursor-pointer">
                  <Play size={13} aria-hidden /> {t('eco_live_start_exam', 'Boshlash')}
                </button>
                <button type="button" onClick={() => void runControl(snapshot.status === 'LOBBY_OPEN' ? 'lock_lobby' : 'unlock_lobby')} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold px-3 py-2 cursor-pointer">
                  {snapshot.status === 'LOBBY_OPEN' ? <Lock size={13} aria-hidden /> : <Unlock size={13} aria-hidden />}
                  <span>{snapshot.status === 'LOBBY_OPEN' ? t('eco_live_lock', 'Lobini yopish') : t('eco_live_unlock', 'Lobini ochish')}</span>
                </button>
              </>
            )}
            {snapshot.status === 'RUNNING' && (
              <button type="button" onClick={() => void runControl('pause')} className="inline-flex items-center gap-1.5 rounded-xl border border-amber-500/40 bg-amber-500/10 text-xs font-bold px-3 py-2 cursor-pointer">
                <Pause size={13} aria-hidden /> {t('eco_tc_pause', 'Pauza')}
              </button>
            )}
            {snapshot.status === 'PAUSED' && (
              <button type="button" onClick={() => void runControl('resume')} className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 text-xs font-bold px-3 py-2 cursor-pointer">
                <Play size={13} aria-hidden /> {t('eco_tc_resume', 'Davom ettirish')}
              </button>
            )}
            {(snapshot.status === 'RUNNING' || snapshot.status === 'PAUSED') && (
              <>
                <button type="button" onClick={() => void runControl('add_minutes', { minutes: 5 })} className="rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold px-3 py-2 cursor-pointer">+5</button>
                <button type="button" onClick={() => void runControl('add_minutes', { minutes: 10 })} className="rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold px-3 py-2 cursor-pointer">+10</button>
                <div className="inline-flex items-center gap-1">
                  <input
                    type="number"
                    min={1}
                    max={180}
                    value={customAddMin}
                    onChange={(e) => setCustomAddMin(Math.max(1, Math.min(180, Number(e.target.value) || 5)))}
                    aria-label={t('eco_tc_add_custom', 'Qo‘shimcha daqiqa')}
                    className="w-14 rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-xs font-bold tabular-nums"
                  />
                  <button
                    type="button"
                    onClick={() => void runControl('add_minutes', { minutes: customAddMin })}
                    className="rounded-xl bg-indigo-600 text-white text-xs font-bold px-2.5 py-2 cursor-pointer"
                  >
                    +{customAddMin}
                  </button>
                </div>
                <button type="button" onClick={() => void runControl('end_session')} className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 text-white text-xs font-bold px-3.5 py-2 cursor-pointer">
                  <Square size={12} aria-hidden /> {t('eco_live_end_btn', 'Sessiyani yakunlash')}
                </button>
              </>
            )}
            <button type="button" onClick={() => void runControl('toggle_reveal_answers')} className="rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold px-3 py-2 cursor-pointer">
              {snapshot.reveal_answers ? t('eco_live_reveal_on', 'Javoblar ochiq') : t('eco_live_reveal_off', 'Javoblar yopiq')}
            </button>
            {(snapshot.status === 'ENDED' || snapshot.status === 'CALIBRATED') && (
              <>
                <button type="button" onClick={() => void handleCalibrate()} className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 text-white text-xs font-bold px-3.5 py-2 cursor-pointer">
                  <FlaskConical size={13} aria-hidden /> {t('eco_live_calibrate_btn', 'Rasch bilan kalibrlash')}
                </button>
                <button type="button" onClick={() => void handleExport()} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold px-3 py-2 cursor-pointer">
                  <Download size={13} aria-hidden /> Excel (.xlsx)
                </button>
              </>
            )}
          </div>

          {(snapshot.status === 'ENDED' || snapshot.status === 'CALIBRATED') &&
            (snapshot.calibration_summary?.leaderboard?.length ?? 0) > 0 && (
              <RaschLeaderboardCard
                title={snapshot.title}
                teacherName={
                  snapshot.host_teacher_name
                    ? formatOwnerLabel(snapshot.host_teacher_name, t('tg_user_badge'))
                    : undefined
                }
                groupName={snapshot.group_name}
                dateDmy={snapshot.calibration_summary?.date_dmy}
                hasEssay={Boolean(snapshot.calibration_summary?.has_essay)}
                rows={snapshot.calibration_summary.leaderboard || []}
                gradeDistribution={snapshot.calibration_summary?.grade_distribution}
                testId={snapshot.test_id}
                groupId={snapshot.group_id ?? null}
                sessionId={snapshot.session_id}
                canExport
              />
            )}

          {(snapshot.status === 'ENDED' || snapshot.status === 'CALIBRATED') && snapshot.group_id ? (
            <PostExamInsightsCard
              groupId={snapshot.group_id}
              testId={snapshot.test_id}
              liveSessionId={snapshot.session_id}
            />
          ) : null}

          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse tabular-nums">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-left">
                  <th className="py-2 pr-3">{t('grasch_col_name', 'Ism')}</th>
                  <th className="py-2 pr-3">{t('eco_live_status', 'Holat')}</th>
                  <th className="py-2 pr-3">{t('eco_live_progress', 'Progress')}</th>
                  <th className="py-2 text-right">{t('actions', 'Amal')}</th>
                </tr>
              </thead>
              <tbody>
                {snapshot.roster.map((p) => (
                  <tr key={p.id} className="border-b border-slate-100 dark:border-slate-800/60">
                    <td className="py-2 pr-3 font-bold">
                      {formatOwnerLabel(p.display_name, t('tg_user_badge'))}
                    </td>
                    <td className="py-2 pr-3">{participantStatusLabel(p.status)}</td>
                    <td className="py-2 pr-3">{p.answered_count}/{p.total_questions}</td>
                    <td className="py-2 text-right">
                      {p.status !== 'KICKED' && (
                        <button
                          type="button"
                          onClick={() => void runControl('kick_participant', { participant_id: p.id })}
                          className="inline-flex items-center gap-1 text-rose-600 dark:text-rose-400 font-bold cursor-pointer"
                        >
                          <UserX size={13} aria-hidden /> {t('eco_live_kick', 'Chiqarish')}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
