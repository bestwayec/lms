import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import { RashApi, type MistakeVaultData } from '../lib/rash';
import type { Subject } from '../lib/useSubject';

export type MistakeSubjectFilter = 'all' | Subject;

const SUBJECT_FILTER_ORDER: MistakeSubjectFilter[] = [
  'all',
  'uzbek',
  'chemistry',
  'biology',
  'law',
  'english',
];

interface Props {
  id?: string;
  subject: MistakeSubjectFilter;
  onSubjectChange?: (next: MistakeSubjectFilter) => void;
  lockedSubject?: boolean;
}

/**
 * Unified Stitch 2.0 Mistake Notebook & Leitner Spaced Repetition Section
 * spanning all 5 subjects (`all`, `uzbek`, `chemistry`, `biology`, `law`, `english`).
 */
export default function MistakeNotebookSection({
  id = 'mistakes',
  subject,
  onSubjectChange,
  lockedSubject = false,
}: Props) {
  const { t } = useLang();
  const navigate = useNavigate();

  const [vault, setVault] = useState<MistakeVaultData | null>(null);
  const [topicFilter, setTopicFilter] = useState('');
  const [examFilter, setExamFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<'unresolved' | 'due' | 'bookmarked' | 'resolved' | 'all'>('unresolved');
  const [retryBusy, setRetryBusy] = useState(false);
  const [vaultMsg, setVaultMsg] = useState('');

  const loadMistakes = useCallback(() => {
    RashApi.mistakeVault({
      subject: subject === 'all' ? undefined : subject,
      topic: topicFilter || undefined,
      test_id: examFilter || undefined,
      status: statusFilter,
    })
      .then(setVault)
      .catch(() => {});
  }, [subject, topicFilter, examFilter, statusFilter]);

  useEffect(() => {
    loadMistakes();
  }, [loadMistakes]);

  const toggleMistakeFlag = async (questionId: number, patch: { is_bookmarked?: boolean; is_resolved?: boolean }) => {
    try {
      await RashApi.mistakeAction(questionId, patch);
      loadMistakes();
    } catch {
      setVaultMsg(t('error_retry'));
    }
  };

  const recordSpacedReview = async (questionId: number, remembered: boolean) => {
    try {
      const res = await RashApi.recordMistakeReview(questionId, remembered);
      setVaultMsg(
        remembered
          ? `${t('rash_spaced_advanced')}: Box ${res.box} (${res.interval_days} ${t('days_short')})`
          : `${t('rash_spaced_reset')}: Box 1 (1 ${t('days_short')})`,
      );
      loadMistakes();
    } catch {
      setVaultMsg(t('error_retry'));
    }
  };

  const handleRetryMistakes = async () => {
    setRetryBusy(true);
    setVaultMsg('');
    try {
      const res = await RashApi.retryMistakes({
        subject: subject === 'all' ? undefined : subject,
        topic: topicFilter || undefined,
        test_id: examFilter ? Number(examFilter) : undefined,
        bookmarked_only: statusFilter === 'bookmarked',
      });
      if (res.has_mistakes && res.attempt_id) {
        navigate(`/take/${res.attempt_id}`);
      } else {
        setVaultMsg(res.message || t('rash_no_retry_mistakes'));
      }
    } catch (e) {
      setVaultMsg(e instanceof Error ? e.message : t('error_retry'));
    } finally {
      setRetryBusy(false);
    }
  };

  return (
    <section id={id} className="st-card" style={{ display: 'grid', gap: 14 }} aria-labelledby={`${id}-heading`}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div style={{ minWidth: 0 }}>
          <h2 id={`${id}-heading`} style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>
            {t('rash_mistake_notebook')}
          </h2>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            {t('rash_mistake_notebook_hint')}
          </p>
        </div>
        <button
          type="button"
          className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
          disabled={retryBusy || !vault || vault.mistakes.length === 0}
          onClick={() => void handleRetryMistakes()}
        >
          {retryBusy ? '…' : t('rash_retry_mistakes_btn')}
        </button>
      </div>

      {!lockedSubject && onSubjectChange && (
        <div className="st-chip-row" role="tablist" aria-label={t('all_subjects')}>
          {SUBJECT_FILTER_ORDER.map((sf) => {
            const count =
              sf === 'all'
                ? vault?.unresolved_count
                : vault?.subject_counts?.[sf];
            const active = subject === sf;
            return (
              <button
                key={sf}
                type="button"
                role="tab"
                aria-selected={active}
                className={`st-chip${active ? ' is-active' : ''}`}
                onClick={() => {
                  setTopicFilter('');
                  setExamFilter('');
                  onSubjectChange(sf);
                }}
              >
                <span>{sf === 'all' ? t('cat_filter_all') : t(`subject_${sf}`)}</span>
                {typeof count === 'number' && <span className="st-chip__count">({count})</span>}
              </button>
            );
          })}
        </div>
      )}

      {vaultMsg && (
        <p className="small muted" role="status" style={{ margin: 0 }}>
          {vaultMsg}
        </p>
      )}

      {vault && (
        <>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <select className="ui-input" style={{ width: 'auto', minWidth: 165, flex: '1 1 165px' }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}>
              <option value="unresolved">{t('rash_mistakes_unresolved')} ({vault.unresolved_count})</option>
              <option value="due">{t('rash_mistakes_due')} ({vault.due_count ?? 0})</option>
              <option value="bookmarked">{t('rash_mistakes_bookmarked')} ({vault.bookmarked_count})</option>
              <option value="resolved">{t('rash_mistakes_resolved')} ({vault.resolved_count})</option>
              <option value="all">{t('all')}</option>
            </select>
            <select className="ui-input" style={{ width: 'auto', minWidth: 155, flex: '1 1 155px' }} value={topicFilter} onChange={(e) => setTopicFilter(e.target.value)}>
              <option value="">{t('rash_all_topics')}</option>
              {vault.weak_topics.map((wt) => (
                <option key={wt.topic} value={wt.topic}>
                  {wt.topic} ({wt.error_count})
                </option>
              ))}
            </select>
            <select className="ui-input" style={{ width: 'auto', minWidth: 155, flex: '1 1 155px' }} value={examFilter} onChange={(e) => setExamFilter(e.target.value)}>
              <option value="">{t('rash_all_exams')}</option>
              {vault.available_exams.map((ex) => (
                <option key={ex.test_id} value={ex.test_id}>
                  {ex.title}
                </option>
              ))}
            </select>
          </div>

          {vault.mistakes.length === 0 ? (
            <p className="muted small" style={{ margin: 0 }}>{t('rash_mistakes_empty')}</p>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              {vault.mistakes.slice(0, 25).map((m) => (
                <article
                  key={`${m.question_id}-${m.attempt_id}`}
                  style={{
                    background: 'var(--st-bg-elevated)',
                    border: '1px solid var(--st-border-subtle)',
                    borderRadius: 16,
                    padding: 14,
                    display: 'grid',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
                      {m.subject && (
                        <span className={`st-pill ${m.subject === 'english' ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
                          {t(`subject_${m.subject}`, m.subject)}
                        </span>
                      )}
                      <strong className="small">
                        #{m.rash_label || m.question_number} · {m.test_title} · {m.topic}
                      </strong>
                      {m.box !== undefined && (
                        <span className={`st-pill ${m.is_due ? 'st-pill--amber' : 'st-pill--neutral'}`}>
                          Box {m.box} ({m.interval_days ?? 1} {t('days_short')})
                        </span>
                      )}
                    </div>

                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className={`st-btn-3d st-btn-3d--sm ${m.is_bookmarked ? 'st-btn-3d--amber' : 'st-btn-3d--neutral'}`}
                        onClick={() => void toggleMistakeFlag(m.question_id, { is_bookmarked: !m.is_bookmarked })}
                      >
                        {m.is_bookmarked ? '★' : '☆'} {t('rash_bookmark')}
                      </button>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                        onClick={() => void recordSpacedReview(m.question_id, true)}
                      >
                        ✓ {t('rash_remembered_btn')}
                      </button>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                        onClick={() => void recordSpacedReview(m.question_id, false)}
                      >
                        ↻ {t('rash_needs_practice_btn')}
                      </button>
                      <button
                        type="button"
                        className={`st-btn-3d st-btn-3d--sm ${m.is_resolved ? 'st-btn-3d--indigo' : 'st-btn-3d--neutral'}`}
                        onClick={() => void toggleMistakeFlag(m.question_id, { is_resolved: !m.is_resolved })}
                      >
                        {m.is_resolved ? `✓ ${t('rash_resolved')}` : t('rash_mark_resolved')}
                      </button>
                    </div>
                  </div>

                  {m.passage_excerpt && (
                    <p className="muted small" style={{ margin: 0 }}>
                      <em>{m.passage_title}{m.fragment ? ` [${m.fragment}]` : ''}:</em> {m.passage_excerpt}
                    </p>
                  )}

                  <p className="small" style={{ margin: 0, fontWeight: 600 }}>{m.question_text}</p>

                  <p className="small" style={{ margin: 0 }}>
                    <span>
                      {t('rash_your_answer')}:{' '}
                      <strong style={{ color: 'var(--st-danger)' }}>
                        {m.is_unanswered ? t('rash_unanswered') : m.student_answer}
                      </strong>
                    </span>
                    {' · '}
                    <span>
                      {t('rash_correct_answer')}:{' '}
                      <strong style={{ color: 'var(--st-emerald)' }}>
                        {m.correct_answer || '—'}
                      </strong>
                    </span>
                  </p>

                  {m.explanation && <p className="muted small" style={{ margin: 0 }}>{m.explanation}</p>}
                  {m.teacher_feedback && (
                    <p className="small" style={{ margin: 0 }}>
                      <strong>{t('rash_teacher_feedback')}:</strong> {m.teacher_feedback}
                    </p>
                  )}
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
