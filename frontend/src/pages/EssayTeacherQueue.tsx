import { useCallback, useEffect, useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { TeacherEssays, canReviewEssays } from '../lib/api';
import type { TeacherEssayCard } from '../lib/api';
import EssayReviewDrawer from '../components/studio/EssayReviewDrawer';
import { getEssayQueueCardPresentation } from '../lib/phase4rHelpers';

interface Queue {
  student_requested: TeacherEssayCard[];
  pending: TeacherEssayCard[];
  reviewed: {
    submission_id: number;
    student: string;
    topic: string | null;
    final_score: number;
    display_max?: number;
    reviewed_at: string;
  }[];
}

function Section({
  title,
  items,
  onQuick,
}: {
  title: string;
  items: TeacherEssayCard[];
  onQuick: (id: number) => void;
}) {
  const { t } = useLang();
  if (items.length === 0) return null;
  return (
    <>
      <h2>{title}</h2>
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>
              <th>{t('th_student')}</th>
              <th>{t('th_topic')}</th>
              <th>{t('score')}</th>
              <th>{t('date')}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.map((s) => {
              const pres = getEssayQueueCardPresentation(s);
              return (
                <tr key={s.id}>
                  <td>{s.student}</td>
                  <td>{pres.title ?? t('studio_essay_fallback_title', 'Esse topshirig‘i')}</td>
                  <td>
                    {pres.hasAiScore ? (
                      pres.scoreText
                    ) : (
                      <span className="st-pill st-pill--amber">{t(pres.pendingPillKey, 'AI baholanmagan')}</span>
                    )}
                  </td>
                  <td className="muted small">
                    {s.submitted_at ? s.submitted_at.slice(0, 16).replace('T', ' ') : '—'}
                  </td>
                  <td className="studio-queue-actions">
                    <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => onQuick(s.id)}>
                      {t('studio_quick_review')}
                    </button>
                    <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to={`/teacher/essays/${s.id}/review`}>
                      {t('tr_open_review')} →
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** Teacher essay review queue (parity with legacy /essays/teacher/queue/). */
export default function EssayTeacherQueue() {
  const { t } = useLang();
  const { user, loading } = useAuth();
  const [queue, setQueue] = useState<Queue | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [reviewId, setReviewId] = useState<number | null>(null);
  const [filter, setFilter] = useState<'all' | 'appeals' | 'pending'>('all');

  const load = useCallback(() => {
    TeacherEssays.queue()
      .then((q) => setQueue(q as Queue))
      .catch((e) => setErr(e instanceof Error ? e.message : t('err_retry_js')));
  }, [t]);

  useEffect(() => {
    load();
  }, [load]);

  // Essays expose other students' work: teacher/platform-admin only
  // (is_staff alone is NOT enough — mirrors essays teacher_required).
  if (!loading && user && !canReviewEssays(user)) {
    return <Navigate to="/dashboard" replace />;
  }
  if (err) return <p className="error">{err}</p>;
  if (!queue) return <p className="muted">{t('loading')}</p>;

  const appealsCount = queue.student_requested.length;
  const pendingCount = queue.pending.length;
  const empty = appealsCount === 0 && pendingCount === 0;
  const showAppeals = filter === 'all' || filter === 'appeals';
  const showPending = filter === 'all' || filter === 'pending';
  const filteredEmpty =
    (filter === 'appeals' && appealsCount === 0) ||
    (filter === 'pending' && pendingCount === 0);

  return (
    <div className="studio-page" style={{ maxWidth: 1120, margin: '0 auto', padding: '16px' }}>
      <header className="st-card" style={{ padding: '18px 20px', marginBottom: 16 }}>
        <h1 style={{ margin: 0 }}>{t('teacher_queue')}</h1>
        <p className="muted small" style={{ margin: '4px 0 12px' }}>
          {t('td_essay_queue_hint', "2 bosishda tezkor tekshiruv: o'quvchi matni va AI mezon ballari yonma-yon.")}
        </p>
        <div className="st-chip-row">
          <button
            type="button"
            className={`st-chip ${filter === 'all' ? 'is-active' : ''}`}
            onClick={() => setFilter('all')}
          >
            {t('tr_filter_all')} ({appealsCount + pendingCount})
          </button>
          <button
            type="button"
            className={`st-chip ${filter === 'appeals' ? 'is-active' : ''}`}
            onClick={() => setFilter('appeals')}
          >
            {t('tr_filter_appeals')} ({appealsCount})
          </button>
          <button
            type="button"
            className={`st-chip ${filter === 'pending' ? 'is-active' : ''}`}
            onClick={() => setFilter('pending')}
          >
            {t('tr_filter_pending')} ({pendingCount})
          </button>
        </div>
      </header>
      {empty && queue.reviewed.length === 0 && (
        <p className="muted">{t('tr_no_items')}</p>
      )}
      {!empty && filteredEmpty && (
        <p className="muted">{t('tr_no_filtered_items')}</p>
      )}
      {showAppeals && (
        <Section title={t('tr_requested')} items={queue.student_requested} onQuick={setReviewId} />
      )}
      {showPending && (
        <Section title={t('tr_pending')} items={queue.pending} onQuick={setReviewId} />
      )}
      {reviewId !== null && (
        <EssayReviewDrawer submissionId={reviewId} onClose={() => setReviewId(null)} onSaved={load} />
      )}
      {queue.reviewed.length > 0 && (
        <>
          <h2>{t('tr_reviewed')}</h2>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>{t('th_student')}</th>
                  <th>{t('th_topic')}</th>
                  <th>{t('score')}</th>
                  <th>{t('date')}</th>
                </tr>
              </thead>
              <tbody>
                {queue.reviewed.map((r) => (
                  <tr key={r.submission_id}>
                    <td>{r.student}</td>
                    <td>{r.topic ?? '—'}</td>
                    <td>{r.final_score}/{r.display_max ?? 24}</td>
                    <td className="muted small">
                      {r.reviewed_at.slice(0, 16).replace('T', ' ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
