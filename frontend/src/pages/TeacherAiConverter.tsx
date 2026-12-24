import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, FileText, FlaskConical, RefreshCw, ScanText, Upload } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { Alert } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { downloadPrivateFile, type ApiError } from '../lib/api';
import { ASSESSMENT_CATEGORIES, STUDIO_SUBJECTS, StudioApi, type AssessmentCategory, type StudioBlock } from '../lib/studio';
import { Conversion, TestsApi, type ConversionJob, type ConversionMode } from '../lib/testing';
import { formatDateDMY } from '../lib/dateFormat';
import '../styles/converter.css';

const ACCEPT = '.pdf,.docx,.txt,.csv,.tsv,.xlsx,.json,.jpg,.jpeg,.png,.webp';
const KEY_ACCEPT = '.pdf,.docx,.txt,.csv,.tsv,.xlsx';
const MODES: ConversionMode[] = ['auto', 'quick', 'ocr', 'vision'];
const MB = 1024 * 1024;
const ongoing = (job?: ConversionJob) => job?.status === 'queued' || job?.status === 'running';

export default function TeacherAiConverter() {
  const { t } = useLang();
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const requestKey = useRef<string>(undefined);
  const [files, setFiles] = useState<File[]>([]);
  const [keyFile, setKeyFile] = useState<File>();
  const [text, setText] = useState('');
  const [subject, setSubject] = useState<(typeof STUDIO_SUBJECTS)[number]>('uzbek');
  const [category, setCategory] = useState<AssessmentCategory>('topic_test');
  const [mode, setMode] = useState<ConversionMode>('auto');
  const [job, setJob] = useState<ConversionJob>();
  const [jobs, setJobs] = useState<ConversionJob[]>([]);
  const [capabilities, setCapabilities] = useState<Awaited<ReturnType<typeof TestsApi.converterCapabilities>>>();
  const [busy, setBusy] = useState<'import' | 'draft' | 'action'>();
  const [error, setError] = useState<string>();
  const [dragging, setDragging] = useState(false);
  const [reviewPending, setReviewPending] = useState(false);

  useEffect(() => {
    let mounted = true;
    TestsApi.converterCapabilities().then((result) => {
      if (mounted) setCapabilities(result);
    }).catch(() => undefined);
    Conversion.list().then((result) => {
      if (mounted) setJobs(result.jobs);
    }).catch(() => undefined);
    return () => { mounted = false; };
  }, []);

  const active = ongoing(job);
  useEffect(() => {
    if (!active || !job) return;
    let mounted = true;
    let timer: number;
    const poll = () => {
      timer = window.setTimeout(async () => {
        try {
          const current = await Conversion.detail(job.id);
          if (!mounted) return;
          setError(undefined);
          setJob(current);
          setJobs((prior) => prior.map((item) => item.id === current.id ? current : item));
          if (ongoing(current)) poll();
        } catch (cause) {
          if (!mounted) return;
          const code = (cause as ApiError).status;
          if (code === 404 || code === 403) { setJob(undefined); return; }
          setError(t('next10_poll_retry'));
          poll();
        }
      }, 1800);
    };
    poll();
    return () => { mounted = false; window.clearTimeout(timer); };
  }, [active, job?.id, t]); // eslint-disable-line react-hooks/exhaustive-deps

  const fail = (cause: unknown) => {
    const failure = cause as ApiError;
    setError(t(`converter_${failure.code}`, failure.message || t('error')));
  };

  function select(next: File[]) {
    if (!next.length || busy || active) return;
    const invalid = next.some((entry) => !ACCEPT.split(',').includes(entry.name.toLowerCase().match(/\.[^.]+$/)?.[0] || ''));
    if (invalid) { setError(t('converter_unsupported_format')); return; }
    if (next.length > 6 || next.reduce((size, file) => size + file.size, 0) > 15 * MB) {
      setError(t('converter_file_too_large'));
      return;
    }
    requestKey.current = undefined;
    setFiles(next);
    setError(undefined);
  }

  function adopt(result: ConversionJob) {
    setJob(result);
    setJobs((items) => [result, ...items.filter((item) => item.id !== result.id)].slice(0, 30));
  }

  async function convert(event: FormEvent) {
    event.preventDefault();
    if ((!files.length && !text.trim()) || busy || active || reviewPending) return;
    setBusy('import');
    setError(undefined);
    try {
      const form = new FormData();
      files.forEach((file) => form.append('file', file));
      if (keyFile) form.set('answer_key', keyFile);
      if (text.trim()) form.set('text', text);
      form.set('subject', subject);
      form.set('mode', mode);
      requestKey.current ??= crypto.randomUUID();
      form.set('request_key', requestKey.current);
      adopt(await Conversion.create(form));
    } catch (cause: unknown) {
      fail(cause);
    } finally {
      setBusy(undefined);
    }
  }

  async function openJob(id: number, action?: 'cancel' | 'retry') {
    if (busy) return;
    setBusy('action');
    setError(undefined);
    try {
      adopt(action ? await Conversion.action(id, action) : await Conversion.detail(id));
    } catch (cause: unknown) {
      fail(cause);
    } finally {
      setBusy(undefined);
    }
  }

  async function openDraft(blocks: StudioBlock[], reviewConfirmed: boolean) {
    const preview = job?.output;
    if (!preview || !job || busy || !reviewConfirmed) return;
    setBusy('draft');
    setError(undefined);
    try {
      const currentReview = job.review ?? { revision: 0, based_on_retry: job.retries };
      await Conversion.saveReview(
        job.id,
        currentReview.revision,
        job.retries,
        currentReview.based_on_retry,
        blocks,
        true,
      );
      const handoff = await Conversion.handoff(job.id, {
        title: preview.test_title,
        subject,
        time_limit_minutes: 60,
        assessment_category: category,
        review_confirmed: true,
      });
      navigate(`/teacher/studio/${handoff.test_id}/edit`);
    } catch (cause: unknown) {
      fail(cause);
    } finally {
      setBusy(undefined);
    }
  }

  async function reprocess(sourceId: number, page: number, pageMode?: 'ocr' | 'vision' | 'auto') {
    if (!job || busy) return;
    setBusy('action');
    setError(undefined);
    try {
      adopt(await Conversion.reprocess(job.id, sourceId, page, pageMode));
    } catch (cause: unknown) {
      fail(cause);
    } finally {
      setBusy(undefined);
    }
  }

  const disabled = Boolean(busy) || active;
  return <div className="gx-converter">
    <Link className="gx-converter__back" to="/teacher/studio"><ArrowLeft size={16} aria-hidden /> {t('studio_title')}</Link>
    <header className="gx-page-header">
      <div><h1>{t('nav_converter')}</h1><p>{t('converter_intro')}</p></div>
    </header>
    {error && <Alert tone="danger" onClose={() => setError(undefined)}>{error}</Alert>}
    <div className="gx-converter__grid">
      <form className="st-card gx-converter__card" onSubmit={convert} aria-busy={busy === 'import'}>
        <h2>{t('converter_document')}</h2>
        <div className={`gx-converter__file${dragging ? ' is-dragging' : ''}`}
          onDragOver={(event) => { event.preventDefault(); if (!disabled) setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => { event.preventDefault(); setDragging(false); select(Array.from(event.dataTransfer.files)); }}>
          <FileText size={22} aria-hidden />
          <div><strong>{t('converter_choose')}</strong><small>{t('next10_source_formats')}</small></div>
          <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(event) => {
            select(Array.from(event.target.files || [])); event.target.value = '';
          }} />
          <button type="button" className="btn secondary" disabled={disabled} onClick={() => input.current?.click()}>
            <Upload size={16} aria-hidden /> {t('converter_browse')}
          </button>
        </div>
        {files.length > 0 && <ul className="gx-converter__sources">{files.map((file, index) => <li key={`${file.name}-${index}`}>
          <span>{file.name}</span><button type="button" className="btn secondary sm" disabled={disabled}
            onClick={() => { requestKey.current = undefined; setFiles(files.filter((_, i) => i !== index)); }}>{t('next10_remove_file')}</button>
        </li>)}</ul>}
        <details><summary>{t('next10_paste_or_key')}</summary>
          <label className="gx-converter__subject">{t('next10_paste')}<textarea rows={5} maxLength={60000}
            disabled={disabled} value={text} onChange={(event) => { requestKey.current = undefined; setText(event.target.value); }} /></label>
          <label className="gx-converter__subject">{t('next10_answer_key')}<input type="file" accept={KEY_ACCEPT} disabled={disabled}
            onChange={(event) => { requestKey.current = undefined; setKeyFile(event.target.files?.[0]); }} /></label>
        </details>
        <div className="gx-converter__settings">
          <label className="gx-converter__subject">{t('subject')}
            <select value={subject} disabled={disabled} onChange={(event) => {
              requestKey.current = undefined; setSubject(event.target.value as typeof subject);
            }}>{STUDIO_SUBJECTS.map((value) => <option key={value} value={value}>{t(`studio_subject_${value}`, value)}</option>)}</select>
          </label>
          <label className="gx-converter__subject">{t('next10_mode')}
            <select value={mode} disabled={disabled} onChange={(event) => {
              requestKey.current = undefined; setMode(event.target.value as ConversionMode);
            }}>{MODES.map((value) => <option key={value} value={value} disabled={value === 'vision' && !capabilities?.vision}>
              {t(`next10_mode_${value}`)}</option>)}</select>
          </label>
          <label className="gx-converter__subject">{t('next10_exam_profile')}
            <select value={category} onChange={(event) => setCategory(event.target.value as AssessmentCategory)}>
              {ASSESSMENT_CATEGORIES.map((value) => <option key={value} value={value}>{t(`studio_category_${value}`, value)}</option>)}
            </select>
          </label>
        </div>
        <button type="submit" className="st-btn-3d st-btn-3d--emerald gx-converter__action" disabled={disabled || reviewPending || (!files.length && !text.trim())}>
          <ScanText size={17} aria-hidden /> {busy === 'import' ? t('converter_processing') : t('converter_import')}
        </button>
      </form>
      <aside className="st-card gx-converter__card">
        <h2>{t('next10_job_history')}</h2>
        {job && <div className="gx-converter__job">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <p role="status">
              {t(`next10_job_${job.status}`)} · {job.completed_sources}/{job.total_sources}
            </p>
            <span className="st-pill st-pill--indigo st-font-mono">
              {job.progress_percent ?? Math.round((job.completed_sources / Math.max(1, job.total_sources)) * 100)}%
            </span>
          </div>
          <progress value={job.progress_percent ?? job.completed_sources} max={job.progress_percent !== undefined ? 100 : job.total_sources} aria-label={t('next10_source_progress')} />
          {job.sources?.filter((source) => source.total_pages > 0).map((source) => <div key={source.id}>
            <p>{source.filename} · {source.completed_pages}/{source.total_pages} {t('next10_pages_checkpointed')}</p>
            {source.pages && source.pages.length > 0 && (
              <div className="st-converter-box__pages" style={{ marginTop: 6 }}>
                {source.pages.map((pg) => (
                  <span
                    key={pg.page}
                    className={`st-pill ${
                      pg.status === 'failed'
                        ? 'st-pill--danger'
                        : pg.status === 'complete'
                        ? 'st-pill--emerald'
                        : 'st-pill--amber'
                    }`}
                  >
                    {pg.page}: {pg.status || (pg.ocr ? 'ocr' : 'ok')}
                    {source.can_reprocess && job.retries < 2 && (pg.status === 'failed' || pg.status === 'complete') && (
                      <button
                        type="button"
                        className="st-converter-box__retry"
                        disabled={Boolean(busy)}
                        title={t('next10_reprocess_page')}
                        onClick={() => void reprocess(source.id, pg.page, 'ocr')}
                      >
                        <RefreshCw size={11} aria-hidden="true" />
                      </button>
                    )}
                  </span>
                ))}
              </div>
            )}
            {job.status === 'failed' && source.pending_page && <p>
              {t('next10_next_page_on_retry')} {source.pending_page}
            </p>}
          </div>)}
          {job.partial?.map((source) => <p key={source.position}>{job.sources?.[source.position]?.filename} · {source.questions_count} {t('converter_questions')}</p>)}
          {job.error_code && <Alert tone="warning">{t(`converter_${job.error_code}`, t('next10_conversion_failed'))}</Alert>}
          {ongoing(job) && <button className="btn secondary" type="button" disabled={Boolean(busy)}
            onClick={() => void openJob(job.id, 'cancel')}>{t('cancel')}</button>}
          {['failed', 'cancelled'].includes(job.status) && job.retries < 2 && <button className="btn secondary" type="button"
            disabled={Boolean(busy)} onClick={() => void openJob(job.id, 'retry')}>{t('next10_resume')}</button>}
        </div>}
        {jobs.length ? <ul className="gx-converter__history">{jobs.map((item) => <li key={item.id}>
          <button className="btn secondary" type="button" aria-pressed={job?.id === item.id} disabled={Boolean(busy) || reviewPending}
            onClick={() => void openJob(item.id)}>#{item.id} · {t(`next10_job_${item.status}`)} · {formatDateDMY(item.updated_at)}</button>
        </li>)}</ul> : <p>{t('next10_no_jobs')}</p>}
      </aside>
    </div>
    {job?.output && <SourceReview key={`${job.id}:${job.retries}`} job={job} busy={Boolean(busy)} onDraft={openDraft}
      onReprocess={reprocess} onPending={setReviewPending} onReload={adopt} />}
  </div>;
}

function SourceReview({ job, busy, onDraft, onReprocess, onPending, onReload }: {
  job: ConversionJob; busy: boolean; onDraft: (blocks: StudioBlock[], reviewConfirmed: boolean) => void;
  onReprocess: (sourceId: number, page: number, pageMode?: 'ocr' | 'vision' | 'auto') => void;
  onPending: (pending: boolean) => void;
  onReload: (job: ConversionJob) => void;
}) {
  const { t } = useLang();
  const output = job.output!;
  const original = { blocks: output.blocks, based_on_retry: job.retries };
  const [history, setHistory] = useState(() => [job.review || original]);
  const [cursor, setCursor] = useState(0);
  const [saved, setSaved] = useState(() => ({ ...history[0], revision: job.review?.revision ?? 0 }));
  const [saveState, setSaveState] = useState<'saving' | 'error' | 'conflict'>();
  const [source, setSource] = useState(0);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [bitmap, setBitmap] = useState('');
  const [sourceError, setSourceError] = useState(false);
  const [confirmPage, setConfirmPage] = useState(false);
  const [splitAt, setSplitAt] = useState<{ block: number; question: number; offset: number }>();
  const [uploading, setUploading] = useState<number>();
  const [mediaError, setMediaError] = useState(false);
  const [selectedDiagramId, setSelectedDiagramId] = useState<number>();
  const [diagramImage, setDiagramImage] = useState<{ url: string; blob: Blob }>();
  const [reviewConfirmed, setReviewConfirmed] = useState(Boolean(job.review_confirmed || job.review?.review_confirmed));
  const [chemBusy, setChemBusy] = useState(false);
  const file = job.sources?.[source];
  const document = output.sources?.[source] || (source === 0 ? output.source : undefined);
  const diagrams = document?.diagrams ?? [];
  const selectedDiagram = diagrams.find((item) => item.id === selectedDiagramId);
  const diagramSourceId = file?.id;
  const canPreview = Boolean(file && /\.(pdf|jpe?g|png|webp)$/i.test(file.filename));
  const review = history[cursor];
  const blocks = review.blocks;
  const pending = blocks !== saved.blocks || review.based_on_retry !== saved.based_on_retry;
  const questions = blocks.flatMap((block) => block.questions);
  const duplicateNumbers = new Set(questions.map((question) => question.number)).size < questions.length;
  const missing = blocks.flatMap((block) => block.questions.filter((q) => block.type !== 'written' && !q.answer)).length;

  useEffect(() => {
    onPending(pending || Boolean(saveState) || uploading !== undefined);
  }, [onPending, pending, saveState, uploading]);

  useEffect(() => {
    if (!pending && saveState !== 'saving') return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [pending, saveState]);

  useEffect(() => {
    if (!pending || saveState) return;
    const timer = window.setTimeout(async () => {
      setSaveState('saving');
      try {
        const { revision } = await Conversion.saveReview(job.id, saved.revision, job.retries, review.based_on_retry, review.blocks);
        setSaved({ ...review, revision });
        setSaveState(undefined);
      } catch (cause: unknown) {
        setSaveState((cause as ApiError).code === 'review_conflict' ? 'conflict' : 'error');
      }
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [job.id, job.retries, pending, review, saved.revision, saveState]);

  useEffect(() => {
    if (!file || !canPreview) return;
    let live = true;
    let url = '';
    Conversion.preview(job.id, file.id, page).then((blob) => {
      if (!live) return;
      url = URL.createObjectURL(blob);
      setBitmap(url);
      setSourceError(false);
    }).catch(() => { if (live) setSourceError(true); });
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [job.id, file, page, canPreview]);

  useEffect(() => {
    if (!diagramSourceId || !selectedDiagramId) return;
    let live = true;
    let url = '';
    Conversion.diagram(job.id, diagramSourceId, selectedDiagramId).then((blob) => {
      if (!live) return;
      url = URL.createObjectURL(blob);
      setDiagramImage({ url, blob });
    }).catch(() => { if (live) setMediaError(true); });
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [job.id, diagramSourceId, selectedDiagramId]);

  function pick(nextSource: number, nextPage = 1) {
    if (nextSource === source && nextPage === page) return;
    setBitmap('');
    setSelectedDiagramId(undefined);
    setDiagramImage(undefined);
    setSourceError(false);
    setConfirmPage(false);
    setSource(nextSource);
    setPage(nextPage);
  }

  function update(next: typeof review) {
    const updates = [...history.slice(Math.max(0, cursor - 18), cursor + 1), next];
    setHistory(updates);
    setCursor(updates.length - 1);
  }

  function updateQuestions(blockIndex: number, next: StudioBlock['questions']) {
    update({ ...review, blocks: blocks.map((block, index) => index === blockIndex ? { ...block, questions: next } : block) });
  }

  function edit(blockIndex: number, questionIndex: number, patch: Partial<StudioBlock['questions'][number]>) {
    setSplitAt(undefined);
    updateQuestions(blockIndex, blocks[blockIndex].questions.map((question, index) => index === questionIndex ? { ...question, ...patch } : question));
  }

  function moveQuestion(blockIndex: number, questionIndex: number, offset: number) {
    setSplitAt(undefined);
    const next = [...blocks[blockIndex].questions];
    const otherIndex = questionIndex + offset;
    const question = next[questionIndex];
    const other = next[otherIndex];
    next[questionIndex] = { ...other, source_number: other.source_number ?? other.number, number: question.number };
    next[otherIndex] = { ...question, source_number: question.source_number ?? question.number, number: other.number };
    updateQuestions(blockIndex, next);
  }

  const nextNumber = Math.max(0, ...questions.map((q) => q.number)) + 1;

  function splitQuestion(blockIndex: number, questionIndex: number, offset: number) {
    const rows = blocks[blockIndex].questions;
    const question = rows[questionIndex];
    const first = question.text.slice(0, offset).trim();
    const second = question.text.slice(offset).trim();
    if (!first || !second || questions.length >= 300 || nextNumber > 999) return;
    setSplitAt(undefined);
    updateQuestions(blockIndex, [
      ...rows.slice(0, questionIndex), { ...question, text: first },
      { ...question, number: nextNumber, source_number: question.source_number ?? question.number,
        text: second, answer: '', options: [], explanation: '' },
      ...rows.slice(questionIndex + 1),
    ]);
  }

  function canMerge(blockIndex: number, questionIndex: number) {
    const rows = blocks[blockIndex].questions;
    const question = rows[questionIndex];
    const next = rows[questionIndex + 1];
    return Boolean(next && question.source_document === next.source_document &&
      !next.options.some((option) => option.trim()) && !next.answer.trim() && !next.explanation?.trim() &&
      question.text.length + next.text.length < 3000);
  }

  function mergeNext(blockIndex: number, questionIndex: number) {
    if (!canMerge(blockIndex, questionIndex)) return;
    const rows = blocks[blockIndex].questions;
    setSplitAt(undefined);
    updateQuestions(blockIndex, [
      ...rows.slice(0, questionIndex), { ...rows[questionIndex], text: `${rows[questionIndex].text.trimEnd()}
${rows[questionIndex + 1].text.trimStart()}` },
      ...rows.slice(questionIndex + 2),
    ]);
  }

  function refreshedQuestion(block: StudioBlock, question: StudioBlock['questions'][number]) {
    if (review.based_on_retry >= job.retries || block.type === 'gap' || !question.source_page) return undefined;
    const sourceNumber = question.source_number ?? question.number;
    const matches = (candidate: StudioBlock['questions'][number]) => (
      candidate.source_page === question.source_page && candidate.source_document === question.source_document &&
      (candidate.source_number ?? candidate.number) === sourceNumber
    );
    if (questions.filter(matches).length !== 1) return undefined;
    const candidates = output.blocks.filter((item) => item.type === block.type)
      .flatMap((item) => item.questions.filter(matches));
    return candidates.length === 1 ? candidates[0] : undefined;
  }

  async function attachImage(blockIndex: number, file?: File) {
    if (!file || uploading !== undefined) return;
    setUploading(blockIndex);
    setMediaError(false);
    try {
      const image = await StudioApi.uploadMedia(file, 'image');
      update({ ...review, blocks: blocks.map((block, index) => index === blockIndex
        ? { ...block, image_path: image.path, image_url: image.url } : block) });
    } catch {
      setMediaError(true);
    } finally {
      setUploading(undefined);
    }
  }

  async function loadSavedReview() {
    setSplitAt(undefined);
    setSaveState('saving');
    try {
      const current = await Conversion.detail(job.id);
      if (!current.output || current.retries !== job.retries) {
        onPending(false);
        onReload(current);
        return;
      }
      const next = current.review ?? { blocks: current.output.blocks, based_on_retry: current.retries, revision: 0 };
      setHistory([next]);
      setCursor(0);
      setSaved(next);
      setSaveState(undefined);
    } catch {
      setSaveState('conflict');
    }
  }

  async function formatReviewChemistry() {
    if (chemBusy || editingLocked) return;
    setChemBusy(true);
    try {
      const res = await StudioApi.formatChemistryBlocks(blocks);
      update({ ...review, blocks: res.blocks });
    } catch {
      setMediaError(true);
    } finally {
      setChemBusy(false);
    }
  }

  const editingLocked = busy || uploading !== undefined || chemBusy;
  const locked = editingLocked || pending || Boolean(saveState);

  return <section className="st-card gx-converter__card gx-converter__review">
    <header><h2>{t('converter_review')}</h2><p>{output.test_title}</p></header>
    <dl className="gx-converter__counts">
      <div><dt>{t('converter_questions')}</dt><dd>{questions.length}</dd></div>
      <div><dt>{t('converter_missing')}</dt><dd>{missing}</dd></div>
    </dl>
    <p role="status">{t(saveState === 'error' ? 'rash2_review_save_error' : saveState === 'conflict' ? 'rash2_review_conflict'
      : pending || saveState === 'saving' ? 'rash2_review_saving' : 'rash2_review_saved')}</p>
    {saveState === 'error' && <button type="button" className="btn secondary sm" onClick={() => setSaveState(undefined)}>{t('retry')}</button>}
    {(saveState === 'conflict' || saveState === 'error') && <button type="button" className="btn secondary sm" disabled={editingLocked}
      onClick={() => void loadSavedReview()}>{t('rash2_review_load_saved')}</button>}
    {review.based_on_retry < job.retries && <Alert tone="warning">
      <p>{t('rash2_review_reprocessed')}</p>
      <button type="button" className="btn secondary sm" disabled={locked} onClick={() => update(original)}>{t('rash2_review_use_extraction')}</button>
    </Alert>}
    {duplicateNumbers && <p role="status">{t('rash2_review_duplicate_numbers')}</p>}
    {output.warnings.length > 0 && <details><summary>{t('next10_validation')} · {output.warnings.length}</summary>
      <ul>{output.warnings.slice(0, 100).map((warning, index) => <li key={index}>
        {t(`next10_warning_${warning.code}`, warning.code)}{warning.number ? ` · #${warning.number}` : ''}
      </li>)}</ul>
    </details>}
    <div className="gx-converter__compare">
      <div className="gx-converter__original">
        <label className="gx-converter__subject">{t('next10_original')}
          <select value={source} onChange={(event) => pick(Number(event.target.value))}>
            {job.sources?.map((item, index) => <option key={item.id} value={index}>{item.filename}</option>)}
          </select>
        </label>
        {canPreview && <div className="gx-converter__tools">
          <button className="btn secondary sm" type="button" disabled={page === 1} onClick={() => pick(source, page - 1)}>{t('pt_prev')}</button>
          <span>{page} / {document?.page_count ?? 1}</span>
          <button className="btn secondary sm" type="button" disabled={page >= (document?.page_count ?? 1)} onClick={() => pick(source, page + 1)}>{t('pt_next')}</button>
          <label>{t('next10_zoom')}<input type="range" min={75} max={160} step={5} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} /></label>
        </div>}
        {canPreview && !sourceError && bitmap && <div className="gx-converter__image"><img src={bitmap} alt={file?.filename} style={{ width: `${zoom}%` }} /></div>}
        {sourceError && <p role="status">{t('next10_preview_failed')}</p>}
        {diagrams.length > 0 && <label className="gx-converter__subject">{t('rash2_diagrams')}
          <select value={selectedDiagramId ?? ''} onChange={(event) => {
            const next = Number(event.currentTarget.value) || undefined;
            const candidate = diagrams.find((diagram) => diagram.id === next);
            if (candidate) pick(source, candidate.page);
            setSelectedDiagramId(next);
            setDiagramImage(undefined);
            setMediaError(false);
          }}>
            <option value="">{t('rash2_diagram_select')}</option>
            {diagrams.map((diagram) => <option key={diagram.id} value={diagram.id}>
              {t('next10_source_page')} {diagram.page} · {diagram.suggested_number ? `#${diagram.suggested_number}` : t('rash2_diagram_review')}
            </option>)}
          </select>
        </label>}
        {selectedDiagram && diagramImage && <div className="gx-converter__image">
          <img src={diagramImage.url} alt={t('rash2_diagram_review')} style={{ width: '100%' }} />
        </div>}
        {file && <button type="button" className="btn secondary sm" onClick={() => {
          void downloadPrivateFile(Conversion.path(job.id, file.id), file.filename).catch(() => setSourceError(true));
        }}>{t('next10_download_source')}</button>}
        {file?.can_reprocess && job.retries < 2 && <>
          <button type="button" className="btn secondary sm" disabled={locked} onClick={() => setConfirmPage(!confirmPage)}>
            {t('next10_reprocess_page')}
          </button>
          {confirmPage && <Alert tone="warning">
            <p>{t('next10_reprocess_confirm')}</p>
            <button type="button" className="btn secondary sm" disabled={locked} onClick={() => onReprocess(file.id, page)}>
              {t('next10_reprocess_page')} {page}
            </button>
          </Alert>}
        </>}
      </div>
      <div className="gx-converter__extracted">
        <div className="gx-converter__tools">
          <button type="button" className="btn secondary sm" disabled={editingLocked || !cursor} onClick={() => { setSplitAt(undefined); setCursor(cursor - 1); }}>{t('next10_undo')}</button>
          <button type="button" className="btn secondary sm" disabled={editingLocked || cursor === history.length - 1} onClick={() => { setSplitAt(undefined); setCursor(cursor + 1); }}>{t('next10_redo')}</button>
          <button type="button" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm" disabled={editingLocked} onClick={() => void formatReviewChemistry()}>
            <FlaskConical size={13} aria-hidden="true" /> {t('fp_chem_format_btn', 'Kimyo formulalarini formatlash')}
          </button>
        </div>
        {mediaError && <p role="alert">{t('err_retry_js')}</p>}
        {blocks.map((block, bi) => block.questions.map((q, qi) => {
          const offset = splitAt?.block === bi && splitAt.question === qi ? splitAt.offset : 0;
          const reviewedSource = (q.source_document ?? 1) - 1;
          const sourceFile = job.sources?.[reviewedSource];
          const replacement = refreshedQuestion(block, q);
          return <details key={`${bi}:${q.number}:${qi}`}>
          <summary>#{q.number} {q.text}</summary>
          <div className="gx-converter__review-fields">
            {q.source_number !== undefined && q.source_number !== q.number && <small>{t('rash2_review_source_number')} {q.source_number}</small>}
            {q.source_page && <button type="button" className="btn secondary sm" onClick={() => pick((q.source_document ?? 1) - 1, q.source_page)}>
              {t('next10_source_page')} {q.source_page}</button>}
            {q.source_page && sourceFile?.can_reprocess && job.retries < 2 && <button type="button" className="btn secondary sm"
              disabled={locked} onClick={() => {
                pick(reviewedSource, q.source_page);
                setConfirmPage(true);
              }}>{t('rash2_review_question_page')}</button>}
            {replacement && (replacement.text !== q.text || replacement.answer !== q.answer ||
              replacement.options.join('\n') !== q.options.join('\n')) && <button type="button" className="btn secondary sm"
              disabled={editingLocked} onClick={() => edit(bi, qi, { text: replacement.text, answer: replacement.answer,
                options: replacement.options })}>{t('rash2_review_refresh_question')}</button>}
            {qi === 0 && <div className="gx-converter__tools">
              <label className="gx-converter__subject">{t(uploading === bi ? 'studio_uploading' : 'studio_image_upload')}
                <input type="file" accept=".png,.jpg,.jpeg,.webp" disabled={editingLocked} onChange={(event) => {
                  void attachImage(bi, event.currentTarget.files?.[0]);
                  event.currentTarget.value = '';
                }} />
              </label>
              {selectedDiagram && diagramImage && <button type="button" disabled={editingLocked} className="btn secondary sm"
                onClick={() => void attachImage(bi, new File([diagramImage.blob], 'reviewed-diagram.jpg', { type: 'image/jpeg' }))}>
                {t('rash2_diagram_attach')}
              </button>}
              {block.image_path && <button type="button" disabled={editingLocked} className="btn secondary sm"
                onClick={() => update({ ...review, blocks: blocks.map((item, index) => index === bi
                  ? { ...item, image_path: '', image_url: '' } : item) })}>
                {t('studio_remove_media')}
              </button>}
            </div>}
            {block.type !== 'gap' && <label className="gx-converter__subject">{t('studio_q_text')}<textarea value={q.text} rows={3} maxLength={3000}
              disabled={editingLocked}
              onSelect={(event) => setSplitAt({ block: bi, question: qi, offset: event.currentTarget.selectionStart })}
              onChange={(event) => edit(bi, qi, { text: event.target.value })} /></label>}
            {q.options.length > 0 && <ol type="A">{q.options.map((option, i) => <li key={i}>
              <input aria-label={`${t('studio_option')} ${String.fromCharCode(65 + i)}`} value={option} maxLength={500} disabled={editingLocked}
                onChange={(event) => edit(bi, qi, { options: q.options.map((item, index) => index === i ? event.target.value : item) })} />
            </li>)}</ol>}
            {block.type === 'mcq' && q.options.length < 12 && <button className="btn secondary sm" type="button"
              disabled={editingLocked} onClick={() => edit(bi, qi, { options: [...q.options, ''] })}>{t('studio_add_option')}</button>}
            {block.type !== 'written' && <label className="gx-converter__subject">{t('studio_correct')}
              <input value={q.answer} maxLength={500} disabled={editingLocked} onChange={(event) => edit(bi, qi, { answer: event.target.value })} /></label>}
            {block.type !== 'gap' && <div className="gx-converter__tools">
              <button className="btn secondary sm" type="button" disabled={editingLocked || qi === 0} onClick={() => moveQuestion(bi, qi, -1)}>{t('rash2_review_move_up')}</button>
              <button className="btn secondary sm" type="button" disabled={editingLocked || qi === block.questions.length - 1} onClick={() => moveQuestion(bi, qi, 1)}>{t('rash2_review_move_down')}</button>
              <button className="btn secondary sm" type="button" disabled={editingLocked || !canMerge(bi, qi)} onClick={() => mergeNext(bi, qi)}>{t('rash2_review_merge_next')}</button>
              <button className="btn secondary sm" type="button" aria-describedby={`split-hint-${bi}-${qi}`}
                disabled={editingLocked || !offset || offset >= q.text.length || questions.length >= 300 || nextNumber > 999}
                onClick={() => splitQuestion(bi, qi, offset)}>{t('rash2_review_split')}</button>
              <small id={`split-hint-${bi}-${qi}`}>{t('rash2_review_split_hint')}</small>
            </div>}
          </div>
        </details>;
        }))}
      </div>
    </div>
    <p>{t('converter_review_hint')}</p>
    <label className="st-fast-paster__check">
      <input
        type="checkbox"
        checked={reviewConfirmed}
        disabled={locked}
        onChange={(e) => setReviewConfirmed(e.target.checked)}
      />
      <span>{t('fp_confirm_review_label', 'Savollar va kalitlarni ko‘rib chiqdim (Studio qoralamasiga o‘tkazish)')}</span>
    </label>
    <button type="button" className="st-btn-3d st-btn-3d--emerald gx-converter__action" onClick={() => onDraft(blocks, reviewConfirmed)} disabled={locked || !reviewConfirmed}>
      {busy ? t('loading') : t('converter_open_builder')} <ArrowRight size={17} aria-hidden />
    </button>
  </section>;
}
