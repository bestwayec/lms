import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type QuestionBankItem,
  type RashImportRecord,
  type RashManifest,
  type RashMode,
  type RashQuestionRow,
  type RashRevisionRow,
  type RashValidationReport,
  type ValidationInspectorReport,
} from '../lib/rash';
import { TOPICS_BY_SUBJECT } from '../lib/studio';

const DRAFT_KEY_PREFIX = 'grandec_rash_builder_draft_v1:';
const UZBEK_TOPICS = TOPICS_BY_SUBJECT.uzbek;

export default function RashBuilderPage() {
  const { t } = useLang();
  const navigate = useNavigate();
  const { testId: rawTestId } = useParams();
  const [testId, setTestId] = useState<number | undefined>(rawTestId ? Number(rawTestId) : undefined);
  const [tab, setTab] = useState<'builder' | 'import' | 'revisions'>('builder');
  const [manifest, setManifest] = useState<RashManifest | null>(null);
  const [validation, setValidation] = useState<RashValidationReport | null>(null);
  const [inspector, setInspector] = useState<ValidationInspectorReport | null>(null);
  const [showPreviewModal, setShowPreviewModal] = useState(false);
  const [showBankDrawer, setShowBankDrawer] = useState(false);
  const [bankQuery, setBankQuery] = useState('');
  const [bankTopic, setBankTopic] = useState('');
  const [bankItems, setBankItems] = useState<QuestionBankItem[]>([]);
  const [dragQNum, setDragQNum] = useState<number | null>(null);
  const [selectedQ, setSelectedQ] = useState<number>(1);
  const [highlightedQ, setHighlightedQ] = useState<number | null>(null);
  const activeQuestionRef = useRef<HTMLDivElement | null>(null);
  const [revisions, setRevisions] = useState<RashRevisionRow[]>([]);
  const [imports, setImports] = useState<RashImportRecord[]>([]);
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const storageKey = `${DRAFT_KEY_PREFIX}${testId ?? 'new'}`;
  const [autosaveAt, setAutosaveAt] = useState<string | null>(null);
  const [recoverableDraft, setRecoverableDraft] = useState<RashManifest | null>(() => {
    try {
      const savedLocal = localStorage.getItem(storageKey);
      if (savedLocal) {
        const parsed = JSON.parse(savedLocal) as RashManifest;
        if (parsed?.questions?.length) return parsed;
      }
    } catch {
      // ignore corrupt local draft
    }
    return null;
  });

  // Undo / Redo stacks
  const [past, setPast] = useState<RashManifest[]>([]);
  const [future, setFuture] = useState<RashManifest[]>([]);

  // Universal import state
  const [importFile, setImportFile] = useState<File | null>(null);
  const [keyFile, setKeyFile] = useState<File | null>(null);
  const [importText, setImportText] = useState('');
  const [importMode, setImportMode] = useState<RashMode>('practice');
  const [importPreview, setImportPreview] = useState<{
    import_record_id: number;
    source_format: string;
    ocr_required: boolean;
    ocr_status?: 'not_needed' | 'ocr_extracted' | 'ocr_unavailable';
    ocr_provider?: string;
    key_reconciliation?: {
      total_keys_supplied: number;
      matched: number;
      unmatched_keys: string[];
      missing_keys: string[];
    };
    inspector?: ValidationInspectorReport;
    pages_preview: { page: number; chars: number; excerpt: string }[];
    manifest: RashManifest;
    validation: RashValidationReport;
  } | null>(null);

  const isInitialMount = useRef(true);

  const pushManifest = useCallback((updater: (prev: RashManifest) => RashManifest) => {
    setManifest((prev) => {
      if (!prev) return prev;
      const next = updater(prev);
      setPast((p) => [...p.slice(-24), prev]);
      setFuture([]);
      return next;
    });
  }, []);

  const undo = useCallback(() => {
    setPast((p) => {
      if (!p.length || !manifest) return p;
      const previous = p[p.length - 1];
      setFuture((f) => [manifest, ...f.slice(0, 24)]);
      setManifest(previous);
      return p.slice(0, -1);
    });
  }, [manifest]);

  const redo = useCallback(() => {
    setFuture((f) => {
      if (!f.length || !manifest) return f;
      const next = f[0];
      setPast((p) => [...p.slice(-24), manifest]);
      setManifest(next);
      return f.slice(1);
    });
  }, [manifest]);

  // Keyboard shortcuts for Undo / Redo
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        if (e.shiftKey) {
          e.preventDefault();
          redo();
        } else {
          e.preventDefault();
          undo();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undo, redo]);

  // Initial load: existing test or 44Q/49-field scaffold
  useEffect(() => {
    let active = true;
    const loader = testId
      ? RashApi.builderExport(testId)
      : RashApi.builderScaffold('practice', 'Yangi RASH imtihoni');
    loader
      .then((m) => {
        if (active) setManifest(m);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : t('error'));
      });
    if (testId) {
      RashApi.listRevisions(testId).then((r) => { if (active) setRevisions(r.revisions); }).catch(() => {});
    }
    RashApi.importHistory().then((r) => { if (active) setImports(r.results); }).catch(() => {});
    return () => { active = false; };
  }, [testId, storageKey, t]);

  // Debounced local autosave
  useEffect(() => {
    if (!manifest) return;
    if (isInitialMount.current) {
      isInitialMount.current = false;
      return;
    }
    const handle = window.setTimeout(() => {
      try {
        localStorage.setItem(storageKey, JSON.stringify(manifest));
        setAutosaveAt(new Date().toLocaleTimeString());
      } catch {
        // storage full
      }
    }, 600);
    return () => window.clearTimeout(handle);
  }, [manifest, storageKey]);

  const loadScaffold = async (mode: RashMode) => {
    setBusy(true);
    setError('');
    try {
      const scaf = await RashApi.builderScaffold(mode, manifest?.title || 'Yangi RASH imtihoni');
      setPast((p) => (manifest ? [...p.slice(-24), manifest] : p));
      setFuture([]);
      setManifest(scaf);
      setStatusMsg(t('rash_scaffold_loaded', '44 savolli / 49 maydonli RASH shabloni yuklandi'));
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async (createRevision = false) => {
    if (!manifest) return;
    setBusy(true);
    setError('');
    setStatusMsg('');
    try {
      const res = await RashApi.builderSave(
        { ...manifest, create_revision: createRevision, revision_reason: createRevision ? 'Updated published RASH exam' : undefined },
        testId,
      );
      setTestId(res.test_id);
      setManifest(res.manifest);
      setValidation(res.validation);
      localStorage.removeItem(storageKey);
      setRecoverableDraft(null);
      setStatusMsg(t('rash_builder_saved', 'RASH qoralamasi saqlandi'));
      if (res.test_id !== testId) {
        navigate(`/teacher/rash-builder/${res.test_id}`, { replace: true });
      }
      RashApi.listRevisions(res.test_id).then((r) => setRevisions(r.revisions)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handlePublish = async () => {
    if (!testId) {
      setError(t('rash_save_before_publish', 'Nashr qilishdan oldin qoralamani saqlang.'));
      return;
    }
    setBusy(true);
    setError('');
    try {
      const res = await RashApi.builderPublish(testId);
      setStatusMsg(`${t('rash_published_ok', 'Nashr qilindi')}: ${res.revision}`);
      RashApi.listRevisions(testId).then((r) => setRevisions(r.revisions)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleExportJson = () => {
    if (!manifest) return;
    const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${manifest.identifier || 'rash-exam'}-${manifest.revision || 'v1'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const updateQuestion = (num: number, patch: Partial<RashQuestionRow>) => {
    pushManifest((prev) => ({
      ...prev,
      questions: prev.questions.map((q) => (q.number === num ? { ...q, ...patch } : q)),
    }));
  };

  const handleInspect = async () => {
    if (!manifest) return;
    setBusy(true);
    setError('');
    try {
      const report = await RashApi.builderInspect(manifest, manifest.mode);
      setInspector(report);
      setStatusMsg(
        report.valid
          ? t('rash_inspector_ok', 'Validatsiya tekshiruvi: barcha bloklovchi talablar bajarilgan.')
          : `${t('rash_inspector_found', 'Tekshiruv topilmalari')}: ${report.blocking_count} bloklovchi · ${report.warning_count} ogohlantirish`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const loadQuestionBank = async () => {
    setBusy(true);
    setError('');
    try {
      const res = await RashApi.builderQuestionBank({
        q: bankQuery.trim() || undefined,
        topic: bankTopic || undefined,
        limit: 30,
      });
      setBankItems(res.results || []);
      setShowBankDrawer(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const insertFromBank = (item: QuestionBankItem) => {
    if (!currentQuestion) return;
    const isMultipart = currentQuestion.number >= 40;
    const isShort = currentQuestion.options.length === 0;
    const nextPatch: Partial<RashQuestionRow> = {
      text: item.text,
      topic: item.topic || currentQuestion.topic,
      explanation: item.explanation || currentQuestion.explanation,
      fragment: item.fragment || currentQuestion.fragment,
    };
    if (!isShort && item.choices.length >= currentQuestion.options.length) {
      nextPatch.options = item.choices.slice(0, currentQuestion.options.length).map((c) => c.text);
      if (item.correct_choice) nextPatch.answers = [[item.correct_choice]];
    } else if (isShort && !isMultipart && item.correct_answers.length > 0) {
      nextPatch.answers = [item.correct_answers];
    }
    updateQuestion(currentQuestion.number, nextPatch);
    setStatusMsg(`${t('rash_bank_inserted', 'Savollar bankidan qo‘shildi')} → #${currentQuestion.number}`);
    setShowBankDrawer(false);
  };

  const swapQuestions = (numA: number, numB: number) => {
    if (numA === numB) return;
    pushManifest((prev) => {
      const qa = prev.questions.find((q) => q.number === numA);
      const qb = prev.questions.find((q) => q.number === numB);
      if (!qa || !qb) return prev;
      // Preserve RASH slot structure (only swap questions with compatible option/subpart structure)
      if (qa.options.length !== qb.options.length || (qa.number >= 40) !== (qb.number >= 40)) {
        setError(t('rash_swap_incompatible', 'Faqat bir xil turdagi savollarni o‘rin almashtirish mumkin (masalan, A–D bilan A–D).'));
        return prev;
      }
      setError('');
      return {
        ...prev,
        questions: prev.questions.map((q) => {
          if (q.number === numA) return { ...qb, number: numA };
          if (q.number === numB) return { ...qa, number: numB };
          return q;
        }),
      };
    });
    setSelectedQ(numB);
  };

  const duplicateCurrentQuestion = () => {
    if (!manifest || !currentQuestion) return;
    const target = manifest.questions.find(
      (q) =>
        q.number > currentQuestion.number &&
        q.options.length === currentQuestion.options.length &&
        (q.number >= 40) === (currentQuestion.number >= 40),
    );
    if (!target) {
      setError(t('rash_duplicate_no_slot', 'Nusxalash uchun keyingi mos savol uyasi topilmadi.'));
      return;
    }
    updateQuestion(target.number, {
      text: currentQuestion.text,
      topic: currentQuestion.topic,
      options: [...currentQuestion.options],
      subparts: currentQuestion.subparts ? [...currentQuestion.subparts] : undefined,
      answers: currentQuestion.answers.map((grp) => [...grp]),
      passage: currentQuestion.passage,
      fragment: currentQuestion.fragment,
      explanation: currentQuestion.explanation,
    });
    setSelectedQ(target.number);
    setStatusMsg(`#${currentQuestion.number} → #${target.number} ${t('rash_duplicated', 'nusxalandi')}`);
  };

  const appendSnippetToQuestion = (snippet: string) => {
    if (!currentQuestion) return;
    updateQuestion(currentQuestion.number, {
      text: `${currentQuestion.text}${currentQuestion.text ? '\n' : ''}${snippet}`,
    });
  };

  const handleImportPreview = async () => {
    setBusy(true);
    setError('');
    try {
      const fd = new FormData();
      if (importFile) fd.append('file', importFile);
      if (keyFile) fd.append('answer_key', keyFile);
      if (importText.trim()) fd.append('text', importText);
      fd.append('mode', importMode);
      const prev = await RashApi.importPreview(fd);
      setImportPreview(prev);
      setStatusMsg(t('rash_import_preview_ready', 'Import ko‘rib chiqish tayyor'));
      RashApi.importHistory().then((r) => setImports(r.results)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleImportCommit = async (dryRun: boolean) => {
    if (!importPreview) return;
    setBusy(true);
    setError('');
    try {
      const res = await RashApi.importCommit({
        manifest: importPreview.manifest,
        mode: importMode,
        dry_run: dryRun,
        filename: importFile?.name || 'pasted.txt',
        source_format: importPreview.source_format,
      });
      setValidation(res.validation);
      setStatusMsg(
        dryRun
          ? t('rash_import_dry_ok', 'Dry-run tekshiruv muvaffaqiyatli yakunlandi')
          : `${t('rash_import_committed', 'Import qoralama sifatida saqlandi')} (#${res.test_id})`,
      );
      if (!dryRun && res.test_id) {
        setTestId(res.test_id);
        setManifest(importPreview.manifest);
        setTab('builder');
      }
      RashApi.importHistory().then((r) => setImports(r.results)).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async (recordId: number) => {
    setBusy(true);
    setError('');
    try {
      await RashApi.importRollback(recordId, 'Teacher rolled back unreleased draft');
      setStatusMsg(t('rash_import_rolled_back', 'Import xavfsiz bekor qilindi'));
      const h = await RashApi.importHistory();
      setImports(h.results);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  const currentQuestion = manifest?.questions.find((q) => q.number === selectedQ) ?? manifest?.questions[0];

  return (
    <div className="studio-page" style={{ maxWidth: 1200, margin: '0 auto', padding: '16px' }}>
      <header className="st-card studio-hub__head" style={{ padding: '18px 20px', marginBottom: 16 }}>
        <div>
          <p className="muted small" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <Link to="/teacher/studio">← {t('studio_title', 'Ustoz Studiyasi')}</Link>
            <span>·</span>
            <Link to="/teacher/rash">{t('rash_workspace_title', 'RASH Ustoz Kabineti')}</Link>
            <span>·</span>
            <Link to="/teacher/studio/new">{t('sb_switch_to_all_subjects', 'Kimyo / Biologiya / Huquq / Ingliz tili (Smart Builder 3.0)')} →</Link>
          </p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 6 }}>
            <span className="st-pill st-pill--indigo">{t('studio_subject_uzbek')} · 44/49</span>
            <h1 className="studio-h1" style={{ margin: 0 }}>{t('rash_builder_title', 'Smart RASH Builder 2.0 & Universal Import')}</h1>
          </div>
          <p className="muted small" style={{ marginTop: 4 }}>
            {t('rash_builder_subtitle', '44 savolli / 49 maydonli Milliy Sertifikat (RASH) imtihon konstruktori, matn va parcha bog‘lash, versiya nazorati va universal import.')}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={!past.length} onClick={undo}>
            ↩ {t('rash_undo', 'Ortga')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={!future.length} onClick={redo}>
            ↪ {t('rash_redo', 'Oldinga')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={busy || !manifest} onClick={() => void handleInspect()}>
            ✓ {t('rash_inspect_btn', 'Tekshirish')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" disabled={busy || !manifest} onClick={() => void loadQuestionBank()}>
            📚 {t('rash_question_bank_btn', 'Savollar banki')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm" disabled={!manifest} onClick={() => setShowPreviewModal((v) => !v)}>
            👁 {t('rash_preview_btn', 'Ko‘rib chiqish')}
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={handleExportJson} disabled={!manifest}>
            ⬇ JSON
          </button>
          <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy || !manifest} onClick={() => void handleSave(false)}>
            {t('save_changes', 'Saqlash')}
          </button>
          {testId && (
            <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" disabled={busy} onClick={() => void handlePublish()}>
              {t('publish', 'Nashr qilish')}
            </button>
          )}
        </div>
      </header>

      {autosaveAt && (
        <p className="muted small" role="status" style={{ marginBottom: 8 }}>
          {t('rash_autosaved_at', 'Lokal avtosaqlash')}: {autosaveAt}
        </p>
      )}
      {recoverableDraft && (
        <div className="card" style={{ padding: 12, marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span>{t('rash_draft_found', 'Saqlanmagan lokal RASH qoralamasi topildi.')}</span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn sm primary" onClick={() => { setManifest(recoverableDraft); setRecoverableDraft(null); }}>
              {t('rash_draft_restore', 'Tiklash')}
            </button>
            <button type="button" className="btn sm secondary" onClick={() => { localStorage.removeItem(storageKey); setRecoverableDraft(null); }}>
              {t('cancel', 'Bekor qilish')}
            </button>
          </div>
        </div>
      )}
      {error && <div className="studio-alert is-bad" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
      {statusMsg && <div className="studio-alert" role="status" style={{ marginBottom: 12 }}>{statusMsg}</div>}

      <div role="tablist" className="st-chip-row" style={{ marginBottom: 16 }}>
        <button type="button" role="tab" aria-selected={tab === 'builder'} className={`st-chip ${tab === 'builder' ? 'is-active' : ''}`} onClick={() => setTab('builder')}>
          {t('rash_tab_builder', 'RASH Konstruktor (44/49)')}
        </button>
        <button type="button" role="tab" aria-selected={tab === 'import'} className={`st-chip ${tab === 'import' ? 'is-active' : ''}`} onClick={() => setTab('import')}>
          {t('rash_tab_import', 'Universal Import')}
        </button>
        <button type="button" role="tab" aria-selected={tab === 'revisions'} className={`st-chip ${tab === 'revisions' ? 'is-active' : ''}`} onClick={() => setTab('revisions')}>
          {t('rash_tab_revisions', 'Versiya tarixi')} ({revisions.length})
        </button>
      </div>

      {tab === 'builder' && manifest && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="st-card" style={{ padding: 16 }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 12 }}>
              <label>
                {t('title', 'Sarlavha')}
                <input
                  value={manifest.title}
                  onChange={(e) => pushManifest((m) => ({ ...m, title: e.target.value }))}
                  style={{ width: '100%' }}
                />
              </label>
              <label>
                {t('rash_mode_label', 'RASH rejimi')}
                <select
                  value={manifest.mode}
                  onChange={(e) => pushManifest((m) => ({ ...m, mode: e.target.value as RashMode }))}
                  style={{ width: '100%' }}
                >
                  <option value="practice">{t('rash_mode_practice', 'RASH Mashq (essesiz)')}</option>
                  <option value="full">{t('rash_mode_full', 'To‘liq RASH Sinov (44+esse)')}</option>
                </select>
              </label>
              <label>
                {t('rash_duration_min', 'Davomiyligi (daqiqa)')}
                <input
                  type="number"
                  min={10}
                  max={360}
                  value={manifest.time_limit_minutes}
                  onChange={(e) => pushManifest((m) => ({ ...m, time_limit_minutes: Number(e.target.value) || 180 }))}
                  style={{ width: '100%' }}
                />
              </label>
              <label>
                {t('rash_revision_label', 'Versiya')}
                <input
                  value={manifest.revision}
                  onChange={(e) => pushManifest((m) => ({ ...m, revision: e.target.value }))}
                  style={{ width: '100%' }}
                />
              </label>
            </div>
            <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
              <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void loadScaffold('practice')}>
                {t('rash_scaffold_practice', '44/49 Mashq shabloni')}
              </button>
              <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void loadScaffold('full')}>
                {t('rash_scaffold_full', '44/49 + Esse shabloni')}
              </button>
              {testId && (
                <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleSave(true)}>
                  {t('rash_branch_revision', 'Yangi versiya sifatida saqlash')}
                </button>
              )}
            </div>
          </section>

          {/* Examination Validation Inspector (Smart Builder 2.1) */}
          {inspector && (
            <section
              className="card"
              style={{
                padding: 14,
                borderLeft: `4px solid ${inspector.blocking_count > 0 ? 'var(--danger, #dc2626)' : 'var(--green-border, #16a34a)'}`,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <strong>
                  {t('rash_inspector_title', 'Imtihon Validatsiya Inspektori')} —{' '}
                  {inspector.blocking_count} {t('rash_blocking', 'bloklovchi')} · {inspector.warning_count} {t('rash_warnings', 'ogohlantirish')}
                </strong>
                <button type="button" className="btn sm ghost" onClick={() => setInspector(null)}>
                  × {t('close', 'Yopish')}
                </button>
              </div>
              {inspector.items.length === 0 ? (
                <p className="small muted" style={{ marginTop: 6 }}>
                  {t('rash_inspector_clean', 'Muammolar topilmadi. Imtihon nashr qilishga tayyor.')}
                </p>
              ) : (
                <ul className="small" style={{ marginTop: 8, display: 'grid', gap: 4, paddingLeft: 18 }}>
                  {inspector.items.slice(0, 25).map((item, idx) => (
                    <li
                      key={`${item.category}-${idx}`}
                      style={{ color: item.severity === 'blocking' ? 'var(--danger, #dc2626)' : undefined }}
                    >
                      <span>[{item.category}] {item.message}</span>
                      {item.question_number && (
                        <>
                          {' '}
                          <button
                            type="button"
                            className="btn sm ghost"
                            style={{ padding: '0 6px' }}
                            onClick={() => {
                              setSelectedQ(item.question_number!);
                              setHighlightedQ(item.question_number!);
                              window.setTimeout(() => {
                                activeQuestionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                              }, 60);
                            }}
                          >
                            → #{item.question_number}
                          </button>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {/* Question Bank Drawer (Smart Builder 2.1) */}
          {showBankDrawer && (
            <section className="card" style={{ padding: 14, borderLeft: '4px solid var(--accent, #2563eb)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                <strong>{t('rash_question_bank_title', 'O‘zbek tili RASH Savollar Banki')} → #{selectedQ}</strong>
                <button type="button" className="btn sm ghost" onClick={() => setShowBankDrawer(false)}>
                  × {t('close', 'Yopish')}
                </button>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                <input
                  value={bankQuery}
                  onChange={(e) => setBankQuery(e.target.value)}
                  placeholder={t('rash_bank_search_ph', 'Savol matni bo‘yicha qidirish...')}
                  style={{ flex: 1, minWidth: 200 }}
                />
                <select value={bankTopic} onChange={(e) => setBankTopic(e.target.value)}>
                  <option value="">{t('rash_all_topics', 'Barcha mavzular')}</option>
                  {UZBEK_TOPICS.map((tp) => <option key={tp} value={tp}>{tp}</option>)}
                </select>
                <button type="button" className="btn sm primary" disabled={busy} onClick={() => void loadQuestionBank()}>
                  {t('search', 'Qidirish')}
                </button>
              </div>
              {bankItems.length === 0 ? (
                <p className="muted small">{t('rash_bank_empty', 'Mos savollar topilmadi.')}</p>
              ) : (
                <ul style={{ display: 'grid', gap: 8, listStyle: 'none', padding: 0, maxHeight: 260, overflowY: 'auto' }}>
                  {bankItems.map((bi) => (
                    <li
                      key={bi.id}
                      style={{
                        border: '1px solid var(--border, #e5e7eb)',
                        borderRadius: 8,
                        padding: 8,
                        display: 'flex',
                        justifyContent: 'space-between',
                        gap: 8,
                        alignItems: 'center',
                      }}
                    >
                      <div className="small">
                        <strong>#{bi.rash_label}</strong> ({bi.kind} · {bi.topic || '—'}) — {bi.text.slice(0, 120)}
                        <div className="muted">{bi.test_title}</div>
                      </div>
                      <button type="button" className="btn sm secondary" onClick={() => insertFromBank(bi)}>
                        + #{selectedQ}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {/* Live Student Preview Modal (Smart Builder 2.1) */}
          {showPreviewModal && currentQuestion && (
            <section className="card" style={{ padding: 16, border: '2px solid var(--accent, #2563eb)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                <strong>
                  {t('rash_student_preview_title', 'O‘quvchi ko‘rinishi (Live Preview)')} — {manifest.title} · #{currentQuestion.number}
                </strong>
                <button type="button" className="btn sm secondary" onClick={() => setShowPreviewModal(false)}>
                  × {t('close', 'Yopish')}
                </button>
              </div>
              {currentQuestion.passage && (() => {
                const linked = manifest.passages.find((p) => p.identifier === currentQuestion.passage);
                if (!linked) return null;
                return (
                  <div className="card" style={{ padding: 12, marginBottom: 10, background: 'var(--surface-2, #f8fafc)' }}>
                    <strong>{linked.title}{currentQuestion.fragment ? ` [${currentQuestion.fragment}]` : ''}</strong>
                    <p className="small" style={{ whiteSpace: 'pre-wrap', marginTop: 6 }}>{linked.text}</p>
                  </div>
                );
              })()}
              <p style={{ whiteSpace: 'pre-wrap', fontWeight: 500 }}>
                {currentQuestion.number}. {currentQuestion.text}
              </p>
              {currentQuestion.options.length > 0 ? (
                <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 6, marginTop: 8 }}>
                  {currentQuestion.options.map((opt, idx) => (
                    <li key={idx} className="small" style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border, #e5e7eb)' }}>
                      <strong>{'ABCDEF'[idx]})</strong> {opt}
                    </li>
                  ))}
                </ul>
              ) : currentQuestion.number >= 40 ? (
                <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
                  {['a', 'b'].map((letter, subIdx) => (
                    <div key={letter} className="small">
                      <strong>{currentQuestion.number}{letter})</strong> {currentQuestion.subparts?.[subIdx] || '—'}
                      <div className="muted">[ ________ ]</div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="muted small" style={{ marginTop: 8 }}>[ Qisqa yozma javob maydoni ]</div>
              )}
            </section>
          )}

          {validation && (validation.blocking_errors.length > 0 || validation.editorial_issues.length > 0) && (
            <section className="card" style={{ padding: 14, borderLeft: '4px solid var(--danger, #dc2626)' }}>
              <strong>{t('rash_validation_issues', 'Nashrdan oldingi tekshiruv natijalari')}</strong>
              <ul className="small" style={{ marginTop: 6 }}>
                {validation.blocking_errors.map((errItem, idx) => <li key={`b-${idx}`} style={{ color: 'var(--danger, #dc2626)' }}>{errItem}</li>)}
                {validation.editorial_issues.slice(0, 12).map((iss, idx) => <li key={`e-${idx}`}>{iss}</li>)}
              </ul>
            </section>
          )}

          {/* Shared Passages Editor */}
          <section className="card" style={{ padding: 16 }}>
            <h2 style={{ marginBottom: 8 }}>{t('rash_passages_title', 'Umumiy matnlar (Ilmiy, Badiiy, G‘azal)')}</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
              {manifest.passages.map((p, idx) => (
                <div key={p.identifier} className="card" style={{ padding: 12 }}>
                  <input
                    value={p.title}
                    onChange={(e) => pushManifest((m) => ({
                      ...m,
                      passages: m.passages.map((row, i) => (i === idx ? { ...row, title: e.target.value } : row)),
                    }))}
                    style={{ width: '100%', marginBottom: 6, fontWeight: 600 }}
                  />
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                    <button
                      type="button"
                      className="btn sm ghost"
                      onClick={() => pushManifest((m) => ({
                        ...m,
                        passages: m.passages.map((row, i) => (i === idx ? { ...row, text: `${row.text}\n[1] ` } : row)),
                      }))}
                    >
                      + [N]
                    </button>
                    <button
                      type="button"
                      className="btn sm ghost"
                      onClick={() => pushManifest((m) => ({
                        ...m,
                        passages: m.passages.map((row, i) => (i === idx ? { ...row, text: `${row.text}\n| Ustun 1 | Ustun 2 |\n| --- | --- |\n| ... | ... |` } : row)),
                      }))}
                    >
                      + {t('rash_insert_table', 'Jadval')}
                    </button>
                  </div>
                  <textarea
                    rows={5}
                    value={p.text}
                    placeholder="[1] Birinchi parcha..."
                    onChange={(e) => pushManifest((m) => ({
                      ...m,
                      passages: m.passages.map((row, i) => (i === idx ? { ...row, text: e.target.value } : row)),
                    }))}
                    style={{ width: '100%' }}
                  />
                </div>
              ))}
            </div>
          </section>

          {/* 44-Question Navigator (Drag-and-Drop + Reorder + Duplicate) + Active Question Editor */}
          <section className="card" style={{ padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
              <h2>{t('rash_questions_palette', 'Savollar palitrasi (1–44 · 49 obyektiv maydon)')}</h2>
              {currentQuestion && (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn sm secondary"
                    disabled={currentQuestion.number <= 1}
                    onClick={() => swapQuestions(currentQuestion.number, currentQuestion.number - 1)}
                  >
                    ↑ {t('rash_move_up', 'Oldinga')}
                  </button>
                  <button
                    type="button"
                    className="btn sm secondary"
                    disabled={currentQuestion.number >= manifest.questions.length}
                    onClick={() => swapQuestions(currentQuestion.number, currentQuestion.number + 1)}
                  >
                    ↓ {t('rash_move_down', 'Keyinga')}
                  </button>
                  <button type="button" className="btn sm secondary" onClick={duplicateCurrentQuestion}>
                    ⧉ {t('rash_duplicate_q', 'Nusxalash')}
                  </button>
                </div>
              )}
            </div>
            <p className="muted small" style={{ marginBottom: 8 }}>
              {t('rash_dnd_hint', 'Bir xil turdagi savollarni sichqoncha bilan sudrab o‘rin almashtirish mumkin.')}
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginBottom: 16 }}>
              {manifest.questions.map((q) => {
                const hasKeys = q.answers.every((grp) => grp.length > 0);
                return (
                  <button
                    key={q.number}
                    type="button"
                    draggable
                    onDragStart={() => setDragQNum(q.number)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (dragQNum !== null) {
                        swapQuestions(dragQNum, q.number);
                        setDragQNum(null);
                      }
                    }}
                    className={`btn sm ${selectedQ === q.number ? 'primary' : 'secondary'}`}
                    style={{ minWidth: 42, opacity: hasKeys ? 1 : 0.72 }}
                    onClick={() => setSelectedQ(q.number)}
                  >
                    {q.number}{q.number >= 40 ? 'ab' : ''}
                  </button>
                );
              })}
            </div>

            {currentQuestion && (
              <div
                ref={activeQuestionRef}
                className={highlightedQ === currentQuestion.number ? 'st-card is-highlighted' : 'st-card'}
                style={{ padding: 16, display: 'grid', gap: 12 }}
              >
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
                  <label>
                    {t('rash_topic_label', 'Mavzu')}
                    <select
                      value={currentQuestion.topic}
                      onChange={(e) => updateQuestion(currentQuestion.number, { topic: e.target.value })}
                      style={{ width: '100%' }}
                    >
                      {UZBEK_TOPICS.map((tp) => <option key={tp} value={tp}>{tp}</option>)}
                    </select>
                  </label>
                  <label>
                    {t('rash_passage_link', 'Bog‘langan matn')}
                    <select
                      value={currentQuestion.passage || ''}
                      onChange={(e) => updateQuestion(currentQuestion.number, { passage: e.target.value || undefined })}
                      style={{ width: '100%' }}
                    >
                      <option value="">—</option>
                      {manifest.passages.map((p) => <option key={p.identifier} value={p.identifier}>{p.title}</option>)}
                    </select>
                  </label>
                  <label>
                    {t('rash_fragment_ref', 'Parcha raqami [N]')}
                    <input
                      value={currentQuestion.fragment || ''}
                      placeholder="1"
                      onChange={(e) => updateQuestion(currentQuestion.number, { fragment: e.target.value.trim() || undefined })}
                      style={{ width: '100%' }}
                    />
                  </label>
                </div>

                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('**muhim so‘z**')}>
                    B
                  </button>
                  <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('_kursiv_')}>
                    I
                  </button>
                  <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('> Sheʼriy bayt misrasi\n> Ikkinchi misra')}>
                    {t('rash_insert_poetry', 'Bayt / Sheʼr')}
                  </button>
                  <button type="button" className="btn sm ghost" onClick={() => appendSnippetToQuestion('| Ustun A | Ustun B |\n| --- | --- |\n| 1 | ... |')}>
                    {t('rash_insert_table', 'Jadval')}
                  </button>
                </div>

                <label>
                  #{currentQuestion.number} {t('question_text', 'Savol matni')}
                  <textarea
                    rows={3}
                    value={currentQuestion.text}
                    onChange={(e) => updateQuestion(currentQuestion.number, { text: e.target.value })}
                    style={{ width: '100%' }}
                  />
                </label>

                {currentQuestion.options.length > 0 && (
                  <div style={{ display: 'grid', gap: 6 }}>
                    <strong>{t('rash_options_and_key', 'Variantlar va to‘g‘ri kalit')}</strong>
                    {currentQuestion.options.map((opt, idx) => {
                      const letter = 'ABCDEF'[idx];
                      const isKey = currentQuestion.answers[0]?.[0]?.toUpperCase() === letter;
                      return (
                        <div key={letter} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                          <button
                            type="button"
                            className={`btn sm ${isKey ? 'primary' : 'secondary'}`}
                            onClick={() => updateQuestion(currentQuestion.number, { answers: [[letter]] })}
                          >
                            {letter}
                          </button>
                          <input
                            value={opt}
                            onChange={(e) => {
                              const nextOpts = currentQuestion.options.map((o, i) => (i === idx ? e.target.value : o));
                              updateQuestion(currentQuestion.number, { options: nextOpts });
                            }}
                            style={{ flex: 1 }}
                          />
                        </div>
                      );
                    })}
                  </div>
                )}

                {currentQuestion.options.length === 0 && currentQuestion.number < 40 && (
                  <label>
                    {t('rash_short_key_alts', 'Qisqa javob kalitlari (muqobillarni | bilan ajrating)')}
                    <input
                      value={(currentQuestion.answers[0] || []).join(' | ')}
                      onChange={(e) => updateQuestion(currentQuestion.number, {
                        answers: [e.target.value.split('|').map((s) => s.trim()).filter(Boolean)],
                      })}
                      style={{ width: '100%' }}
                    />
                  </label>
                )}

                {currentQuestion.number >= 40 && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 }}>
                    {[0, 1].map((subIdx) => {
                      const letter = subIdx === 0 ? 'a' : 'b';
                      return (
                        <div key={letter} className="card" style={{ padding: 12 }}>
                          <label>
                            {currentQuestion.number}{letter}) {t('rash_subpart_prompt', 'Kichik topshiriq')}
                            <input
                              value={currentQuestion.subparts?.[subIdx] || ''}
                              onChange={(e) => {
                                const subs = [...(currentQuestion.subparts || ['', ''])];
                                subs[subIdx] = e.target.value;
                                updateQuestion(currentQuestion.number, { subparts: subs });
                              }}
                              style={{ width: '100%', marginBottom: 8 }}
                            />
                          </label>
                          <label>
                            {currentQuestion.number}{letter} {t('rash_short_key_alts', 'Javob kalitlari (| bilan)')}
                            <input
                              value={(currentQuestion.answers[subIdx] || []).join(' | ')}
                              onChange={(e) => {
                                const ans = [...currentQuestion.answers];
                                while (ans.length < 2) ans.push([]);
                                ans[subIdx] = e.target.value.split('|').map((s) => s.trim()).filter(Boolean);
                                updateQuestion(currentQuestion.number, { answers: ans });
                              }}
                              style={{ width: '100%' }}
                            />
                          </label>
                        </div>
                      );
                    })}
                  </div>
                )}

                <label>
                  {t('explanation', 'Izoh / tushuntirish')}
                  <textarea
                    rows={2}
                    value={currentQuestion.explanation || ''}
                    onChange={(e) => updateQuestion(currentQuestion.number, { explanation: e.target.value })}
                    style={{ width: '100%' }}
                  />
                </label>
              </div>
            )}
          </section>

          {/* Essay Topic (Q45) */}
          <section className="card" style={{ padding: 16 }}>
            <h2 style={{ marginBottom: 8 }}>{t('rash_essay_topic_section', '45-topshiriq: Esse mavzusi (24 ballik mezon)')}</h2>
            <label style={{ display: 'block', marginBottom: 8 }}>
              {t('rash_essay_title', 'Esse mavzusi')}
              <input
                value={manifest.essay_title}
                onChange={(e) => pushManifest((m) => ({ ...m, essay_title: e.target.value }))}
                style={{ width: '100%' }}
              />
            </label>
            <label style={{ display: 'block' }}>
              {t('rash_essay_prompt', 'Esse topshiriq matni')}
              <textarea
                rows={4}
                value={manifest.essay_prompt}
                onChange={(e) => pushManifest((m) => ({ ...m, essay_prompt: e.target.value }))}
                style={{ width: '100%' }}
              />
            </label>
          </section>
        </div>
      )}

      {tab === 'import' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card" style={{ padding: 16 }}>
            <h2>{t('rash_universal_import_title', 'Universal RASH Import (PDF, DOCX, JSON, TXT + Alohida kalit)')}</h2>
            <p className="muted small" style={{ marginBottom: 12 }}>
              {t('rash_universal_import_hint', 'Yuklangan fayl avval qoralama ko‘rinishida tahlil qilinadi, tahrirlanadi va dry-run orqali tekshiriladi.')}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
              <label>
                {t('rash_import_source_file', 'Asosiy fayl (.json, .pdf, .docx, .txt)')}
                <input type="file" accept=".json,.pdf,.docx,.txt" onChange={(e) => setImportFile(e.target.files?.[0] ?? null)} />
              </label>
              <label>
                {t('rash_import_key_file', 'Alohida javob kaliti (ixtiyoriy: .txt, .csv, .json)')}
                <input type="file" accept=".txt,.csv,.tsv,.json" onChange={(e) => setKeyFile(e.target.files?.[0] ?? null)} />
              </label>
              <label>
                {t('rash_mode_label', 'RASH rejimi')}
                <select value={importMode} onChange={(e) => setImportMode(e.target.value as RashMode)}>
                  <option value="practice">{t('rash_mode_practice', 'RASH Mashq')}</option>
                  <option value="full">{t('rash_mode_full', 'To‘liq RASH Sinov')}</option>
                </select>
              </label>
            </div>
            <label style={{ display: 'block', marginTop: 12 }}>
              {t('rash_import_paste_text', 'Yoki savollar matnini kiriting')}
              <textarea rows={5} value={importText} onChange={(e) => setImportText(e.target.value)} style={{ width: '100%' }} />
            </label>
            <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
              <button type="button" className="btn primary" disabled={busy} onClick={() => void handleImportPreview()}>
                {t('rash_import_preview_btn', 'Tahlil va ko‘rib chiqish')}
              </button>
              {importPreview && (
                <>
                  <button type="button" className="btn secondary" disabled={busy} onClick={() => void handleImportCommit(true)}>
                    {t('rash_import_dry_run', 'Dry-run tekshiruv')}
                  </button>
                  <button type="button" className="btn primary" disabled={busy} onClick={() => void handleImportCommit(false)}>
                    {t('rash_import_apply_draft', 'Qoralama sifatida import qilish')}
                  </button>
                </>
              )}
            </div>
          </section>

          {importPreview && (
            <section className="card" style={{ padding: 16 }}>
              <h3>
                {t('rash_import_preview_heading', 'Import tahlili')}: {importPreview.source_format} ·{' '}
                {importPreview.validation.summary.questions} / 44
              </h3>
              {importPreview.ocr_status === 'ocr_extracted' && (
                <p className="studio-alert" role="status">
                  {t('rash_ocr_extracted_notice', 'OCR tahlili bajarildi')} ({importPreview.ocr_provider || 'OCR'}).{' '}
                  {t('rash_ocr_proofread', 'Nashrdan oldin matn va javob kalitlarini qo‘lda tekshiring.')}
                </p>
              )}
              {importPreview.ocr_required && (
                <p className="studio-alert is-bad">{t('rash_ocr_notice', 'Skanerlangan PDF aniqlandi: OCR yoki tasdiqlangan JSON manifest kerak.')}</p>
              )}
              {importPreview.key_reconciliation && importPreview.key_reconciliation.total_keys_supplied > 0 && (
                <p className="small" style={{ marginTop: 6 }}>
                  <strong>{t('rash_key_reconciliation', 'Kalit mosligi')}:</strong>{' '}
                  {importPreview.key_reconciliation.matched}/{importPreview.key_reconciliation.total_keys_supplied}{' '}
                  {importPreview.key_reconciliation.unmatched_keys.length > 0 &&
                    `· ${t('rash_unmatched_keys', 'Mos kelmagan')}: ${importPreview.key_reconciliation.unmatched_keys.join(', ')}`}
                  {importPreview.key_reconciliation.missing_keys.length > 0 &&
                    ` · ${t('rash_missing_keys', 'Yetishmayotgan')}: ${importPreview.key_reconciliation.missing_keys.slice(0, 10).join(', ')}`}
                </p>
              )}
              {importPreview.validation.blocking_errors.length > 0 && (
                <ul className="small" style={{ color: 'var(--danger, #dc2626)' }}>
                  {importPreview.validation.blocking_errors.map((e, i) => <li key={i}>{e}</li>)}
                </ul>
              )}
              {importPreview.validation.duplicates.length > 0 && (
                <p className="small">
                  <strong>{t('rash_duplicates_detected', 'Dublikat aniqlandi')}:</strong>{' '}
                  {importPreview.validation.duplicates.map((d) => `${d.identifier} (${d.revision})`).join(', ')}
                </p>
              )}
            </section>
          )}

          <section className="card" style={{ padding: 16 }}>
            <h3>{t('rash_import_history_title', 'Import tarixi va xavfsiz bekor qilish')}</h3>
            {imports.length === 0 ? (
              <p className="muted small">{t('rash_import_history_empty', 'Hozircha import tarixi yo‘q.')}</p>
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>{t('file', 'Fayl')}</th>
                      <th>{t('rash_mode_label', 'Rejim')}</th>
                      <th>{t('status', 'Holat')}</th>
                      <th>{t('actions', 'Amallar')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {imports.map((rec) => (
                      <tr key={rec.id}>
                        <td>{rec.id}</td>
                        <td>{rec.filename} ({rec.source_format})</td>
                        <td>{rec.mode}</td>
                        <td>{rec.status}</td>
                        <td>
                          {rec.status === 'imported' && (
                            <button type="button" className="btn sm secondary" disabled={busy} onClick={() => void handleRollback(rec.id)}>
                              {t('rash_rollback_btn', 'Bekor qilish')}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}

      {tab === 'revisions' && (
        <section className="card" style={{ padding: 16 }}>
          <h2>{t('rash_revisions_title', 'Imtihon versiyalari tarixi')}</h2>
          {revisions.length === 0 ? (
            <p className="muted small">{t('rash_revisions_empty', 'Versiya tarixi imtihon saqlangandan keyin ko‘rinadi.')}</p>
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>{t('rash_revision_label', 'Versiya')}</th>
                    <th>{t('status', 'Holat')}</th>
                    <th>{t('attempts', 'Urinishlar')}</th>
                    <th>{t('actions', 'Amal')}</th>
                  </tr>
                </thead>
                <tbody>
                  {revisions.map((rev) => (
                    <tr key={rev.package_id}>
                      <td><strong>{rev.revision}</strong> {rev.is_current && '★'}</td>
                      <td>{rev.status}</td>
                      <td>{rev.attempts_count}</td>
                      <td>
                        <Link className="btn sm secondary" to={`/teacher/rash-builder/${rev.test_id}`}>
                          {t('open', 'Ochish')}
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
