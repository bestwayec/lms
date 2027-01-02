import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Award, CheckCircle2, Clock, Radio, Wifi, WifiOff } from 'lucide-react';
import UnifiedResultStrip from '../ecosystem/UnifiedResultStrip';
import PostExamNextActionCard from '../components/PostExamNextActionCard';
import RaschLeaderboardCard, { type RaschLeaderboardRow } from '../components/RaschLeaderboardCard';
import TeacherBonusBanner from '../components/TeacherBonusBanner';
import { formatCountdownLabel } from '../ecosystem/durationHelpers';
import { useLiveSessionSocket } from '../ecosystem/live/useLiveSessionSocket';
import { api, canTeach, isPlatformAdmin, type ApiError } from '../lib/api';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { formatGradeLabel } from '../lib/gradeFormat';
import { localizedSubjectLabel } from '../ecosystem/subjectState';

export default function LiveShell() {
  const { t, lang } = useLang();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { pin: routePin } = useParams();
  const [searchParams] = useSearchParams();
  const initialPin = routePin || searchParams.get('pin') || '';

  const [pinInput, setPinInput] = useState(initialPin);
  const [activePin, setActivePin] = useState<string | null>(routePin || null);
  const [joining, setJoining] = useState(false);
  const [err, setErr] = useState('');
  const [leaderboard, setLeaderboard] = useState<{
    has_essay?: boolean;
    teacher_name?: string;
    group_name?: string;
    date_dmy?: string;
    grade_distribution?: Record<string, number>;
    leaderboard: RaschLeaderboardRow[];
  } | null>(null);
  const userSubjectKey = `${user?.active_subject_code || user?.active_subject || ''}`;
  const [prevSubjKey, setPrevSubjKey] = useState(userSubjectKey);
  if (userSubjectKey !== prevSubjKey) {
    setPrevSubjKey(userSubjectKey);
    setErr('');
  }

  const { state, mode } = useLiveSessionSocket(activePin);
  const isHostCapable = canTeach(user) || isPlatformAdmin(user);

  useEffect(() => {
    if (!state?.session_id || (state.status !== 'ENDED' && state.status !== 'CALIBRATED')) return;
    let alive = true;
    api<{
      has_essay?: boolean;
      teacher_name?: string;
      group_name?: string;
      date_dmy?: string;
      grade_distribution?: Record<string, number>;
      leaderboard: RaschLeaderboardRow[];
    }>(`/api/v1/teacher/sessions/${state.session_id}/leaderboard/`)
      .then((res) => {
        if (alive) setLeaderboard(res);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [state?.session_id, state?.status]);

  const handleJoin = async (rawPin?: string) => {
    const clean = (rawPin ?? pinInput).replace(/\D/g, '').slice(0, 6);
    if (clean.length !== 6) {
      setErr(t('eco_live_pin_invalid', '6 xonali raqamli PIN kiriting.'));
      return;
    }
    setJoining(true);
    setErr('');
    try {
      await api('/api/v1/ecosystem/live/join/', {
        method: 'POST',
        body: JSON.stringify({ pin_code: clean }),
      });
      setActivePin(clean);
      navigate(`/live/${clean}`, { replace: true });
    } catch (e) {
      const apiErr = e as ApiError;
      setErr(apiErr?.detail || apiErr?.message || t('eco_live_join_err', 'Sessiyaga qo‘shilib bo‘lmadi.'));
    } finally {
      setJoining(false);
    }
  };

  // Auto-open live TakeTest attempt once teacher starts the session
  useEffect(() => {
    if (
      state &&
      (state.status === 'RUNNING' || state.status === 'PAUSED') &&
      state.participant?.attempt_id &&
      state.participant.status !== 'KICKED'
    ) {
      navigate(`/take/${state.participant.attempt_id}`, { replace: true });
    }
  }, [state, navigate]);

  return (
    <div className="max-w-3xl mx-auto px-3 sm:px-4 py-4 space-y-4">
      <UnifiedResultStrip />

      {!activePin ? (
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-6 sm:p-8 text-center space-y-4">
          <div className="mx-auto w-12 h-12 rounded-2xl bg-amber-500/12 text-amber-600 dark:text-amber-400 inline-flex items-center justify-center">
            <Radio size={24} />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-slate-100 m-0">
              {t('eco_live_title', 'PIN Live')}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400 mt-1.5 mb-0">
              {t('eco_live_join_subtitle', 'Ustoz bergan 6 xonali PIN kodni kiriting va jonli imtihonga qo‘shiling.')}
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleJoin();
            }}
            className="flex flex-col sm:flex-row items-center justify-center gap-2.5 max-w-sm mx-auto"
          >
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={pinInput}
              onChange={(e) => setPinInput(e.target.value.replace(/\D/g, '').slice(0, 6))}
              placeholder="123456"
              aria-label={t('eco_live_pin_label', '6 xonali PIN')}
              className="w-full sm:w-44 text-center text-2xl font-black tracking-[0.35em] rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2.5 tabular-nums"
            />
            <button
              type="submit"
              disabled={joining}
              className="w-full sm:w-auto rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-bold px-5 py-3 cursor-pointer"
            >
              {joining ? t('loading', 'Yuklanmoqda...') : t('eco_live_join_btn', 'Qo‘shilish')}
            </button>
          </form>

          {err && (
            <div role="alert" className="text-xs font-bold text-rose-600 dark:text-rose-400">
              {err}
            </div>
          )}

          {isHostCapable && (
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800">
              <Link
                to="/teacher/live"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-indigo-600 dark:text-indigo-400 no-underline hover:underline"
              >
                <Radio size={14} />
                <span>{t('eco_live_open_host', 'Ustoz boshqaruv panelini ochish')}</span>
              </Link>
            </div>
          )}
        </section>
      ) : (
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-xs font-mono font-bold text-slate-500">PIN {activePin}</span>
              <h1 className="text-xl font-extrabold text-slate-900 dark:text-slate-100 m-0">
                {state?.title || t('eco_live_title', 'PIN Live')}
              </h1>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold ${
                mode === 'ws'
                  ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                  : 'bg-amber-500/12 text-amber-700 dark:text-amber-300'
              }`}
            >
              {mode === 'ws' ? <Wifi size={13} /> : <WifiOff size={13} />}
              <span>
                {mode === 'ws'
                  ? t('eco_live_conn_ws', 'Jonli aloqa')
                  : t('eco_live_conn_poll', 'Zaxira sinxronlash')}
              </span>
            </span>
          </div>

          {state && (
            <>
              <TeacherBonusBanner accessBonus={state.access_bonus} />
              <div className="grid grid-cols-3 gap-2.5 text-center tabular-nums">
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
                  <div className="text-[10px] font-bold uppercase text-slate-500">{t('eco_live_status', 'Holat')}</div>
                  <div className="text-sm font-extrabold mt-0.5">{t(`eco_live_st_${state.status}`, state.status)}</div>
                </div>
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
                  <div className="text-[10px] font-bold uppercase text-slate-500">{t('eco_live_participants', 'Ishtirokchilar')}</div>
                  <div className="text-sm font-extrabold mt-0.5">{state.participant_count}</div>
                </div>
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3">
                  <div className="text-[10px] font-bold uppercase text-slate-500">{t('eco_dur_picker_label', 'Vaqt')}</div>
                  <div className="text-sm font-extrabold mt-0.5 inline-flex items-center gap-1">
                    <Clock size={13} />
                    {state.is_untimed
                      ? t('eco_unlimited_mode', 'Vaqtsiz')
                      : formatCountdownLabel(state.remaining_seconds ?? (state.duration_minutes || 120) * 60, false)}
                  </div>
                </div>
              </div>

              {(state.status === 'LOBBY_OPEN' || state.status === 'LOBBY_LOCKED') && (
                <div className="rounded-xl bg-slate-50 dark:bg-slate-800/50 p-5 text-center space-y-1.5">
                  <CheckCircle2 size={22} className="mx-auto text-emerald-500" />
                  <p className="text-sm font-bold text-slate-900 dark:text-slate-100 m-0">
                    {localizedSubjectLabel(state.subject_code, lang)} · {t('eco_live_waiting_host', 'Ustoz imtihonni boshlashini kuting...')}
                  </p>
                </div>
              )}

              {(state.status === 'ENDED' || state.status === 'CALIBRATED') && state.result && (
                <>
                  <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 flex flex-wrap items-center justify-between gap-3 tabular-nums">
                    <div className="flex items-center gap-2.5">
                      <Award size={22} className="text-emerald-600 dark:text-emerald-400" />
                      <div>
                        <div className="text-sm font-black">
                          {formatGradeLabel(state.result.grade_label, t)} · {state.result.t_score_75.toFixed(1)} / 75
                        </div>
                        <div className="text-xs text-slate-600 dark:text-slate-300">
                          {state.result.raw_score}/{state.result.max_score} ({state.result.score_pct}%)
                          {state.result.rank ? ` · #${state.result.rank}` : ''}
                        </div>
                      </div>
                    </div>
                  </div>
                  {leaderboard && leaderboard.leaderboard.length > 0 && (
                    <RaschLeaderboardCard
                      title={state.title}
                      teacherName={leaderboard.teacher_name}
                      groupName={leaderboard.group_name}
                      dateDmy={leaderboard.date_dmy}
                      hasEssay={Boolean(leaderboard.has_essay)}
                      rows={leaderboard.leaderboard}
                      gradeDistribution={leaderboard.grade_distribution}
                    />
                  )}
                  <PostExamNextActionCard />
                </>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}
