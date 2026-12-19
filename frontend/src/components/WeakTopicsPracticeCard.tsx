import { useEffect, useState } from 'react';
import { CheckCircle2, RotateCcw, Target } from 'lucide-react';
import { Modal } from './ui';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

interface WeakTopicRow {
  topic: string;
  total: number;
  correct: number;
  missed: number;
  accuracy_pct: number;
}

interface PracticeQuestion {
  id: number;
  text: string;
  question_type: string;
  explanation: string;
  topic: string;
  choices: { id: number; text: string; is_correct: boolean }[];
}

export default function WeakTopicsPracticeCard({ resultId }: { resultId: number }) {
  const { t } = useLang();
  const [topics, setTopics] = useState<WeakTopicRow[]>([]);
  const [missedCount, setMissedCount] = useState(0);
  const [loaded, setLoaded] = useState(false);

  const [practiceOpen, setPracticeOpen] = useState(false);
  const [practiceLoading, setPracticeLoading] = useState(false);
  const [practiceQuestions, setPracticeQuestions] = useState<PracticeQuestion[]>([]);
  const [practiceMsg, setPracticeMsg] = useState('');
  const [picked, setPicked] = useState<Record<number, number>>({});

  useEffect(() => {
    let active = true;
    api<{ weak_topics: WeakTopicRow[]; missed_count: number }>(
      `/api/v1/results/${resultId}/weak-topics/`,
    )
      .then((res) => {
        if (!active) return;
        setTopics(res.weak_topics || []);
        setMissedCount(res.missed_count || 0);
        setLoaded(true);
      })
      .catch(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [resultId]);

  async function startMistakesPractice() {
    setPracticeLoading(true);
    setPracticeMsg('');
    setPicked({});
    try {
      const res = await api<{
        has_mistakes: boolean;
        message?: string;
        questions?: PracticeQuestion[];
      }>(`/api/v1/results/${resultId}/practice-mistakes/`, { method: 'POST' });
      if (!res.has_mistakes || !(res.questions?.length)) {
        setPracticeQuestions([]);
        setPracticeMsg(res.message || t('s3b_no_mistakes'));
      } else {
        setPracticeQuestions(res.questions);
      }
      setPracticeOpen(true);
    } catch {
      setPracticeMsg(t('error'));
      setPracticeOpen(true);
    } finally {
      setPracticeLoading(false);
    }
  }

  if (!loaded) return null;

  return (
    <>
      <section className="st-card" style={{ display: 'grid', gap: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Target size={18} aria-hidden />
            <strong style={{ fontSize: 15 }}>{t('s3b_weak_topics_title')}</strong>
          </div>
          <button
            type="button"
            className="btn primary"
            style={{ minHeight: 44 }}
            disabled={practiceLoading}
            onClick={() => void startMistakesPractice()}
          >
            <RotateCcw size={15} aria-hidden /> {t('s3b_practice_mistakes_cta')}
            {missedCount > 0 ? ` (${missedCount})` : ''}
          </button>
        </div>

        {topics.length > 0 ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {topics.map((row) => (
              <div key={row.topic} style={{ display: 'grid', gap: 4 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5 }} className="tabular-nums">
                  <span>{row.topic}</span>
                  <span className="muted">
                    {row.correct}/{row.total} ({row.accuracy_pct.toFixed(0)}%)
                  </span>
                </div>
                <div style={{ height: 8, borderRadius: 999, background: 'var(--surface-2, rgba(148,163,184,0.22))', overflow: 'hidden' }}>
                  <div
                    style={{
                      width: `${Math.max(4, Math.min(100, row.accuracy_pct))}%`,
                      height: '100%',
                      borderRadius: 999,
                      background: row.accuracy_pct < 50 ? 'var(--st-danger, #dc2626)' : 'var(--st-streak, #f59e0b)',
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted small" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
            <CheckCircle2 size={15} aria-hidden /> {t('s3b_no_mistakes')}
          </p>
        )}
      </section>

      {practiceOpen && (
        <Modal
          open
          title={t('s3b_practice_mistakes_cta')}
          onClose={() => setPracticeOpen(false)}
          maxWidth={640}
        >
          {practiceQuestions.length === 0 ? (
            <p style={{ margin: 0 }}>{practiceMsg || t('s3b_no_mistakes')}</p>
          ) : (
            <div style={{ display: 'grid', gap: 14 }}>
              {practiceQuestions.map((q, idx) => {
                const chosenId = picked[q.id];
                return (
                  <div key={q.id} className="card" style={{ padding: 12, display: 'grid', gap: 8 }}>
                    <div className="muted small">{idx + 1}. {q.topic}</div>
                    <strong>{q.text}</strong>
                    <div style={{ display: 'grid', gap: 6 }}>
                      {q.choices.map((c) => {
                        const isChosen = chosenId === c.id;
                        const reveal = chosenId !== undefined;
                        const borderColor = reveal
                          ? c.is_correct
                            ? 'var(--st-success, #16a34a)'
                            : isChosen
                              ? 'var(--st-danger, #dc2626)'
                              : undefined
                          : undefined;
                        return (
                          <button
                            key={c.id}
                            type="button"
                            className="btn secondary"
                            style={{
                              minHeight: 44,
                              justifyContent: 'flex-start',
                              textAlign: 'left',
                              borderColor,
                            }}
                            onClick={() => setPicked((prev) => ({ ...prev, [q.id]: c.id }))}
                          >
                            {c.text}
                          </button>
                        );
                      })}
                    </div>
                    {chosenId !== undefined && q.explanation && (
                      <small className="muted">{q.explanation}</small>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
