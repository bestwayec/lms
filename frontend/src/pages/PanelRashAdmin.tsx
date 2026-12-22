import { useCallback, useEffect, useMemo, useState } from 'react';
import { Eye, Lock, RefreshCw, ShieldAlert } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Alert, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import {
  RASH_CALIBRATION_SUBJECTS,
  assessCohortReadiness,
  classifyCalibrationRecalcError,
  extractItemDiagnosticsRows,
  isRaschEligibleSubject,
  type RashCalibrationSubject,
} from '../lib/panelGovernance';
import {
  RashApi,
  type CalibrationDetail,
  type CalibrationImpactPreview,
  type RaschModel,
  type RashCertificateRow,
  type RashReadinessData,
  type TelegramOutboxRow,
} from '../lib/rash';

type AdminTab = 'readiness' | 'calibration' | 'certificates' | 'outbox' | 'imports';
type SubjectFilter = 'all' | RashCalibrationSubject;

/**
 * Admin RASH 2.0 Release Readiness, Calibration Governance 2.0,
 * Certificate Governance, and Telegram Outbox Diagnostics (/panel/rash).
 * Strictly excludes English assessments and never labels GRANDEC mock scales
 * as official UZBMB / National Certificate equivalents.
 */
export default function PanelRashAdmin() {
  const { t } = useLang();
  const [tab, setTab] = useState<AdminTab>('readiness');
  const [subjectFilter, setSubjectFilter] = useState<SubjectFilter>('all');
  const [readiness, setReadiness] = useState<RashReadinessData | null>(null);
  const [certs, setCerts] = useState<RashCertificateRow[]>([]);
  const [certsEnabled, setCertsEnabled] = useState(false);
  const [selectedPkgId, setSelectedPkgId] = useState<number | null>(null);

  // Register non-English package
  const [regTestId, setRegTestId] = useState('');
  const [regMode, setRegMode] = useState<'full' | 'practice'>('practice');
  const [regProfileKey, setRegProfileKey] = useState('');
  const [regReviewed, setRegReviewed] = useState(false);

  // Calibration state
  const [calibrations, setCalibrations] = useState<Awaited<ReturnType<typeof RashApi.packageCalibrations>> | null>(null);
  const [inspectedCalId, setInspectedCalId] = useState<number | null>(null);
  const [historyDetail, setHistoryDetail] = useState<CalibrationDetail | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Mandatory Calibration Impact Preview Modal state
  const [impactModalOpen, setImpactModalOpen] = useState(false);
  const [impactCalId, setImpactCalId] = useState<number | null>(null);
  const [impactPreview, setImpactPreview] = useState<CalibrationImpactPreview | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impactError, setImpactError] = useState<string | null>(null);
  const [impactReason, setImpactReason] = useState('');

  // Import / Estimate calibration JSON form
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
  const [outboxEventCounts, setOutboxEventCounts] = useState<Record<string, number>>({});
  const [outboxEnabled, setOutboxEnabled] = useState(true);
  const [outboxScope, setOutboxScope] = useState<'rash' | 'all'>('all');
  const [outboxStatusFilter, setOutboxStatusFilter] = useState('');
  const [outboxEventFilter, setOutboxEventFilter] = useState('');
  const [outboxNonce, setOutboxNonce] = useState(0);

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refreshReadiness = useCallback(async (subj: SubjectFilter = subjectFilter) => {
    try {
      const [r, c] = await Promise.all([RashApi.readiness(subj), RashApi.certificates()]);
      setReadiness(r);
      setCerts(c.results || []);
      setCertsEnabled(Boolean(c.mock_certificates_enabled));
      const eligiblePackages = r.content_readiness.packages.filter((p) =>
        isRaschEligibleSubject(p.subject || 'uzbek', false, null),
      );
      setSelectedPkgId((prev) => {
        if (prev && eligiblePackages.some((p) => p.package_id === prev)) return prev;
        return eligiblePackages[0]?.package_id ?? null;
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
        const eligiblePackages = r.content_readiness.packages.filter((p) =>
          isRaschEligibleSubject(p.subject || 'uzbek', false, null),
        );
        setSelectedPkgId((prev) => {
          if (prev && eligiblePackages.some((p) => p.package_id === prev)) return prev;
          return eligiblePackages[0]?.package_id ?? null;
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
        setInspectedCalId(data.active_calibration_id ?? data.calibrations[0]?.id ?? null);
        setErr(null);
      } catch (e) {
        setErr(e instanceof Error ? e.message : t('err_retry_js'));
      }
    },
    [t],
  );

  useEffect(() => {
    if (tab !== 'calibration' || !selectedPkgId) return;
    let active = true;
    RashApi.packageCalibrations(selectedPkgId)
      .then((data) => {
        if (!active) return;
        setCalibrations(data);
        setInspectedCalId(data.active_calibration_id ?? data.calibrations[0]?.id ?? null);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    return () => {
      active = false;
    };
  }, [tab, selectedPkgId, t]);

  useEffect(() => {
    if (tab !== 'outbox') return;
    let active = true;
    RashApi.telegramOutbox({
      status: outboxStatusFilter || undefined,
      event: outboxEventFilter || undefined,
      scope: outboxScope,
    })
      .then((res) => {
        if (!active) return;
        setOutboxCounts(res.counts_by_status || {});
        setOutboxEventCounts(res.counts_by_event || {});
        setOutboxRows(res.results || []);
        setOutboxEnabled(res.outbox_enabled !== false);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : t('err_retry_js'));
      });
    return () => {
      active = false;
    };
  }, [tab, outboxStatusFilter, outboxEventFilter, outboxScope, outboxNonce, t]);

  const visiblePackages = useMemo(() => {
    const pkgs = readiness?.content_readiness.packages ?? [];
    return pkgs.filter((p) => isRaschEligibleSubject(p.subject || 'uzbek', false, null));
  }, [readiness]);

  const inspectedCal = useMemo(() => {
    if (!calibrations) return null;
    return (
      calibrations.calibrations.find((c) => c.id === inspectedCalId) ??
      calibrations.calibrations[0] ??
      null
    );
  }, [calibrations, inspectedCalId]);

  const diagnosticRows = useMemo(
    () => extractItemDiagnosticsRows(inspectedCal?.diagnostics, inspectedCal?.difficulties),
    [inspectedCal],
  );

  const historyDiagnosticRows = useMemo(
    () => extractItemDiagnosticsRows(historyDetail?.diagnostics, historyDetail?.difficulties),
    [historyDetail],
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

  const handleOpenHistoryDetail = async (calId: number) => {
    setHistoryLoading(true);
    setHistoryDetail(null);
    setErr(null);
    try {
      const detail = await RashApi.calibrationDetail(calId);
      setHistoryDetail(detail);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setHistoryLoading(false);
    }
  };

  const loadImpactPreviewForRecalc = useCallback(async (pkgId: number, calId: number | null) => {
    setImpactLoading(true);
    setImpactError(null);
    try {
      if (calId) {
        const res = await RashApi.calibrationImpact(calId);
        setImpactPreview(res);
      } else {
        const res = await RashApi.recalculatePackage(pkgId, 'Calibration impact preview dry-run', true, undefined);
        setImpactPreview(res);
      }
    } catch (e) {
      setImpactError(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setImpactLoading(false);
    }
  }, [t]);

  const openImpactRecalcModal = (calId?: number | null) => {
    if (!selectedPkgId) return;
    const targetId = calId ?? calibrations?.active_calibration_id ?? null;
    setImpactCalId(targetId);
    setImpactPreview(null);
    setImpactError(null);
    setImpactReason(auditReason);
    setImpactModalOpen(true);
    void loadImpactPreviewForRecalc(selectedPkgId, targetId);
  };

  const handleApplyRecalculation = async () => {
    if (!selectedPkgId || !impactPreview) return;
    if (impactReason.trim().length < 12) {
      setImpactError(t('rash_reason_min12'));
      return;
    }
    setBusy(true);
    setImpactError(null);
    try {
      const res = await RashApi.recalculatePackage(
        selectedPkgId,
        impactReason.trim(),
        false,
        impactCalId ?? undefined,
        impactPreview.impact_digest,
      );
      setNotice(`${t('rash_recalc_applied')}: ${res.recalculated}`);
      setImpactModalOpen(false);
      setAuditReason('');
      await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      const classified = classifyCalibrationRecalcError(e);
      if (classified.requiresPreviewRefresh) {
        setImpactError(t('panel_cal_preview_stale'));
        await loadImpactPreviewForRecalc(selectedPkgId, impactCalId);
      } else {
        setImpactError(e instanceof Error ? e.message : t('err_retry_js'));
      }
    } finally {
      setBusy(false);
    }
  };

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
      setNotice(`${t('rash_cohort_exported')}: ${data.eligible_count}`);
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
      setNotice(t('rash_cal_file_loaded'));
    } catch {
      setErr(t('rash_invalid_json'));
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
      setNotice(`${t('rash_jmle_estimated')}: ${created.version} (n=${created.eligible_count})`);
      await refreshPackageCalibrations(selectedPkgId);
      setInspectedCalId(created.id);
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
      const created = await RashApi.importCalibration(selectedPkgId, {
        manifest_sha256: calManifestSha.trim(),
        version: calVersion.trim(),
        reference: calReference.trim(),
        mean: calMean.trim(),
        standard_deviation: calSd.trim(),
        synthetic: calSynthetic,
        difficulties: parsedDifficulties,
        observations: parsedObservations,
      });
      setNotice(t('rash_cal_imported'));
      await refreshPackageCalibrations(selectedPkgId);
      setInspectedCalId(created.id);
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
      setErr(t('rash_rubric_ref_min12'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await RashApi.approveRubric(selectedPkgId, rubricRef.trim());
      setNotice(t('rash_rubric_approved_ok'));
      setRubricRef('');
      await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRegisterPackage = async () => {
    const tid = Number(regTestId.trim());
    if (!Number.isInteger(tid) || tid <= 0) {
      setErr(t('rash_reg_invalid_test'));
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
      setNotice(`${t('rash_pkg_registered')}: ${res.identifier}`);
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

  const handleCalibrationDecision = async (calId: number, kind: 'approve' | 'reject' | 'supersede') => {
    if (auditReason.trim().length < 12) {
      setErr(t('rash_reason_min12'));
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      if (kind === 'approve') {
        await RashApi.approveCalibration(calId, auditReason.trim());
        setNotice(t('rash_cal_approved'));
      } else if (kind === 'reject') {
        await RashApi.rejectCalibration(calId, auditReason.trim());
        setNotice(t('rash_cal_rejected'));
      } else {
        await RashApi.supersedeCalibration(calId, auditReason.trim());
        setNotice(t('rash_cal_superseded'));
      }
      setAuditReason('');
      if (selectedPkgId) await refreshPackageCalibrations(selectedPkgId);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeCert = async (certNumber: string) => {
    const reason = revokeReason.trim();
    if (reason.length < 12) {
      setErr(t('rash_reason_min12'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await RashApi.revokeCertificate(certNumber, reason);
      setNotice(`${t('rash_cert_revoked')}: ${certNumber}`);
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
      setErr(t('rash_reason_min12'));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await RashApi.reinstateCertificate(certNumber, reason);
      setNotice(`${t('rash_cert_reinstated')}: ${certNumber}`);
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
      setNotice(`${t('rash_reconcile_done')}: ${res.reconciled_attempts ?? 0}`);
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
      setNotice(`${t('rash_cert_regenerated')}: ${res.certificate_number}`);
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
      await RashApi.retryTelegramOutbox(msgId, 'Manual admin panel retry', outboxScope);
      setNotice(t('rash_outbox_requeued'));
      setOutboxNonce((n) => n + 1);
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const handleRetryFailedOutbox = async () => {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await RashApi.retryFailedTelegramOutbox(outboxScope);
      setNotice(t('rash_outbox_bulk_requeued').replace('{n}', String(res.requeued_count)));
      setOutboxNonce((n) => n + 1);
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
      setNotice(t('rash_import_rolled_back'));
      await refreshReadiness();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusy(false);
    }
  };

  const cohortAssessment = calibrations
    ? assessCohortReadiness(calibrations.eligible_learners_count, false)
    : null;
  const exclusionStats = calibrations?.cohort_exclusion_stats ?? {};

  return (
    <div className="st-panel-page" style={{ padding: 16 }}>
      <header className="st-panel-header">
        <div>
          <p className="muted small" style={{ margin: '0 0 4px' }}>
            <Link to="/panel">← {t('tb_admin_panel')}</Link>
          </p>
          <h1>{t('rash_admin_title')}</h1>
          <p>{t('rash_admin_subtitle')}</p>
          <div className="st-protection-row" style={{ marginTop: 8 }}>
            <span className="st-pill st-pill--amber">
              <ShieldAlert size={12} aria-hidden />
              {t('panel_cal_mock_only_badge')}
            </span>
            <span className="st-pill st-pill--indigo">
              {t('panel_cal_english_excluded_badge')}
            </span>
          </div>
        </div>
        <div className="gx-page-actions">
          <Link to="/panel/resources?resource=rash_calibrations" className="btn secondary sm">
            {t('rc_res_rash_calibrations')}
          </Link>
          <Link to="/teacher/rash-builder" className="btn secondary sm">
            {t('rash_builder_open')}
          </Link>
          <Link to="/teacher/rash" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
            {t('rash_workspace_open')}
          </Link>
        </div>
      </header>

      {/* Primary Section Tabs */}
      <nav className="st-panel-tabs" role="tablist" aria-label={t('rash_admin_title')}>
        {(['readiness', 'calibration', 'certificates', 'outbox', 'imports'] as AdminTab[]).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`st-chip${tab === key ? ' is-active' : ''}`}
            onClick={() => setTab(key)}
          >
            {t(`rash_admin_tab_${key}`, key)}
          </button>
        ))}
      </nav>

      {/* Non-English Subject Filter Bar (Uzbek, Chemistry, Biology, Law only) */}
      {(tab === 'readiness' || tab === 'calibration') && (
        <nav className="st-chip-row" aria-label={t('subject')}>
          {(['all', ...RASH_CALIBRATION_SUBJECTS] as const).map((subj) => (
            <button
              key={subj}
              type="button"
              className={`st-chip${subjectFilter === subj ? ' is-active' : ''}`}
              onClick={() => setSubjectFilter(subj)}
            >
              {subj === 'all' ? t('all') : t(`subject_${subj}`, subj)}
            </button>
          ))}
        </nav>
      )}

      {err && <Alert tone="danger" onClose={() => setErr(null)}>{err}</Alert>}
      {notice && <Alert tone="success" onClose={() => setNotice(null)}>{notice}</Alert>}

      {!readiness && !err && <p className="muted" role="status">{t('loading')}</p>}

      {readiness && tab === 'readiness' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="st-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <div>
                <h2 style={{ margin: 0 }}>{t('rash_eng_readiness')}</h2>
                <p className="muted small" style={{ margin: '4px 0 0' }}>{t('rash_eng_vs_content_note')}</p>
              </div>
              <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleReconcileAnalytics()}>
                <RefreshCw size={14} aria-hidden />
                <span>{t('rash_reconcile_analytics')}</span>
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
                      borderRadius: 12,
                      border: '1px solid var(--st-border-subtle)',
                      background: 'var(--st-bg-elevated)',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                    }}
                  >
                    <span className="small">{k.replace(/_/g, ' ')}</span>
                    <span className={`st-pill ${v ? 'st-pill--emerald' : 'st-pill--amber'}`}>{String(v)}</span>
                  </div>
                ))}
            </div>
          </section>

          <section className="st-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              <h2 style={{ margin: 0 }}>{t('rash_content_readiness')}</h2>
            </div>

            <div className="st-impact-grid" style={{ marginBottom: 16 }}>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_active_packages')}</span>
                <span className="st-impact-tile__value">{readiness.content_readiness.total_active_packages}</span>
              </div>
              <div className="st-impact-tile is-indigo">
                <span className="st-impact-tile__label">{t('rash_released_packages')}</span>
                <span className="st-impact-tile__value">{readiness.content_readiness.released_packages}</span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_calibrated_packages')}</span>
                <span className="st-impact-tile__value">{readiness.content_readiness.packages_with_approved_calibration}</span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_rubric_approved')}</span>
                <span className="st-impact-tile__value">{readiness.content_readiness.packages_with_approved_rubric}</span>
              </div>
              <div className="st-impact-tile is-amber">
                <span className="st-impact-tile__label">{t('rash_mock_cert_flag')}</span>
                <span className="st-impact-tile__value" style={{ fontSize: '0.95rem' }}>
                  {readiness.content_readiness.mock_certificates_enabled ? 'ON' : 'OFF'}
                </span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_tg_groups')}</span>
                <span className="st-impact-tile__value">{readiness.telegram_readiness.connected_groups}</span>
              </div>
            </div>

            <div className="pu-form" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 14 }}>
              <label>
                <span>{t('rash_register_test_id')}</span>
                <input type="number" min={1} value={regTestId} onChange={(e) => setRegTestId(e.target.value)} placeholder="ID" style={{ width: 110 }} />
              </label>
              <label>
                <span>{t('rash_mode')}</span>
                <select value={regMode} onChange={(e) => setRegMode(e.target.value as 'full' | 'practice')}>
                  <option value="practice">{t('rash_mode_practice')}</option>
                  <option value="full">{t('rash_mode_full')}</option>
                </select>
              </label>
              <label>
                <span>{t('rash_profile_key')}</span>
                <input type="text" value={regProfileKey} onChange={(e) => setRegProfileKey(e.target.value)} placeholder="chem_rash_practice" />
              </label>
              <label className="rc-check">
                <input type="checkbox" checked={regReviewed} onChange={(e) => setRegReviewed(e.target.checked)} />
                <span>{t('rash2_studio_confirm_review')}</span>
              </label>
              <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy || !regTestId.trim()} onClick={() => void handleRegisterPackage()}>
                {t('rash_register_package')}
              </button>
            </div>

            <div className="table-wrap">
              <table className="pt-table">
                <thead>
                  <tr>
                    <th>{t('title')}</th>
                    <th>{t('rash_mode')}</th>
                    <th>{t('rash_revision')}</th>
                    <th>{t('rash_validation')}</th>
                    <th>{t('rash_calibration')}</th>
                    <th>{t('rash_rubric')}</th>
                    <th className="pt-c-actions">{t('actions')}</th>
                  </tr>
                </thead>
                <tbody>
                  {visiblePackages.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="muted">{t('rash_no_packages')}</td>
                    </tr>
                  ) : (
                    visiblePackages.map((p) => (
                      <tr key={p.package_id}>
                        <td>
                          <strong>{p.title}</strong>
                          <div className="pt-meta">
                            <span>{p.identifier}</span>
                            <span>{t(`subject_${p.subject || 'uzbek'}`, p.subject || 'uzbek')}</span>
                            {p.profile_key && <span>{p.profile_key}</span>}
                          </div>
                        </td>
                        <td><span className="st-pill">{p.mode}</span></td>
                        <td className="st-font-mono">{p.revision}</td>
                        <td>
                          <span className={`st-pill ${p.content_validation_passed ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                            {p.content_validation_passed ? 'OK' : `${p.unresolved_issues_count} ${t('rash_issues')}`}
                          </span>
                        </td>
                        <td>
                          <span className={`st-pill ${p.calibration_status === 'approved' ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                            {p.approved_calibration_version || p.calibration_status}
                          </span>
                        </td>
                        <td><span className="st-pill">{p.rubric_status}</span></td>
                        <td className="pt-c-actions">
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => {
                              setSelectedPkgId(p.package_id);
                              setTab('calibration');
                            }}
                          >
                            {t('rash_manage_cal')}
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="st-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <h3 style={{ margin: 0 }}>{t('rash_tg_outbox_status')}</h3>
                <p className="muted small" style={{ margin: '4px 0 0' }}>
                  {Object.keys(readiness.telegram_readiness.rash_outbox_by_status).length === 0
                    ? t('rash_tg_no_messages')
                    : Object.entries(readiness.telegram_readiness.rash_outbox_by_status)
                        .map(([s, n]) => `${s}: ${n}`)
                        .join(' · ')}
                </p>
              </div>
              <button type="button" className="btn sm secondary" onClick={() => setTab('outbox')}>
                {t('rash_open_outbox')}
              </button>
            </div>
          </section>
        </div>
      )}

      {readiness && tab === 'calibration' && (
        <div style={{ display: 'grid', gap: 16 }}>
          {/* Package Selector & Cohort Readiness Card */}
          <section className="st-card">
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between' }}>
              <label className="pu-form" style={{ minWidth: 260, flex: '1 1 280px' }}>
                <span>{t('rash_select_package')}</span>
                <select
                  value={selectedPkgId ?? ''}
                  onChange={(e) => setSelectedPkgId(Number(e.target.value) || null)}
                >
                  {visiblePackages.length === 0 && <option value="">{t('rash_no_packages')}</option>}
                  {visiblePackages.map((p) => (
                    <option key={p.package_id} value={p.package_id}>
                      {p.title} ({p.identifier} · {t(`subject_${p.subject || 'uzbek'}`, p.subject || 'uzbek')} · {p.revision})
                    </option>
                  ))}
                </select>
              </label>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn sm secondary" disabled={busy || !selectedPkgId} onClick={() => void handleExportCohort()}>
                  {t('rash_export_cohort')}
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                  disabled={busy || !selectedPkgId || calibrations?.scoring_policy?.model_type === 'rasch_pcm_1pl'}
                  onClick={() => void handleEstimateJmle()}
                >
                  {t('rash_estimate_jmle_btn')}
                </button>
              </div>
            </div>

            {calibrations && cohortAssessment && (
              <div style={{ marginTop: 14, display: 'grid', gap: 12 }}>
                <div className="st-impact-grid">
                  <div className={`st-impact-tile ${cohortAssessment.tier === 'ready' ? '' : cohortAssessment.tier === 'moderate' ? 'is-indigo' : 'is-amber'}`}>
                    <span className="st-impact-tile__label">{t('rash_eligible_learners')}</span>
                    <span className="st-impact-tile__value">{calibrations.eligible_learners_count}</span>
                  </div>
                  <div className="st-impact-tile">
                    <span className="st-impact-tile__label">{t('panel_cal_cohort_readiness')}</span>
                    <span className="st-impact-tile__value" style={{ fontSize: '0.95rem' }}>
                      {t(`panel_cal_tier_${cohortAssessment.tier}`)}
                    </span>
                  </div>
                  <div className="st-impact-tile">
                    <span className="st-impact-tile__label">{t('rash_readiness_state')}</span>
                    <span className="st-impact-tile__value" style={{ fontSize: '0.95rem' }}>{calibrations.readiness_status}</span>
                  </div>
                  <div className="st-impact-tile">
                    <span className="st-impact-tile__label">{t('rash_rubric')}</span>
                    <span className="st-impact-tile__value" style={{ fontSize: '0.9rem' }}>
                      {calibrations.rubric_approved ? 'Approved' : 'Pending'}
                    </span>
                  </div>
                </div>

                {Object.keys(exclusionStats).length > 0 && (
                  <div className="st-protection-row">
                    {Object.entries(exclusionStats).map(([statKey, statVal]) => (
                      <span key={statKey} className="st-pill">
                        {statKey.replace(/_/g, ' ')}: <strong className="st-font-mono">{String(statVal)}</strong>
                      </span>
                    ))}
                  </div>
                )}

                {calibrations.scoring_policy && (
                  <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
                    <label className="pu-form" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                      <span>{t('rash_scoring_model')}</span>
                      <select
                        value={calibrations.scoring_policy.model_type}
                        disabled={busy || calibrations.is_released}
                        onChange={(event) => void changeCalibrationModel(event.target.value as RaschModel)}
                      >
                        <option value="rasch_1pl">1PL (Dichotomous JMLE)</option>
                        <option value="rasch_pcm_1pl">PCM (Partial Credit)</option>
                      </select>
                    </label>
                    {calibrations.scoring_policy.model_type === 'rasch_pcm_1pl' && (
                      <span className="st-pill st-pill--indigo">{t('panel_cal_pcm_import_note')}</span>
                    )}
                  </div>
                )}

                <Alert tone="info">{t('rash_internal_scale_disclaimer')}</Alert>

                {!calibrations.rubric_approved && (
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    <input
                      value={rubricRef}
                      onChange={(e) => setRubricRef(e.target.value)}
                      placeholder={t('rash_rubric_ref_placeholder')}
                      style={{ flex: 1, minWidth: 240 }}
                    />
                    <button type="button" className="btn sm secondary" disabled={busy || rubricRef.trim().length < 12} onClick={() => void handleApproveRubric()}>
                      {t('rash_approve_rubric_btn')}
                    </button>
                  </div>
                )}
              </div>
            )}
          </section>

          {calibrations && (
            <>
              {/* Calibration Versions & Snapshot Governance */}
              <section className="st-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
                  <div>
                    <h2 style={{ margin: 0 }}>{t('rash_cal_revisions')}</h2>
                    <p className="muted small" style={{ margin: '4px 0 0' }}>{t('panel_cal_snapshot_immutable_hint')}</p>
                  </div>
                  <button
                    type="button"
                    className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                    disabled={busy || !selectedPkgId}
                    onClick={() => openImpactRecalcModal(calibrations.active_calibration_id)}
                  >
                    {t('panel_cal_recalc_with_preview')}
                  </button>
                </div>

                <div className="pu-form" style={{ marginBottom: 12 }}>
                  <label htmlFor="rash-audit-reason">
                    <span>
                      {t('rash_audit_reason')}{' '}
                      <span className="muted small">({auditReason.trim().length}/12+)</span>
                    </span>
                    <input
                      id="rash-audit-reason"
                      value={auditReason}
                      onChange={(e) => setAuditReason(e.target.value)}
                      placeholder={t('panel_cal_reason_placeholder')}
                    />
                  </label>
                </div>

                <div className="table-wrap">
                  <table className="pt-table">
                    <thead>
                      <tr>
                        <th>{t('rash_revision')}</th>
                        <th>{t('rash_cal_params')}</th>
                        <th>{t('rash_cal_type')}</th>
                        <th>{t('rash_cal_status')}</th>
                        <th className="pt-c-actions">{t('actions')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {calibrations.calibrations.length === 0 ? (
                        <tr>
                          <td colSpan={5} className="muted">{t('rash_no_calibrations')}</td>
                        </tr>
                      ) : (
                        calibrations.calibrations.map((c) => {
                          const calStatus = c.status || (c.is_approved ? 'approved' : 'draft');
                          const isSelectedDiag = inspectedCal?.id === c.id;
                          return (
                            <tr key={c.id} className={isSelectedDiag ? 'is-selected' : undefined}>
                              <td>
                                <strong>{c.version}</strong>
                                <div className="muted small">{c.reference}</div>
                                <div className="st-protection-row">
                                  <span className="st-pill st-pill--amber">{t('panel_cal_non_official_pill')}</span>
                                  {c.is_approved && (
                                    <span className="st-pill st-pill--emerald">
                                      <Lock size={11} aria-hidden />
                                      {t('panel_prot_approved_cal')}
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td className="st-font-mono">
                                {c.mean} / {c.standard_deviation} (n={c.eligible_count})
                                {typeof c.result_revisions_count === 'number' && (
                                  <div className="muted small">revisions: {c.result_revisions_count}</div>
                                )}
                              </td>
                              <td>
                                {c.synthetic ? (
                                  <span className="st-pill st-pill--danger">Synthetic Fixture</span>
                                ) : (
                                  <span className="st-pill st-pill--indigo">GRANDEC Mock</span>
                                )}
                                {c.model_type && <div className="muted small">{c.model_type}{c.subject ? ` · ${c.subject}` : ''}</div>}
                                {c.warnings_count > 0 && (
                                  <span className="st-pill st-pill--amber">{c.warnings_count} {t('rash_issues')}</span>
                                )}
                              </td>
                              <td>
                                <span className={`st-pill ${c.is_approved ? 'st-pill--emerald' : calStatus === 'rejected' ? 'st-pill--danger' : 'st-pill--amber'}`}>
                                  {calStatus}
                                </span>
                                {c.is_approved && c.approved_by && <div className="muted small">{c.approved_by}</div>}
                              </td>
                              <td className="pt-c-actions">
                                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                                  <button
                                    type="button"
                                    className="btn sm secondary"
                                    onClick={() => {
                                      setInspectedCalId(c.id);
                                      void handleOpenHistoryDetail(c.id);
                                    }}
                                  >
                                    <Eye size={13} aria-hidden />
                                    <span>{t('panel_cal_inspect_history')}</span>
                                  </button>
                                  <button
                                    type="button"
                                    className="btn sm secondary"
                                    disabled={busy}
                                    onClick={() => openImpactRecalcModal(c.id)}
                                  >
                                    {t('rash_impact_preview')}
                                  </button>
                                  {!c.is_approved && calStatus !== 'rejected' && calStatus !== 'superseded' && (
                                    <>
                                      <button
                                        type="button"
                                        className="btn sm primary"
                                        disabled={busy || auditReason.trim().length < 12}
                                        onClick={() => void handleCalibrationDecision(c.id, 'approve')}
                                      >
                                        {t('rash_approve')}
                                      </button>
                                      <button
                                        type="button"
                                        className="btn sm danger"
                                        disabled={busy || auditReason.trim().length < 12}
                                        onClick={() => void handleCalibrationDecision(c.id, 'reject')}
                                      >
                                        {t('rash_reject')}
                                      </button>
                                    </>
                                  )}
                                  {c.is_approved && (
                                    <button
                                      type="button"
                                      className="btn sm secondary"
                                      disabled={busy || auditReason.trim().length < 12}
                                      onClick={() => void handleCalibrationDecision(c.id, 'supersede')}
                                    >
                                      {t('rash_supersede')}
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              {/* Item Difficulty & Infit / Outfit / SE Diagnostics Table */}
              {inspectedCal && (
                <section className="st-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
                    <div>
                      <h3 style={{ margin: 0 }}>
                        {t('panel_cal_diagnostics_title')}: <span className="st-font-mono">{inspectedCal.version}</span>
                      </h3>
                      <p className="muted small" style={{ margin: '4px 0 0' }}>
                        {t('panel_cal_diagnostics_sub')}
                      </p>
                    </div>
                    <div className="st-protection-row">
                      <span className="st-pill">{diagnosticRows.length} items</span>
                      <span className="st-pill st-pill--amber">
                        {diagnosticRows.filter((r) => r.flag !== 'ok').length} flagged
                      </span>
                    </div>
                  </div>

                  {diagnosticRows.length === 0 ? (
                    <p className="muted small">{t('panel_cal_no_item_diagnostics')}</p>
                  ) : (
                    <div className="st-diag-scroll">
                      <table className="st-diag-table">
                        <thead>
                          <tr>
                            <th>{t('panel_cal_col_item')}</th>
                            <th>{t('panel_cal_col_difficulty')}</th>
                            <th>n</th>
                            <th>{t('panel_cal_col_accuracy')}</th>
                            <th>Infit</th>
                            <th>Outfit</th>
                            <th>SE</th>
                            <th>{t('status_header')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {diagnosticRows.map((row) => (
                            <tr key={row.label} className={`is-flag-${row.flag}`}>
                              <td className="st-font-mono"><strong>{row.label}</strong></td>
                              <td className="st-font-mono">{row.difficulty}</td>
                              <td>{row.observed}</td>
                              <td>{Math.round(row.accuracy * 100)}%</td>
                              <td className="st-font-mono">{row.infit.toFixed(2)}</td>
                              <td className="st-font-mono">{row.outfit.toFixed(2)}</td>
                              <td className="st-font-mono">{row.se.toFixed(3)}</td>
                              <td>
                                <span
                                  className={`st-pill ${
                                    row.flag === 'ok'
                                      ? 'st-pill--emerald'
                                      : row.flag === 'no_variance'
                                        ? 'st-pill--danger'
                                        : 'st-pill--amber'
                                  }`}
                                >
                                  {row.flag}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )}

              {/* External Calibration JSON Import */}
              <section className="st-card">
                <h3 style={{ marginTop: 0 }}>{t('rash_cal_import_title')}</h3>
                <div style={{ marginBottom: 10 }}>
                  <label className="small">
                    {t('rash_cal_upload_json')}:{' '}
                    <input
                      type="file"
                      accept=".json"
                      onChange={(e) => void handleCalibrationFileUpload(e.target.files?.[0] ?? null)}
                    />
                  </label>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
                  <label className="pu-form">
                    <span>{t('rash_revision')}</span>
                    <input value={calVersion} onChange={(e) => setCalVersion(e.target.value)} />
                  </label>
                  <label className="pu-form">
                    <span>{t('rash_reference')}</span>
                    <input value={calReference} onChange={(e) => setCalReference(e.target.value)} />
                  </label>
                  <label className="pu-form">
                    <span>Mean (θ)</span>
                    <input value={calMean} onChange={(e) => setCalMean(e.target.value)} />
                  </label>
                  <label className="pu-form">
                    <span>SD (θ)</span>
                    <input value={calSd} onChange={(e) => setCalSd(e.target.value)} />
                  </label>
                  <label className="pu-form">
                    <span>Manifest SHA-256</span>
                    <input
                      value={calManifestSha}
                      onChange={(e) => setCalManifestSha(e.target.value)}
                      placeholder={t('rash_cal_manifest_hint')}
                    />
                  </label>
                </div>
                <label className="rc-check" style={{ marginTop: 10 }}>
                  <input type="checkbox" checked={calSynthetic} onChange={(e) => setCalSynthetic(e.target.checked)} />
                  <span className="small">{t('rash_synthetic_flag')}</span>
                </label>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10, marginTop: 10 }}>
                  <div className="pu-form">
                    <label htmlFor="rash-cal-items">{t('rash_item_difficulties_json')}</label>
                    <textarea
                      id="rash-cal-items"
                      rows={5}
                      value={calDifficultiesJson}
                      onChange={(e) => setCalDifficultiesJson(e.target.value)}
                      placeholder='{"1": -0.5, "40a": 0.4, "40b": 0.8}'
                    />
                  </div>
                  <div className="pu-form">
                    <label htmlFor="rash-cal-obs">{t('rash_cal_observations_json')}</label>
                    <textarea
                      id="rash-cal-obs"
                      rows={5}
                      value={calObservationsJson}
                      onChange={(e) => setCalObservationsJson(e.target.value)}
                      placeholder='[{"alias": "...64 hex...", "items": {"1": true}}]'
                    />
                  </div>
                </div>
                <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" style={{ marginTop: 12 }} disabled={busy} onClick={() => void handleImportCalibration()}>
                  {t('rash_import_cal_btn')}
                </button>
              </section>
            </>
          )}
        </div>
      )}

      {readiness && tab === 'certificates' && (
        <section className="st-card">
          <h2 style={{ marginTop: 0 }}>{t('rash_cert_governance')}</h2>
          <p className="muted small" style={{ marginBottom: 12 }}>
            {t('rash_mock_cert_flag')}: <strong>{certsEnabled ? 'ENABLED' : 'DISABLED (safe default)'}</strong> ·{' '}
            {t('rash_cert_disclaimer')}
          </p>
          <div className="pu-form" style={{ marginBottom: 12 }}>
            <label htmlFor="rash-revoke-reason">
              <span>{t('rash_revoke_reason')}</span>
              <input
                id="rash-revoke-reason"
                value={revokeReason}
                onChange={(e) => setRevokeReason(e.target.value)}
                placeholder={t('panel_reason_placeholder')}
              />
            </label>
          </div>
          <div className="table-wrap">
            <table className="pt-table">
              <thead>
                <tr>
                  <th>{t('rash_cert_number')}</th>
                  <th>{t('student')}</th>
                  <th>{t('tests')}</th>
                  <th>{t('score')}</th>
                  <th>{t('status')}</th>
                  <th className="pt-c-actions">{t('actions')}</th>
                </tr>
              </thead>
              <tbody>
                {certs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="muted">{t('rash_no_certs')}</td>
                  </tr>
                ) : (
                  certs.map((c) => (
                    <tr key={c.id}>
                      <td><Link to={c.verify_url}>{c.certificate_number}</Link></td>
                      <td>{c.student_name}</td>
                      <td>{c.test_title}</td>
                      <td>{c.score ?? '—'} · <strong>{c.level || '—'}</strong></td>
                      <td><span className={`st-pill ${c.status === 'revoked' ? 'st-pill--danger' : 'st-pill--emerald'}`}>{c.status}</span></td>
                      <td className="pt-c-actions">
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                          {c.is_current && (
                            <button type="button" className="btn sm danger" disabled={busy || revokeReason.trim().length < 12} onClick={() => void handleRevokeCert(c.certificate_number)}>
                              {t('rash_revoke')}
                            </button>
                          )}
                          {c.status === 'revoked' && (
                            <button type="button" className="btn sm primary" disabled={busy || revokeReason.trim().length < 12} onClick={() => void handleReinstateCert(c.certificate_number)}>
                              {t('rash_reinstate')}
                            </button>
                          )}
                          <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRegenerateCert(c.result_id)}>
                            {t('rash_regenerate')}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {readiness && tab === 'outbox' && (() => {
        const sentCount = outboxCounts.sent ?? 0;
        const pendingCount = outboxCounts.pending ?? 0;
        const deadCount = outboxCounts.dead ?? 0;
        const suppressedCount = outboxCounts.suppressed ?? 0;
        const retryableFailed = deadCount + suppressedCount;
        return (
          <section className="st-card" style={{ display: 'grid', gap: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <div>
                <h2 style={{ margin: 0 }}>{t('rash_outbox_title')}</h2>
                <p className="muted small" style={{ margin: '4px 0 0' }}>
                  <span className={`st-pill ${outboxEnabled ? 'st-pill--emerald' : 'st-pill--amber'}`} style={{ marginRight: 8 }}>
                    Outbox: {outboxEnabled ? 'ON' : 'OFF'}
                  </span>
                  <span>{t('rash_outbox_diag_subtitle')}</span>
                </p>
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <select value={outboxScope} onChange={(e) => setOutboxScope(e.target.value as 'rash' | 'all')}>
                  <option value="all">{t('all')}</option>
                  <option value="rash">RASH</option>
                </select>
                <select value={outboxStatusFilter} onChange={(e) => setOutboxStatusFilter(e.target.value)}>
                  <option value="">{t('all')}</option>
                  <option value="pending">pending</option>
                  <option value="sent">sent</option>
                  <option value="suppressed">suppressed</option>
                  <option value="dead">dead</option>
                </select>
                <select value={outboxEventFilter} onChange={(e) => setOutboxEventFilter(e.target.value)}>
                  <option value="">{t('rash_outbox_all_events')}</option>
                  {Object.keys(outboxEventCounts).map((ev) => (
                    <option key={ev} value={ev}>{ev} ({outboxEventCounts[ev]})</option>
                  ))}
                </select>
                <button type="button" className="btn sm secondary" onClick={() => setOutboxNonce((n) => n + 1)}>
                  <RefreshCw size={13} aria-hidden />
                  <span>{t('refresh')}</span>
                </button>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                  disabled={busy || retryableFailed === 0}
                  onClick={() => void handleRetryFailedOutbox()}
                >
                  {t('rash_outbox_retry_failed')} ({retryableFailed})
                </button>
              </div>
            </div>

            {/* Outbox Diagnostic Metric Cards */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10 }}>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_outbox_sent')}</span>
                <span className="st-impact-tile__value" style={{ color: 'var(--st-emerald)' }}>{sentCount}</span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_outbox_pending')}</span>
                <span className="st-impact-tile__value" style={{ color: 'var(--st-indigo)' }}>{pendingCount}</span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_outbox_failed')}</span>
                <span className="st-impact-tile__value" style={{ color: 'var(--st-danger)' }}>{deadCount}</span>
              </div>
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('rash_outbox_suppressed')}</span>
                <span className="st-impact-tile__value" style={{ color: 'var(--st-streak)' }}>{suppressedCount}</span>
              </div>
            </div>

            <div className="table-wrap">
              <table className="pt-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>{t('rash_outbox_event')}</th>
                    <th>{t('rash_outbox_recipient')}</th>
                    <th>{t('status')}</th>
                    <th>{t('attempts')}</th>
                    <th>{t('rash_outbox_error')}</th>
                    <th className="pt-c-actions">{t('actions')}</th>
                  </tr>
                </thead>
                <tbody>
                  {outboxRows.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="muted">{t('rash_tg_no_messages')}</td>
                    </tr>
                  ) : (
                    outboxRows.map((m) => (
                      <tr key={m.id}>
                        <td>#{m.id}</td>
                        <td><code>{m.event}</code></td>
                        <td>{m.recipient_email || `#${m.recipient_id}`}</td>
                        <td>
                          <span className={`st-pill ${m.status === 'sent' ? 'st-pill--emerald' : m.status === 'dead' ? 'st-pill--danger' : m.status === 'suppressed' ? 'st-pill--amber' : 'st-pill--indigo'}`}>
                            {m.status}
                          </span>
                        </td>
                        <td className="st-font-mono">{m.attempts}/{m.max_attempts}</td>
                        <td className="small muted">{m.last_error || '—'}</td>
                        <td className="pt-c-actions">
                          {m.can_retry && (
                            <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRetryOutbox(m.id)}>
                              {t('rash_retry_send')}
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
        );
      })()}

      {readiness && tab === 'imports' && (
        <section className="st-card">
          <h2 style={{ marginTop: 0 }}>{t('rash_import_audit')}</h2>
          <div className="table-wrap">
            <table className="pt-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>{t('rash_source_file')}</th>
                  <th>{t('rash_format')}</th>
                  <th>{t('rash_mode')}</th>
                  <th>{t('status')}</th>
                  <th>{t('rash_issues')}</th>
                  <th className="pt-c-actions">{t('actions')}</th>
                </tr>
              </thead>
              <tbody>
                {readiness.import_history.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="muted">{t('rash_no_imports')}</td>
                  </tr>
                ) : (
                  readiness.import_history.map((rec) => (
                    <tr key={rec.id}>
                      <td>#{rec.id}</td>
                      <td>{rec.filename}</td>
                      <td>{rec.source_format}</td>
                      <td>{rec.mode}</td>
                      <td><span className="st-pill">{rec.status}</span></td>
                      <td>{rec.issues_count}</td>
                      <td className="pt-c-actions">
                        {rec.status === 'imported' && (
                          <button type="button" className="btn sm danger" disabled={busy} onClick={() => void handleRollbackImport(rec.id)}>
                            {t('rash_rollback')}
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

      {/* Mandatory Calibration Impact Preview Modal */}
      <Modal
        open={impactModalOpen}
        onClose={() => { if (!busy) setImpactModalOpen(false); }}
        title={t('rash_impact_summary')}
        subtitle={calibrations ? `${calibrations.identifier} · ${calibrations.revision}` : undefined}
        maxWidth={680}
        footer={
          <>
            <button type="button" className="btn secondary" onClick={() => setImpactModalOpen(false)} disabled={busy}>
              {t('pt_cancel')}
            </button>
            <button
              type="button"
              className="btn secondary"
              disabled={busy || impactLoading || !selectedPkgId}
              onClick={() => selectedPkgId && void loadImpactPreviewForRecalc(selectedPkgId, impactCalId)}
            >
              <RefreshCw size={14} aria-hidden />
              <span>{t('panel_refresh_preview')}</span>
            </button>
            <button
              type="button"
              className="btn primary"
              disabled={busy || impactLoading || !impactPreview || impactReason.trim().length < 12}
              onClick={() => void handleApplyRecalculation()}
            >
              {busy ? t('pt_processing') : t('rash_recalc_apply')}
            </button>
          </>
        }
      >
        <div className="st-protection-row" style={{ marginBottom: 10 }}>
          <span className="st-pill st-pill--amber">
            <ShieldAlert size={12} aria-hidden />
            {t('panel_cal_mock_only_badge')}
          </span>
        </div>

        {impactError && (
          <div style={{ marginBottom: 12 }}>
            <Alert tone="danger" onClose={() => setImpactError(null)}>{impactError}</Alert>
          </div>
        )}

        {impactLoading && <p role="status" className="muted">{t('loading')}</p>}

        {impactPreview && (
          <>
            <div className="st-impact-grid">
              <div className="st-impact-tile">
                <span className="st-impact-tile__label">{t('panel_cal_eligible_results')}</span>
                <span className="st-impact-tile__value">{impactPreview.eligible_results}</span>
              </div>
              <div className="st-impact-tile is-indigo">
                <span className="st-impact-tile__label">{t('panel_cal_changed_results')}</span>
                <span className="st-impact-tile__value">{impactPreview.changed_count}</span>
              </div>
              <div className="st-impact-tile is-amber">
                <span className="st-impact-tile__label">{t('panel_cal_pending_essays')}</span>
                <span className="st-impact-tile__value">{impactPreview.pending_essay_count}</span>
              </div>
              <div className={`st-impact-tile ${impactPreview.invalid_scale_count > 0 ? 'is-danger' : ''}`}>
                <span className="st-impact-tile__label">{t('panel_cal_invalid_scales')}</span>
                <span className="st-impact-tile__value">{impactPreview.invalid_scale_count}</span>
              </div>
            </div>

            {impactPreview.impact_digest && (
              <div className="st-phrase-box" style={{ marginBottom: 10 }}>
                <span className="small muted">Impact Digest (official_national_equivalence=false):</span>
                <code className="st-phrase-pill">{impactPreview.impact_digest.slice(0, 24)}…</code>
              </div>
            )}

            <dl className="pt-preview">
              <dt>{t('rash_revision')}</dt><dd className="st-font-mono">{impactPreview.version}</dd>
              <dt>{t('panel_cal_before_dist')}</dt><dd className="st-font-mono">{JSON.stringify(impactPreview.before_band_distribution)}</dd>
              <dt>{t('panel_cal_after_dist')}</dt><dd className="st-font-mono">{JSON.stringify(impactPreview.after_band_distribution)}</dd>
            </dl>

            {impactPreview.samples && impactPreview.samples.length > 0 && (
              <div className="st-diag-scroll" style={{ marginBottom: 12 }}>
                <table className="st-diag-table">
                  <thead>
                    <tr>
                      <th>Result</th>
                      <th>Before</th>
                      <th>After</th>
                    </tr>
                  </thead>
                  <tbody>
                    {impactPreview.samples.slice(0, 12).map((s) => (
                      <tr key={s.result_id}>
                        <td className="st-font-mono">#{s.result_id}</td>
                        <td>{s.before_score ?? '—'} ({s.before_level || '—'})</td>
                        <td><strong>{s.after_score ?? '—'} ({s.after_level || '—'})</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="pu-form">
              <label htmlFor="rash-impact-reason">
                <span>
                  {t('rash_audit_reason')}{' '}
                  <span className="muted small">({impactReason.trim().length}/12+)</span>
                </span>
                <textarea
                  id="rash-impact-reason"
                  rows={2}
                  minLength={12}
                  maxLength={500}
                  value={impactReason}
                  onChange={(e) => setImpactReason(e.target.value)}
                  placeholder={t('panel_cal_reason_placeholder')}
                />
              </label>
            </div>
          </>
        )}
      </Modal>

      {/* Historical Calibration Snapshot Detail & Diagnostics Modal */}
      <Modal
        open={historyLoading || Boolean(historyDetail)}
        onClose={() => { setHistoryDetail(null); setHistoryLoading(false); }}
        title={historyDetail ? `${t('panel_cal_history_title')}: ${historyDetail.version}` : t('panel_cal_history_title')}
        subtitle={historyDetail ? `${historyDetail.package_identifier || ''} · ${historyDetail.reference}` : undefined}
        maxWidth={740}
        footer={
          <button type="button" className="btn secondary" onClick={() => { setHistoryDetail(null); setHistoryLoading(false); }}>
            {t('close')}
          </button>
        }
      >
        {historyLoading && <p role="status" className="muted">{t('loading')}</p>}
        {historyDetail && (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="st-protection-row">
              <span className={`st-pill ${historyDetail.is_approved ? 'st-pill--emerald' : 'st-pill--amber'}`}>
                {historyDetail.is_approved && <Lock size={11} aria-hidden />}
                {historyDetail.status || (historyDetail.is_approved ? 'approved' : 'draft')}
              </span>
              <span className="st-pill st-pill--amber">
                official_national_equivalence: {String(historyDetail.official_national_equivalence)}
              </span>
              {historyDetail.model_type && <span className="st-pill st-pill--indigo">{historyDetail.model_type}</span>}
            </div>

            <dl className="pt-preview" style={{ marginBottom: 0 }}>
              <dt>{t('rash_cal_params')}</dt>
              <dd className="st-font-mono">{historyDetail.mean} / {historyDetail.standard_deviation} (n={historyDetail.eligible_count})</dd>
              <dt>Dataset Digest</dt>
              <dd className="st-font-mono">{historyDetail.dataset_digest.slice(0, 20)}…</dd>
              {historyDetail.approved_by && (
                <>
                  <dt>{t('rash_approve')}</dt>
                  <dd>{historyDetail.approved_by}</dd>
                </>
              )}
              {historyDetail.rejection_reason && (
                <>
                  <dt>{t('rash_reject')}</dt>
                  <dd>{historyDetail.rejection_reason}</dd>
                </>
              )}
            </dl>

            {historyDiagnosticRows.length > 0 && (
              <div className="st-diag-scroll">
                <table className="st-diag-table">
                  <thead>
                    <tr>
                      <th>{t('panel_cal_col_item')}</th>
                      <th>{t('panel_cal_col_difficulty')}</th>
                      <th>n</th>
                      <th>{t('panel_cal_col_accuracy')}</th>
                      <th>Infit</th>
                      <th>Outfit</th>
                      <th>SE</th>
                      <th>{t('status_header')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {historyDiagnosticRows.map((row) => (
                      <tr key={row.label} className={`is-flag-${row.flag}`}>
                        <td className="st-font-mono"><strong>{row.label}</strong></td>
                        <td className="st-font-mono">{row.difficulty}</td>
                        <td>{row.observed}</td>
                        <td>{Math.round(row.accuracy * 100)}%</td>
                        <td className="st-font-mono">{row.infit.toFixed(2)}</td>
                        <td className="st-font-mono">{row.outfit.toFixed(2)}</td>
                        <td className="st-font-mono">{row.se.toFixed(3)}</td>
                        <td><span className="st-pill">{row.flag}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div>
              <h4 style={{ margin: '0 0 6px' }}>{t('next10_audit_entries')}</h4>
              {!historyDetail.audit_events || historyDetail.audit_events.length === 0 ? (
                <p className="muted small">{t('next10_no_audit')}</p>
              ) : (
                <ul className="pu-history">
                  {historyDetail.audit_events.map((ev) => (
                    <li key={ev.id}>
                      <strong>{ev.action}</strong>
                      <small>{ev.reason}{ev.created_at ? ` · ${new Date(ev.created_at).toLocaleString()}` : ''}</small>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
