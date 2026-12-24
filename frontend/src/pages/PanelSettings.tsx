import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Activity, CheckCircle2, Cpu, FlaskConical, FolderOpen, MessageSquare, RefreshCw, Save, Wifi } from 'lucide-react';
import { Alert } from '../components/ui';
import { api } from '../lib/api';
import { formatDateTimeDMY } from '../lib/dateFormat';

interface AiConfigPayload {
  id: number;
  ai_text_primary: string;
  ai_essay_primary: string;
  ai_vision_ocr: string;
  ai_fallback_models: string[];
  ai_timeout_seconds: number;
  ai_daily_limit: number;
  text_primary_effective: string;
  essay_primary_effective: string;
  vision_ocr_effective: string;
  fallback_models_effective: string[];
  timeout_seconds_effective: number;
  daily_limit_effective: number;
  updated_at: string | null;
}

interface AiCallLogRow {
  id: number;
  created_at: string;
  task_type: string;
  model_used: string;
  fallback_used: boolean;
  fallback_model: string | null;
  latency_ms: number;
  status: string;
  error_code: string | null;
  total_tokens: number;
}

interface ConnectionResult {
  ok: boolean;
  detail: string;
  model_used?: string;
  latency_ms?: number;
  error_code?: string;
}

export default function PanelSettings() {
  const [config, setConfig] = useState<AiConfigPayload | null>(null);
  const [logs, setLogs] = useState<AiCallLogRow[]>([]);
  const [textModel, setTextModel] = useState('');
  const [essayModel, setEssayModel] = useState('');
  const [visionModel, setVisionModel] = useState('');
  const [fallbacks, setFallbacks] = useState('');
  const [timeoutSec, setTimeoutSec] = useState(45);
  const [dailyLimit, setDailyLimit] = useState(500);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');
  const [connResult, setConnResult] = useState<ConnectionResult | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErr('');
    try {
      const [cfg, logRes] = await Promise.all([
        api<AiConfigPayload>('/api/v1/panel/ai-config/'),
        api<{ results: AiCallLogRow[] }>('/api/v1/panel/ai-call-logs/?limit=20'),
      ]);
      setConfig(cfg);
      setTextModel(cfg.ai_text_primary || '');
      setEssayModel(cfg.ai_essay_primary || '');
      setVisionModel(cfg.ai_vision_ocr || '');
      setFallbacks((cfg.ai_fallback_models || []).join(', '));
      setTimeoutSec(cfg.ai_timeout_seconds ?? 45);
      setDailyLimit(cfg.ai_daily_limit ?? 500);
      setLogs(logRes.results || []);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Ma'lumotlarni yuklab bo'lmadi.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      api<AiConfigPayload>('/api/v1/panel/ai-config/'),
      api<{ results: AiCallLogRow[] }>('/api/v1/panel/ai-call-logs/?limit=20'),
    ])
      .then(([cfg, logRes]) => {
        if (!active) return;
        setConfig(cfg);
        setTextModel(cfg.ai_text_primary || '');
        setEssayModel(cfg.ai_essay_primary || '');
        setVisionModel(cfg.ai_vision_ocr || '');
        setFallbacks((cfg.ai_fallback_models || []).join(', '));
        setTimeoutSec(cfg.ai_timeout_seconds ?? 45);
        setDailyLimit(cfg.ai_daily_limit ?? 500);
        setLogs(logRes.results || []);
        setErr('');
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : "Ma'lumotlarni yuklab bo'lmadi.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr('');
    setNotice('');
    try {
      await api('/api/v1/panel/ai-config/', {
        method: 'PATCH',
        body: JSON.stringify({
          ai_text_primary: textModel.trim(),
          ai_essay_primary: essayModel.trim(),
          ai_vision_ocr: visionModel.trim(),
          ai_fallback_models: fallbacks.split(',').map((s) => s.trim()).filter(Boolean),
          ai_timeout_seconds: Number(timeoutSec) || 0,
          ai_daily_limit: Number(dailyLimit) || 0,
        }),
      });
      setNotice('AI konfiguratsiyasi muvaffaqiyatli saqlandi.');
      await loadAll();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Saqlashda xatolik yuz berdi.");
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setConnResult(null);
    try {
      const res = await api<{ detail: string; model_used?: string; latency_ms?: number }>(
        '/api/v1/panel/ai-config/test-connection/',
        { method: 'POST', body: JSON.stringify({ task_type: 'text_generation' }) },
      );
      setConnResult({ ok: true, ...res });
    } catch (e: unknown) {
      setConnResult({
        ok: false,
        detail: e instanceof Error ? e.message : 'Ulanish amalga oshmadi.',
      });
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="st-panel-page" style={{ display: 'grid', gap: 18 }}>
      <header className="st-panel-header">
        <div>
          <p className="muted small" style={{ margin: '0 0 4px' }}>
            <Link to="/panel">← Admin panel</Link>
          </p>
          <h1>AI va tizim sozlamalari</h1>
          <p>OpenRouter model marshrutizatori, shaxsiy ma’lumotlarsiz (zero-PII) audit jurnali va tizim bo‘limlari.</p>
        </div>
        <div className="gx-page-actions">
          <button type="button" className="btn secondary sm" style={{ gap: 6 }} onClick={() => void handleTest()} disabled={testing}>
            <Wifi size={15} aria-hidden />
            <span>{testing ? 'Tekshirilmoqda...' : 'Ulanishni tekshirish'}</span>
          </button>
          <button type="button" className="btn secondary sm" style={{ gap: 6 }} onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw size={15} aria-hidden />
            <span>Yangilash</span>
          </button>
        </div>
      </header>

      {err && <Alert tone="danger" onClose={() => setErr('')}>{err}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
      {connResult && (
        <Alert tone={connResult.ok ? 'success' : 'danger'} onClose={() => setConnResult(null)}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {connResult.ok && <CheckCircle2 size={16} aria-hidden />}
            <strong>{connResult.detail}</strong>
            {connResult.model_used && <span className="badge">{connResult.model_used}</span>}
            {connResult.latency_ms != null && <span className="badge">{connResult.latency_ms} ms</span>}
          </div>
        </Alert>
      )}

      {/* AI Model Config */}
      <section className="st-card" style={{ padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          <Cpu size={19} aria-hidden />
          <div>
            <h2 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>AI Model Sozlamalari</h2>
            {config?.updated_at && (
              <p className="muted small" style={{ margin: '2px 0 0' }}>
                Oxirgi yangilanish: {formatDateTimeDMY(config.updated_at)}
              </p>
            )}
          </div>
        </div>

        <form onSubmit={(e) => void handleSave(e)} className="pu-form">
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
            <label>
              <span>Asosiy matn modeli</span>
              <input
                type="text"
                value={textModel}
                onChange={(e) => setTextModel(e.target.value)}
                placeholder={config?.text_primary_effective || 'Bo‘sh bo‘lsa .env ishlatiladi'}
              />
              {config?.text_primary_effective && (
                <small className="muted">Amaldagi: {config.text_primary_effective}</small>
              )}
            </label>
            <label>
              <span>Esse baholash modeli</span>
              <input
                type="text"
                value={essayModel}
                onChange={(e) => setEssayModel(e.target.value)}
                placeholder={config?.essay_primary_effective || 'Bo‘sh bo‘lsa .env ishlatiladi'}
              />
              {config?.essay_primary_effective && (
                <small className="muted">Amaldagi: {config.essay_primary_effective}</small>
              )}
            </label>
            <label>
              <span>Vision / OCR modeli</span>
              <input
                type="text"
                value={visionModel}
                onChange={(e) => setVisionModel(e.target.value)}
                placeholder={config?.vision_ocr_effective || 'Bo‘sh bo‘lsa .env ishlatiladi'}
              />
              {config?.vision_ocr_effective && (
                <small className="muted">Amaldagi: {config.vision_ocr_effective}</small>
              )}
            </label>
          </div>

          <label>
            <span>Zaxira (fallback) modellar (vergul bilan)</span>
            <input
              type="text"
              value={fallbacks}
              onChange={(e) => setFallbacks(e.target.value)}
              placeholder={(config?.fallback_models_effective || []).join(', ')}
            />
          </label>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
            <label>
              <span>Kutish vaqti (soniya)</span>
              <input type="number" min={0} max={300} value={timeoutSec} onChange={(e) => setTimeoutSec(Number(e.target.value))} />
            </label>
            <label>
              <span>Kunlik AI so‘rov limiti</span>
              <input type="number" min={0} value={dailyLimit} onChange={(e) => setDailyLimit(Number(e.target.value))} />
            </label>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="submit" className="btn primary" style={{ gap: 6 }} disabled={saving}>
              <Save size={15} aria-hidden />
              <span>{saving ? 'Saqlanmoqda...' : 'Sozlamalarni saqlash'}</span>
            </button>
          </div>
        </form>
      </section>

      {/* System Tools Links (direct access without cluttering sidebar) */}
      <section className="st-card" style={{ padding: 20 }}>
        <h2 style={{ margin: '0 0 12px', fontSize: 16, fontWeight: 800 }}>Qo‘shimcha tizim vositalari</h2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 10 }}>
          <Link to="/panel/rash-admin" className="pc-quick" style={{ textDecoration: 'none' }}>
            <FlaskConical size={16} aria-hidden />
            <span>Rasch kalibrlash boshqaruvi</span>
          </Link>
          <Link to="/panel/results" className="pc-quick" style={{ textDecoration: 'none' }}>
            <Activity size={16} aria-hidden />
            <span>Barcha imtihon natijalari</span>
          </Link>
          <Link to="/panel/feedback" className="pc-quick" style={{ textDecoration: 'none' }}>
            <MessageSquare size={16} aria-hidden />
            <span>Fikrlar va murojaatlar</span>
          </Link>
          <Link to="/panel/resources" className="pc-quick" style={{ textDecoration: 'none' }}>
            <FolderOpen size={16} aria-hidden />
            <span>Resurslar markazi</span>
          </Link>
        </div>
      </section>

      {/* Zero-PII AI Call Audit Logs */}
      <section className="st-card" style={{ padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, gap: 8, flexWrap: 'wrap' }}>
          <h2 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>Oxirgi AI chaqiruvlari (zero-PII)</h2>
          <span className="badge">{logs.length} ta yozuv</span>
        </div>

        {loading && logs.length === 0 ? (
          <p className="muted">Yuklanmoqda...</p>
        ) : logs.length === 0 ? (
          <p className="muted small">Hozircha AI chaqiruvlar jurnali bo‘sh.</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="data">
              <thead>
                <tr>
                  <th>Vaqt</th>
                  <th>Vazifa</th>
                  <th>Model</th>
                  <th>Holat</th>
                  <th>Tezlik</th>
                  <th>Tokenlar</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((row) => (
                  <tr key={row.id}>
                    <td className="tabular-nums small">{formatDateTimeDMY(row.created_at)}</td>
                    <td><span className="badge">{row.task_type}</span></td>
                    <td className="small">
                      {row.model_used || '—'}
                      {row.fallback_used && <span className="badge amber" style={{ marginLeft: 6 }}>Zaxira</span>}
                    </td>
                    <td>
                      <span className={`badge ${row.status === 'success' ? 'green' : 'rose'}`}>
                        {row.status === 'success' ? 'Muvaffaqiyatli' : row.error_code || 'Xato'}
                      </span>
                    </td>
                    <td className="tabular-nums">{row.latency_ms} ms</td>
                    <td className="tabular-nums">{row.total_tokens}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
