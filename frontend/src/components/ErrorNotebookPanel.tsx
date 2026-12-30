import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { BookOpenCheck, CheckCircle2, Flame, RefreshCw, Sparkles, XCircle } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import {
  ErrorNotebookApi,
  type ErrorNotebookEntryItem,
  type ErrorNotebookListResponse,
  type ErrorNotebookPracticeResponse,
} from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';

interface ErrorNotebookPanelProps {
  subject?: string;
  onDueCountChange?: (dueCount: number) => void;
}

export default function ErrorNotebookPanel({
  subject,
  onDueCountChange,
}: ErrorNotebookPanelProps) {
  const { t } = useLang();
  const [data, setData] = useState<ErrorNotebookListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [selectedChoiceIds, setSelectedChoiceIds] = useState<number[]>([]);
  const [textAnswer, setTextAnswer] = useState('');
  const [matchingAnswers, setMatchingAnswers] = useState<Record<string, number>>({});
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<ErrorNotebookPracticeResponse | null>(null);

  const loadNotebook = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await ErrorNotebookApi.list({ subject });
      setData(res);
      setActiveIndex(0);
      setSelectedChoiceIds([]);
      setTextAnswer('');
      setMatchingAnswers({});
      setFeedback(null);
      onDueCountChange?.(res.due_count);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('err_retry_js'));
    } finally {
      setLoading(false);
    }
  }, [subject, onDueCountChange, t]);

  useEffect(() => {
    void loadNotebook();
  }, [loadNotebook]);

  const items: ErrorNotebookEntryItem[] = data?.items ?? [];
  const current: ErrorNotebookEntryItem | null = items[activeIndex] ?? null;

  const isMatching = Boolean(current && current.matching_prompts.length > 0);
  const isMcq = Boolean(current && !isMatching && current.choices.length > 0);

  const canSubmit = (() => {
    if (!current || submitting) return false;
    if (isMatching) {
      return current.matching_prompts.every((p) => typeof matchingAnswers[String(p.id)] === 'number');
    }
    if (isMcq) {
      return selectedChoiceIds.length > 0;
    }
    return Boolean(textAnswer.trim());
  })();

  const handleSubmitDrill = async (e: FormEvent) => {
    e.preventDefault();
    if (!current || !canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload = isMatching
        ? { matching: matchingAnswers }
        : isMcq
          ? { choice_ids: selectedChoiceIds }
          : { text_answer: textAnswer.trim() };
      const res = await ErrorNotebookApi.practice(current.id, payload);
      setFeedback(res);
      const nextDue = Math.max(0, (data?.due_count ?? 1) - 1);
      onDueCountChange?.(nextDue);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('err_retry_js'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleNext = () => {
    if (activeIndex + 1 < items.length) {
      setActiveIndex((idx) => idx + 1);
      setSelectedChoiceIds([]);
      setTextAnswer('');
      setMatchingAnswers({});
      setFeedback(null);
    } else {
      void loadNotebook();
    }
  };

  const stageLabel = (stage: number) => {
    if (stage >= 3) return t('errnb_stage_mastered');
    if (stage === 2) return t('errnb_stage_2');
    if (stage === 1) return t('errnb_stage_1');
    return t('errnb_stage_0');
  };

  return (
    <section
      className="st-card"
      aria-labelledby="errnb-title"
      style={{ padding: 18, display: 'grid', gap: 16 }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span
            style={{
              width: 40,
              height: 40,
              borderRadius: 12,
              display: 'inline-grid',
              placeItems: 'center',
              background: 'var(--brand-tint)',
              color: 'var(--brand-primary)',
              flexShrink: 0,
            }}
          >
            <BookOpenCheck size={20} aria-hidden />
          </span>
          <div>
            <h2 id="errnb-title" style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>
              {t('errnb_title')}
            </h2>
            <p className="muted small" style={{ margin: '2px 0 0' }}>
              {t('errnb_subtitle')}
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {data && (
            <>
              <span className="st-pill st-pill--amber">
                <Flame size={13} aria-hidden /> {t('errnb_due_badge').replace('{n}', String(data.due_count))}
              </span>
              <span className="st-pill st-pill--emerald">
                <Sparkles size={13} aria-hidden /> {t('errnb_mastered_badge').replace('{n}', String(data.mastered_count))}
              </span>
            </>
          )}
          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            onClick={() => void loadNotebook()}
            disabled={loading}
            style={{ minHeight: 44 }}
          >
            <RefreshCw size={14} aria-hidden />
            <span>{t('errnb_refresh_btn')}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="studio-alert is-bad" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <p className="muted">{t('loading')}</p>
      ) : !current ? (
        <div
          style={{
            padding: 24,
            borderRadius: 14,
            textAlign: 'center',
            background: 'var(--bg-elevated)',
            border: '1px dashed var(--border-strong)',
            display: 'grid',
            gap: 6,
          }}
        >
          <strong style={{ fontSize: 15 }}>{t('errnb_empty_title')}</strong>
          <p className="muted small" style={{ margin: 0 }}>
            {t('errnb_empty_desc')}
          </p>
        </div>
      ) : (
        <form
          onSubmit={(e) => void handleSubmitDrill(e)}
          style={{
            padding: 16,
            borderRadius: 14,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-subtle)',
            display: 'grid',
            gap: 14,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <span className="st-pill st-pill--neutral">
              {t('errnb_drill_progress')
                .replace('{current}', String(activeIndex + 1))
                .replace('{total}', String(items.length))}
            </span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="st-pill st-pill--amber">{stageLabel(current.mastery_stage)}</span>
              {current.source_test_title && (
                <span className="muted small">{current.source_test_title}</span>
              )}
            </div>
          </div>

          <p style={{ margin: 0, fontSize: 15, fontWeight: 700, lineHeight: 1.55, wordBreak: 'break-word' }}>
            {current.question_text}
          </p>

          {isMatching ? (
            <div style={{ display: 'grid', gap: 10 }}>
              {current.matching_prompts.map((prompt, idx) => (
                <div
                  key={prompt.id}
                  style={{
                    display: 'grid',
                    gap: 6,
                    padding: 10,
                    borderRadius: 12,
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <label
                    htmlFor={`errnb-match-${prompt.id}`}
                    style={{ fontSize: 14, fontWeight: 700, wordBreak: 'break-word' }}
                  >
                    {idx + 1}. {prompt.text}
                  </label>
                  <select
                    id={`errnb-match-${prompt.id}`}
                    disabled={Boolean(feedback) || submitting}
                    value={matchingAnswers[String(prompt.id)] ?? ''}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setMatchingAnswers((prev) => {
                        const next = { ...prev };
                        if (!e.target.value || Number.isNaN(val)) {
                          delete next[String(prompt.id)];
                        } else {
                          next[String(prompt.id)] = val;
                        }
                        return next;
                      });
                    }}
                    style={{
                      minHeight: 44,
                      padding: '8px 12px',
                      borderRadius: 10,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-elevated)',
                      color: 'var(--text-primary)',
                      fontSize: 14,
                    }}
                  >
                    <option value="">{t('errnb_select_match')}</option>
                    {current.matching_options.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.text}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          ) : isMcq ? (
            <div style={{ display: 'grid', gap: 8 }}>
              {current.choices.map((ch, idx) => {
                const picked = selectedChoiceIds.includes(ch.id);
                const isCorrectHighlight = feedback && feedback.correct_choice_ids.includes(ch.id);
                const letter = String.fromCharCode(65 + idx);
                return (
                  <button
                    key={ch.id}
                    type="button"
                    disabled={Boolean(feedback) || submitting}
                    onClick={() => setSelectedChoiceIds([ch.id])}
                    style={{
                      minHeight: 46,
                      padding: '10px 14px',
                      borderRadius: 12,
                      textAlign: 'left',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      cursor: feedback ? 'default' : 'pointer',
                      background: isCorrectHighlight
                        ? 'var(--success-bg)'
                        : picked
                          ? 'var(--brand-tint)'
                          : 'var(--bg-surface)',
                      color: 'var(--text-primary)',
                      border: `2px solid ${
                        isCorrectHighlight
                          ? 'var(--success-border)'
                          : picked
                            ? 'var(--brand-primary)'
                            : 'var(--border-subtle)'
                      }`,
                      fontWeight: picked ? 700 : 500,
                    }}
                  >
                    <span
                      style={{
                        width: 28,
                        height: 28,
                        borderRadius: 8,
                        display: 'inline-grid',
                        placeItems: 'center',
                        background: 'var(--bg-elevated)',
                        border: '1px solid var(--border-strong)',
                        fontWeight: 800,
                        flexShrink: 0,
                      }}
                    >
                      {letter}
                    </span>
                    <span style={{ wordBreak: 'break-word' }}>{ch.text}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <input
              type="text"
              value={textAnswer}
              disabled={Boolean(feedback) || submitting}
              onChange={(e) => setTextAnswer(e.target.value)}
              placeholder={t('errnb_text_placeholder')}
              style={{
                minHeight: 46,
                padding: '10px 14px',
                borderRadius: 12,
                border: '1px solid var(--border-strong)',
                background: 'var(--bg-surface)',
                color: 'var(--text-primary)',
                fontSize: 15,
              }}
            />
          )}

          {feedback && (
            <div
              role="status"
              style={{
                padding: 12,
                borderRadius: 12,
                background: feedback.is_correct ? 'var(--success-bg)' : 'var(--danger-bg)',
                border: `1px solid ${feedback.is_correct ? 'var(--success-border)' : 'var(--danger-border)'}`,
                color: feedback.is_correct ? 'var(--success-text)' : 'var(--danger-text)',
                display: 'grid',
                gap: 6,
              }}
            >
              <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                {feedback.is_correct ? <CheckCircle2 size={16} aria-hidden /> : <XCircle size={16} aria-hidden />}
                {feedback.is_correct ? t('errnb_feedback_correct') : t('errnb_feedback_wrong')}
              </strong>
              <span className="small">
                {t('errnb_next_review').replace('{date}', formatDateDMY(feedback.next_review_at))} · {stageLabel(feedback.mastery_stage)}
              </span>
              {feedback.explanation && (
                <p className="small" style={{ margin: 0, color: 'var(--text-primary)' }}>
                  {feedback.explanation}
                </p>
              )}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            {!feedback ? (
              <button
                type="submit"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={!canSubmit}
                style={{ minHeight: 44 }}
              >
                {submitting ? t('loading') : t('errnb_check_btn')}
              </button>
            ) : (
              <button
                type="button"
                className="st-btn-3d st-btn-3d--indigo"
                onClick={handleNext}
                style={{ minHeight: 44 }}
              >
                {activeIndex + 1 < items.length ? t('errnb_next_btn') : t('errnb_finish_btn')}
              </button>
            )}
          </div>
        </form>
      )}
    </section>
  );
}
