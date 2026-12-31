import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Copy, KeyRound, PlusCircle, Radio } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import {
  api,
  TeacherAccessCodesApi,
  type TeacherAccessCodeItem,
} from '../lib/api';
import { buildLiveJoinUrl } from '../lib/shareHelpers';

interface TestOption {
  id: number;
  title: string;
}

interface GroupQuickActionsBarProps {
  groupId: number;
  groupName: string;
  onFlash: (msg: string) => void;
}

export default function GroupQuickActionsBar({
  groupId,
  groupName,
  onFlash,
}: GroupQuickActionsBarProps) {
  const { t } = useLang();
  const [groupCode, setGroupCode] = useState<TeacherAccessCodeItem | null>(null);
  const [codeBusy, setCodeBusy] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [tests, setTests] = useState<TestOption[]>([]);
  const [selectedTestId, setSelectedTestId] = useState<number | ''>('');
  const [liveBusy, setLiveBusy] = useState(false);
  const [assignBusy, setAssignBusy] = useState(false);
  const [livePin, setLivePin] = useState<string | null>(null);
  const [copiedPin, setCopiedPin] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    TeacherAccessCodesApi.list(undefined, groupId)
      .then((res) => {
        if (!alive) return;
        const active = (res.results || []).find((c) => c.is_active && c.is_redeemable);
        setGroupCode(active || null);
      })
      .catch(() => undefined);

    api<{ results?: TestOption[] }>('/api/tests/?page_size=50')
      .then((res) => {
        if (!alive) return;
        const list = res.results || [];
        setTests(list);
        if (list[0]) setSelectedTestId((prev) => prev || list[0].id);
      })
      .catch(() => undefined);

    return () => {
      alive = false;
    };
  }, [groupId]);

  const handleGenerateOrCopyGroupCode = async () => {
    setErr(null);
    if (groupCode?.code) {
      try {
        await navigator.clipboard.writeText(groupCode.code);
        setCopiedCode(true);
        onFlash(t('grp_code_copied_toast').replace('{code}', groupCode.code));
        window.setTimeout(() => setCopiedCode(false), 1800);
      } catch {
        onFlash(groupCode.code);
      }
      return;
    }
    setCodeBusy(true);
    try {
      const created = await TeacherAccessCodesApi.create({
        target_group_id: groupId,
        note: groupName.slice(0, 120),
      });
      setGroupCode(created);
      try {
        await navigator.clipboard.writeText(created.code);
        setCopiedCode(true);
        window.setTimeout(() => setCopiedCode(false), 1800);
      } catch {
        /* ignore clipboard permission issues */
      }
      onFlash(t('grp_code_created_toast').replace('{code}', created.code));
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setCodeBusy(false);
    }
  };

  const handleAssignTest = async () => {
    if (!selectedTestId) return;
    setAssignBusy(true);
    setErr(null);
    try {
      await api('/api/classroom/teacher/assign-test/', {
        method: 'POST',
        body: JSON.stringify({
          test_id: Number(selectedTestId),
          group_id: groupId,
        }),
      });
      onFlash(t('grp_assign_test_ok'));
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setAssignBusy(false);
    }
  };

  const handleStartLivePin = async () => {
    if (!selectedTestId) return;
    setLiveBusy(true);
    setErr(null);
    try {
      const snap = await api<{ pin_code: string }>('/api/v1/ecosystem/live/sessions/', {
        method: 'POST',
        body: JSON.stringify({
          test_id: Number(selectedTestId),
          group_id: groupId,
          duration_minutes: 90,
        }),
      });
      setLivePin(snap.pin_code);
      onFlash(t('grp_live_pin_started_toast').replace('{pin}', snap.pin_code));
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setLiveBusy(false);
    }
  };

  const copyLiveLink = async () => {
    if (!livePin) return;
    const url = buildLiveJoinUrl(livePin);
    try {
      await navigator.clipboard.writeText(url);
      setCopiedPin(true);
      onFlash(t('share_copied_toast'));
      window.setTimeout(() => setCopiedPin(false), 1800);
    } catch {
      onFlash(url);
    }
  };

  return (
    <div
      className="st-card"
      data-testid="group-quick-actions-bar"
      style={{
        padding: 14,
        borderRadius: 14,
        border: '1px solid var(--border-subtle)',
        background: 'var(--bg-elevated)',
        display: 'grid',
        gap: 12,
        marginBottom: 12,
      }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            disabled={codeBusy}
            onClick={() => void handleGenerateOrCopyGroupCode()}
          >
            {copiedCode ? <Check size={15} aria-hidden /> : groupCode ? <Copy size={15} aria-hidden /> : <KeyRound size={15} aria-hidden />}
            <span>
              {codeBusy
                ? t('loading')
                : groupCode
                ? `${t('grp_copy_bonus_code')}: ${groupCode.code}`
                : t('grp_create_bonus_code')}
            </span>
          </button>
          <span className="muted small">{t('grp_bonus_code_hint')}</span>
        </div>
      </div>

      {tests.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <select
            aria-label={t('grp_select_test_label')}
            value={selectedTestId}
            onChange={(e) => setSelectedTestId(Number(e.target.value))}
            style={{
              flex: '1 1 200px',
              minHeight: 44,
              padding: '8px 10px',
              borderRadius: 10,
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
            }}
          >
            {tests.map((test) => (
              <option key={test.id} value={test.id}>
                {test.title}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            disabled={assignBusy || !selectedTestId}
            onClick={() => void handleAssignTest()}
          >
            <PlusCircle size={15} aria-hidden />
            <span>{assignBusy ? t('saving') : t('grp_assign_test_btn')}</span>
          </button>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
            style={{ minHeight: 44, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            disabled={liveBusy || !selectedTestId}
            onClick={() => void handleStartLivePin()}
          >
            <Radio size={15} aria-hidden />
            <span>{liveBusy ? t('loading') : t('grp_start_live_pin_btn')}</span>
          </button>
        </div>
      )}

      {livePin && (
        <div
          role="status"
          style={{
            padding: 10,
            borderRadius: 12,
            border: '1px solid var(--success-border)',
            background: 'var(--success-bg)',
            display: 'flex',
            flexWrap: 'wrap',
            gap: 8,
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="st-pill st-pill--emerald" style={{ fontWeight: 900, letterSpacing: '0.12em' }}>
              PIN: {livePin}
            </span>
            <span className="small" style={{ fontWeight: 600 }}>
              {buildLiveJoinUrl(livePin)}
            </span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn secondary sm"
              style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 5 }}
              onClick={() => void copyLiveLink()}
            >
              {copiedPin ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
              <span>{copiedPin ? t('td_copied_pill') : t('grp_copy_live_link')}</span>
            </button>
            <Link
              to={`/teacher/live?pin=${livePin}`}
              className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
              style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 5 }}
            >
              <Radio size={14} aria-hidden />
              <span>{t('grp_open_live_console')}</span>
            </Link>
          </div>
        </div>
      )}

      {err && (
        <p className="error small" role="alert" style={{ margin: 0 }}>
          {err}
        </p>
      )}
    </div>
  );
}
