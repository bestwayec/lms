import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BookOpen, CheckCircle2, Search, Users } from 'lucide-react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import Brand from '../components/Brand';
import { Alert } from '../components/ui';
import FooterCredit from '../components/FooterCredit';
import { openTelegramUrl } from './tma/telegram';
import { useLang } from '../i18n/LangContext';
import { ClassroomApi, GroupInviteApi } from '../lib/api';
import './JoinGroup.css';

function invitationReference(value: string) {
  const trimmed = value.trim();
  try {
    const url = new URL(trimmed, window.location.origin);
    const match = /^\/join\/([^/]+)\/?$/.exec(url.pathname);
    if (match && url.origin === window.location.origin) return decodeURIComponent(match[1]);
  } catch {
    // The API validates malformed codes using the same rules as direct joins.
  }
  return trimmed;
}

export default function JoinGroup() {
  const { token } = useParams<{ token?: string }>();
  return <JoinGroupContent key={token ?? ''} token={token} />;
}

function JoinGroupContent({ token }: { token?: string }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { t } = useLang();
  const [input, setInput] = useState(token || '');
  const [reference, setReference] = useState(token || '');
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof GroupInviteApi.preview>> | null>(null);
  const [error, setError] = useState('');
  const [pendingMessage, setPendingMessage] = useState('');
  const [searching, setSearching] = useState(Boolean(token));
  const [submitting, setSubmitting] = useState(false);
  const joining = useRef(false);
  const [lookup, setLookup] = useState(token ? 1 : 0);

  useEffect(() => {
    if (!lookup || !reference) return;
    let current = true;
    GroupInviteApi.preview(reference)
      .then((result) => { if (current) setPreview(result); })
      .catch((err: unknown) => {
        if (current) setError(err instanceof Error ? err.message : t('jg_not_found_text'));
      })
      .finally(() => { if (current) setSearching(false); });
    return () => { current = false; };
  }, [lookup, reference, t, user?.id]);

  async function join() {
    if (joining.current || !reference) return;
    joining.current = true;
    setSubmitting(true);
    setError('');
    try {
      const response = await ClassroomApi.studentJoin({ reference });
      if (response.status === 'REQUESTED' || response.status === 'pending_approval') {
        setPendingMessage(response.message);
      } else {
        navigate(response.group_id ? `/groups/${response.group_id}` : '/groups', { replace: true });
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('jg_join_failed'));
    } finally {
      joining.current = false;
      setSubmitting(false);
    }
  }

  const currentPreview = invitationReference(input) === reference ? preview : null;
  const group = currentPreview && !('requires_login' in currentPreview) ? currentPreview : null;
  const showLogin = currentPreview && !user;
  const next = encodeURIComponent(reference ? `/join/${encodeURIComponent(reference)}` : '/join');

  return (
    <main id="main-content" tabIndex={-1} className="join-page">
      <header className="join-page__header">
        <Link to="/" aria-label="GRANDEC"><Brand /></Link>
        <h1>{t('jg_page_title', 'Join a classroom')}</h1>
        <p>{t('jg_page_subtitle', 'Enter the code or invitation link from your teacher.')}</p>
      </header>
      <section className="card join-page__card">
        <form className="join-page__form" onSubmit={(event) => {
          event.preventDefault();
          if (searching || submitting) return;
          const candidate = invitationReference(input);
          if (!candidate) return;
          setReference(candidate);
          setPreview(null);
          setError('');
          setPendingMessage('');
          setSearching(true);
          setLookup((count) => count + 1);
        }}>
          <label htmlFor="classroom-invite">{t('jg_invite_label', 'Group code or invitation link')}</label>
          <input id="classroom-invite" value={input} onChange={(event) => setInput(event.target.value)}
            placeholder={t('jg_code_placeholder', 'Group code')}
            autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={500} />
          <button type="submit" className="btn primary" disabled={searching || submitting || !input.trim()}>
            <Search size={18} aria-hidden /> {searching ? t('jg_searching') : t('jg_find_btn')}
          </button>
        </form>
        {error && <Alert tone="danger">{error}</Alert>}
        {group && (
          <div className="join-page__preview">
            <h2>{group.name}</h2>
            <div className="join-page__meta">
              <span><BookOpen size={16} aria-hidden />{group.subject_display || group.subject}</span>
              <span><Users size={16} aria-hidden />{t('jg_students').replace('{n}', String(group.student_count))}</span>
            </div>
            {group.teacher_name && <p>{t('jg_teacher')} {group.teacher_name}</p>}
            {group.description && <p>{group.description}</p>}
            {pendingMessage ? <Alert tone="info">{pendingMessage}</Alert> : group.is_member && user ? (
              <div className="join-page__actions">
                <span><CheckCircle2 size={16} aria-hidden />{t('jg_already')}</span>
                <Link className="btn primary" to={`/groups/${group.id}`}>{t('jg_to_cabinet')} <ArrowRight size={16} aria-hidden /></Link>
              </div>
            ) : user ? (
              <button type="button" className="btn primary" disabled={submitting} onClick={() => void join()}>
                {submitting ? t('loading') : t('jg_join')}
              </button>
            ) : null}
          </div>
        )}
        {showLogin && (
          <div className="join-page__actions">
            <Link className="btn primary" to={`/login?next=${next}`}>{t('jg_login_join')}</Link>
            <Link className="btn" to={`/register?next=${next}`}>{t('jg_register')}</Link>
          </div>
        )}
      </section>
      <section className="card join-page__card" style={{ marginTop: 12, borderColor: 'var(--info-border)', background: 'var(--brand-telegram-bg)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <div>
            <strong>✈️ Telegram Kursxona &amp; Mini App</strong>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              Taklif kodi bilan guruhga qo&apos;shiling — barcha yangi testlar va natijalar Telegram botda darhol keladi.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <a
              className="btn sm primary"
              href={`https://t.me/uz_essaygrader_bot/app${reference ? `?startapp=join_${encodeURIComponent(reference)}` : ''}`}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                const url = `https://t.me/uz_essaygrader_bot/app${reference ? `?startapp=join_${encodeURIComponent(reference)}` : ''}`;
                if (openTelegramUrl(url)) e.preventDefault();
              }}
            >
              📱 Mini App&apos;da ochish
            </a>
            <a
              className="btn sm secondary"
              href="https://t.me/uz_essaygrader_bot"
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                if (openTelegramUrl('https://t.me/uz_essaygrader_bot')) e.preventDefault();
              }}
            >
              ✈️ Botni ochish
            </a>
          </div>
        </div>
      </section>
      <Link className="join-page__rankings" to="/leaderboard">{t('jg_leaderboard_card_cta')} <ArrowRight size={16} aria-hidden /></Link>
      <FooterCredit compact />
    </main>
  );
}
