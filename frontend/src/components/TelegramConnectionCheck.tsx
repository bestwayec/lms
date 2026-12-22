import { useEffect, useState } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { api } from '../lib/api';

type Check = {
  linked: boolean;
  chat_title: string;
  state: string;
  detail?: string;
  bot_accessible?: boolean | null;
  bot_member?: boolean | null;
  bot_admin?: boolean | null;
  operations?: { membership_sync: boolean; send_messages: boolean };
  last_success_at?: string | null;
  sync?: { observed_users: number; last_event_at: string | null };
};

const FIXABLE = ['bot_not_added', 'bot_removed', 'not_admin', 'invalid_link'];

/** Verifies through the Bot API that the GRANDEC bot can see the classroom's Telegram group. */
export default function TelegramConnectionCheck({ groupId }: { groupId: number }) {
  const { t } = useLang();
  const [data, setData] = useState<Check>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const url = `/api/v1/classroom/teacher/groups/${groupId}/telegram/check/`;

  useEffect(() => {
    let live = true;
    api<Check>(url)
      .then((r) => {
        if (live) setData(r);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [url]);

  async function run() {
    setBusy(true);
    setError('');
    try {
      setData(await api<Check>(url, { method: 'POST' }));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  }

  const state = data?.state ?? 'unchecked';
  const pillTone =
    state === 'connected'
      ? 'st-pill--emerald'
      : ['unchecked', 'api_unavailable'].includes(state)
        ? 'st-pill--amber'
        : 'st-pill--danger';
  const yesNo = (v: boolean | null | undefined) => (v == null ? '—' : v ? t('tgc_yes', 'Yes') : t('tgc_no', 'No'));

  return (
    <section className="st-card tg-check" style={{ padding: 14, display: 'grid', gap: 10 }} aria-labelledby={`tgc-${groupId}`}>
      <header className="tg-check__head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <ShieldCheck size={16} aria-hidden="true" style={{ color: state === 'connected' ? 'var(--st-emerald)' : 'var(--st-streak)' }} />
          <h3 id={`tgc-${groupId}`} className="small" style={{ margin: 0, fontWeight: 800 }}>
            {t('tgc_title', 'Connection and permissions')}
          </h3>
          <span className={`st-pill ${pillTone}`} role="status">
            {t(`tgc_state_${state}`, state)}
          </span>
        </div>
        <button
          type="button"
          className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
          onClick={() => void run()}
          disabled={busy || !data?.linked}
        >
          <RefreshCw size={13} aria-hidden="true" />
          <span>{busy ? t('tgc_checking', 'Checking…') : t('tgc_check', 'Check connection')}</span>
        </button>
      </header>
      {error && (
        <p className="small" role="alert" style={{ color: 'var(--st-danger)', margin: 0 }}>
          {error}
        </p>
      )}
      {data && (
        <dl className="pt-preview tg-check__facts" style={{ margin: 0 }}>
          <dt>{t('tgc_linked', 'Telegram group linked')}</dt>
          <dd>
            {yesNo(data.linked)}
            {data.chat_title ? ` · ${data.chat_title}` : ''}
          </dd>
          <dt>{t('tgc_bot_accessible', 'Bot reachable')}</dt>
          <dd>{yesNo(data.bot_accessible)}</dd>
          <dt>{t('tgc_bot_member', 'Bot is a group member')}</dt>
          <dd>{yesNo(data.bot_member)}</dd>
          <dt>{t('tgc_bot_admin', 'Bot is an administrator')}</dt>
          <dd>{yesNo(data.bot_admin)}</dd>
          <dt>{t('tgc_sync', 'Membership sync')}</dt>
          <dd>
            {data.operations ? yesNo(data.operations.membership_sync) : '—'}
            {data.sync ? ` · ${t('tgc_observed', '{n} users seen').replace('{n}', String(data.sync.observed_users))}` : ''}
          </dd>
          <dt>{t('tgc_last_success', 'Last successful check')}</dt>
          <dd>{data.last_success_at ? new Date(data.last_success_at).toLocaleString() : '—'}</dd>
        </dl>
      )}
      {data && FIXABLE.includes(state) && (
        <ol className="tg-check__steps small" style={{ margin: 0, paddingLeft: 18 }}>
          <li>{t('tgc_step1', 'Add the GRANDEC bot to the Telegram group.')}</li>
          <li>{t('tgc_step2', 'Open the group settings.')}</li>
          <li>{t('tgc_step3', 'Make the bot an administrator.')}</li>
          <li>{t('tgc_step4', 'No special rights are needed: you can switch off every optional administrator right.')}</li>
          <li>{t('tgc_step5', 'Return here and press “Check connection”.')}</li>
        </ol>
      )}
      {state === 'api_unavailable' && (
        <p className="muted small" style={{ margin: 0 }}>
          {t('tgc_unavailable_hint', 'Telegram did not answer. Nothing was changed; try again in a minute.')}
        </p>
      )}
      {state === 'invalid_link' && (
        <p className="muted small" style={{ margin: 0 }}>
          {t('tgc_invalid_hint', 'The linked chat no longer exists for Telegram (for example, it became a supergroup). Link the group again with the connect button.')}
        </p>
      )}
    </section>
  );
}
