import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import {
  RashApi,
  type RashImportRecord,
  type RashManifest,
  type RashMode,
  type RashQuestionRow,
  type RashRevisionRow,
  type RashValidationReport,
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
  const [selectedQ, setSelectedQ] = useState<number>(1);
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
      <header className="studio-hub__head" style={{ marginBottom: 16 }}>
        <div>
          <p className="muted small">
            <Link to="/teacher/studio">← {t('studio_title', 'Ustoz Studiyasi')}</Link> ·{' '}
            <Link to="/teacher/rash">{t('rash_workspace_title', 'RASH Ustoz Kabineti')}</Link>
          </p>
          <h1 className="studio-h1">{t('rash_builder_title', 'Smart RASH Builder 2.0 & Universal Import')}</h1>
          <p className="muted small">
            {t('rash_builder_subtitle', '44 savolli / 49 maydonli Milliy Sertifikat (RASH) imtihon konstruktori, matn va parcha bog‘lash, versiya nazorati va universal import.')}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="button" className="btn sm secondary" disabled={!past.length} onClick={undo}>
            ↩ {t('rash_undo', 'Ortga')}
          </button>
          <button type="button" className="btn sm secondary" disabled={!future.length} onClick={redo}>
            ↪ {t('rash_redo', 'Oldinga')}
          </button>
          <button type="button" className="btn sm secondary" onClick={handleExportJson} disabled={!manifest}>
            ⬇ JSON
          </button>
          <button type="button" className="btn sm primary" disabled={busy || !manifest} onClick={() => void handleSave(false)}>
            {t('save_changes', 'Saqlash')}
          </button>
          {testId && (
            <button type="button" className="btn sm primary" disabled={busy} onClick={() => void handlePublish()}>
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

      <div role="tablist" style={{ display: 'flex', gap: 8, marginBottom: 16, flexWrap: 'wrap' }}>
        <button type="button" role="tab" aria-selected={tab === 'builder'} className={`btn sm ${tab === 'builder' ? 'primary' : 'secondary'}`} onClick={() => setTab('builder')}>
          {t('rash_tab_builder', 'RASH Konstruktor (44/49)')}
        </button>
        <button type="button" role="tab" aria-selected={tab === 'import'} className={`btn sm ${tab === 'import' ? 'primary' : 'secondary'}`} onClick={() => setTab('import')}>
          {t('rash_tab_import', 'Universal Import')}
        </button>
        <button type="button" role="tab" aria-selected={tab === 'revisions'} className={`btn sm ${tab === 'revisions' ? 'primary' : 'secondary'}`} onClick={() => setTab('revisions')}>
          {t('rash_tab_revisions', 'Versiya tarixi')} ({revisions.length})
        </button>
      </div>

      {tab === 'builder' && manifest && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card" style={{ padding: 16 }}>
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

          {/* 44-Question Navigator + Active Question Editor */}
          <section className="card" style={{ padding: 16 }}>
            <h2 style={{ marginBottom: 8 }}>{t('rash_questions_palette', 'Savollar palitrasi (1–44 · 49 obyektiv maydon)')}</h2>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginBottom: 16 }}>
              {manifest.questions.map((q) => {
                const hasKeys = q.answers.every((grp) => grp.length > 0);
                return (
                  <button
                    key={q.number}
                    type="button"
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
              <div style={{ display: 'grid', gap: 12 }}>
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
              {importPreview.ocr_required && (
                <p className="studio-alert is-bad">{t('rash_ocr_notice', 'Skanerlangan PDF aniqlandi: OCR yoki tasdiqlangan JSON manifest kerak.')}</p>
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
