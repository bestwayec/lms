import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, Check, Copy, ExternalLink, Search, ShieldCheck, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { HomeworkAPI } from '../lib/school';
import {
  classifyLiveStudentStatus,
  filterTrackingRows,
  formatTelegramDeepLinks,
  summarizeTrackingBoard,
  type DeepLinkKind,
  type TrackingFilterStatus,
  type TrackingRowLike,
} from '../lib/assignmentHub';

interface LiveRow extends TrackingRowLike {
  attempts_used?: number;
}

interface LiveBoard {
  homework_id: number;
  title: string;
  content_type?: string;
  test_id?: number | null;
  essay_topic_id?: number | null;
  group_id?: number | null;
  group_name?: string;
  due_date?: string;
  subject?: string;
  is_english?: boolean;
  telegram_linked?: boolean;
  is_rash?: boolean;
  total_questions: number | null;
  revision: string;
  summary: {
    total_students: number;
    submitted: number;
    graded: number;
    awaiting_review: number;
    grading_failed: number;
    in_progress: number;
  };
  students: LiveRow[];
}

const POLL_MS = 10_000;

function mmss(sec: number | null): string {
  if (sec === null) return '—';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export default function HomeworkLiveBoard({ homeworkId, onClose }: { homeworkId: number; onClose: () => void }) {
  const { t } = useLang();
  const [board, setBoard] = useState<LiveBoard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<TrackingFilterStatus>('all');
  const [search, setSearch] = useState('');
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);
  const [remindBusy, setRemindBusy] = useState(false);
  const [remindFeedback, setRemindFeedback] = useState<string | null>(null);
  const timer = useRef<number | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api<LiveBoard>(`/api/v1/school/teacher/homeworks/${homeworkId}/live/`);
      setBoard(data);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('err_retry_js'));
    }
  }, [homeworkId, t]);

  useEffect(() => {
    const tick = () => {
      if (document.visibilityState === 'visible') void load();
    };
    tick();
    timer.current = window.setInterval(tick, POLL_MS);
    document.addEventListener('visibilitychange', tick);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const counts = useMemo(() => summarizeTrackingBoard(board?.students ?? []), [board?.students]);
  const visibleRows = useMemo(
    () => filterTrackingRows(board?.students ?? [], filter, search),
    [board?.students, filter, search],
  );

  const copyCommand = async (kind: DeepLinkKind, id: number) => {
    const links = formatTelegramDeepLinks(kind, id);
    try {
      await navigator.clipboard.writeText(links.startCommand);
      setCopiedCmd(`${kind}_${id}`);
      window.setTimeout(() => setCopiedCmd((prev) => (prev === `${kind}_${id}` ? null : prev)), 2000);
    } catch {
      /* clipboard blocked */
    }
  };

  const sendPendingReminders = async () => {
    setRemindBusy(true);
    setRemindFeedback(null);
    try {
      const res = await HomeworkAPI.remindPending(homeworkId);
      setRemindFeedback(
        t('assign_remind_sent_summary')
          .replace('{queued}', String(res.queued_count))
          .replace('{pending}', String(res.pending_count)),
      );
    } catch (e) {
      setRemindFeedback(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setRemindBusy(false);
    }
  };

  const statusPillClass = (bucket: ReturnType<typeof classifyLiveStudentStatus>) => {
    if (bucket === 'completed') return 'st-pill st-pill--emerald';
    if (bucket === 'awaiting_review') return 'st-pill st-pill--amber';
    if (bucket === 'in_progress') return 'st-pill st-pill--indigo';
    return 'st-pill';
  };

  const deepLinkButtons: { kind: DeepLinkKind; id: number; label: string }[] = [];
  if (board) {
    deepLinkButtons.push({ kind: 'hw', id: board.homework_id, label: `/start hw_${board.homework_id}` });
    if (board.test_id) {
      deepLinkButtons.push({ kind: 'test', id: board.test_id, label: `/start test_${board.test_id}` });
      deepLinkButtons.push({ kind: 'exam', id: board.test_id, label: `/start exam_${board.test_id}` });
    }
    if (board.essay_topic_id) {
      deepLinkButtons.push({ kind: 'essay', id: board.essay_topic_id, label: `/start essay_${board.essay_topic_id}` });
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(2, 6, 23, 0.6)',
        zIndex: 1050,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 12,
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t('hw_live_title')}
        onClick={(e) => e.stopPropagation()}
        className="st-card"
        style={{
          width: 'min(860px, 100%)',
          maxHeight: '90vh',
          display: 'flex',
          flexDirection: 'column',
          padding: 0,
          overflow: 'hidden',
        }}
      >
        {/* Fixed Header */}
        <div
          style={{
            padding: '16px 20px',
            borderBottom: '1px solid var(--st-border-subtle)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
              <span className="st-pill st-pill--indigo">{t('assign_tracking_badge')}</span>
              {board?.subject && (
                <span className={`st-pill ${board.is_english ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                  {t(`subject_${board.subject}`, board.subject)}
                </span>
              )}
              {board?.group_name && <span className="st-pill">{board.group_name}</span>}
            </div>
            <h2 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800 }}>
              {t('hw_live_title')}: {board?.title ?? ''}
            </h2>
          </div>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            onClick={onClose}
            aria-label={t('close')}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div style={{ padding: 20, overflowY: 'auto', flex: 1, display: 'grid', gap: 14 }}>
          {error && (
            <p role="alert" className="small" style={{ color: 'var(--st-danger)', margin: 0 }}>
              {t('hw_live_reconnecting')}
            </p>
          )}

          {!board ? (
            <p className="muted">{t('loading')}</p>
          ) : (
            <>
              {/* Completion Progress Bar + Action Toolbar */}
              <div
                style={{
                  padding: 14,
                  borderRadius: 14,
                  background: 'var(--st-bg-elevated)',
                  border: '1px solid var(--st-border-subtle)',
                  display: 'grid',
                  gap: 10,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                  <strong style={{ fontSize: 13.5 }}>
                    {t('assign_completion_progress')}: {counts.completed + counts.awaiting_review}/{counts.total} ({counts.completionRate}%)
                  </strong>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {board.test_id && (
                      <Link
                        to={`/tests/${board.test_id}/gradebook`}
                        className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      >
                        <ExternalLink size={13} aria-hidden="true" /> {t('assign_open_inspector')}
                      </Link>
                    )}
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                      disabled={remindBusy || counts.not_started + counts.in_progress === 0}
                      onClick={() => void sendPendingReminders()}
                    >
                      <Bell size={13} aria-hidden="true" />{' '}
                      {remindBusy ? t('loading') : t('assign_send_tg_reminder')}
                    </button>
                  </div>
                </div>

                <div style={{ height: 8, borderRadius: 999, background: 'var(--st-border-subtle)', overflow: 'hidden' }}>
                  <div
                    style={{
                      height: '100%',
                      width: `${counts.completionRate}%`,
                      background: 'var(--st-emerald)',
                      transition: 'width 0.25s ease',
                    }}
                  />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <span className="muted small" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                    <ShieldCheck size={13} aria-hidden="true" style={{ color: 'var(--st-emerald)' }} />
                    {t('assign_tg_privacy_hint')}
                  </span>
                  {remindFeedback && (
                    <span className="st-pill st-pill--emerald">{remindFeedback}</span>
                  )}
                </div>

                {/* 1-Click Telegram Deep Link Copy Strip */}
                {deepLinkButtons.length > 0 && (
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    <span className="muted small" style={{ fontWeight: 700 }}>{t('assign_deep_links_label')}:</span>
                    {deepLinkButtons.map((btn) => {
                      const key = `${btn.kind}_${btn.id}`;
                      const isCopied = copiedCmd === key;
                      return (
                        <button
                          key={key}
                          type="button"
                          className={`st-pill ${isCopied ? 'st-pill--emerald' : ''}`}
                          style={{ cursor: 'pointer' }}
                          onClick={() => void copyCommand(btn.kind, btn.id)}
                          title={t('assign_copy_deep_link')}
                        >
                          {isCopied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                          <span className="st-font-mono">{isCopied ? t('studio_copied') : btn.label}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Filter Pills + Search */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <div className="st-chip-row" role="tablist" aria-label={t('status')}>
                  {(
                    [
                      ['all', t('all'), counts.total],
                      ['not_started', t('assign_status_not_started'), counts.not_started],
                      ['in_progress', t('assign_status_in_progress'), counts.in_progress],
                      ['awaiting_review', t('assign_status_awaiting_review'), counts.awaiting_review],
                      ['completed', t('assign_status_completed'), counts.completed],
                    ] as const
                  ).map(([key, label, count]) => (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={filter === key}
                      className={`st-chip ${filter === key ? 'is-active' : ''}`}
                      style={{ minHeight: 34, padding: '0 12px', fontSize: 12.5 }}
                      onClick={() => setFilter(key)}
                    >
                      {label} ({count})
                    </button>
                  ))}
                </div>

                <div style={{ position: 'relative', minWidth: 190, flex: '0 1 240px' }}>
                  <Search
                    size={14}
                    aria-hidden="true"
                    style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--st-text-muted)' }}
                  />
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={t('search')}
                    style={{ width: '100%', paddingLeft: 30, minHeight: 36, borderRadius: 10, border: '1px solid var(--st-border-strong)' }}
                  />
                </div>
              </div>

              {/* Roster Table */}
              {visibleRows.length === 0 ? (
                <p className="muted" style={{ margin: '8px 0' }}>{t('hw_live_empty')}</p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                    <thead>
                      <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--st-border-subtle)' }}>
                        <th style={{ padding: '8px 6px' }}>{t('student')}</th>
                        <th style={{ padding: '8px 6px' }}>{t('status')}</th>
                        <th style={{ padding: '8px 6px' }}>{t('hw_live_answered')}</th>
                        <th style={{ padding: '8px 6px' }}>{t('hw_live_time_left')}</th>
                        <th style={{ padding: '8px 6px' }}>{t('score')}</th>
                        <th style={{ padding: '8px 6px', textAlign: 'right' }}>{t('actions')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleRows.map((r) => {
                        const bucket = classifyLiveStudentStatus(r);
                        return (
                          <tr
                            key={r.student_id}
                            style={{
                              borderBottom: '1px solid var(--st-border-subtle)',
                              opacity: r.is_current_member ? 1 : 0.65,
                            }}
                          >
                            <td style={{ padding: '8px 6px' }}>
                              <strong>{r.student_name}</strong>
                              {!r.is_current_member && (
                                <span className="muted small"> ({t('hw_live_left_group')})</span>
                              )}
                            </td>
                            <td style={{ padding: '8px 6px' }}>
                              <span className={statusPillClass(bucket)}>
                                {t(`assign_status_${bucket}`)}
                              </span>
                              {r.is_late && (
                                <span className="st-pill st-pill--danger" style={{ marginLeft: 4 }}>
                                  {t('hw_late')}
                                </span>
                              )}
                            </td>
                            <td style={{ padding: '8px 6px' }} className="st-font-mono">
                              {board.total_questions !== null ? `${r.answered}/${board.total_questions}` : '—'}
                            </td>
                            <td style={{ padding: '8px 6px' }} className="st-font-mono">
                              {mmss(r.remaining_seconds)}
                            </td>
                            <td style={{ padding: '8px 6px', fontWeight: 800 }} className="st-font-mono">
                              {r.score !== null ? `${r.score}%` : '—'}
                            </td>
                            <td style={{ padding: '8px 6px', textAlign: 'right' }}>
                              {r.result_id ? (
                                <Link to={`/results/${r.result_id}`} className="btn sm">
                                  {t('assign_inspect_result')}
                                </Link>
                              ) : board.test_id && r.attempt_id ? (
                                <Link to={`/tests/${board.test_id}/gradebook`} className="btn sm">
                                  {t('assign_open_inspector')}
                                </Link>
                              ) : (
                                <span className="muted small">—</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
