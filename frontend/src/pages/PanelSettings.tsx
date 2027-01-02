import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Activity, Building2, CheckCircle2, Clock, Cpu, FlaskConical, FolderOpen, MessageSquare, RefreshCw, Save, Shield, Wifi } from 'lucide-react';
import { Alert } from '../components/ui';
import PanelAuditTrailTab from '../ecosystem/PanelAuditTrailTab';
import PanelSubjectProfilesTab from '../ecosystem/PanelSubjectProfilesTab';
import PanelCenterAnalyticsTab from '../ecosystem/PanelCenterAnalyticsTab';
import { api } from '../lib/api';
import { formatDateTimeDMY } from '../lib/dateFormat';
import { useLang } from '../i18n/LangContext';

interface AiConfigPayload {
  id: number;
  key_configured?: boolean;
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
  key_configured?: boolean;
  model?: string;
  model_used?: string;
  fallback_models?: string[];
  provider_status_code?: number | null;
  latency_ms?: number;
  error_code?: string;
  message?: string;
  detail?: string;
}

function localizedAiDiagMessage(
  errorCode: string | undefined,
  fallbackText: string | undefined,
  t: (k: string, fb?: string) => string,
): string {
  switch ((errorCode || '').toUpperCase()) {
    case 'MISSING_API_KEY':
      return t('pset_diag_missing_key');
    case 'INVALID_API_KEY':
      return t('pset_diag_invalid_key');
    case 'INSUFFICIENT_CREDITS':
      return t('pset_diag_insufficient_credits');
    case 'RATE_LIMITED':
      return t('pset_diag_rate_limited');
    case 'MODEL_TIMEOUT':
      return t('pset_diag_timeout');
    case 'NO_MODEL':
      return t('pset_diag_no_model');
    case 'UPSTREAM_ERROR':
      return t('pset_diag_upstream');
    default:
      return fallbackText || t('pset_conn_err');
  }
}

export default function PanelSettings() {
  const { t } = useLang();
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
  const [activeTab, setActiveTab] = useState<'ai' | 'subjects' | 'center' | 'audit'>('ai');

  const loadLogsOnly = useCallback(async () => {
    try {
      const logRes = await api<{ results: AiCallLogRow[] }>('/api/v1/panel/ai-call-logs/?limit=20');
      setLogs(logRes.results || []);
    } catch {
      /* keep previous logs on transient refresh failure */
    }
  }, []);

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
      setErr(e instanceof Error ? e.message : t('pset_load_err', "Ma'lumotlarni yuklab bo'lmadi."));
    } finally {
      setLoading(false);
    }
  }, [t]);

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
        if (active) setErr(e instanceof Error ? e.message : t('pset_load_err', "Ma'lumotlarni yuklab bo'lmadi."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [t]);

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
      setNotice(t('pset_saved_ok', 'AI konfiguratsiyasi muvaffaqiyatli saqlandi.'));
      await loadAll();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('pset_save_err', 'Saqlashda xatolik yuz berdi.'));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setConnResult(null);
    setErr('');
    try {
      const res = await api<ConnectionResult>(
        '/api/v1/panel/ai-config/test-connection/',
        { method: 'POST', body: JSON.stringify({ task_type: 'text_generation' }) },
      );
      const isOk = Boolean(res.ok);
      setConnResult({
        ...res,
        ok: isOk,
        detail: isOk
          ? t('pset_diag_ok')
          : localizedAiDiagMessage(res.error_code, res.message || res.detail, t),
      });
      await loadLogsOnly();
    } catch (e: unknown) {
      setConnResult({
        ok: false,
        error_code: 'UPSTREAM_ERROR',
        detail: e instanceof Error ? e.message : t('pset_conn_err', 'Ulanish amalga oshmadi.'),
      });
      await loadLogsOnly();
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="st-panel-page" style={{ display: 'grid', gap: 18 }}>
      <header className="st-panel-header">
        <div>
          <p className="muted small" style={{ margin: '0 0 4px' }}>
            <Link to="/panel">← {t('panel_nav_overview', 'Admin panel')}</Link>
          </p>
          <h1>{t('pset_title', 'AI va tizim sozlamalari')}</h1>
          <p>{t('pset_subtitle', 'OpenRouter model marshrutizatori, shaxsiy ma’lumotlarsiz (zero-PII) audit jurnali va tizim bo‘limlari.')}</p>
        </div>
        <div className="gx-page-actions">
          <button type="button" className="btn secondary sm" style={{ gap: 6 }} onClick={() => void handleTest()} disabled={testing}>
            <Wifi size={15} aria-hidden />
            <span>{testing ? t('pset_testing', 'Tekshirilmoqda...') : t('pset_test_conn', 'Ulanishni tekshirish')}</span>
          </button>
          <button type="button" className="btn secondary sm" style={{ gap: 6 }} onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw size={15} aria-hidden />
            <span>{t('refresh', 'Yangilash')}</span>
          </button>
        </div>
      </header>

      <div role="tablist" aria-label={t('pset_title', 'AI va tizim sozlamalari')} className="flex flex-nowrap overflow-x-auto gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'ai'}
          onClick={() => setActiveTab('ai')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'ai'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Cpu size={14} aria-hidden />
          <span>{t('pset_models_title', 'AI Model Sozlamalari')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'subjects'}
          onClick={() => setActiveTab('subjects')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'subjects'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Clock size={14} aria-hidden />
          <span>{t('eco_admin_tab_title', 'Fan va vaqt sozlamalari')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'center'}
          onClick={() => setActiveTab('center')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'center'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Building2 size={14} aria-hidden />
          <span>{t('eco_center_tab_title', 'Markaz va ustozlar tahlili')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'audit'}
          onClick={() => setActiveTab('audit')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'audit'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Shield size={14} aria-hidden />
          <span>{t('eco_audit_tab_title', 'Audit jurnali')}</span>
        </button>
      </div>

      {activeTab === 'subjects' ? (
        <PanelSubjectProfilesTab />
      ) : activeTab === 'center' ? (
        <PanelCenterAnalyticsTab />
      ) : activeTab === 'audit' ? (
        <PanelAuditTrailTab />
      ) : (
        <>
      {err && <Alert tone="danger" onClose={() => setErr('')}>{err}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice('')}>{notice}</Alert>}
      {connResult && (
        <Alert tone={connResult.ok ? 'success' : 'danger'} onClose={() => setConnResult(null)}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {connResult.ok && <CheckCircle2 size={16} aria-hidden />}
            <strong>{connResult.detail}</strong>
            {(connResult.model_used || connResult.model) && (
              <span className="badge">{connResult.model_used || connResult.model}</span>
            )}
            {connResult.provider_status_code != null && (
              <span className="badge tabular-nums">HTTP {connResult.provider_status_code}</span>
            )}
            {connResult.latency_ms != null && connResult.latency_ms > 0 && (
              <span className="badge tabular-nums">{connResult.latency_ms} ms</span>
            )}
          </div>
        </Alert>
      )}

      {/* AI Model Config */}
      <section className="st-card" style={{ padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <Cpu size={19} aria-hidden />
            <div>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>{t('pset_models_title', 'AI Model Sozlamalari')}</h2>
              {config?.updated_at && (
                <p className="muted small" style={{ margin: '2px 0 0' }}>
                  {t('pset_last_updated', 'Oxirgi yangilanish')}: {formatDateTimeDMY(config.updated_at)}
                </p>
              )}
            </div>
          </div>
          {config && typeof config.key_configured === 'boolean' && (
            <span className={`badge ${config.key_configured ? 'green' : 'rose'}`}>
              {config.key_configured
                ? t('pset_key_configured_yes', 'API kalit sozlangan')
                : t('pset_key_configured_no', 'API kalit kiritilmagan')}
            </span>
          )}
        </div>

        <form onSubmit={(e) => void handleSave(e)} className="pu-form">
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
            <label>
              <span>{t('pset_text_model', 'Asosiy matn modeli')}</span>
              <input
                type="text"
                value={textModel}
                onChange={(e) => setTextModel(e.target.value)}
                placeholder={config?.text_primary_effective || t('pset_env_fallback', 'Bo‘sh bo‘lsa .env ishlatiladi')}
              />
              {config?.text_primary_effective && (
                <small className="muted">{t('pset_effective', 'Amaldagi')}: {config.text_primary_effective}</small>
              )}
            </label>
            <label>
              <span>{t('pset_essay_model', 'Esse baholash modeli')}</span>
              <input
                type="text"
                value={essayModel}
                onChange={(e) => setEssayModel(e.target.value)}
                placeholder={config?.essay_primary_effective || t('pset_env_fallback', 'Bo‘sh bo‘lsa .env ishlatiladi')}
              />
              {config?.essay_primary_effective && (
                <small className="muted">{t('pset_effective', 'Amaldagi')}: {config.essay_primary_effective}</small>
              )}
            </label>
            <label>
              <span>{t('pset_vision_model', 'Vision / OCR modeli')}</span>
              <input
                type="text"
                value={visionModel}
                onChange={(e) => setVisionModel(e.target.value)}
                placeholder={config?.vision_ocr_effective || t('pset_env_fallback', 'Bo‘sh bo‘lsa .env ishlatiladi')}
              />
              {config?.vision_ocr_effective && (
                <small className="muted">{t('pset_effective', 'Amaldagi')}: {config.vision_ocr_effective}</small>
              )}
            </label>
          </div>

          <label>
            <span>{t('pset_fallbacks', 'Zaxira (fallback) modellar (vergul bilan)')}</span>
            <input
              type="text"
              value={fallbacks}
              onChange={(e) => setFallbacks(e.target.value)}
              placeholder={(config?.fallback_models_effective || []).join(', ')}
            />
          </label>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
            <label>
              <span>{t('pset_timeout', 'Kutish vaqti (soniya)')}</span>
              <input type="number" min={0} max={300} value={timeoutSec} onChange={(e) => setTimeoutSec(Number(e.target.value))} />
            </label>
            <label>
              <span>{t('pset_daily_limit', 'Kunlik AI so‘rov limiti')}</span>
              <input type="number" min={0} value={dailyLimit} onChange={(e) => setDailyLimit(Number(e.target.value))} />
            </label>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button
              type="submit"
              className="btn primary inline-flex items-center gap-2"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}
              disabled={saving}
            >
              <Save size={15} aria-hidden />
              <span>{saving ? t('saving', 'Saqlanmoqda...') : t('pset_save_btn', 'Sozlamalarni saqlash')}</span>
            </button>
          </div>
        </form>
      </section>

      {/* System Tools Links (direct access without cluttering sidebar) */}
      <section className="st-card" style={{ padding: 20 }}>
        <h2 style={{ margin: '0 0 12px', fontSize: 16, fontWeight: 800 }}>{t('pset_tools_title', 'Qo‘shimcha tizim vositalari')}</h2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 10 }}>
          <Link to="/panel/rash-admin" className="pc-quick" style={{ textDecoration: 'none' }}>
            <FlaskConical size={16} aria-hidden />
            <span>{t('pset_tool_rasch', 'Rasch kalibrlash boshqaruvi')}</span>
          </Link>
          <Link to="/panel/results" className="pc-quick" style={{ textDecoration: 'none' }}>
            <Activity size={16} aria-hidden />
            <span>{t('pset_tool_results', 'Barcha imtihon natijalari')}</span>
          </Link>
          <Link to="/panel/feedback" className="pc-quick" style={{ textDecoration: 'none' }}>
            <MessageSquare size={16} aria-hidden />
            <span>{t('pset_tool_feedback', 'Fikrlar va murojaatlar')}</span>
          </Link>
          <Link to="/panel/resources" className="pc-quick" style={{ textDecoration: 'none' }}>
            <FolderOpen size={16} aria-hidden />
            <span>{t('pset_tool_resources', 'Resurslar markazi')}</span>
          </Link>
        </div>
      </section>

      {/* Zero-PII AI Call Audit Logs */}
      <section className="st-card" style={{ padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, gap: 8, flexWrap: 'wrap' }}>
          <h2 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>{t('pset_logs_title', 'Oxirgi AI chaqiruvlari (zero-PII)')}</h2>
          <span className="badge tabular-nums">{logs.length}</span>
        </div>

        {loading && logs.length === 0 ? (
          <div className="g-skeleton" style={{ height: 100 }} aria-busy="true" />
        ) : logs.length === 0 ? (
          <p className="muted small">{t('pset_logs_empty', 'Hozircha AI chaqiruvlar jurnali bo‘sh.')}</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="data">
              <thead>
                <tr>
                  <th>{t('pset_col_time', 'Vaqt')}</th>
                  <th>{t('pset_col_task', 'Vazifa')}</th>
                  <th>{t('pset_col_model', 'Model')}</th>
                  <th>{t('pset_col_status', 'Holat')}</th>
                  <th>{t('pset_col_latency', 'Tezlik')}</th>
                  <th>{t('pset_col_tokens', 'Tokenlar')}</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((row) => {
                  const isOkStatus = row.status === 'ok' || row.status === 'success' || row.status === 'fallback';
                  return (
                    <tr key={row.id}>
                      <td className="tabular-nums small">{formatDateTimeDMY(row.created_at)}</td>
                      <td><span className="badge">{row.task_type}</span></td>
                      <td className="small">
                        {row.model_used || '—'}
                        {row.fallback_used && <span className="badge amber" style={{ marginLeft: 6 }}>{t('pset_fallback_badge', 'Zaxira')}</span>}
                      </td>
                      <td>
                        <span className={`badge ${isOkStatus ? 'green' : 'rose'}`}>
                          {isOkStatus
                            ? t('pset_status_ok', 'Muvaffaqiyatli')
                            : localizedAiDiagMessage(row.error_code || undefined, t('error', 'Xato'), t)}
                        </span>
                      </td>
                      <td className="tabular-nums">{row.latency_ms} ms</td>
                      <td className="tabular-nums">{row.total_tokens}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
        </>
      )}
    </div>
  );
}
