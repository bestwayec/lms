import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, FileText, ScanText, Upload } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { Alert } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { type ApiError } from '../lib/api';
import { STUDIO_SUBJECTS, StudioApi } from '../lib/studio';
import { TestsApi, type ConvertedTestResult } from '../lib/testing';
import '../styles/converter.css';

const ACCEPT = '.pdf,.docx,.jpg,.jpeg,.png,.webp';
const MB = 1024 * 1024;
const fileSize = (bytes: number) => bytes < MB ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / MB).toFixed(2)} MB`;

export default function TeacherAiConverter() {
  const { t } = useLang();
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [subject, setSubject] = useState<(typeof STUDIO_SUBJECTS)[number]>('uzbek');
  const [preview, setPreview] = useState<ConvertedTestResult>();
  const [capabilities, setCapabilities] = useState<Awaited<ReturnType<typeof TestsApi.converterCapabilities>>>();
  const [busy, setBusy] = useState<'import' | 'draft'>();
  const [error, setError] = useState<string>();
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    let mounted = true;
    TestsApi.converterCapabilities().then((result) => {
      if (mounted) setCapabilities(result);
    }).catch(() => undefined);
    return () => { mounted = false; };
  }, []);

  function select(next?: File) {
    if (!next || busy) return;
    setPreview(undefined);
    setError(undefined);
    setFile(undefined);
    const extension = next.name.toLowerCase().match(/\.[^.]+$/)?.[0];
    if (!extension || !ACCEPT.split(',').includes(extension)) {
      setError(t('converter_unsupported_format'));
    } else if (next.size > (['.pdf', '.docx'].includes(extension) ? capabilities?.max_bytes ?? 15 * MB : 10 * MB)) {
      setError(t('converter_file_too_large'));
    } else {
      setFile(next);
    }
  }

  async function convert(event: FormEvent) {
    event.preventDefault();
    if (!file || busy) return;
    setBusy('import');
    setError(undefined);
    try {
      const form = new FormData();
      form.set('file', file);
      form.set('subject', subject);
      setPreview((await TestsApi.aiConvertDocument(form)).data);
    } catch (cause: unknown) {
      const failure = cause as ApiError;
      setError(t(`converter_${failure.code}`, failure.message || t('error')));
    } finally {
      setBusy(undefined);
    }
  }

  async function openDraft() {
    if (!preview || busy) return;
    setBusy('draft');
    setError(undefined);
    try {
      const { test } = await StudioApi.create({
        title: preview.test_title,
        subject: preview.subject,
        time_limit_minutes: 60,
        blocks: preview.blocks,
      });
      navigate(`/teacher/studio/${test.id}/edit`);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : t('error'));
    } finally {
      setBusy(undefined);
    }
  }

  const report = preview?.report;
  const recognizedScan = preview?.warnings.some(({ code }) => code === 'ocr_review');
  return <div className="gx-converter">
    <Link className="gx-converter__back" to="/teacher/studio"><ArrowLeft size={16} aria-hidden /> {t('studio_title', 'Smart Builder')}</Link>
    <header className="gx-page-header">
      <div><h1>{t('nav_converter', 'AI Converter')}</h1><p>{t('converter_intro')}</p></div>
    </header>
    {error && <Alert tone="danger" onClose={() => setError(undefined)}>{error}</Alert>}
    <div className="gx-converter__grid">
      <form className="gx-converter__card" onSubmit={convert} aria-busy={busy === 'import'}>
        <h2>{t('converter_document')}</h2>
        <div className={`gx-converter__file${dragging ? ' is-dragging' : ''}`}
          onDragOver={(event) => { event.preventDefault(); if (!busy) setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => { event.preventDefault(); setDragging(false); select(event.dataTransfer.files[0]); }}>
          <FileText size={22} aria-hidden />
          <div><strong>{file?.name || t('converter_choose')}</strong><small>{file ? fileSize(file.size) : t('converter_formats')}</small></div>
          <input ref={input} type="file" accept={ACCEPT} hidden onChange={(event) => {
            select(event.target.files?.[0]); event.target.value = '';
          }} />
          <button type="button" className="btn secondary" disabled={Boolean(busy)} onClick={() => input.current?.click()}>
            <Upload size={16} aria-hidden /> {t('converter_browse')}
          </button>
        </div>
        <label className="gx-converter__subject">{t('subject')}
          <select value={subject} disabled={Boolean(busy)} onChange={(event) => {
            setSubject(event.target.value as typeof subject); setPreview(undefined);
          }}>
            {STUDIO_SUBJECTS.map((option) => <option key={option} value={option}>{t(`studio_subject_${option}`, option)}</option>)}
          </select>
        </label>
        {busy === 'import' && <p className="gx-converter__progress" role="status"><progress />{t('converter_processing')}</p>}
        <button type="submit" className="btn primary gx-converter__action" disabled={!file || Boolean(busy)}>
          <ScanText size={17} aria-hidden /> {t('converter_import')}
        </button>
      </form>
      <aside className="gx-converter__card">
        <h2>{t('converter_review')}</h2>
        {preview ? <>
          <p className="gx-converter__source">{preview.test_title}</p>
          <dl className="gx-converter__counts">
            <div><dt>{t('converter_questions')}</dt><dd>{preview.questions_count}</dd></div>
            <div><dt>{t('converter_missing')}</dt><dd>{report?.missing_answers ?? 0}</dd></div>
          </dl>
          {recognizedScan && <Alert tone="warning">{t('converter_ocr_review')}</Alert>}
          <p>{t('converter_review_hint')}</p>
          <button type="button" className="btn primary gx-converter__action" onClick={() => void openDraft()} disabled={Boolean(busy)}>
            {busy === 'draft' ? t('loading') : t('converter_open_builder')} <ArrowRight size={17} aria-hidden />
          </button>
        </> : <>
          <p>{t('converter_review_hint')}</p>
          <ul className="gx-converter__support">
            <li><FileText size={17} aria-hidden /><span>{t('converter_digital_ready')}</span></li>
            <li><ScanText size={17} aria-hidden /><span>{!capabilities
              ? t('converter_ocr_requirement')
              : capabilities.scanned_pdf_ocr ? t('converter_ocr_ready')
                : capabilities.image_ocr ? t('converter_image_only') : t('converter_ocr_unavailable')}</span></li>
          </ul>
        </>}
      </aside>
    </div>
  </div>;
}
