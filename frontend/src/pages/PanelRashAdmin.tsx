import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type CalibrationImpactPreview,
  type RaschModel,
  type RashCertificateRow,
  type RashReadinessData,
  type TelegramOutboxRow,
} from '../lib/rash';

type AdminTab = 'readiness' | 'calibration' | 'certificates' | 'outbox' | 'imports';

/**
 * Admin RASH 1.1 Release Readiness, Calibration Engine 2.0, Certificate Governance,
 * and Telegram Outbox Diagnostics Control Center (/panel/rash).
 * Separates verified engineering infrastructure from owner-dependent content,
 * calibration, rubric, certificate-flag, and Telegram activation gates.
 */
export default function PanelRashAdmin() {
  const { t } = useLang();
  const [tab, setTab] = useState<AdminTab>('readiness');
  const [subjectFilter, setSubjectFilter] = useState<'all' | 'uzbek' | 'chemistry' | 'biology' | 'law'>('all');
  const [readiness, setReadiness] = useState<RashReadinessData | null>(null);
  const [certs, setCerts] = useState<RashCertificateRow[]>([]);
  const [certsEnabled, setCertsEnabled] = useState(false);
  const [selectedPkgId, setSelectedPkgId] = useState<number | null>(null);
  const [regTestId, setRegTestId] = useState('');
  const [regMode, setRegMode] = useState<'full' | 'practice'>('practice');
  const [regProfileKey, setRegProfileKey] = useState('');
  const [regReviewed, setRegReviewed] = useState(false);
  const [calibrations, setCalibrations] = useState<Awaited<ReturnType<typeof RashApi.packageCalibrations>> | null>(null);
  const [impact, setImpact] = useState<CalibrationImpactPreview | null>(null);
  const [impactCalId, setImpactCalId] = useState<number | null>(null);
  const [recalcPreview, setRecalcPreview] = useState<(CalibrationImpactPreview & { dry_run: boolean; recalculated: number }) | null>(null);

  // Import calibration JSON form (supports full dataset JSON upload OR manual fields + exported cohort)
  const [calVersion, setCalVersion] = useState('v1.0-mock');
  const [calReference, setCalReference] = useState('GRANDEC internal mock calibration');
  const [calMean, setCalMean] = useState('0');
  const [calSd, setCalSd] = useState('1');
  const [calSynthetic, setCalSynthetic] = useState(false);
  const [calManifestSha, setCalManifestSha] = useState('');
  const [calDifficultiesJson, setCalDifficultiesJson] = useState('');
  const [calObservationsJson, setCalObservationsJson] = useState('');
  const [rubricRef, setRubricRef] = useState('');
  const [auditReason, setAuditReason] = useState('');
  const [revokeReason, setRevokeReason] = useState('');

  // Telegram outbox diagnostics state
  const [outboxRows, setOutboxRows] = useState<TelegramOutboxRow[]>([]);
  const [outboxCounts, setOutboxCounts] = useState<Record<string, number>>({});
  const [outboxStatusFilter, setOutboxStatusFilter] = useState('');

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refreshReadiness = useCallback(async (subj = subjectFilter) => {
    try {
      const [r, c] = await Promise.all([RashApi.readiness(subj), RashApi.certificates()]);
      setReadiness(r);
      setCerts(c.results || []);
      setCertsEnabled(Boolean(c.mock_certificates_enabled));
      setSelectedPkgId((prev) => {
        if (prev && r.content_readiness.packages.some((p) => p.package_id === prev)) return prev;
        return r.content_readiness.packages[0]?.package_id ?? null;
      });
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    }
  }, [t, subjectFilter]);

  useEffect(() => {
    let active = true;
    Promise.all([RashApi.readiness(subjectFilter), RashApi.certificates()])
      .then(([r, c]) => {
        if (!active) return;
        setReadiness(r);
        setCerts(c.results || []);
        setCertsEnabled(Boolean(c.mock_certificates_enabled));
        setSelectedPkgId((prev) => {
          if (prev && r.content_readiness.packages.some((p) => p.package_id === prev)) return prev;
          return r.content_readiness.packages[0]?.package_id ?? null;
        });
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    return () => {
      active = false;
    };
  }, [t, subjectFilter]);

  const refreshPackageCalibrations = useCallback(
    async (pkgId: number) => {
      try {
        const data = await RashApi.packageCalibrations(pkgId);
        setCalibrations(data);
        setImpact(null);
        setImpactCalId(null);
        setRecalcPreview(null);
        setErr(null);
      } catch (e) {
        setErr(e instanceof Error ? e.message : t('err_retry_js'));
      }
    },
    [t],
  );

  async function changeCalibrationModel(model: RaschModel) {
    if (!selectedPkgId || !calibrations?.scoring_policy) return;
    setBusy(true);
    setErr(null);
    try {
      await RashApi.setCalibrationModel(selectedPkgId, { ...calibrations.scoring_policy, model_type: model });
      await refreshPackageCalibrations(selectedPkgId);
    } catch (error) {
      setErr(error instanceof Error ? error.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (tab !== 'calibration' || !selectedPkgId) return;
    let active = true;
    RashApi.packageCalibrations(selectedPkgId)
      .then((data) => {
        if (!active) return;
        setCalibrations(data);
        setImpact(null);
        setImpactCalId(null);
        setRecalcPreview(null);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    return () => {
      active = false;
    };
  }, [tab, selectedPkgId, t]);

  const refreshOutbox = useCallback(async () => {
    try {
      const res = await RashApi.telegramOutbox({ status: outboxStatusFilter || undefined });
      setOutboxCounts(res.counts_by_status || {});
      setOutboxRows(res.results || []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    }
  }, [outboxStatusFilter, t]);

  useEffect(() => {
    if (tab !== 'outbox') return;
    let active = true;
    RashApi.telegramOutbox({ status: outboxStatusFilter || undefined })
      .then((res) => {
        if (!active) return;
        setOutboxCounts(res.counts_by_status || {});
        setOutboxRows(res.results || []);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    return () => {
      active = false;
    };
  }, [tab, outboxStatusFilter, t]);

  const handleExportCohort = async () => {
    if (!selectedPkgId) return;
    setBusy(true);
    setErr(null);
    try {
      const data = await RashApi.exportCohort(selectedPkgId);
      setCalManifestSha(data.manifest_sha256 || '');
      setCalObservationsJson(JSON.stringify(data.observations || [], null, 2));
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

  const handleCalibrationFileUpload = async (file: File | null) => {
    if (!file) return;
    try {
      const raw = await file.text();
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      if (typeof parsed.version === 'string') setCalVersion(parsed.version);
      if (typeof parsed.reference === 'string') setCalReference(parsed.reference);
      if (parsed.mean !== undefined) setCalMean(String(parsed.mean));
      if (parsed.standard_deviation !== undefined) setCalSd(String(parsed.standard_deviation));
      if (typeof parsed.synthetic === 'boolean') setCalSynthetic(parsed.synthetic);
      if (typeof parsed.manifest_sha256 === 'string') setCalManifestSha(parsed.manifest_sha256);
      if (parsed.difficulties && typeof parsed.difficulties === 'object') {
        setCalDifficultiesJson(JSON.stringify(parsed.difficulties, null, 2));
      }
      if (Array.isArray(parsed.observations)) {
        setCalObservationsJson(JSON.stringify(parsed.observations, null, 2));
      }
      setNotice(t('rash_cal_file_loaded', 'Kalibratsiya JSON fayli formaga yuklandi.'));
    } catch {
      setErr(t('rash_invalid_json', 'JSON fayl formati noto‘g‘ri.'));
    }
  };

  const handleEstimateJmle = async () => {
    if (!selectedPkgId) return;
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      let observations: unknown[] | undefined;
      if (calObservationsJson.trim()) {
        const parsed = JSON.parse(calObservationsJson);
        if (Array.isArray(parsed) && parsed.length > 0) observations = parsed;
      }
      const created = await RashApi.estimateCalibration(selectedPkgId, {
        version: calVersion.trim() || undefined,
        reference: calReference.trim() || undefined,
        synthetic: calSynthetic,
        observations,
      });
      setNotice(
        `${t('rash_jmle_estimated', '1PL Rasch (JMLE) qoralama kalibratsiyasi hisoblandi')}: ${created.version} (n=${created.eligible_count})`,
      );
      await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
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
      const parsedDifficulties = JSON.parse(calDifficultiesJson || '{}') as Record<string, number | string>;
      const parsedObservations = JSON.parse(calObservationsJson || '[]') as unknown[];
      await RashApi.importCalibration(selectedPkgId, {
        manifest_sha256: calManifestSha.trim(),
        version: calVersion.trim(),
        reference: calReference.trim(),
        mean: calMean.trim(),
        standard_deviation: calSd.trim(),
        synthetic: calSynthetic,
        difficulties: parsedDifficulties,
        observations: parsedObservations,
      });
      setNotice(t('rash_cal_imported', 'Kalibratsiya profili yuklandi (tasdiqlash kutilmoqda).'));
      await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleApproveRubric = async () => {
    if (!selectedPkgId) return;
    if (rubricRef.trim().length < 12) {
      setErr(t('rash_rubric_ref_min12', 'Rasmiy rubrika tasdig‘i uchun kamida 12 ta belgili hujjat raqami/izoh kiriting.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.approveRubric(selectedPkgId, rubricRef.trim());
      setNotice(t('rash_rubric_approved_ok', 'Rasmiy rubrika tasdig‘i qayd etildi.'));
      setRubricRef('');
      await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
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

  const handleRegisterPackage = async () => {
    const tid = Number(regTestId.trim());
    if (!Number.isInteger(tid) || tid <= 0) {
      setErr(t('rash_reg_invalid_test', 'Amalga oshirish uchun to‘g‘ri Test ID kiriting.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await RashApi.registerPackage({
        test_id: tid,
        mode: regMode,
        profile_key: regProfileKey.trim() || undefined,
        confirm_review: regReviewed,
        confirm_distribution: regReviewed,
      });
      setNotice(`${t('rash_pkg_registered', 'RASH paketi ro‘yxatga olindi')}: ${res.identifier}`);
      setRegTestId('');
      setRegProfileKey('');
      setRegReviewed(false);
      setSelectedPkgId(res.package_id);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleApproveCalibration = async (calId: number) => {
    if (auditReason.trim().length < 12) {
      setErr(t('rash_reason_min12', 'Tasdiqlash sababi kamida 12 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.approveCalibration(calId, auditReason.trim());
      setNotice(t('rash_cal_approved', 'Kalibratsiya profili tasdiqlandi.'));
      setAuditReason('');
      if (selectedPkgId) await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRejectCalibration = async (calId: number) => {
    if (auditReason.trim().length < 12) {
      setErr(t('rash_reason_min12', 'Sabab kamida 12 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.rejectCalibration(calId, auditReason.trim());
      setNotice(t('rash_cal_rejected', 'Kalibratsiya profili rad etildi.'));
      setAuditReason('');
      if (selectedPkgId) await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleSupersedeCalibration = async (calId: number) => {
    if (auditReason.trim().length < 12) {
      setErr(t('rash_reason_min12', 'Sabab kamida 12 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.supersedeCalibration(calId, auditReason.trim());
      setNotice(t('rash_cal_superseded', 'Kalibratsiya eskirgan deb belgilandi.'));
      setAuditReason('');
      if (selectedPkgId) await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRecalculate = async (dryRun: boolean) => {
    if (!selectedPkgId) return;
    if (!dryRun && auditReason.trim().length < 12) {
      setErr(t('rash_reason_min12', 'Qayta hisoblash sababi kamida 12 ta belgidan iborat bo‘lishi kerak.'));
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
        await refreshReadiness();
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeCert = async (certNumber: string) => {
    const reason = revokeReason.trim();
    if (reason.length < 12) {
      setErr(t('rash_reason_min12', 'Sabab kamida 12 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await RashApi.revokeCertificate(certNumber, reason);
      setNotice(`${t('rash_cert_revoked', 'Sertifikat bekor qilindi')}: ${certNumber}`);
      setRevokeReason('');
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleReinstateCert = async (certNumber: string) => {
    const reason = revokeReason.trim();
    if (reason.length < 12) {
      setErr(t('rash_reason_min12', 'Sabab kamida 12 ta belgidan iborat bo‘lishi kerak.'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await RashApi.reinstateCertificate(certNumber, reason);
      setNotice(`${t('rash_cert_reinstated', 'Sertifikat tiklandi')}: ${certNumber}`);
      setRevokeReason('');
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleReconcileAnalytics = async () => {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await RashApi.reconcileAnalytics({
        reason: auditReason.trim().length >= 8 ? auditReason.trim() : 'RASH admin console full academic reconciliation',
      });
      setNotice(`${t('rash_reconcile_done', 'Analitika va hosilaviy natijalar sinxronlashtirildi')}: ${res.reconciled_attempts ?? 0}`);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRegenerateCert = async (resultId: number) => {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await RashApi.regenerateCertificate(resultId);
      setNotice(`${t('rash_cert_regenerated', 'Sertifikat qayta yaratildi')}: ${res.certificate_number}`);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRetryOutbox = async (msgId: number) => {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.retryTelegramOutbox(msgId, 'Manual admin panel retry');
      setNotice(t('rash_outbox_requeued', 'Xabar qayta yuborish navbatiga qo‘shildi.'));
      await refreshOutbox();
      await refreshReadiness();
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
      await refreshReadiness();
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
          <h1 className="studio-h1">{t('rash_admin_title', 'RASH 2.0 Reliz va Kalibratsiya Boshqaruvi')}</h1>
          <p className="muted">
            {t(
              'rash_admin_subtitle',
              'Muhandislik tayyorgarligi, kontent tasdig‘i, 1PL Rasch JMLE kalibratsiyasi, mock sertifikatlar va Telegram Outbox nazorati',
            )}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/teacher/rash-builder" className="btn secondary sm">
            {t('rash_builder_open', 'Smart RASH Builder')}
          </Link>
          <Link to="/teacher/rash" className="btn secondary sm">
            {t('rash_workspace_open', 'Ustoz RASH Kabineti')}
          </Link>
        </div>
      </header>

      <nav className="tabs" role="tablist" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
        {(['readiness', 'calibration', 'certificates', 'outbox', 'imports'] as AdminTab[]).map((key) => (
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
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <div>
                <h2>{t('rash_eng_readiness', 'Muhandislik tayyorgarligi (Infratuzilma)')}</h2>
                <p className="muted small">
                  {t(
                    'rash_eng_vs_content_note',
                    'Dasturiy infratuzilma holati egaga bog‘liq kontent, kalibratsiya va rasmiy rubrika tasdig‘idan alohida ko‘rsatiladi.',
                  )}
                </p>
              </div>
              <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleReconcileAnalytics()}>
                {t('rash_reconcile_analytics', 'Analitikani sinxronlashtirish')}
              </button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10, marginTop: 12 }}>
              {Object.entries(readiness.engineering_readiness)
                .filter(([, v]) => typeof v !== 'object')
                .map(([k, v]) => (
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
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              <h2>{t('rash_content_readiness', 'Kontent va Operatsion Tayyorgarlik (Ega tasdig‘i)')}</h2>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} role="group" aria-label={t('subject', 'Subject')}>
                {(['all', 'uzbek', 'chemistry', 'biology', 'law'] as const).map((subj) => (
                  <button
                    key={subj}
                    type="button"
                    className={`btn sm ${subjectFilter === subj ? 'primary' : 'secondary'}`}
                    onClick={() => setSubjectFilter(subj)}
                  >
                    {subj === 'all' ? t('all', 'Barchasi') : t(`subject_${subj}`, subj)}
                  </button>
                ))}
              </div>
            </div>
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

            <div className="form" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 14 }}>
              <label>
                <span className="small muted">{t('rash_register_test_id', 'Test ID')}</span>
                <input type="number" min={1} value={regTestId} onChange={(e) => setRegTestId(e.target.value)} placeholder="ID" style={{ width: 96 }} />
              </label>
              <label>
                <span className="small muted">{t('rash_mode', 'Rejim')}</span>
                <select value={regMode} onChange={(e) => setRegMode(e.target.value as 'full' | 'practice')}>
                  <option value="practice">{t('rash_mode_practice')}</option>
                  <option value="full">{t('rash_mode_full')}</option>
                </select>
              </label>
              <label>
                <span className="small muted">{t('rash_profile_key', 'Profil kaliti')}</span>
                <input type="text" value={regProfileKey} onChange={(e) => setRegProfileKey(e.target.value)} placeholder="chem_rash_practice" />
              </label>
              <label className="small">
                <input type="checkbox" checked={regReviewed} onChange={(e) => setRegReviewed(e.target.checked)} />
                {' '}{t('rash2_studio_confirm_review')}
              </label>
              <button type="button" className="btn sm primary" disabled={busy || !regTestId.trim()} onClick={() => void handleRegisterPackage()}>
                {t('rash_register_package', 'Paketni ro‘yxatga olish')}
              </button>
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
                            {p.identifier} · {p.subject || 'uzbek'}{p.profile_key ? ` (${p.profile_key})` : ''} · {p.source_origin}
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
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <h3>{t('rash_tg_outbox_status', 'Telegram Outbox holati')}</h3>
                <p className="muted small">
                  {Object.keys(readiness.telegram_readiness.rash_outbox_by_status).length === 0
                    ? t('rash_tg_no_messages', 'Hozircha RASH Telegram xabarlari yuborilmagan.')
                    : Object.entries(readiness.telegram_readiness.rash_outbox_by_status)
                        .map(([s, n]) => `${s}: ${n}`)
                        .join(' · ')}
                </p>
              </div>
              <button type="button" className="btn sm secondary" onClick={() => setTab('outbox')}>
                {t('rash_open_outbox', 'Outbox diagnostikasi →')}
              </button>
            </div>
          </section>
        </div>
      )}

      {readiness && tab === 'calibration' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card">
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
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
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn sm secondary" disabled={busy || !selectedPkgId} onClick={() => void handleExportCohort()}>
                  {t('rash_export_cohort', 'Anonim kohortni eksport qilish (JSON)')}
                </button>
                <button type="button" className="btn sm primary" disabled={busy || !selectedPkgId || calibrations?.scoring_policy?.model_type === 'rasch_pcm_1pl'} onClick={() => void handleEstimateJmle()}>
                  {t('rash_estimate_jmle_btn', 'Kohortdan 1PL JMLE hisoblash')}
                </button>
              </div>
            </div>

            {calibrations && (
              <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
                {calibrations.scoring_policy && <label>
                  {t('rash_scoring_model')}{' '}
                  <select value={calibrations.scoring_policy.model_type} disabled={busy || calibrations.is_released}
                    onChange={(event) => void changeCalibrationModel(event.target.value as RaschModel)}>
                    <option value="rasch_1pl">1PL</option>
                    <option value="rasch_pcm_1pl">PCM</option>
                  </select>
                </label>}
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

                {!calibrations.rubric_approved && (
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 4 }}>
                    <input
                      value={rubricRef}
                      onChange={(e) => setRubricRef(e.target.value)}
                      placeholder={t('rash_rubric_ref_placeholder', 'Rasmiy rubrika hujjati raqami/manbasi (min. 12 belgi)')}
                      style={{ flex: 1, minWidth: 240 }}
                    />
                    <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleApproveRubric()}>
                      {t('rash_approve_rubric_btn', 'Rubrikani tasdiqlash')}
                    </button>
                  </div>
                )}
              </div>
            )}
          </section>

          {calibrations && (
            <>
              <section className="card">
                <h3>{t('rash_cal_revisions', 'Kalibratsiya versiyalari va tasdiqlash')}</h3>
                <div className="form" style={{ marginBottom: 12 }}>
                  <label htmlFor="rash-audit-reason">{t('rash_audit_reason', 'Audit sababi (tasdiqlash / rad etish / qayta hisoblash uchun min. 12 belgi)')}</label>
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
                        calibrations.calibrations.map((c) => {
                          const calStatus = c.status || (c.is_approved ? 'approved' : 'draft');
                          return (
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
                                {c.model_type && <div className="muted small">{c.model_type}{c.subject ? ` · ${c.subject}` : ''}</div>}
                                {c.warnings_count > 0 && <div className="muted small">Blocking warnings: {c.warnings_count}</div>}
                              </td>
                              <td>
                                <span className={`pt-status ${c.is_approved ? 'is-published' : ''}`}>{calStatus}</span>
                                {c.is_approved && c.approved_by && <div className="muted small">{c.approved_by}</div>}
                              </td>
                              <td style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handlePreviewImpact(c.id)}>
                                  {t('rash_impact_preview', 'Taʼsir tahlili')}
                                </button>
                                {!c.is_approved && calStatus !== 'rejected' && (
                                  <>
                                    <button type="button" className="btn sm primary" disabled={busy} onClick={() => void handleApproveCalibration(c.id)}>
                                      {t('rash_approve', 'Tasdiqlash')}
                                    </button>
                                    <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRejectCalibration(c.id)}>
                                      {t('rash_reject', 'Rad etish')}
                                    </button>
                                  </>
                                )}
                                {c.is_approved && (
                                  <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleSupersedeCalibration(c.id)}>
                                    {t('rash_supersede', 'Eskirgan')}
                                  </button>
                                )}
                              </td>
                            </tr>
                          );
                        })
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
                <h3>{t('rash_cal_import_title', 'Yangi kalibratsiya profilini import qilish (JSON)')}</h3>
                <div style={{ marginBottom: 10 }}>
                  <label className="small">
                    {t('rash_cal_upload_json', 'Tayyor kalibratsiya JSON faylini yuklash')}:{' '}
                    <input
                      type="file"
                      accept=".json"
                      onChange={(e) => void handleCalibrationFileUpload(e.target.files?.[0] ?? null)}
                    />
                  </label>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
                  <label className="form">
                    <span>{t('rash_revision', 'Versiya')}</span>
                    <input value={calVersion} onChange={(e) => setCalVersion(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>{t('rash_reference', 'Manba / Izoh (12–500 belgi)')}</span>
                    <input value={calReference} onChange={(e) => setCalReference(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>Mean (θ)</span>
                    <input value={calMean} onChange={(e) => setCalMean(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>SD (θ)</span>
                    <input value={calSd} onChange={(e) => setCalSd(e.target.value)} />
                  </label>
                  <label className="form">
                    <span>Manifest SHA-256</span>
                    <input
                      value={calManifestSha}
                      onChange={(e) => setCalManifestSha(e.target.value)}
                      placeholder={t('rash_cal_manifest_hint', 'Kohort eksportidan olinadi')}
                    />
                  </label>
                </div>
                <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 10 }}>
                  <input type="checkbox" checked={calSynthetic} onChange={(e) => setCalSynthetic(e.target.checked)} />
                  <span className="small">{t('rash_synthetic_flag', 'Sintetik test fiksturasi (ishlab chiqarishda ishlatilmaydi)')}</span>
                </label>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10, marginTop: 10 }}>
                  <div className="form">
                    <label htmlFor="rash-cal-items">{t('rash_item_difficulties_json', '49 savol qiyinliklari (difficulties JSON)')}</label>
                    <textarea
                      id="rash-cal-items"
                      rows={5}
                      value={calDifficultiesJson}
                      onChange={(e) => setCalDifficultiesJson(e.target.value)}
                      placeholder='{"1": -0.5, "40a": 0.4, "40b": 0.8}'
                    />
                  </div>
                  <div className="form">
                    <label htmlFor="rash-cal-obs">{t('rash_cal_observations_json', 'Anonim kohort kuzatuvlari (observations JSON)')}</label>
                    <textarea
                      id="rash-cal-obs"
                      rows={5}
                      value={calObservationsJson}
                      onChange={(e) => setCalObservationsJson(e.target.value)}
                      placeholder='[{"alias": "...64 hex...", "items": {"1": true}}]'
                    />
                  </div>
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
            <label htmlFor="rash-revoke-reason">{t('rash_revoke_reason', 'Bekor qilish / tiklash sababi (min. 12 belgi)')}</label>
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
                      <td style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {c.is_current && (
                          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRevokeCert(c.certificate_number)}>
                            {t('rash_revoke', 'Bekor qilish')}
                          </button>
                        )}
                        {c.status === 'revoked' && (
                          <button type="button" className="btn sm primary" disabled={busy} onClick={() => void handleReinstateCert(c.certificate_number)}>
                            {t('rash_reinstate', 'Tiklash')}
                          </button>
                        )}
                        <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRegenerateCert(c.result_id)}>
                          {t('rash_regenerate', 'Qayta yaratish')}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {readiness && tab === 'outbox' && (
        <section className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
            <div>
              <h2>{t('rash_outbox_title', 'Telegram Outbox Diagnostikasi')}</h2>
              <p className="muted small">
                {Object.keys(outboxCounts).length === 0
                  ? t('rash_tg_no_messages', 'Hozircha RASH Telegram xabarlari yuborilmagan.')
                  : Object.entries(outboxCounts)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(' · ')}
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <select value={outboxStatusFilter} onChange={(e) => setOutboxStatusFilter(e.target.value)}>
                <option value="">{t('all', 'Barchasi')}</option>
                <option value="pending">pending</option>
                <option value="sent">sent</option>
                <option value="suppressed">suppressed</option>
                <option value="dead">dead</option>
              </select>
              <button type="button" className="btn sm secondary" onClick={() => void refreshOutbox()}>
                ↻ {t('refresh', 'Yangilash')}
              </button>
            </div>
          </div>

          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>{t('rash_outbox_event', 'Hodisa')}</th>
                  <th>{t('rash_outbox_recipient', 'Qabul qiluvchi')}</th>
                  <th>{t('status', 'Holat')}</th>
                  <th>{t('attempts', 'Urinishlar')}</th>
                  <th>{t('rash_outbox_error', 'Oxirgi xatolik')}</th>
                  <th>{t('actions', 'Amal')}</th>
                </tr>
              </thead>
              <tbody>
                {outboxRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="muted">{t('rash_tg_no_messages', 'Hozircha RASH Telegram xabarlari yuborilmagan.')}</td>
                  </tr>
                ) : (
                  outboxRows.map((m) => (
                    <tr key={m.id}>
                      <td>#{m.id}</td>
                      <td><code>{m.event}</code></td>
                      <td>{m.recipient_email || `#${m.recipient_id}`}</td>
                      <td><span className="pt-status">{m.status}</span></td>
                      <td>{m.attempts}/{m.max_attempts}</td>
                      <td className="small muted">{m.last_error || '—'}</td>
                      <td>
                        {m.can_retry && (
                          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRetryOutbox(m.id)}>
                            {t('rash_retry_send', 'Qayta yuborish')}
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
