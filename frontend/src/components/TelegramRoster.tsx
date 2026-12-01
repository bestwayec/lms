import { useEffect, useState } from 'react';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

type Roster = {
  telegram_linked: boolean;
  chat_title: string;
  students: { id: number; name: string; state: 'in_chat' | 'left_chat' | 'linked' | 'not_linked'; telegram_linked: boolean; origin: 'telegram' | 'manual' }[];
  pending: { request_id: number; id: number; name: string; source: 'telegram' | 'web' }[];
  unlinked_in_chat: number;
  counts: Record<'in_chat' | 'left_chat' | 'linked' | 'not_linked', number>;
};

/** Students GRANDEC knows for a classroom chat. Telegram cannot list past members, so only observed and linked users appear. */
export default function TelegramRoster({ groupId }: { groupId: number }) {
  const { t } = useLang();
  const [data, setData] = useState<Roster>();
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    api<Roster>(`/api/v1/classroom/teacher/groups/${groupId}/telegram/`)
      .then((r) => { if (live) setData(r); })
      .catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : t('error')); });
    return () => { live = false; };
  }, [groupId, t]);
  if (error) return <p className="muted small" role="alert">{error}</p>;
  if (!data) return <p className="muted small" role="status">{t('loading')}</p>;
  const states = ['in_chat', 'linked', 'left_chat', 'not_linked'] as const;
  return (
    <section className="tg-roster" aria-label={t('tgr_title', 'Telegram roster')}>
      <div className="tg-roster__counts">
        {states.map((s) => <span key={s} className={`pt-status is-${s === 'in_chat' ? 'published' : s === 'left_chat' ? 'draft' : 'archived'}`}>
          {t(`tgr_state_${s}`, s)}: {data.counts[s]}</span>)}
        {data.unlinked_in_chat > 0 && <span className="muted small">{t('tgr_unlinked', '{n} unlinked Telegram users in the chat').replace('{n}', String(data.unlinked_in_chat))}</span>}
      </div>
      {data.pending.length > 0 && <div>
        <strong className="small">{t('tgr_pending', 'Waiting for your approval')}</strong>
        <ul className="uzc-tests">{data.pending.map((p) => <li key={p.request_id}><span>{p.name}</span>
          <span className="muted small">{p.source === 'telegram' ? t('tgr_source_telegram', 'joined the Telegram chat') : t('tgr_source_web', 'requested on the website')}</span></li>)}</ul>
      </div>}
      {data.students.length > 0 && <ul className="uzc-tests">{data.students.map((s) => <li key={s.id}>
        <span>{s.name}</span>
        <span className="muted small">{t(`tgr_state_${s.state}`, s.state)}{s.state === 'left_chat' && s.origin === 'manual' ? ` · ${t('tgr_kept', 'membership kept')}` : ''}</span>
      </li>)}</ul>}
      <p className="muted small">{t('tgr_note', 'Telegram does not share past group members. Students appear here after they link their account or after the bot sees them join; the bot must be a group administrator.')}</p>
    </section>
  );
}
