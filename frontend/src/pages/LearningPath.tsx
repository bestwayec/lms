import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Alert } from '../components/ui';
import MistakeNotebookSection, { type MistakeSubjectFilter } from '../components/MistakeNotebookSection';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';
import { isValidSubject, useSubject, type Subject } from '../lib/useSubject';

const SUBJECT_FILTER_ORDER: MistakeSubjectFilter[] = ['all', 'uzbek', 'chemistry', 'biology', 'law', 'english'];

type Overview = {
  subject: string;
  goal: { target_percentage: number; weekly_tests: number; target_date: string | null } | null;
  progress: {
    results_total: number;
    this_week: number;
    average_30d: number | null;
    average_prev_30d: number | null;
    trend: number | null;
    goal_gap: number | null;
  };
  topics: { topic: string; correct: number; answered: number; accuracy: number }[];
  weak_topics: { topic: string; accuracy: number }[];
  review_due: number;
  review_total: number;
  next_difficulty: string;
  recommendations: (
    | { kind: 'review'; count: number }
    | { kind: 'topic'; topic: string; accuracy: number }
    | { kind: 'weekly_goal'; remaining: number }
    | { kind: 'tests'; difficulty: string; tests: { id: number; title: string; difficulty: string }[] }
  )[];
};

type Card = {
  id: number;
  box: number;
  subject?: string;
  topic?: string;
  question: {
    text: string;
    type: string;
    passage: string;
    choices: { id: number; text: string }[];
  };
};

type Feedback = {
  correct: boolean;
  box: number;
  correct_choice_ids: number[];
  correct_text: string;
  explanation: string;
};

/** Personal learning path, cross-subject Leitner revision, and Mistake Notebook across all 5 subjects. */
export default function LearningPath() {
  const { t } = useLang();
  const active = useSubject();
  const [params, setParams] = useSearchParams();
  const rawSubject = params.get('subject');
  const subjectFilter: MistakeSubjectFilter =
    rawSubject === 'all' ? 'all' : isValidSubject(rawSubject) ? rawSubject : active;
  const overviewSubject: Subject = subjectFilter === 'all' ? active : subjectFilter;

  const [data, setData] = useState<Overview>();
  const [error, setError] = useState('');
  const [reviewing, setReviewing] = useState(false);
  const [reload, setReload] = useState(0);

  const pickSubject = (next: MistakeSubjectFilter) => {
    setData(undefined);
    setError('');
    setReviewing(false);
    setParams({ subject: next });
  };

  useEffect(() => {
    let current = true;
    api<Overview>(`/api/v1/learning/overview/?subject=${overviewSubject}`)
      .then((r) => {
        if (current) {
          setData(r);
          setError('');
        }
      })
      .catch((e: unknown) => {
        if (current) setError(e instanceof Error ? e.message : t('error'));
      });
    return () => {
      current = false;
    };
  }, [overviewSubject, reload, t]);

  const p = data?.progress;

  return (
    <div className="lp-page" style={{ display: 'grid', gap: 16 }}>
      <header className="lp-head gx-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="st-font-display" style={{ fontSize: 'clamp(1.65rem, 3vw, 2.25rem)', margin: 0 }}>
            {t('lp_title')}
          </h1>
          <p className="muted small" style={{ margin: '4px 0 0' }}>{t('lp_source_note')}</p>
        </div>
      </header>

      {/* All-5-Subject Selector Pills (supports ?subject=all|uzbek|chemistry|biology|law|english) */}
      <div className="st-chip-row" role="tablist" aria-label={t('all_subjects')}>
        {SUBJECT_FILTER_ORDER.map((sf) => (
          <button
            key={sf}
            type="button"
            role="tab"
            aria-selected={subjectFilter === sf}
            className={`st-chip${subjectFilter === sf ? ' is-active' : ''}`}
            onClick={() => pickSubject(sf)}
          >
            {sf === 'all' ? t('cat_filter_all') : t(`subject_${sf}`)}
          </button>
        ))}
      </div>

      {error && <Alert tone="danger">{error}</Alert>}

      {/* Cross-Subject Leitner Spaced Repetition Session */}
      {!reviewing && (
        <section className="st-card lp-next-review" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div>
            <h2 style={{ margin: '0 0 4px', fontSize: 17, fontWeight: 800 }}>{t('lp_review_due')}</h2>
            <p className="muted small" style={{ margin: 0 }}>
              {t('lp_rec_review').replace('{n}', String(data?.review_due ?? 0))} · {subjectFilter === 'all' ? t('cat_filter_all') : t(`subject_${subjectFilter}`)}
            </p>
          </div>
          <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => setReviewing(true)}>
            {t('lp_start_review')}
          </button>
        </section>
      )}

      {reviewing && (
        <ReviewSession
          subject={subjectFilter}
          onClose={() => {
            setReviewing(false);
            setReload((n) => n + 1);
          }}
        />
      )}

      {/* Unified Mistake Notebook across all 5 subjects */}
      <MistakeNotebookSection id="mistakes" subject={subjectFilter} onSubjectChange={pickSubject} />

      {!data || !p ? (
        !error && <p role="status">{t('loading')}</p>
      ) : (
        <>
          <section className="lp-tiles" aria-label={t('lp_progress')}>
            <Tile
              label={t('lp_avg_30d')}
              value={p.average_30d !== null ? `${p.average_30d}%` : '—'}
              hint={p.trend !== null ? `${p.trend > 0 ? '+' : ''}${p.trend} ${t('lp_vs_prev')}` : t('lp_no_trend')}
            />
            <Tile
              label={t('lp_this_week')}
              value={data.goal ? `${p.this_week} / ${data.goal.weekly_tests}` : String(p.this_week)}
              hint={t('lp_tests_done')}
            />
            <Tile
              label={t('lp_review_due')}
              value={String(data.review_due)}
              hint={`${t('lp_cards_total')}: ${data.review_total}`}
            />
            <Tile
              label={t('lp_goal')}
              value={data.goal ? `${data.goal.target_percentage}%` : '—'}
              hint={
                p.goal_gap !== null
                  ? p.goal_gap > 0
                    ? t('lp_gap').replace('{n}', String(p.goal_gap))
                    : t('lp_goal_met')
                  : t('lp_set_goal_hint')
              }
            />
          </section>

          {p.results_total === 0 ? (
            <div className="st-card lp-empty">
              <p>{t('lp_empty')}</p>
              <Link className="st-btn-3d st-btn-3d--emerald" to={`/tests?subject=${subjectFilter}`}>
                {t('lp_go_tests')}
              </Link>
            </div>
          ) : (
            <>
              <section className="st-card lp-section" aria-labelledby="lp-recs">
                <h2 id="lp-recs">{t('lp_recommendations')}</h2>
                {!data.recommendations.length ? (
                  <p className="muted">{t('lp_no_recs')}</p>
                ) : (
                  <ul className="lp-recs">
                    {data.recommendations.map((r, i) => (
                      <li key={i}>
                        {r.kind === 'review' && <span>{t('lp_rec_review').replace('{n}', String(r.count))}</span>}
                        {r.kind === 'topic' && (
                          <span>{t('lp_rec_topic').replace('{topic}', r.topic).replace('{n}', String(r.accuracy))}</span>
                        )}
                        {r.kind === 'weekly_goal' && (
                          <span>{t('lp_rec_weekly').replace('{n}', String(r.remaining))}</span>
                        )}
                        {r.kind === 'tests' && (
                          <div className="lp-rec-tests">
                            <span>{t('lp_rec_tests').replace('{level}', t(`lp_level_${r.difficulty}`))}</span>
                            {r.tests.map((test) => (
                              <Link key={test.id} className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to={`/tests/${test.id}`}>
                                {test.title}
                              </Link>
                            ))}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="st-card lp-section" aria-labelledby="lp-topics">
                <h2 id="lp-topics">{t('lp_topics')}</h2>
                {!data.topics.length ? (
                  <p className="muted">{t('lp_no_topics')}</p>
                ) : (
                  <ul className="lp-topics">
                    {data.topics.map((topic) => (
                      <li key={topic.topic}>
                        <span className="lp-topics__name">{t(`topic_${topic.topic}`, topic.topic)}</span>
                        <span className="lp-bar" aria-hidden="true">
                          <span className={topic.accuracy < 60 ? 'is-weak' : ''} style={{ width: `${topic.accuracy}%` }} />
                        </span>
                        <span className="lp-topics__val">
                          {topic.accuracy}% · {topic.correct}/{topic.answered}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}

          <GoalForm key={overviewSubject} subject={overviewSubject} goal={data.goal} onSaved={setData} />
        </>
      )}
    </div>
  );
}

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="lp-tile">
      <span className="lp-tile__label">{label}</span>
      <strong>{value}</strong>
      <small className="muted">{hint}</small>
    </div>
  );
}

function GoalForm({ subject, goal, onSaved }: { subject: string; goal: Overview['goal']; onSaved: (o: Overview) => void }) {
  const { t } = useLang();
  const [target, setTarget] = useState(goal?.target_percentage ?? 80);
  const [weekly, setWeekly] = useState(goal?.weekly_tests ?? 3);
  const [date, setDate] = useState(goal?.target_date ?? '');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMsg('');
    try {
      onSaved(
        await api<Overview>('/api/v1/learning/overview/', {
          method: 'PUT',
          body: JSON.stringify({
            subject,
            target_percentage: target,
            weekly_tests: weekly,
            target_date: date || null,
          }),
        }),
      );
      setMsg(t('lp_goal_saved'));
    } catch (e: unknown) {
      setMsg(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="st-card lp-section lp-goal" onSubmit={submit} aria-labelledby="lp-goal-h">
      <h2 id="lp-goal-h">{t('lp_goal')} · {t(`subject_${subject}`, subject)}</h2>
      <div className="lesson-editor__dates">
        <label>{t('lp_target_pct')}<input type="number" min={1} max={100} value={target} onChange={(e) => setTarget(Number(e.target.value))} /></label>
        <label>{t('lp_weekly_tests')}<input type="number" min={1} max={50} value={weekly} onChange={(e) => setWeekly(Number(e.target.value))} /></label>
        <label>{t('lp_target_date')}<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      </div>
      <div className="lp-goal__actions">
        <button className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy}>{t('save')}</button>
        {msg && <span role="status" className="muted small">{msg}</span>}
      </div>
    </form>
  );
}

function ReviewSession({ subject, onClose }: { subject: string; onClose: () => void }) {
  const { t } = useLang();
  const [cards, setCards] = useState<Card[]>();
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<number[]>([]);
  const [textAnswer, setTextAnswer] = useState('');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    api<{ results: Card[] }>(`/api/v1/learning/review/?subject=${encodeURIComponent(subject)}`)
      .then((r) => setCards(r.results))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : t('error')));
  }, [subject, t]);

  useEffect(() => {
    load();
  }, [load]);

  if (error) return <Alert tone="danger">{error}</Alert>;
  if (!cards) return <p role="status">{t('loading')}</p>;
  const card = cards[index];
  if (!card) {
    return (
      <div className="st-card lp-section">
        <p>{t('lp_review_done')}</p>
        <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={onClose}>
          {t('close')}
        </button>
      </div>
    );
  }

  const isTextMode = card.question.choices.length === 0;

  async function check() {
    try {
      setFeedback(
        await api<Feedback>(`/api/v1/learning/review/${card.id}/answer/`, {
          method: 'POST',
          body: JSON.stringify(isTextMode ? { choice_ids: [], text: textAnswer } : { choice_ids: picked }),
        }),
      );
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    }
  }

  return (
    <section className="st-card lp-section lp-review" aria-live="polite" style={{ display: 'grid', gap: 12 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <div className="lp-review__meta muted small st-font-mono">
          {index + 1} / {cards.length} · {t('lp_box')} {card.box}
        </div>
        {card.subject && (
          <span className={`st-pill ${card.subject === 'english' ? 'st-pill--indigo' : 'st-pill--emerald'}`}>
            {t(`subject_${card.subject}`, card.subject)}
            {card.topic ? ` · ${card.topic}` : ''}
          </span>
        )}
      </div>

      {card.question.passage && <p className="lp-review__passage">{card.question.passage}</p>}
      <p className="lp-review__q">{card.question.text}</p>

      {isTextMode ? (
        <label style={{ display: 'grid', gap: 6 }}>
          <span className="small muted">{t('lp_review_answer_input_label')}</span>
          <input
            type="text"
            className="ui-input"
            disabled={Boolean(feedback)}
            placeholder={t('lp_review_answer_placeholder')}
            value={textAnswer}
            onChange={(e) => setTextAnswer(e.target.value)}
          />
        </label>
      ) : (
        <div className="lp-review__choices">
          {card.question.choices.map((c) => {
            const state = feedback
              ? feedback.correct_choice_ids.includes(c.id)
                ? 'is-right'
                : picked.includes(c.id)
                  ? 'is-wrong'
                  : ''
              : picked.includes(c.id)
                ? 'is-picked'
                : '';
            return (
              <button
                key={c.id}
                type="button"
                className={`lp-choice ${state}`}
                disabled={Boolean(feedback)}
                aria-pressed={picked.includes(c.id)}
                onClick={() => setPicked((prev) => (prev.includes(c.id) ? prev.filter((x) => x !== c.id) : [...prev, c.id]))}
              >
                {c.text}
              </button>
            );
          })}
        </div>
      )}

      {feedback && (
        <Alert tone={feedback.correct ? 'success' : 'warning'}>
          {t(feedback.correct ? 'lp_correct' : 'lp_incorrect')}{' '}
          {feedback.correct_text && `${t('answer')}: ${feedback.correct_text}`}
          {feedback.explanation && <span className="lp-review__expl">{feedback.explanation}</span>}
        </Alert>
      )}

      <div className="lp-goal__actions" style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {!feedback ? (
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            disabled={isTextMode ? !textAnswer.trim() : !picked.length}
            onClick={() => void check()}
          >
            {isTextMode ? t('lp_review_submit_text') : t('lp_check')}
          </button>
        ) : (
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            onClick={() => {
              setFeedback(null);
              setPicked([]);
              setTextAnswer('');
              setIndex(index + 1);
            }}
          >
            {t('lp_next')}
          </button>
        )}
        <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={onClose}>
          {t('close')}
        </button>
      </div>
    </section>
  );
}
