import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, BellRing, Target } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

export interface PostExamWeakTopic {
  topic: string;
  missed?: number;
  accuracy_pct?: number;
}

interface PostExamNextActionCardProps {
  /** Optional test result ID used to fetch weak topic tags for this exam */
  resultId?: number;
  /** Optional precomputed weak topics (skips network call when provided) */
  weakTopics?: PostExamWeakTopic[];
}

export default function PostExamNextActionCard({
  resultId,
  weakTopics: providedTopics,
}: PostExamNextActionCardProps) {
  const { user } = useAuth();
  const { t } = useLang();
  const [fetchedTopics, setFetchedTopics] = useState<PostExamWeakTopic[]>([]);
  const [loaded, setLoaded] = useState(Boolean(providedTopics !== undefined || !resultId));

  useEffect(() => {
    if (providedTopics !== undefined || !resultId) return;
    let alive = true;
    api<{ weak_topics?: PostExamWeakTopic[] }>(`/api/v1/results/${resultId}/weak-topics/`)
      .then((res) => {
        if (!alive) return;
        const rows = (res.weak_topics || []).filter(
          (row) => row && typeof row.topic === 'string' && row.topic.trim().length > 0,
        );
        setFetchedTopics(rows);
        setLoaded(true);
      })
      .catch(() => {
        if (alive) {
          setFetchedTopics([]);
          setLoaded(true);
        }
      });
    return () => {
      alive = false;
    };
  }, [providedTopics, resultId]);

  const weakTopics = (providedTopics ?? fetchedTopics).filter(
    (item) => item && item.topic.trim().length > 0 && (item.missed === undefined || item.missed > 0),
  );
  const telegramLinked = Boolean(user?.telegram_linked ?? user?.telegram_chat_id);
  const showTelegramPrompt = Boolean(user && !telegramLinked);
  const showWeakTopics = loaded && weakTopics.length > 0;

  // Never render an empty or broken card when exam has no weak topic tags and Telegram is already linked
  if (!showWeakTopics && !showTelegramPrompt) {
    return null;
  }

  return (
    <section
      className="st-card"
      data-testid="post-exam-next-action"
      style={{
        display: 'grid',
        gap: 14,
        borderColor: 'rgba(99, 102, 241, 0.3)',
        background: 'linear-gradient(135deg, rgba(99, 102, 241, 0.06) 0%, rgba(16, 185, 129, 0.05) 100%)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Target size={18} style={{ color: 'var(--brand-primary, #4f46e5)' }} aria-hidden />
        <strong style={{ fontSize: 15.5 }}>{t('next_action_title')}</strong>
      </div>

      {showWeakTopics && (
        <div style={{ display: 'grid', gap: 10 }}>
          <p className="muted small" style={{ margin: 0 }}>
            {t('next_action_weak_desc')}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {weakTopics.slice(0, 4).map((wt) => (
              <span
                key={wt.topic}
                className="st-pill st-pill--amber tabular-nums"
                style={{ fontSize: 12.5, fontWeight: 700 }}
              >
                {wt.topic}
                {typeof wt.accuracy_pct === 'number' ? ` · ${Math.round(wt.accuracy_pct)}%` : ''}
              </span>
            ))}
          </div>
          <div>
            <Link
              to="/topics"
              className="btn primary"
              style={{
                minHeight: 42,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                textDecoration: 'none',
                fontWeight: 700,
              }}
            >
              <span>{t('next_action_practice_weak_topics')}</span>
              <ArrowRight size={15} aria-hidden />
            </Link>
          </div>
        </div>
      )}

      {showTelegramPrompt && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 10,
            padding: '10px 12px',
            borderRadius: 12,
            background: 'rgba(14, 165, 233, 0.08)',
            border: '1px solid rgba(14, 165, 233, 0.25)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flex: '1 1 220px' }}>
            <BellRing size={16} style={{ color: 'var(--info-text, #0284c7)', flexShrink: 0 }} aria-hidden />
            <span className="small" style={{ fontWeight: 600 }}>
              {t('next_action_link_tg_prompt')}
            </span>
          </div>
          <Link
            to="/profile"
            className="btn sm"
            style={{
              textDecoration: 'none',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              minHeight: 36,
              fontWeight: 700,
            }}
          >
            <span>{t('next_action_link_tg_btn')}</span>
            <ArrowRight size={13} aria-hidden />
          </Link>
        </div>
      )}
    </section>
  );
}
