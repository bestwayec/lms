import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, ChevronDown, Minus, RotateCcw, Sparkles, X, Zap } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { CachedAiExplain, Tests as TestsApi, type ApiError } from '../lib/api';
import FormulaText from './FormulaText';
import {
  correctAnswer,
  givenAnswer,
  groupQuestions,
  isReviewable,
  statusOf,
  type ReviewGroup,
  type ReviewQuestion,
} from '../lib/review';

type Filter = 'all' | 'wrong' | 'blank';

interface ExplainState {
  loading?: boolean;
  text?: string;
  message?: string;
  upgrade?: boolean;
}

interface CachedExplainState {
  loading?: boolean;
  explanation?: string;
  cached?: boolean;
  error?: string;
  upgrade?: boolean;
}

interface Props {
  questions: ReviewQuestion[];
  /** Result id: needed for the on-demand AI explanation. */
  resultId: number;
  /** Attempt id: used for the shared DB-cached AI question explanation endpoint. */
  attemptId?: number | null;
  /** Renders a per-question "Problem with this question?" control. */
  renderIssue?: (q: ReviewQuestion) => React.ReactNode;
}

const StatusIcon = ({ status }: { status: string }) =>
  status === 'correct' ? (
    <Check size={14} aria-hidden="true" />
  ) : status === 'wrong' ? (
    <X size={14} aria-hidden="true" />
  ) : (
    <Minus size={14} aria-hidden="true" />
  );

const anchorOf = (key: string) => `rv-g-${key.replace(/\W+/g, '_')}`;

/**
 * Per-question review of a finished attempt: what you answered, the right answer,
 * and — for mistakes — why (deterministic hint, stored explanation and evidence,
 * and an on-demand AI explanation for paid plans).
 */
export default function QuestionReview({ questions, resultId, attemptId, renderIssue }: Props) {
  const { t, lang } = useLang();
  const items = useMemo(() => questions.filter(isReviewable), [questions]);
  const [filter, setFilter] = useState<Filter>('all');
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const [explain, setExplain] = useState<Record<number, ExplainState>>({});
  const [cachedExplain, setCachedExplain] = useState<Record<number, CachedExplainState>>({});
  const [socratic, setSocratic] = useState<Record<number, { loading?: boolean; text?: string; error?: string }>>({});

  const counts = useMemo(() => {
    let wrong = 0;
    let blank = 0;
    for (const q of items) {
      const s = statusOf(q);
      if (s === 'wrong' || s === 'partial') wrong += 1;
      if (s === 'blank') blank += 1;
    }
    return { all: items.length, wrong, blank };
  }, [items]);

  const fullGroups = useMemo(() => groupQuestions(items), [items]);
  const groups = useMemo<ReviewGroup[]>(() => {
    const visible = items.filter((q) => {
      const s = statusOf(q);
      return filter === 'all' || (filter === 'wrong' ? s === 'wrong' || s === 'partial' : s === 'blank');
    });
    return groupQuestions(visible);
  }, [items, filter]);
  const hasStructure = fullGroups.some((g) => g.sectionCode || g.partNumber);

  if (items.length === 0) return null;

  const groupTitle = (g: ReviewGroup) => {
    if (!g.sectionCode && !g.partNumber) return t('rv_flat_group');
    const section = g.sectionCode ? t(`omr_section_${g.sectionCode}`, g.sectionName || g.sectionCode) : '';
    const part = g.partNumber ? `${t('rv_part')} ${g.partNumber}` : '';
    return [section, part, g.partTitle].filter(Boolean).join(' · ');
  };

  const askSocratic = async (q: ReviewQuestion, userAns: string) => {
    setSocratic((prev) => ({ ...prev, [q.question_id]: { loading: true } }));
    try {
      const res = await TestsApi.socraticTutor({
        question_id: q.question_id,
        result_id: resultId,
        user_answer: userAns,
      });
      setSocratic((prev) => ({
        ...prev,
        [q.question_id]: { text: res.explanation },
      }));
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : (e && typeof e === 'object' && 'message' in e ? String((e as { message: unknown }).message) : null);
      setSocratic((prev) => ({
        ...prev,
        [q.question_id]: { error: msg || t('rv_socratic_error') },
      }));
    }
  };

  const ask = async (q: ReviewQuestion) => {
    setExplain((prev) => ({ ...prev, [q.question_id]: { loading: true } }));
    try {
      const res = await TestsApi.explainResultQuestion(resultId, q.question_id, lang);
      setExplain((prev) => ({
        ...prev,
        [q.question_id]: res.text ? { text: res.text } : { message: t('rv_explain_unavailable') },
      }));
    } catch (e) {
      const err = e as ApiError;
      const state: ExplainState =
        err.code === 'paid_only'
          ? { message: t('rv_explain_paid'), upgrade: true }
          : err.code === 'limit'
            ? { message: t('rv_explain_limit') }
            : { message: t('rv_explain_failed') };
      setExplain((prev) => ({ ...prev, [q.question_id]: state }));
    }
  };

  const askCachedExplain = async (q: ReviewQuestion) => {
    if (!attemptId) return;
    setCachedExplain((prev) => ({ ...prev, [q.question_id]: { loading: true } }));
    try {
      const res = await CachedAiExplain.explain(attemptId, q.question_id, lang);
      setCachedExplain((prev) => ({
        ...prev,
        [q.question_id]: {
          explanation: res.explanation,
          cached: Boolean(res.cached),
        },
      }));
    } catch (e) {
      const err = e as ApiError;
      const isSubErr =
        err.code === 'PLAN_REQUIRED' ||
        err.code === 'DENIED_SUBSCRIPTION_REQUIRED' ||
        err.code === 'paid_only';
      const msg = isSubErr
        ? t('rv_explain_paid')
        : err.code === 'ATTEMPT_NOT_SUBMITTED'
          ? t('ai_explain_not_submitted')
          : err.code === 'AI_EXPLAIN_UNAVAILABLE'
            ? t('ai_explain_unavailable')
            : err.detail || err.message || t('ai_explain_unavailable');
      setCachedExplain((prev) => ({
        ...prev,
        [q.question_id]: { error: msg, upgrade: isSubErr },
      }));
    }
  };

  const hintText = (q: ReviewQuestion): string => {
    if (!q.hint) return '';
    return t(`rv_hint_${q.hint.code}`).replace('{limit}', String(q.hint.limit ?? ''));
  };

  const renderCard = (q: ReviewQuestion) => {
    const status = statusOf(q);
    const given = givenAnswer(q);
    const right = correctAnswer(q);
    const missed = status === 'wrong' || status === 'partial' || status === 'blank';
    const ex = explain[q.question_id];
    const soc = socratic[q.question_id];
    const hint = hintText(q);
    const hasWhy = missed;

    return (
      <li key={q.question_id} id={`q-${q.question_id}`} className={`rv-card rv-card--${status}`}>
        <div className="rv-card__head">
          <span className="rv-num">{q.number ?? '·'}</span>
          <span className="rv-type">{t(`rv_type_${q.question_type}`, q.question_type)}</span>
          {q.difficulty_level && (
            <span
              className={`st-pill tabular-nums ${
                q.difficulty_level === 'easy'
                  ? 'st-pill--emerald'
                  : q.difficulty_level === 'hard'
                    ? 'st-pill--danger'
                    : 'st-pill--amber'
              }`}
              style={{ fontSize: 11, padding: '2px 8px' }}
            >
              {q.difficulty_level === 'easy' ? 'Oson' : q.difficulty_level === 'hard' ? 'Qiyin' : 'O‘rta'}
              {typeof q.accuracy_pct === 'number' ? ` · ${Math.round(q.accuracy_pct)}%` : ''}
            </span>
          )}
          <span className={`rv-status rv-status--${status}`}>
            <StatusIcon status={status} />
            {t(`rv_status_${status}`)}
          </span>
        </div>

        {q.group_title && <p className="rv-group-title">{q.group_title}</p>}
        <p className="rv-question">{q.question_text}</p>

        {status !== 'hidden' ? (
          <dl className="rv-answers">
            <div className={`rv-answer rv-answer--given${status === 'correct' ? ' is-right' : ''}`}>
              <dt>{t('rv_your_answer')}</dt>
              <dd>{given || <span className="rv-muted">{t('rv_no_answer')}</span>}</dd>
            </div>
            {missed && (
              <div className="rv-answer rv-answer--right">
                <dt>{t('rv_correct_answer')}</dt>
                <dd>{right || '—'}</dd>
              </div>
            )}
          </dl>
        ) : (
          <p className="rv-muted">{t('rv_hidden_note')}</p>
        )}

        {hasWhy && (
          <div className="rv-why">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
              <h4>{t('rv_why_title')}</h4>
              {!soc?.text && !soc?.loading && (
                <button
                  type="button"
                  onClick={() => void askSocratic(q, given)}
                  style={{
                    padding: '6px 12px',
                    borderRadius: '8px',
                    border: '1px solid rgba(200, 146, 42, 0.4)',
                    background: 'linear-gradient(135deg, rgba(200, 146, 42, 0.15), rgba(200, 146, 42, 0.05))',
                    color: 'var(--warning-text)',
                    fontWeight: 600,
                    fontSize: '12px',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    cursor: 'pointer',
                    transition: 'all 0.2s ease',
                  }}
                >
                  <span>🧠</span>
                  <span>{t('rv_socratic_btn')}</span>
                </button>
              )}
            </div>

            {soc?.loading && (
              <div
                style={{
                  margin: '10px 0',
                  padding: '12px 16px',
                  borderRadius: '10px',
                  background: 'rgba(200, 146, 42, 0.08)',
                  backdropFilter: 'blur(8px)',
                  border: '1px solid rgba(200, 146, 42, 0.25)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                }}
              >
                <div
                  style={{
                    width: '16px',
                    height: '16px',
                    border: '2px solid #C8922A',
                    borderTopColor: 'transparent',
                    borderRadius: '50%',
                    animation: 'spin 0.8s linear infinite',
                  }}
                />
                <span style={{ fontSize: '13px', fontWeight: 500, color: 'var(--warning-text)' }}>
                  {t('rv_socratic_loading')}
                </span>
              </div>
            )}

            {soc?.text && (
              <div
                style={{
                  margin: '10px 0',
                  padding: '14px 18px',
                  borderRadius: '12px',
                  background: 'var(--st-bg-elevated)',
                  border: '1px solid var(--st-gold-border)',
                  boxShadow: 'var(--st-shadow-card)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                  <span style={{ fontSize: '16px' }}>🧠</span>
                  <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--warning-text)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                    {t('rv_socratic_title')}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: '13.5px', lineHeight: 1.6, color: 'inherit' }}>
                  {soc.text}
                </p>
              </div>
            )}
            {hint && <p className="rv-hint">{hint}</p>}
            {q.explanation && (
              <p className="rv-explanation">
                {q.explanation}{' '}
                {q.explanation_status === 'draft' && <span className="rv-draft">{t('rv_draft_badge')}</span>}
              </p>
            )}
            {q.evidence && (
              <blockquote className="rv-evidence">
                <span>{t('rv_evidence')}</span>
                {q.evidence}
              </blockquote>
            )}
            {ex?.text && (
              <div className="rv-ai">
                <span className="rv-ai__label">
                  <Sparkles size={13} aria-hidden="true" /> {t('rv_explain_ai_label')}
                </span>
                <p>{ex.text}</p>
              </div>
            )}
            {ex?.message && (
              <p className="rv-muted" role="status">
                {ex.message} {ex.upgrade && <Link to="/pricing">{t('rv_explain_upgrade')}</Link>}
              </p>
            )}
            {q.can_ai_explain && !ex?.text && (
              <button
                type="button"
                className="ui-btn ui-btn--sm"
                disabled={ex?.loading}
                onClick={() => void ask(q)}
              >
                <Sparkles size={14} aria-hidden="true" />
                {ex?.loading ? t('rv_explain_loading') : t('rv_explain_btn')}
              </button>
            )}
          </div>
        )}

        {attemptId && status !== 'hidden' && (() => {
          const ce = cachedExplain[q.question_id];
          return (
            <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
              {!ce?.explanation && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    disabled={Boolean(ce?.loading)}
                    onClick={() => void askCachedExplain(q)}
                    className={`st-btn-3d st-btn-3d--sm ${missed ? 'st-btn-3d--amber' : 'st-btn-3d--neutral'}`}
                    style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
                  >
                    <Sparkles size={15} aria-hidden="true" />
                    <span>{ce?.loading ? t('ai_explain_loading') : t('ai_explain_solve_btn')}</span>
                  </button>
                </div>
              )}

              {ce?.loading && (
                <div
                  role="status"
                  style={{
                    padding: '12px 14px',
                    borderRadius: 12,
                    border: '1px solid var(--st-border-subtle)',
                    background: 'var(--st-bg-elevated)',
                    fontSize: 13.5,
                    color: 'var(--st-text-secondary)',
                  }}
                >
                  {t('ai_explain_loading')}
                </div>
              )}

              {ce?.error && !ce?.loading && (
                <div
                  role="alert"
                  style={{
                    padding: '10px 14px',
                    borderRadius: 12,
                    border: '1px solid var(--st-danger-border)',
                    background: 'var(--st-bg-elevated)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                    gap: 8,
                    fontSize: 13,
                  }}
                >
                  <span style={{ color: 'var(--st-danger)', fontWeight: 600 }}>
                    {ce.error}
                  </span>
                  {ce.upgrade ? (
                    <Link
                      to="/subscribe"
                      className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                      style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6, textDecoration: 'none' }}
                    >
                      <Sparkles size={14} aria-hidden="true" />
                      <span>{t('rv_explain_upgrade')}</span>
                    </Link>
                  ) : (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      onClick={() => void askCachedExplain(q)}
                      style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 5 }}
                    >
                      <RotateCcw size={14} aria-hidden="true" />
                      <span>{t('ai_explain_retry')}</span>
                    </button>
                  )}
                </div>
              )}

              {ce?.explanation && (
                <div
                  role="region"
                  aria-label={t('ai_explain_title')}
                  style={{
                    padding: '14px 16px',
                    borderRadius: 12,
                    border: '1px solid var(--st-emerald-border)',
                    background: 'var(--st-bg-elevated)',
                    display: 'grid',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 6,
                        fontSize: 12.5,
                        fontWeight: 800,
                        color: 'var(--st-emerald)',
                        textTransform: 'uppercase',
                        letterSpacing: '0.03em',
                      }}
                    >
                      <Sparkles size={14} aria-hidden="true" />
                      <span>{t('ai_explain_title')}</span>
                    </span>
                    {ce.cached && (
                      <span
                        className="st-pill st-pill--emerald"
                        style={{ fontSize: 11.5, display: 'inline-flex', alignItems: 'center', gap: 4 }}
                      >
                        <Zap size={12} aria-hidden="true" />
                        <span>{t('ai_explain_cached_badge')}</span>
                      </span>
                    )}
                  </div>
                  <div style={{ display: 'grid', gap: 6, fontSize: 14, lineHeight: 1.65 }}>
                    {ce.explanation
                      .split(/\n+/)
                      .map((line) => line.trim())
                      .filter(Boolean)
                      .map((line, idx) => (
                        <FormulaText key={idx} as="p" text={line} style={{ margin: 0 }} />
                      ))}
                  </div>
                </div>
              )}
            </div>
          );
        })()}

        {renderIssue && <div className="rv-issue">{renderIssue(q)}</div>}
      </li>
    );
  };

  return (
    <section className="rv" aria-label={t('rv_title')}>
      <h3 className="rv-title">{t('rv_title')}</h3>

      {hasStructure && (
        <div className="rv-summary">
          <h4>{t('rv_by_part')}</h4>
          <ul>
            {fullGroups.map((g) => (
              <li key={g.key}>
                <a href={`#${anchorOf(g.key)}`} onClick={() => setClosed((prev) => ({ ...prev, [g.key]: false }))}>
                  <span>{groupTitle(g)}</span>
                  <b>
                    {g.correct}/{g.items.length}
                  </b>
                </a>
                <span className="rv-bar" aria-hidden="true">
                  <i style={{ width: `${(g.correct / g.items.length) * 100}%` }} />
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="rv-filters" role="group" aria-label={t('rv_title')}>
        {(['all', 'wrong', 'blank'] as Filter[]).map((f) => (
          <button
            key={f}
            type="button"
            className={`rv-chip${filter === f ? ' is-active' : ''}`}
            aria-pressed={filter === f}
            onClick={() => setFilter(f)}
          >
            {t(`rv_filter_${f}`)} <b>{counts[f]}</b>
          </button>
        ))}
      </div>

      {groups.length === 0 ? (
        <p className="rv-muted">{t('rv_empty_filter')}</p>
      ) : (
        groups.map((g) => {
          const full = fullGroups.find((x) => x.key === g.key) ?? g;
          const isClosed = closed[g.key] === true;
          return (
            <div key={g.key} className="rv-group" id={anchorOf(g.key)}>
              {(hasStructure || groups.length > 1) && (
                <button
                  type="button"
                  className="rv-group__head"
                  aria-expanded={!isClosed}
                  aria-label={`${groupTitle(g)} — ${t('rv_group_toggle')}`}
                  onClick={() => setClosed((prev) => ({ ...prev, [g.key]: !isClosed }))}
                >
                  <span>{groupTitle(g)}</span>
                  <span className="rv-group__score">
                    {full.correct}/{full.items.length}
                  </span>
                  <ChevronDown size={18} aria-hidden="true" className={isClosed ? '' : 'is-open'} />
                </button>
              )}
              {!isClosed && <ol className="rv-list">{g.items.map(renderCard)}</ol>}
            </div>
          );
        })
      )}
    </section>
  );
}
