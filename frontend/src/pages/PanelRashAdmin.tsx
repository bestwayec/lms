import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type CalibrationDetail,
  type CalibrationImpactPreview,
  type RashCertificateRow,
  type RashReadinessData,
} from '../lib/rash';

type AdminTab = 'readiness' | 'calibration' | 'certificates' | 'imports';

/**
 * Admin RASH Release Readiness & Calibration Control Center (/panel/rash).
 * Separates verified engineering infrastructure from owner-dependent content,
 * calibration, rubric, certificate-flag, and Telegram activation gates.
 */
export default function PanelRashAdmin() {
  const { t } = useLang();
  const [tab, setTab] = useState<AdminTab>('readiness');
  const [readiness, setReadiness] = useState<RashReadinessData | null>(null);
  const [certs, setCerts] = useState<RashCertificateRow[]>([]);
  const [certsEnabled, setCertsEnabled] = useState(false);
  const [selectedPkgId, setSelectedPkgId] = useState<number | null>(null);
  const [calibrations, setCalibrations] = useState<{
    package_id: number;
    identifier: string;
    mode: string;
    revision: string;
    eligible_learners_count: number;
    readiness_status: string;
    active_calibration_id: number | null;
    rubric_approved: boolean;
    rubric_approval_reference: string;
    calibrations: CalibrationDetail[];
  } | null>(null);
  const [impact, setImpact] = useState<CalibrationImpactPreview | null>(null);
  const [impactCalId, setImpactCalId] = useState<number | null>(null);
  const [recalcPreview, setRecalcPreview] = useState<(CalibrationImpactPreview & { dry_run: boolean; recalculated: number }) | null>(null);

  // Import calibration JSON form
  const [calVersion, setCalVersion] = useState('v1.0-mock');
  const [calReference, setCalReference] = useState('GRANDEC internal mock calibration');
  const [calMean, setCalMean] = useState('50');
  const [calSd, setCalSd] = useState('10');
  const [calSynthetic, setCalSynthetic] = useState(false);
  const [calItemsJson, setCalItemsJson] = useState('{\n  "1": 0.0\n}');
  const [auditReason, setAuditReason] = useState('');
  const [revokeReason, setRevokeReason] = useState('');

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadReadiness = useCallback(async () => {
    setErr(null);
    try {
      const [r, c] = await Promise.all([RashApi.readiness(), RashApi.certificates()]);
      setReadiness(r);
      setCerts(c.results || []);
      setCertsEnabled(Boolean(c.mock_certificates_enabled));
      if (!selectedPkgId && r.content_readiness.packages.length > 0) {
        setSelectedPkgId(r.content_readiness.packages[0].package_id);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    }
  }, [selectedPkgId, t]);

  useEffect(() => {
    void loadReadiness();
  }, [loadReadiness]);

  const loadPackageCalibrations = useCallback(async (pkgId: number) => {
    setErr(null);
    setImpact(null);
    setImpactCalId(null);
    setRecalcPreview(null);
    try {
      const data = await RashApi.packageCalibrations(pkgId);
      setCalibrations(data);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    }
  }, [t]);

  useEffect(() => {
    if (tab === 'calibration' && selectedPkgId) {
      void loadPackageCalibrations(selectedPkgId);
    }
  }, [tab, selectedPkgId, loadPackageCalibrations]);

  const handleExportCohort = async () => {
    if (!selectedPkgId) return;
    setBusy(true);
    setErr(null);
    try {
      const data = await RashApi.exportCohort(selectedPkgId);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `rash-cohort-pkg-${selectedPkgId}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice(
        `${t('rash_cohort_exported', 'Anonimlashtirilgan kohort eksport qilindi')}: ${data.eligible_count} ${t('students', 'talaba')}`,
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleImportCalibration = async () => {
    if (!selectedPkgId) return;
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const parsedItems = JSON.parse(calItemsJson) as Record<string, number>;
      await RashApi.importCalibration(selectedPkgId, {
        version: calVersion.trim(),
        reference: calReference.trim(),
        mean: calMean.trim(),
        standard_deviation: calSd.trim(),
        synthetic: calSynthetic,
        items: parsedItems,
      });
      setNotice(t('rash_cal_imported', 'Kalibratsiya profili yuklandi (tasdiqlash kutilmoqda).'));
      await loadPackageCalibrations(selectedPkgId);
      await loadReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewImpact = async (calId: number) => {
    setBusy(true);
    setErr(null);
    try {
      const res = await RashApi.calibrationImpact(calId);
      setImpact(res);
      setImpactCalId(calId);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleApproveCalibration = async (calId: number) => {
    if (auditReason.trim().length < 10) {
      setErr(t('rash_reason_min10', 'Tasdiqlash sababi kamida 10 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.approveCalibration(calId, auditReason.trim());
      setNotice(t('rash_cal_approved', 'Kalibratsiya profili tasdiqlandi.'));
      setAuditReason('');
      if (selectedPkgId) await loadPackageCalibrations(selectedPkgId);
      await loadReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRecalculate = async (dryRun: boolean) => {
    if (!selectedPkgId) return;
    if (!dryRun && auditReason.trim().length < 10) {
      setErr(t('rash_reason_min10', 'Qayta hisoblash sababi kamida 10 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await RashApi.recalculatePackage(
        selectedPkgId,
        auditReason.trim() || 'Dry-run impact review',
        dryRun,
        impactCalId ?? undefined,
      );
      setRecalcPreview(res);
      setNotice(
        dryRun
          ? `${t('rash_recalc_dry_done', 'Taʼsir tahlili tayyor')}: ${res.changed_count}/${res.eligible_results}`
          : `${t('rash_recalc_applied', 'Natijalar qayta hisoblandi')}: ${res.recalculated}`,
      );
      if (!dryRun) {
        setAuditReason('');
        await loadReadiness();
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeCert = async (certNumber: string) => {
    const reason = revokeReason.trim();
    if (reason.length < 10) {
      setErr(t('rash_reason_min10', 'Bekor qilish sababi kamida 10 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await RashApi.revokeCertificate(certNumber, reason);
      setNotice(`${t('rash_cert_revoked', 'Sertifikat bekor qilindi')}: ${certNumber}`);
      setRevokeReason('');
      await loadReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRollbackImport = async (recordId: number) => {
    setBusy(true);
    setErr(null);
    try {
      await RashApi.importRollback(recordId, 'Admin panel rollback');
      setNotice(t('rash_import_rolled_back', 'Import xavfsiz bekor qilindi.'));
      await loadReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="studio-page" style={{ maxWidth: 1200, margin: '0 auto' }}>
      <header className="studio-hub__head" style={{ marginBottom: 16 }}>
        <div>
          <p className="muted small" style={{ marginBottom: 4 }}>
            <Link to="/panel">← {t('tb_admin_panel', 'Admin Panel')}</Link>
          </p>
          <h1 className="studio-h1">{t('rash_admin_title', 'RASH 1.0 Reliz va Kalibratsiya Boshqaruvi')}</h1>
          <p className="muted">
            {t(
              'rash_admin_subtitle',
              'Muhandislik tayyorgarligi, kontent tasdig‘i, Rasch kalibratsiyasi, mock sertifikatlar va Telegram holati',
            )}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/teacher/rash-builder" className="btn secondary sm">
            {t('rash_builder_open', 'Smart RASH Builder 2.0')}
          </Link>
          <Link to="/teacher/rash" className="btn secondary sm">
            {t('rash_workspace_open', 'Ustoz RASH Kabineti')}
          </Link>
        </div>
      </header>

      <nav className="tabs" role="tablist" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
        {(['readiness', 'calibration', 'certificates', 'imports'] as AdminTab[]).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`btn sm ${tab === key ? 'primary' : 'secondary'}`}
            onClick={() => setTab(key)}
          >
            {t(`rash_admin_tab_${key}`, key)}
          </button>
        ))}
      </nav>

      {err && <div className="studio-alert is-bad" role="alert" style={{ marginBottom: 12 }}>{err}</div>}
      {notice && (
        <div
          className="studio-alert"
          role="status"
          style={{
            marginBottom: 12,
            background: 'var(--green-bg, #ecfdf5)',
            color: 'var(--green-text, #065f46)',
            border: '1px solid var(--green-border, #a7f3d0)',
          }}
        >
          {notice}
        </div>
      )}

      {!readiness && !err && <p className="muted">{t('loading')}</p>}

      {readiness && tab === 'readiness' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card">
            <h2>{t('rash_eng_readiness', 'Muhandislik tayyorgarligi (Infratuzilma)')}</h2>
            <p className="muted small" style={{ marginBottom: 12 }}>
              {t(
                'rash_eng_vs_content_note',
                'Dasturiy infratuzilma holati egaga bog‘liq kontent, kalibratsiya va rasmiy rubrika tasdig‘idan alohida ko‘rsatiladi.',
              )}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
              {Object.entries(readiness.engineering_readiness).map(([k, v]) => (
                <div
                  key={k}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    border: '1px solid var(--border, #e5e7eb)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <span className="small">{k.replace(/_/g, ' ')}</span>
                  <span className={`pt-status ${v ? 'is-published' : ''}`}>{String(v)}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="card">
            <h2>{t('rash_content_readiness', 'Kontent va Operatsion Tayyorgarlik (Ega tasdig‘i)')}</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 10, marginBottom: 16 }}>
              <div className="card stat">
                <div className="muted small">{t('rash_active_packages', 'Faol paketlar')}</div>
                <strong style={{ fontSize: 22 }}>{readiness.content_readiness.total_active_packages}</strong>
              </div>
              <div className="card stat">
                <div className="muted small">{t('rash_released_packages', 'Nashr etilgan')}</div>
                <strong style={{ fontSize: 22 }}>{readiness.content_readiness.released_packages}</strong>
              </div>
              <div className="card stat">
                <div className="muted small">{t('rash_calibrated_packages', 'Kalibratsiya tasdiqlangan')}</div>
                <strong style={{ fontSize: 22 }}>{readiness.content_readiness.packages_with_approved_calibration}</strong>
              </div>
              <div className="card stat">
                <div className="muted small">{t('rash_rubric_approved', 'Rubrika tasdiqlangan')}</div>
                <strong style={{ fontSize: 22 }}>{readiness.content_readiness.packages_with_approved_rubric}</strong>
              </div>
              <div className="card stat">
                <div className="muted small">{t('rash_mock_cert_flag', 'Mock sertifikat flagi')}</div>
                <strong style={{ fontSize: 18 }}>
                  {readiness.content_readiness.mock_certificates_enabled ? 'ON' : 'OFF (Safe Default)'}
                </strong>
              </div>
              <div className="card stat">
                <div className="muted small">{t('rash_tg_groups', 'Telegram guruhlar')}</div>
                <strong style={{ fontSize: 22 }}>{readiness.telegram_readiness.connected_groups}</strong>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>{t('title', 'Nomi')}</th>
                    <th>{t('rash_mode', 'Rejim')}</th>
                    <th>{t('rash_revision', 'Versiya')}</th>
                    <th>{t('rash_validation', 'Validatsiya')}</th>
                    <th>{t('rash_calibration', 'Kalibratsiya')}</th>
                    <th>{t('rash_rubric', 'Rubrika')}</th>
                    <th>{t('actions', 'Amal')}</th>
                  </tr>
                </thead>
                <tbody>
                  {readiness.content_readiness.packages.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="muted">
                        {t('rash_no_packages', 'Hozircha faol RASH paketlari yo‘q. Builder yoki Universal Import orqali qo‘shing.')}
                      </td>
                    </tr>
                  ) : (
                    readiness.content_readiness.packages.map((p) => (
                      <tr key={p.package_id}>
                        <td>
                          <strong>{p.title}</strong>
                          <div className="muted small">
                            {p.identifier} · {p.source_origin}
                          </div>
                        </td>
                        <td>{p.mode}</td>
                        <td>{p.revision}</td>
                        <td>
                          {p.content_validation_passed
                            ? 'OK'
                            : `${p.unresolved_issues_count} ${t('rash_issues', 'muammo')}`}
                        </td>
                        <td>{p.approved_calibration_version || p.calibration_status}</td>
                        <td>{p.rubric_status}</td>
                        <td>
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => {
                              setSelectedPkgId(p.package_id);
                              setTab('calibration');
                            }}
                          >
                            {t('rash_manage_cal', 'Kalibratsiya')}
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card">
            <h3>{t('rash_tg_outbox_status', 'Telegram Outbox holati')}</h3>
            <p className="muted small">
              {Object.keys(readiness.telegram_readiness.rash_outbox_by_status).length === 0
                ? t('rash_tg_no_messages', 'Hozircha RASH Telegram xabarlari yuborilmagan.')
                : Object.entries(readiness.telegram_readiness.rash_outbox_by_status)
                    .map(([s, n]) => `${s}: ${n}`)
                    .join(' · ')}
            </p>
          </section>
        </div>
      )}

      {readiness && tab === 'calibration' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card">
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span>{t('rash_select_package', 'RASH paketini tanlang')}:</span>
                <select
                  value={selectedPkgId ?? ''}
                  onChange={(e) => setSelectedPkgId(Number(e.target.value) || null)}
                >
                  {readiness.content_readiness.packages.map((p) => (
                    <option key={p.package_id} value={p.package_id}>
                      {p.title} ({p.identifier} · {p.revision})
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className="btn sm secondary" disabled={busy || !selectedPkgId} onClick={() => void handleExportCohort()}>
                {t('rash_export_cohort', 'Anonim kohortni eksport qilish (JSON)')}
              </button>
            </div>

            {calibrations && (
              <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
                <p className="small">
                  <strong>{t('rash_readiness_state', 'Holat')}:</strong> {calibrations.readiness_status} ·{' '}
                  <strong>{t('rash_eligible_learners', 'Yaroqli urinishlar')}:</strong> {calibrations.eligible_learners_count} ·{' '}
                  <strong>{t('rash_rubric', 'Rubrika')}:</strong>{' '}
                  {calibrations.rubric_approved ? calibrations.rubric_approval_reference || 'Approved' : 'Awaiting official verification'}
                </p>
                <p className="muted small">
                  {t(
                    'rash_internal_scale_disclaimer',
                    'Eslatma: GRANDEC ichki mock kalibratsiyasi rasmiy davlat (UZBMB) imtihon ekvivalenti emas. Sintetik fiksturalar ishlab chiqarishda tasdiqlanmasligi shart.',
                  )}
                </p>
              </div>
            )}
          </section>

          {calibrations && (
            <>
              <section className="card">
                <h3>{t('rash_cal_revisions', 'Kalibratsiya versiyalari va tasdiqlash')}</h3>
                <div className="form" style={{ marginBottom: 12 }}>
                  <label htmlFor="rash-audit-reason">{t('rash_audit_reason', 'Audit sababi (tasdiqlash / qayta hisoblash uchun min. 10 belgi)')}</label>
                  <input
                    id="rash-audit-reason"
                    value={auditReason}
                    onChange={(e) => setAuditReason(e.target.value)}
                    placeholder="Masalan: 320 nafar o'quvchi kohorti asosida GRANDEC ichki mock kalibratsiyasi tasdiqlandi"
                  />
                </div>
                <div className="table-wrap">
                  <table className="data">
                    <thead>
                      <tr>
                        <th>{t('rash_revision', 'Versiya')}</th>
                        <th>{t('rash_cal_params', 'Mean / SD')}</th>
                        <th>{t('rash_cal_type', 'Turi')}</th>
                        <th>{t('rash_cal_status', 'Holat')}</th>
                        <th>{t('actions', 'Amallar')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {calibrations.calibrations.length === 0 ? (
                        <tr>
                          <td colSpan={5} className="muted">{t('rash_no_calibrations', 'Hozircha kalibratsiya profili yo‘q.')}</td>
                        </tr>
                      ) : (
                        calibrations.calibrations.map((c) => (
                          <tr key={c.id}>
                            <td>
                              <strong>{c.version}</strong>
                              <div className="muted small">{c.reference}</div>
                            </td>
                            <td>
                              {c.mean} / {c.standard_deviation} (n={c.eligible_count})
                            </td>
                            <td>
                              {c.synthetic ? 'Synthetic Fixture (Test Only)' : 'GRANDEC Internal Mock'}
                              {c.warnings_count > 0 && <div className="muted small">Warnings: {c.warnings_count}</div>}
                            </td>
                            <td>{c.is_approved ? `Approved (${c.approved_by || 'admin'})` : 'Draft'}</td>
                            <td style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                              <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handlePreviewImpact(c.id)}>
                                {t('rash_impact_preview', 'Taʼsir tahlili')}
                              </button>
                              {!c.is_approved && (
                                <button type="button" className="btn sm primary" disabled={busy} onClick={() => void handleApproveCalibration(c.id)}>
                                  {t('rash_approve', 'Tasdiqlash')}
                                </button>
                              )}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                  <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRecalculate(true)}>
                    {t('rash_recalc_dry', 'Qayta hisoblash (Dry-Run)')}
                  </button>
                  <button type="button" className="btn sm primary" disabled={busy} onClick={() => void handleRecalculate(false)}>
                    {t('rash_recalc_apply', 'Tasdiqlangan qayta hisoblashni qo‘llash')}
                  </button>
                </div>

                {(impact || recalcPreview) && (
                  <div className="card" style={{ marginTop: 12 }}>
                    <h4>{t('rash_impact_summary', 'Natijalarga taʼsir tahlili')}</h4>
                    {(() => {
                      const view = recalcPreview || impact;
                      if (!view) return null;
                      return (
                        <p className="small">
                          Version: <strong>{view.version}</strong> · Eligible: <strong>{view.eligible_results}</strong> · Changed:{' '}
                          <strong>{view.changed_count}</strong> · Pending Essay: <strong>{view.pending_essay_count}</strong>
                          <br />
                          Before: {JSON.stringify(view.before_band_distribution)} · After:{' '}
                          {JSON.stringify(view.after_band_distribution)}
                        </p>
                      );
                    })()}
                  </div>
                )}
              </section>

              <section className="card">
                <h3>{t('rash_cal_import_title', 'Yangi kalibratsiya profilini import qilish')}</h3>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
                  <label className="form">
                    <span>{t('rash_revision', 'Versiya')}</span>
                    <input value={calVersion} onChange={(e) => setCalVersion(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>{t('rash_reference', 'Manba / Izoh')}</span>
                    <input value={calReference} onChange={(e) => setCalReference(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>Mean (θ → 50)</span>
                    <input value={calMean} onChange={(e) => setCalMean(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>SD (θ → 10)</span>
                    <input value={calSd} onChange={(e) => setCalSd(e.target.value)} />
                  </label>
                </div>
                <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 10 }}>
                  <input type="checkbox" checked={calSynthetic} onChange={(e) => setCalSynthetic(e.target.checked)} />
                  <span className="small">{t('rash_synthetic_flag', 'Sintetik test fiksturasi (ishlab chiqarishda ishlatilmaydi)')}</span>
                </label>
                <div className="form" style={{ marginTop: 10 }}>
                  <label htmlFor="rash-cal-items">{t('rash_item_difficulties_json', 'Savol qiyinliklari (JSON: {"1": -0.5, "40a": 0.8})')}</label>
                  <textarea id="rash-cal-items" rows={5} value={calItemsJson} onChange={(e) => setCalItemsJson(e.target.value)} />
                </div>
                <button type="button" className="btn primary sm" style={{ marginTop: 10 }} disabled={busy} onClick={() => void handleImportCalibration()}>
                  {t('rash_import_cal_btn', 'Kalibratsiya profilini saqlash')}
                </button>
              </section>
            </>
          )}
        </div>
      )}

      {readiness && tab === 'certificates' && (
        <section className="card">
          <h2>{t('rash_cert_governance', 'GRANDEC Mock Sertifikatlar Markazi')}</h2>
          <p className="muted small" style={{ marginBottom: 12 }}>
            {t('rash_mock_cert_flag', 'Mock sertifikat flagi')}: <strong>{certsEnabled ? 'ENABLED' : 'DISABLED (default safe state)'}</strong> ·{' '}
            {t('rash_cert_disclaimer', 'Barcha GRANDEC RASH sertifikatlari ichki mock sertifikat bo‘lib, davlat sertifikati hisoblanmaydi.')}
          </p>
          <div className="form" style={{ marginBottom: 12 }}>
            <label htmlFor="rash-revoke-reason">{t('rash_revoke_reason', 'Bekor qilish sababi (min. 10 belgi)')}</label>
            <input
              id="rash-revoke-reason"
              value={revokeReason}
              onChange={(e) => setRevokeReason(e.target.value)}
              placeholder="Masalan: Kalit xatoligi tufayli sertifikat bekor qilindi"
            />
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>{t('rash_cert_number', 'Raqam')}</th>
                  <th>{t('student', 'O‘quvchi')}</th>
                  <th>{t('tests', 'Imtihon')}</th>
                  <th>{t('score', 'Ball / Daraja')}</th>
                  <th>{t('status', 'Holat')}</th>
                  <th>{t('actions', 'Amal')}</th>
                </tr>
              </thead>
              <tbody>
                {certs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="muted">{t('rash_no_certs', 'Hozircha GRANDEC mock sertifikatlari mavjud emas.')}</td>
                  </tr>
                ) : (
                  certs.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <Link to={c.verify_url}>{c.certificate_number}</Link>
                      </td>
                      <td>{c.student_name}</td>
                      <td>{c.test_title}</td>
                      <td>
                        {c.score ?? '—'} · <strong>{c.level || '—'}</strong>
                      </td>
                      <td>{c.status}</td>
                      <td>
                        {c.is_current && (
                          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRevokeCert(c.certificate_number)}>
                            {t('rash_revoke', 'Bekor qilish')}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {readiness && tab === 'imports' && (
        <section className="card">
          <h2>{t('rash_import_audit', 'Universal RASH Import Tarixi')}</h2>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>{t('rash_source_file', 'Fayl')}</th>
                  <th>{t('rash_format', 'Format')}</th>
                  <th>{t('rash_mode', 'Rejim')}</th>
                  <th>{t('status', 'Holat')}</th>
                  <th>{t('rash_issues', 'Muammolar')}</th>
                  <th>{t('actions', 'Amal')}</th>
                </tr>
              </thead>
              <tbody>
                {readiness.import_history.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="muted">{t('rash_no_imports', 'Import yozuvlari hali mavjud emas.')}</td>
                  </tr>
                ) : (
                  readiness.import_history.map((rec) => (
                    <tr key={rec.id}>
                      <td>#{rec.id}</td>
                      <td>{rec.filename}</td>
                      <td>{rec.source_format}</td>
                      <td>{rec.mode}</td>
                      <td>{rec.status}</td>
                      <td>{rec.issues_count}</td>
                      <td>
                        {rec.status === 'imported' && (
                          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRollbackImport(rec.id)}>
                            {t('rash_rollback', 'Bekor qilish (Rollback)')}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
