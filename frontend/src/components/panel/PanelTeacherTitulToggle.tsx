import { useEffect, useState } from 'react';
import { api } from '../../lib/api';

interface GrantState {
  is_active: boolean;
  is_effective: boolean;
  monthly_scan_limit: number | null;
  scans_used_this_month: number;
  expires_at: string | null;
}

/**
 * 1-click Admin toggle for Teacher Titul (OMR) access.
 * Displays an instant status badge ("Titul: Faol" / "Titul: O'chiq") and calls
 * /api/v1/panel/teachers/<id>/grants/, recording every change in AuditLog.
 */
export default function PanelTeacherTitulToggle({ teacherId }: { teacherId: number }) {
  const [grant, setGrant] = useState<GrantState | null>(null);
  const [limit, setLimit] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    api<{ results: Array<GrantState & { feature: string }> }>(`/api/v1/panel/teachers/${teacherId}/grants/`)
      .then((res) => {
        if (!active) return;
        const found = (res.results ?? []).find((g) => g.feature === 'titul_omr') ?? null;
        setGrant(found);
        setLimit(found?.monthly_scan_limit != null ? String(found.monthly_scan_limit) : '');
      })
      .catch(() => {
        if (active) setGrant(null);
      });
    return () => {
      active = false;
    };
  }, [teacherId]);

  async function toggle() {
    setSaving(true);
    try {
      const nextActive = !(grant?.is_active ?? false);
      const updated = await api<GrantState>(`/api/v1/panel/teachers/${teacherId}/grants/`, {
        method: 'POST',
        body: JSON.stringify({
          feature: 'titul_omr',
          is_active: nextActive,
          monthly_scan_limit: limit.trim() ? Number(limit) : null,
        }),
      });
      setGrant(updated);
    } finally {
      setSaving(false);
    }
  }

  const isOn = Boolean(grant?.is_effective);

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
      <span
        className={`st-pill ${isOn ? 'st-pill--emerald' : ''}`}
        style={{
          fontSize: 11,
          fontWeight: 700,
          whiteSpace: 'nowrap',
          background: isOn ? undefined : 'var(--bg-elevated)',
          color: isOn ? undefined : 'var(--text-muted)',
          border: isOn ? undefined : '1px solid var(--border-subtle)',
        }}
      >
        {isOn ? 'Titul: Faol' : "Titul: O'chiq"}
      </span>
      <input
        type="number"
        min={0}
        placeholder="Limit"
        value={limit}
        onChange={(e) => setLimit(e.target.value)}
        className="input"
        style={{ width: 66, minHeight: 30, fontSize: 12, padding: '2px 6px' }}
        aria-label="Oylik Titul skan limiti"
      />
      <button
        type="button"
        className={`btn sm ${isOn ? 'secondary' : 'primary'}`}
        disabled={saving}
        onClick={() => void toggle()}
        style={{ whiteSpace: 'nowrap' }}
      >
        {saving ? '...' : isOn ? "O'chirish" : 'Yoqish'}
      </button>
    </div>
  );
}
