import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Ban, Check, Copy, KeyRound, Plus, Send } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { TeacherAccessCodesApi, type TeacherAccessCodeItem } from '../../lib/api';
import { formatDateDMY } from '../../lib/dateFormat';
import type { StudioListItem } from '../../lib/studio';

interface TeacherAccessCodesPanelProps {
  tests: StudioListItem[];
}

export default function TeacherAccessCodesPanel({ tests }: TeacherAccessCodesPanelProps) {
  const { t } = useLang();
  const [items, setItems] = useState<TeacherAccessCodeItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [copiedId, setCopiedId] = useState<number | null>(null);

  const [testId, setTestId] = useState<string>('all');
  const [maxUses, setMaxUses] = useState<string>('');
  const [expiresDays, setExpiresDays] = useState<string>('30');
  const [note, setNote] = useState<string>('');

  const loadCodes = useCallback(() => {
    setError(null);
    TeacherAccessCodesApi.list()
      .then((res) => setItems(res.results))
      .catch((err) => setError(err instanceof Error ? err.message : t('err_retry_js')));
  }, [t]);

  useEffect(() => {
    loadCodes();
  }, [loadCodes]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (creating) return;
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await TeacherAccessCodesApi.create({
        test_id: testId === 'all' ? null : Number(testId),
        max_uses: maxUses.trim() ? Number(maxUses) : null,
        expires_in_days: expiresDays.trim() ? Number(expiresDays) : null,
        note: note.trim() || undefined,
      });
      setItems((prev) => [created, ...(prev ?? [])]);
      setNote('');
      setNotice(t('tac_created_ok').replace('{code}', created.code));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('err_retry_js'));
    } finally {
      setCreating(false);
    }
  };

  const handleCopy = async (item: TeacherAccessCodeItem) => {
    try {
      await navigator.clipboard.writeText(item.code);
      setCopiedId(item.id);
      window.setTimeout(() => setCopiedId((cur) => (cur === item.id ? null : cur)), 1800);
    } catch {
      /* ignore clipboard refusal */
    }
  };

  const handleDeactivate = async (item: TeacherAccessCodeItem) => {
    setBusyId(item.id);
    setError(null);
    try {
      const updated = await TeacherAccessCodesApi.deactivate(item.id);
      setItems((prev) => (prev ?? []).map((row) => (row.id === updated.id ? updated : row)));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('err_retry_js'));
    } finally {
      setBusyId(null);
    }
  };

  const shareUrlFor = (item: TeacherAccessCodeItem) => {
    const scopeText = item.test_title || t('tac_scope_all');
    const msg = t('tac_share_message')
      .replace('{scope}', scopeText)
      .replace('{code}', item.code);
    return `https://t.me/share/url?url=${encodeURIComponent('https://grandec.uz/tests')}&text=${encodeURIComponent(msg)}`;
  };

  return (
    <section className="st-card" style={{ padding: 18, display: 'grid', gap: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <KeyRound size={20} aria-hidden />
        <div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>{t('tac_mgr_title')}</h2>
          <p className="muted small" style={{ margin: '2px 0 0' }}>
            {t('tac_mgr_desc')}
          </p>
        </div>
      </div>

      <form
        onSubmit={(e) => void handleCreate(e)}
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
          gap: 10,
          alignItems: 'end',
          padding: 14,
          borderRadius: 14,
          border: '1px solid var(--border-subtle)',
          background: 'var(--bg-elevated)',
        }}
      >
        <label style={{ display: 'grid', gap: 4, fontSize: 12.5, fontWeight: 700 }}>
          <span>{t('tac_field_scope')}</span>
          <select
            value={testId}
            onChange={(e) => setTestId(e.target.value)}
            style={{
              minHeight: 42,
              borderRadius: 10,
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              padding: '0 10px',
            }}
          >
            <option value="all">{t('tac_scope_all')}</option>
            {tests.map((row) => (
              <option key={row.id} value={String(row.id)}>
                {row.title}
              </option>
            ))}
          </select>
        </label>

        <label style={{ display: 'grid', gap: 4, fontSize: 12.5, fontWeight: 700 }}>
          <span>{t('tac_field_max_uses')}</span>
          <input
            type="number"
            min={1}
            value={maxUses}
            onChange={(e) => setMaxUses(e.target.value)}
            placeholder={t('tac_unlimited')}
            style={{
              minHeight: 42,
              borderRadius: 10,
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              padding: '0 10px',
            }}
          />
        </label>

        <label style={{ display: 'grid', gap: 4, fontSize: 12.5, fontWeight: 700 }}>
          <span>{t('tac_field_expires_days')}</span>
          <input
            type="number"
            min={1}
            max={3650}
            value={expiresDays}
            onChange={(e) => setExpiresDays(e.target.value)}
            placeholder="30"
            style={{
              minHeight: 42,
              borderRadius: 10,
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              padding: '0 10px',
            }}
          />
        </label>

        <label style={{ display: 'grid', gap: 4, fontSize: 12.5, fontWeight: 700 }}>
          <span>{t('tac_field_note')}</span>
          <input
            type="text"
            maxLength={160}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t('tac_note_placeholder')}
            style={{
              minHeight: 42,
              borderRadius: 10,
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              padding: '0 10px',
            }}
          />
        </label>

        <button
          type="submit"
          className="st-btn-3d st-btn-3d--emerald"
          disabled={creating}
          style={{ minHeight: 42, whiteSpace: 'nowrap' }}
        >
          <Plus size={16} aria-hidden />
          <span>{creating ? t('loading') : t('tac_generate_btn')}</span>
        </button>
      </form>

      {error && (
        <div className="studio-alert is-bad" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="studio-alert is-ok" role="status">
          {notice}
        </div>
      )}

      {items === null ? (
        <p className="muted">{t('loading')}</p>
      ) : items.length === 0 ? (
        <p className="muted">{t('tac_empty')}</p>
      ) : (
        <div style={{ display: 'grid', gap: 10 }}>
          {items.map((item) => (
            <article
              key={item.id}
              style={{
                padding: 14,
                borderRadius: 14,
                border: '1px solid var(--border-subtle)',
                background: 'var(--bg-surface)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                flexWrap: 'wrap',
                gap: 12,
                opacity: item.is_active ? 1 : 0.65,
              }}
            >
              <div style={{ display: 'grid', gap: 4, minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <code
                    style={{
                      fontSize: 15,
                      fontWeight: 800,
                      letterSpacing: '0.06em',
                      padding: '3px 8px',
                      borderRadius: 8,
                      background: 'var(--bg-elevated)',
                      border: '1px solid var(--border-strong)',
                    }}
                  >
                    {item.code}
                  </code>
                  <span className={`st-pill ${item.is_redeemable ? 'st-pill--emerald' : 'st-pill--neutral'}`}>
                    {item.is_active
                      ? item.is_expired
                        ? t('tac_status_expired')
                        : item.is_exhausted
                          ? t('tac_status_exhausted')
                          : t('tac_status_active')
                      : t('tac_status_inactive')}
                  </span>
                </div>
                <div className="muted small" style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <span>{item.test_title || t('tac_scope_all')}</span>
                  <span>
                    {t('tac_usage')}: {item.uses_count} / {item.max_uses ?? '∞'}
                  </span>
                  {item.expires_at && (
                    <span>
                      {t('tac_expires')}: {formatDateDMY(item.expires_at)}
                    </span>
                  )}
                  {item.note && <span>{item.note}</span>}
                </div>
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  onClick={() => void handleCopy(item)}
                  style={{ minHeight: 44 }}
                >
                  {copiedId === item.id ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
                  <span>{copiedId === item.id ? t('tg_auth_copied') : t('tac_copy_btn')}</span>
                </button>
                <a
                  href={shareUrlFor(item)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                  style={{ minHeight: 44, textDecoration: 'none' }}
                >
                  <Send size={14} aria-hidden />
                  <span>{t('tac_share_tg_btn')}</span>
                </a>
                {item.is_active && (
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--danger st-btn-3d--sm"
                    disabled={busyId === item.id}
                    onClick={() => void handleDeactivate(item)}
                    style={{ minHeight: 44 }}
                  >
                    <Ban size={14} aria-hidden />
                    <span>{t('tac_deactivate_btn')}</span>
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
