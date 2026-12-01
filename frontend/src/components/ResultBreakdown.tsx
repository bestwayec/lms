import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

type Detail = {
  question_id: number;
  status?: string;
  topic?: string;
  section_name?: string;
  points?: number | string;
  earned_points?: number | null;
};

const STATUSES = ['correct', 'partial', 'wrong', 'blank', 'written'] as const;

/** Released-result summary: counts, points, topic and section performance, teacher feedback and revision. */
export default function ResultBreakdown({ details, feedback }: {
  details: Detail[];
  feedback?: { kind: string; text: string }[];
}) {
  const { t } = useLang();
  const [saved, setSaved] = useState<Record<number, 'ok' | 'err'>>({});
  const released = details.some((d) => d.status && d.status !== 'hidden');

  const summary = useMemo(() => {
    const counts: Record<string, number> = {};
    const groups = (key: 'topic' | 'section_name') => {
      const out: Record<string, { earned: number; available: number; count: number }> = {};
      for (const d of details) {
        const name = (d[key] || '').trim();
        if (!name) continue;
        const row = out[name] ?? (out[name] = { earned: 0, available: 0, count: 0 });
        row.earned += Number(d.earned_points ?? 0);
        row.available += Number(d.points ?? 0);
        row.count += 1;
      }
      return Object.entries(out).sort((a, b) => a[1].earned / (a[1].available || 1) - b[1].earned / (b[1].available || 1));
    };
    for (const d of details) counts[d.status ?? 'hidden'] = (counts[d.status ?? 'hidden'] ?? 0) + 1;
    const earned = details.reduce((n, d) => n + Number(d.earned_points ?? 0), 0);
    const available = details.reduce((n, d) => n + Number(d.points ?? 0), 0);
    return { counts, earned, available, topics: groups('topic'), sections: groups('section_name') };
  }, [details]);

  const missed = details.filter((d) => ['wrong', 'blank', 'partial'].includes(d.status ?? ''));

  async function saveAll() {
    for (const d of missed) {
      try {
        await api('/api/v1/learning/bookmarks/', { method: 'POST', body: JSON.stringify({ question_id: d.question_id }) });
        setSaved((s) => ({ ...s, [d.question_id]: 'ok' }));
      } catch {
        setSaved((s) => ({ ...s, [d.question_id]: 'err' }));
      }
    }
  }

  return (
    <section className="card rb-panel" aria-labelledby="rb-title">
      <h2 id="rb-title">{t('rb_title', 'Question breakdown')}</h2>
      {!released
        ? <p className="muted small">{t('rb_hidden', 'Your teacher has not released answers yet. Correctness and points appear after release.')}</p>
        : <>
          <div className="exr-counts">
            {STATUSES.filter((s) => summary.counts[s]).map((s) => (
              <span key={s} className={`exr-count is-rb-${s}`}><b>{summary.counts[s]}</b> {t(`rb_status_${s}`, s)}</span>
            ))}
            <span className="exr-count"><b>{Math.round(summary.earned * 10) / 10} / {summary.available}</b> {t('rb_points', 'points')}</span>
          </div>
          <div className="uzc-grid">
            {[['rb_topics', summary.topics] as const, ['rb_sections', summary.sections] as const].map(([key, rows]) => rows.length > 0 && (
              <div key={key}>
                <h3 className="small">{t(key, key === 'rb_topics' ? 'By topic' : 'By section')}</h3>
                <ul className="lp-topics">
                  {rows.map(([name, r]) => {
                    const pct = r.available ? Math.round((r.earned / r.available) * 100) : 0;
                    return (
                      <li key={name}>
                        <span className="lp-topics__name">{t(`topic_${name}`, name)}</span>
                        <span className="lp-bar" aria-hidden="true"><span className={pct < 60 ? 'is-weak' : ''} style={{ width: `${pct}%` }} /></span>
                        <span className="lp-topics__val">{pct}% · {r.count}</span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
          {missed.length > 0 && (
            <div className="rb-revision">
              <p className="small">{t('rb_revision_hint', '{n} questions to revise.').replace('{n}', String(missed.length))}</p>
              <button type="button" className="btn sm primary" onClick={() => void saveAll()}>{t('rb_save_revision', 'Add them to Smart Revision')}</button>
              <Link className="btn sm secondary" to="/learning">{t('rb_open_revision', 'Open Smart Revision')}</Link>
              {Object.keys(saved).length > 0 && <span className="muted small" role="status">
                {t('rb_saved', '{n} saved').replace('{n}', String(Object.values(saved).filter((v) => v === 'ok').length))}</span>}
            </div>
          )}
        </>}
      {feedback && feedback.length > 0 && (
        <div className="rb-feedback">
          <h3 className="small">{t('rb_feedback', 'Teacher feedback')}</h3>
          {feedback.map((f, i) => <p key={i} className="small">{f.text}</p>)}
        </div>
      )}
    </section>
  );
}
