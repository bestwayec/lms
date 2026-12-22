import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Clock, FileText, BookOpen, CheckCircle2, AlertTriangle } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import TmaSiteLink from '../../pages/tma/TmaSiteLink';
import {
  classifyTmaAssignedItem,
  filterAndSortTmaAssignments,
  type TmaAssignedItem,
} from '../../lib/assignmentHub';

type SubjectFilter = 'all' | 'uzbek' | 'chemistry' | 'biology' | 'law' | 'english';

interface Props {
  items: TmaAssignedItem[];
  subject: SubjectFilter;
  onOpenTest: (testId: number) => void;
  onOpenEssay?: (topicId?: number) => void;
  limit?: number;
}

export default function TmaAssignedSection({
  items,
  subject,
  onOpenTest,
  onOpenEssay,
  limit,
}: Props) {
  const { t } = useLang();

  const visible = useMemo(() => {
    const sorted = filterAndSortTmaAssignments(items, subject);
    return typeof limit === 'number' ? sorted.slice(0, limit) : sorted;
  }, [items, subject, limit]);

  if (visible.length === 0) {
    return (
      <section className="st-card" style={{ padding: 14, display: 'grid', gap: 6 }} aria-label={t('tma_assigned_title')}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <strong style={{ fontSize: 14.5 }}>{t('tma_assigned_title')}</strong>
          <span className="st-pill st-font-mono">0</span>
        </div>
        <p className="tma-sub" style={{ margin: 0 }}>{t('tma_assigned_empty')}</p>
      </section>
    );
  }

  return (
    <section style={{ display: 'grid', gap: 8 }} aria-label={t('tma_assigned_title')}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <h2 className="tma-h3" style={{ margin: 0 }}>{t('tma_assigned_title')}</h2>
        <span className="st-pill st-pill--amber st-font-mono">
          {visible.length}
        </span>
      </div>

      <div className="tma-list" style={{ marginBottom: 0 }}>
        {visible.map((item) => {
          const pres = classifyTmaAssignedItem(item);
          const subj = (item.subject || 'uzbek').toLowerCase();
          const deadlineLabel =
            pres.kind === 'completed'
              ? t('assign_status_completed')
              : pres.kind === 'upcoming_window'
                ? t('tma_deadline_opens_in_hours').replace('{n}', String(pres.countValue ?? 1))
                : pres.kind === 'urgent_hours'
                  ? t('tma_deadline_hours_left').replace('{n}', String(pres.countValue ?? 1))
                  : pres.kind === 'days_left'
                    ? t('tma_deadline_days_left').replace('{n}', String(pres.countValue ?? 1))
                    : t('tma_deadline_overdue');

          const isTest = item.content_type === 'test' && item.test_id;
          const isEssay = item.content_type === 'essay' && item.essay_topic_id;

          return (
            <article
              key={item.id}
              className="st-card"
              style={{
                padding: 12,
                display: 'grid',
                gap: 8,
                borderLeft: `3px solid ${
                  pres.tone === 'danger'
                    ? 'var(--st-danger)'
                    : pres.tone === 'amber'
                      ? 'var(--st-streak)'
                      : pres.tone === 'emerald'
                        ? 'var(--st-emerald)'
                        : 'var(--st-indigo)'
                }`,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                <div className="tma-grow" style={{ minWidth: 0 }}>
                  <p className="tma-title" style={{ whiteSpace: 'normal', lineHeight: 1.3 }}>{item.title}</p>
                  {item.group_name && (
                    <p className="tma-sub" style={{ marginTop: 2 }}>
                      {item.group_name}{item.teacher_name ? ` · ${item.teacher_name}` : ''}
                    </p>
                  )}
                </div>
                <span className={`st-pill st-pill--${pres.tone === 'neutral' ? 'indigo' : pres.tone}`}>
                  {pres.kind === 'overdue' ? (
                    <AlertTriangle size={11} aria-hidden="true" />
                  ) : pres.kind === 'completed' ? (
                    <CheckCircle2 size={11} aria-hidden="true" />
                  ) : (
                    <Clock size={11} aria-hidden="true" />
                  )}
                  <span>{deadlineLabel}</span>
                </span>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                <span className={`st-pill ${pres.isEnglishIsolated ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                  {t(`subject_${subj}`, subj)}
                </span>
                <span className={`st-pill ${pres.isEnglishIsolated ? 'st-pill--indigo' : 'st-pill--neutral'}`}>
                  {pres.isEnglishIsolated ? t('cat_badge_english') : t('cat_badge_rasch')}
                </span>
                <span className="st-pill">
                  {t(pres.statusKey)}
                </span>
                {item.time_limit ? (
                  <span className="tma-sub st-font-mono">
                    {item.time_limit} {t('tma_minutes_short')}
                  </span>
                ) : null}
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                {item.score_display ? (
                  <span className="st-pill st-pill--emerald st-font-mono">{item.score_display}</span>
                ) : (
                  <span className="tma-sub st-font-mono">
                    {item.attempts_used ?? 0}/{item.max_attempts ?? 1}
                  </span>
                )}

                {isTest && item.can_start ? (
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                    onClick={() => onOpenTest(item.test_id!)}
                  >
                    <FileText size={13} aria-hidden="true" />
                    <span>{item.status === 'in_progress' ? t('tma_continue_attempt') : t('start_test')}</span>
                  </button>
                ) : isTest && item.result_id ? (
                  <Link to={`/tma/results/${item.result_id}`} className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
                    {t('view_results')}
                  </Link>
                ) : isEssay && onOpenEssay ? (
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                    onClick={() => onOpenEssay(item.essay_topic_id ?? undefined)}
                  >
                    <BookOpen size={13} aria-hidden="true" />
                    <span>{t('cat_essays')}</span>
                  </button>
                ) : (
                  <TmaSiteLink
                    to={item.action_url || `/homeworks/${item.id}`}
                    className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  >
                    {t('open')} →
                  </TmaSiteLink>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
