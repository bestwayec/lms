import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardPaste,
  Eye,
  FileText,
  FlaskConical,
  KeyRound,
  RefreshCw,
  ScanText,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { type ApiError } from '../../lib/api';
import {
  buildDiagnosticJumpTarget,
  flattenPreviewCards,
  formatFastPasterFilesSelected,
  formatFastPasterInvalidKeyOpts,
  formatFastPasterIssuesPill,
  formatFastPasterJumpHint,
  formatFastPasterReadyPill,
  getCardDiagnosticSummary,
  shouldShowChemistryFormatButton,
  upsertBulkAnswerKeyEntry,
} from '../../lib/fastPaster';
import { parseRashManifestJson } from '../../lib/phase4rHelpers';
import type { RashManifest } from '../../lib/rash';
import {
  LETTERS,
  STUDIO_SUBJECTS,
  StudioApi,
  type AssessmentCategory,
  type FastPastePreviewResult,
  type SectionCode,
  type StudioBlock,
  type ValidationDiagnosticIssue,
} from '../../lib/studio';
import {
  Conversion,
  TestsApi,
  type ConversionJob,
  type ConversionMode,
} from '../../lib/testing';

const CONVERTER_ACCEPT = '.pdf,.docx,.txt,.csv,.tsv,.xlsx,.json,.jpg,.jpeg,.png,.webp';
const CONVERTER_KEY_ACCEPT = '.pdf,.docx,.txt,.csv,.tsv,.xlsx';
const CONVERTER_MODES: ConversionMode[] = ['auto', 'quick', 'ocr', 'vision'];
const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

const SUBJECT_SAMPLES: Record<string, { title: string; text: string; keys: string }> = {
  uzbek: {
    title: 'Ona tili va adabiyot — Tezkor test',
    text: `1. Qaysi qatorda tutuq belgisi ma'no farqlash vazifasini bajargan?
A) ma'no
B) ta'lim
C) qal'a
D) sa'va

2. "O'tkan kunlar" romanining muallifi kim?
A) Cho'lpon
B) Abdulla Qodiriy
C) Fitrat
D) Oybek`,
    keys: '1-D, 2-B',
  },
  chemistry: {
    title: 'Kimyo — Reaksiya va eritmalar',
    text: `1. H2SO4 + 2NaOH -> Na2SO4 + 2H2O reaksiyasida 98 g H2SO4 bilan necha mol NaOH reaksiyaga kirishadi?
A) 1 mol
B) 2 mol
C) 3 mol
D) 4 mol

2. Fe3+ ioni qaysi rangli cho'kma hosil qiladi (OH- bilan)?
A) Oq
B) Yashil
C) Qo'ng'ir-qizil
D) Moviy`,
    keys: '1-B, 2-C',
  },
  biology: {
    title: 'Biologiya — Sitologiya va genetika',
    text: `1. Hujayraning energiya stansiyasi qaysi organoid hisoblanadi?
A) Ribosoma
B) Mitoxondriya
C) Lizosoma
D) Golji majmuasi

2. Aa x Aa chatishtirishda retsessiv homozigota (aa) ulushi necha foiz bo'ladi?
A) 25%
B) 50%
C) 75%
D) 100%`,
    keys: '1-B, 2-A',
  },
  law: {
    title: 'Huquqshunoslik — Konstitutsiya va kazus',
    text: `1. O'zbekiston Respublikasi Konstitutsiyasiga ko'ra, davlat hokimiyatining birdan-bir manbai kim?
A) Oliy Majlis
B) Xalq
C) Hukumat
D) Sud hokimiyati

2. Fuqarolik muomala layoqati to'liq hajmda necha yoshdan vujudga keladi?
A) 14 yoshdan
B) 16 yoshdan
C) 18 yoshdan
D) 21 yoshdan`,
    keys: '1-B, 2-C',
  },
  english: {
    title: 'English CBT — Grammar & Reading',
    text: `1. She has lived in Tashkent ___ 2019.
A) for
B) since
C) during
D) at

2. Choose the synonym of "meticulous":
A) Careless
B) Thorough
C) Hasty
D) Brief`,
    keys: '1-B, 2-B',
  },
};

export interface FastPasterWorkbenchProps {
  subject: string;
  onSubjectChange?: (subject: string) => void;
  title?: string;
  timeLimitMinutes?: number;
  assessmentCategory?: AssessmentCategory;
  /** Enable 44-question RASH structural parsing (1-32 MCQ, 33-35 matching A-F, 36-39 short, 40-44 a/b multipart) */
  rashMode?: boolean;
  rawText: string;
  onRawTextChange: (text: string) => void;
  answerKeyText: string;
  onAnswerKeyTextChange: (keys: string) => void;
  section?: SectionCode;
  onSectionChange?: (section: SectionCode) => void;
  disabled?: boolean;
  /** Optional custom callback when preview updates from backend */
  onPreviewChange?: (preview: FastPastePreviewResult | null) => void;
  /** Optional 1-click JSON manifest import handler for `rash-manifest-1.0` files */
  onRashManifestImport?: (manifest: RashManifest) => void;
  /** Render custom action buttons in the Right Pane footer (e.g. Apply to Studio or Save Mock) */
  renderActions?: (ctx: {
    preview: FastPastePreviewResult | null;
    blocks: StudioBlock[];
    hasIssues: boolean;
    hasConflicts: boolean;
    readyCount: number;
    issueCount: number;
  }) => React.ReactNode;
  /** Called after a Converter job completes mandatory review confirmation and handoff */
  onConverterHandoff?: (result: {
    test_id: number;
    title: string;
    subject: string;
    status: string;
    studio_url?: string;
  }) => void;
}

export default function FastPasterWorkbench({
  subject,
  onSubjectChange,
  title = '',
  timeLimitMinutes = 60,
  assessmentCategory = 'topic_test',
  rashMode = false,
  rawText,
  onRawTextChange,
  answerKeyText,
  onAnswerKeyTextChange,
  section = 'GENERAL',
  onSectionChange,
  disabled = false,
  onPreviewChange,
  onRashManifestImport,
  renderActions,
  onConverterHandoff,
}: FastPasterWorkbenchProps) {
  const { t } = useLang();
  const [mobilePane, setMobilePane] = useState<'left' | 'right'>('left');
  const [chemOverride, setChemOverride] = useState<boolean | null>(null);
  const [previewState, setPreviewState] = useState<{
    key: string;
    data: FastPastePreviewResult | null;
    error: string | null;
  } | null>(null);
  const [previewPendingKey, setPreviewPendingKey] = useState<string | null>(null);
  const [chemBanner, setChemBanner] = useState<string | null>(null);
  const [chemBusy, setChemBusy] = useState(false);
  const [highlightedCardId, setHighlightedCardId] = useState<string | null>(null);
  const highlightTimer = useRef<number | null>(null);
  const previewSeq = useRef(0);

  // Embedded Document/PDF/Image Converter state
  const [converterOpen, setConverterOpen] = useState(false);
  const [convFiles, setConvFiles] = useState<File[]>([]);
  const [convKeyFile, setConvKeyFile] = useState<File | undefined>(undefined);
  const [convMode, setConvMode] = useState<ConversionMode>('auto');
  const [convJob, setConvJob] = useState<ConversionJob | null>(null);
  const [convBusy, setConvBusy] = useState<'upload' | 'action' | 'handoff' | null>(null);
  const [convErr, setConvErr] = useState<string | null>(null);
  const [convReviewConfirmed, setConvReviewConfirmed] = useState(false);
  const [convCaps, setConvCaps] = useState<{ vision?: boolean } | null>(null);
  const convReqKey = useRef<string | undefined>(undefined);
  const convFileInputRef = useRef<HTMLInputElement>(null);

  const normalizedSubject = STUDIO_SUBJECTS.includes(subject as (typeof STUDIO_SUBJECTS)[number])
    ? subject
    : 'uzbek';
  const showChemistryControls = shouldShowChemistryFormatButton(normalizedSubject);
  const autoFormatChem = showChemistryControls ? (chemOverride ?? true) : false;

  const trimmedRaw = rawText.trim();
  const previewKey = `${normalizedSubject}|${section}|${autoFormatChem ? '1' : '0'}|${rashMode ? '1' : '0'}|${rawText}|${answerKeyText}`;
  const preview = trimmedRaw && previewState?.key === previewKey ? previewState.data : null;
  const previewErr = trimmedRaw && previewState?.key === previewKey ? previewState.error : null;
  const previewLoading = Boolean(trimmedRaw) && previewPendingKey === previewKey;

  // Load converter capabilities only when panel opens
  useEffect(() => {
    if (!converterOpen || convCaps) return;
    let mounted = true;
    TestsApi.converterCapabilities()
      .then((c) => {
        if (mounted) setConvCaps(c);
      })
      .catch(() => undefined);
    return () => {
      mounted = false;
    };
  }, [converterOpen, convCaps]);

  // Debounced live Fast Paster preview (POST /api/v1/teacher/studio/fast-paste/preview/)
  useEffect(() => {
    if (!trimmedRaw) {
      onPreviewChange?.(null);
      return;
    }
    const seq = ++previewSeq.current;
    const timer = window.setTimeout(async () => {
      if (seq !== previewSeq.current) return;
      setPreviewPendingKey(previewKey);
      try {
        const res = await StudioApi.fastPastePreview({
          text: rawText,
          answer_key: answerKeyText,
          subject: normalizedSubject,
          section,
          auto_format_chemistry: autoFormatChem,
          rash_mode: rashMode,
        });
        if (seq !== previewSeq.current) return;
        setPreviewState({ key: previewKey, data: res, error: null });
        onPreviewChange?.(res);
      } catch (e) {
        if (seq !== previewSeq.current) return;
        const apiErr = e as ApiError;
        setPreviewState({
          key: previewKey,
          data: null,
          error: apiErr?.code ? t(`studio_err_${apiErr.code}`, apiErr.message || t('err_retry_js')) : e instanceof Error ? e.message : t('err_retry_js'),
        });
      } finally {
        if (seq === previewSeq.current) setPreviewPendingKey((cur) => (cur === previewKey ? null : cur));
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
    };
  }, [trimmedRaw, previewKey, rawText, answerKeyText, normalizedSubject, section, autoFormatChem, rashMode, t, onPreviewChange]);

  // Converter job polling
  const isJobOngoing = convJob?.status === 'queued' || convJob?.status === 'running';
  useEffect(() => {
    if (!isJobOngoing || !convJob) return;
    let alive = true;
    let timer = 0;
    const poll = () => {
      timer = window.setTimeout(async () => {
        try {
          const fresh = await Conversion.detail(convJob.id);
          if (!alive) return;
          setConvJob(fresh);
          if (fresh.status === 'queued' || fresh.status === 'running') {
            poll();
          }
        } catch {
          if (alive) poll();
        }
      }, 1500);
    };
    poll();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [isJobOngoing, convJob]);

  const handleFormatChemistry = async () => {
    if (!rawText.trim() || chemBusy || disabled) return;
    setChemBusy(true);
    setChemBanner(null);
    try {
      const res = await StudioApi.formatChemistryText(rawText);
      onRawTextChange(res.text);
      setChemBanner(
        t('fp_chem_formatted', '{n} ta kimyoviy formula va belgi yangilandi').replace('{n}', String(res.replacements)),
      );
    } catch (e) {
      const apiErr = e as ApiError;
      setPreviewState({ key: previewKey, data: preview, error: apiErr?.message || t('err_retry_js') });
    } finally {
      setChemBusy(false);
    }
  };

  const handleSelectConverterFiles = (files: File[]) => {
    if (!files.length || convBusy || isJobOngoing) return;
    const invalid = files.some(
      (f) => !CONVERTER_ACCEPT.split(',').includes(f.name.toLowerCase().match(/\.[^.]+$/)?.[0] || ''),
    );
    if (invalid) {
      setConvErr(t('converter_unsupported_format', 'Qo‘llab-quvvatlanmaydigan fayl formati.'));
      return;
    }
    const totalBytes = files.reduce((s, f) => s + f.size, 0);
    if (files.length > 6 || totalBytes > MAX_UPLOAD_BYTES) {
      setConvErr(t('converter_file_too_large', 'Fayl hajmi 15 MB dan oshmasligi kerak.'));
      return;
    }
    // 1-click JSON manifest import for rash-manifest-1.0 files when handler is provided
    if (onRashManifestImport && files.length === 1 && files[0].name.toLowerCase().endsWith('.json')) {
      void files[0]
        .text()
        .then((raw) => {
          const parsedManifest = parseRashManifestJson(raw);
          setConvErr(null);
          setConvFiles([]);
          setConverterOpen(false);
          onRashManifestImport(parsedManifest);
        })
        .catch(() => {
          // Not a RASH manifest JSON — fall back to regular converter upload
          convReqKey.current = undefined;
          setConvFiles(files);
          setConvErr(null);
        });
      return;
    }
    convReqKey.current = undefined;
    setConvFiles(files);
    setConvErr(null);
  };

  const handleStartConversion = async () => {
    if ((!convFiles.length && !rawText.trim()) || convBusy || isJobOngoing) return;
    setConvBusy('upload');
    setConvErr(null);
    setConvReviewConfirmed(false);
    try {
      const fd = new FormData();
      convFiles.forEach((f) => fd.append('file', f));
      if (convKeyFile) fd.append('answer_key', convKeyFile);
      if (!convFiles.length && rawText.trim()) fd.append('text', rawText.trim());
      fd.append('subject', normalizedSubject);
      fd.append('mode', convMode);
      convReqKey.current ??= crypto.randomUUID();
      fd.append('request_key', convReqKey.current);
      const job = await Conversion.create(fd);
      setConvJob(job);
    } catch (e) {
      const apiErr = e as ApiError;
      setConvErr(t(`converter_${apiErr.code}`, apiErr.message || t('error')));
    } finally {
      setConvBusy(null);
    }
  };

  const handleReprocessPage = async (sourceId: number, page: number, pageMode?: 'ocr' | 'vision' | 'auto') => {
    if (!convJob || convBusy) return;
    setConvBusy('action');
    setConvErr(null);
    setConvReviewConfirmed(false);
    try {
      const updated = await Conversion.reprocess(convJob.id, sourceId, page, pageMode);
      setConvJob(updated);
    } catch (e) {
      const apiErr = e as ApiError;
      setConvErr(t(`converter_${apiErr.code}`, apiErr.message || t('error')));
    } finally {
      setConvBusy(null);
    }
  };

  const handleConverterHandoff = async () => {
    if (!convJob || !convReviewConfirmed || convBusy) return;
    setConvBusy('handoff');
    setConvErr(null);
    try {
      const res = await Conversion.handoff(convJob.id, {
        title: title.trim() || convJob.output?.test_title || undefined,
        subject: normalizedSubject,
        time_limit_minutes: timeLimitMinutes,
        assessment_category: assessmentCategory,
        review_confirmed: true,
      });
      if (onConverterHandoff) {
        onConverterHandoff(res);
      }
    } catch (e) {
      const apiErr = e as ApiError;
      setConvErr(t(`converter_${apiErr.code}`, apiErr.message || t('error')));
    } finally {
      setConvBusy(null);
    }
  };

  const jumpToDiagnostic = useCallback((issue: ValidationDiagnosticIssue) => {
    setMobilePane('right');
    const target = buildDiagnosticJumpTarget(issue, 'fast-paste');
    setHighlightedCardId(target.cardId);
    if (highlightTimer.current) window.clearTimeout(highlightTimer.current);
    highlightTimer.current = window.setTimeout(() => setHighlightedCardId(null), 2600);

    requestAnimationFrame(() => {
      const cardEl = document.getElementById(target.cardId);
      if (cardEl) {
        cardEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      const fieldEl = target.fieldElementId ? document.getElementById(target.fieldElementId) : null;
      if (fieldEl && typeof (fieldEl as HTMLElement).focus === 'function') {
        (fieldEl as HTMLElement).focus({ preventScroll: true });
      } else if (cardEl) {
        cardEl.focus({ preventScroll: true });
      }
    });
  }, []);

  const cards = useMemo(() => flattenPreviewCards(preview?.blocks ?? []), [preview?.blocks]);
  const maxChoiceCount = useMemo(() => {
    let maxOpts = rashMode ? 6 : 4;
    for (const b of preview?.blocks ?? []) {
      if (b.type === 'matching' && b.options.length > maxOpts) maxOpts = b.options.length;
      for (const q of b.questions ?? []) {
        if (q.options.length > maxOpts) maxOpts = q.options.length;
      }
    }
    return maxOpts;
  }, [preview?.blocks, rashMode]);
  const diagnostics = preview?.diagnostics;
  const recon = preview?.key_reconciliation;
  const readyCount = preview?.ready_count ?? diagnostics?.ready_count ?? 0;
  const issueCount = preview?.issue_count ?? diagnostics?.issue_count ?? 0;
  const hasConflicts = (recon?.conflicting_questions.length ?? 0) > 0;
  const loadSample = () => {
    const sample = SUBJECT_SAMPLES[normalizedSubject] ?? SUBJECT_SAMPLES.uzbek;
    onRawTextChange(sample.text);
    onAnswerKeyTextChange(sample.keys);
  };

  return (
    <div className="st-fast-paster">
      {/* Mobile pane switch (< 1024px) */}
      <div className="studio-pane-switch st-fast-paster__mobile-tabs" role="tablist" aria-label={t('fp_panes', 'Paster oynalari')}>
        <button
          type="button"
          role="tab"
          aria-selected={mobilePane === 'left'}
          className={mobilePane === 'left' ? 'is-on' : ''}
          onClick={() => setMobilePane('left')}
        >
          <ClipboardPaste size={15} aria-hidden="true" /> {t('fp_left_pane', 'Matn & Kalitlar')}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mobilePane === 'right'}
          className={mobilePane === 'right' ? 'is-on' : ''}
          onClick={() => setMobilePane('right')}
        >
          <Eye size={15} aria-hidden="true" /> {t('fp_right_pane', 'Jonli natija')} ({cards.length})
        </button>
      </div>

      <div className="st-fast-paster__grid">
        {/* LEFT PANE: Raw paste + Bulk Answer Key + Chemistry Formatter + Document Converter */}
        <section
          className={`st-card st-fast-paster__pane${mobilePane === 'right' ? ' is-hidden-mobile' : ''}`}
          aria-label={t('fp_left_pane', 'Matn va kalit kiritish')}
        >
          <div className="st-fast-paster__head">
            <div>
              <h2 className="st-fast-paster__title">
                <ClipboardPaste size={18} aria-hidden="true" /> {t('fp_title', 'Tezkor test kiritish')}
              </h2>
              <p className="muted small" style={{ margin: '2px 0 0' }}>
                {t('fp_subtitle', 'Word yoki Telegram matnini tashlang — 100ms ichida AI’siz aniq tahlil qilinadi.')}
              </p>
            </div>
            <button
              type="button"
              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
              disabled={disabled}
              onClick={loadSample}
            >
              <Sparkles size={14} aria-hidden="true" /> {t('fp_load_sample', 'Namuna')}
            </button>
          </div>

          {/* 5-Subject Pill Strip */}
          {onSubjectChange && (
            <div className="st-chip-row" role="group" aria-label={t('studio_subject', 'Fan')}>
              {STUDIO_SUBJECTS.map((subj) => (
                <button
                  key={subj}
                  type="button"
                  className={`st-chip${normalizedSubject === subj ? ' is-active' : ''}`}
                  disabled={disabled}
                  onClick={() => onSubjectChange(subj)}
                >
                  {t(`studio_subject_${subj}`, subj)}
                </button>
              ))}
            </div>
          )}

          {/* Section + Chemistry Auto-format Controls */}
          <div className="st-fast-paster__toolbar">
            {onSectionChange && (
              <label className="st-fast-paster__select-wrap">
                <span className="muted small">{t('studio_section', 'Bo‘lim')}</span>
                <select
                  value={section}
                  disabled={disabled}
                  onChange={(e) => onSectionChange(e.target.value as SectionCode)}
                >
                  <option value="GENERAL">{t('studio_section_general', 'Asosiy')}</option>
                  <option value="READING">{t('studio_section_reading', 'Reading / Matn')}</option>
                  <option value="LISTENING">{t('studio_section_listening', 'Listening')}</option>
                </select>
              </label>
            )}

            {showChemistryControls && (
              <button
                type="button"
                className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm"
                disabled={disabled || chemBusy || !rawText.trim()}
                onClick={() => void handleFormatChemistry()}
                title="H2SO4 → H₂SO₄, Fe3+ → Fe³⁺, -> → →, <=> → ⇌"
              >
                <FlaskConical size={14} aria-hidden="true" />{' '}
                {chemBusy ? t('loading', 'Yuklanmoqda...') : t('fp_chem_format_btn', 'Kimyo formulalarini formatlash')}
              </button>
            )}

            <button
              type="button"
              className={`st-btn-3d st-btn-3d--sm ${converterOpen ? 'st-btn-3d--amber' : 'st-btn-3d--neutral'}`}
              disabled={disabled}
              onClick={() => setConverterOpen((v) => !v)}
            >
              <Upload size={14} aria-hidden="true" /> {t('fp_converter_toggle', 'PDF / DOCX / Rasm yuklash')}
            </button>
          </div>

          {showChemistryControls && (
            <label className="st-fast-paster__check">
              <input
                type="checkbox"
                checked={autoFormatChem}
                disabled={disabled}
                onChange={(e) => setChemOverride(e.target.checked)}
              />
              <span>{t('fp_chem_auto_toggle', 'Kimyo formulalarini jonli ko‘rinishda avtomatik chiroyli qilish (H₂SO₄, Fe³⁺)')}</span>
            </label>
          )}

          {chemBanner && (
            <div className="studio-alert is-ok" role="status">
              <CheckCircle2 size={16} aria-hidden="true" /> <span>{chemBanner}</span>
            </div>
          )}

          {/* Embedded Phase 2A Document/Image Converter */}
          {converterOpen && (
            <div className="st-converter-box" aria-label={t('nav_converter', 'Hujjat konvertori')}>
              <div className="st-converter-box__top">
                <strong>
                  <ScanText size={16} aria-hidden="true" /> {t('fp_converter_heading', 'PDF / Word / Rasm Konvertori (Tekshiruv bilan)')}
                </strong>
                <span className="st-pill st-pill--amber">{t('fp_no_auto_publish', 'Avto-nashr yo‘q')}</span>
              </div>

              <div className="st-converter-box__controls">
                <input
                  ref={convFileInputRef}
                  type="file"
                  accept={CONVERTER_ACCEPT}
                  multiple
                  hidden
                  onChange={(e) => {
                    handleSelectConverterFiles(Array.from(e.target.files || []));
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                  disabled={Boolean(convBusy) || isJobOngoing}
                  onClick={() => convFileInputRef.current?.click()}
                >
                  <FileText size={14} aria-hidden="true" />{' '}
                  {convFiles.length
                    ? formatFastPasterFilesSelected(t('fp_files_selected', '{n} ta fayl tanlandi'), convFiles.length)
                    : t('converter_choose', 'PDF / DOCX / Rasm tanlang')}
                </button>

                <label className="st-converter-box__keyfile">
                  <span className="muted small">{t('next10_answer_key', 'Alohida kalit fayli (ixtiyoriy)')}</span>
                  <input
                    type="file"
                    accept={CONVERTER_KEY_ACCEPT}
                    disabled={Boolean(convBusy) || isJobOngoing}
                    onChange={(e) => setConvKeyFile(e.target.files?.[0])}
                  />
                </label>
              </div>

              {/* Explicit Mode Selection (auto, quick, ocr, vision) */}
              <div className="st-chip-row" role="group" aria-label={t('next10_mode', 'Rejim')}>
                {CONVERTER_MODES.map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`st-chip${convMode === m ? ' is-active' : ''}`}
                    disabled={Boolean(convBusy) || isJobOngoing || (m === 'vision' && convCaps?.vision === false)}
                    onClick={() => {
                      convReqKey.current = undefined;
                      setConvMode(m);
                    }}
                  >
                    {t(`next10_mode_${m}`, m.toUpperCase())}
                  </button>
                ))}
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <button
                  type="button"
                  className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                  disabled={Boolean(convBusy) || isJobOngoing || (!convFiles.length && !rawText.trim())}
                  onClick={() => void handleStartConversion()}
                >
                  <ScanText size={14} aria-hidden="true" />{' '}
                  {convBusy === 'upload' ? t('converter_processing', 'Ishlanmoqda...') : t('converter_import', 'Konvertatsiya qilish')}
                </button>
                {convFiles.length > 0 && (
                  <button
                    type="button"
                    className="btn sm ghost"
                    disabled={Boolean(convBusy) || isJobOngoing}
                    onClick={() => {
                      setConvFiles([]);
                      setConvKeyFile(undefined);
                    }}
                  >
                    {t('cancel', 'Bekor qilish')}
                  </button>
                )}
              </div>

              {convErr && (
                <div className="studio-alert is-bad" role="alert">
                  <AlertTriangle size={16} aria-hidden="true" /> <span>{convErr}</span>
                </div>
              )}

              {convJob && (
                <div className="st-converter-box__progress">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span className="st-pill st-pill--indigo">
                      #{convJob.id} · {t(`next10_job_${convJob.status}`, convJob.status)}
                    </span>
                    <span className="st-font-mono muted small">
                      {convJob.progress_percent ?? Math.round((convJob.completed_sources / Math.max(1, convJob.total_sources)) * 100)}%
                    </span>
                  </div>
                  <progress
                    value={convJob.progress_percent ?? convJob.completed_sources}
                    max={convJob.progress_percent !== undefined ? 100 : Math.max(1, convJob.total_sources)}
                  />

                  {/* Per-page checkpoint progress */}
                  {convJob.sources?.map((src) => (
                    <div key={src.id} className="st-converter-box__source">
                      <div className="small" style={{ fontWeight: 700 }}>
                        {src.filename} {src.total_pages > 0 ? `(${src.completed_pages}/${src.total_pages})` : ''}
                      </div>
                      {src.pages && src.pages.length > 0 && (
                        <div className="st-converter-box__pages">
                          {src.pages.map((pg) => (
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
                              {pg.page}-bet ({pg.status || (pg.ocr ? 'ocr' : 'ok')})
                              {src.can_reprocess && convJob.retries < 2 && (pg.status === 'failed' || pg.status === 'complete') && (
                                <button
                                  type="button"
                                  className="st-converter-box__retry"
                                  title={t('next10_reprocess_page', 'Sahifani qayta OCR qilish')}
                                  disabled={Boolean(convBusy)}
                                  onClick={() => void handleReprocessPage(src.id, pg.page, 'ocr')}
                                >
                                  <RefreshCw size={11} aria-hidden="true" />
                                </button>
                              )}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}

                  {/* Mandatory review confirmation before Studio handoff */}
                  {convJob.status === 'complete' && convJob.output && (
                    <div className="st-converter-box__handoff">
                      <p className="small" style={{ margin: 0 }}>
                        <strong>{convJob.output.questions_count}</strong> {t('converter_questions', 'ta savol')} ·{' '}
                        {t('fp_review_before_handoff', 'AI/OCR natijasi avtomatik nashr qilinmaydi — avval tekshirib tasdiqlang.')}
                      </p>
                      <label className="st-fast-paster__check">
                        <input
                          type="checkbox"
                          checked={convReviewConfirmed}
                          onChange={(e) => setConvReviewConfirmed(e.target.checked)}
                        />
                        <span>{t('fp_confirm_review_label', 'Savollar va kalitlarni ko‘rib chiqdim (Studio qoralamasiga o‘tkazish)')}</span>
                      </label>
                      <button
                        type="button"
                        className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                        disabled={!convReviewConfirmed || Boolean(convBusy)}
                        onClick={() => void handleConverterHandoff()}
                      >
                        {convBusy === 'handoff'
                          ? t('loading', 'Yuklanmoqda...')
                          : t('fp_handoff_btn', 'Tasdiqlash va Studio qoralamasiga o‘tkazish')}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Raw Text Paste Box */}
          <label className="studio-field" htmlFor="fp-raw-text">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <span>{t('fp_raw_text_label', 'Savollar matni (Word / Telegramdan nusxa)')}</span>
              <span className="st-font-mono muted small">{rawText.length} / 60000</span>
            </div>
            <textarea
              id="fp-raw-text"
              className="studio-mono st-fast-paster__textarea"
              rows={13}
              maxLength={60000}
              disabled={disabled}
              value={rawText}
              placeholder={t(
                'fp_raw_text_ph',
                '1. Savol matni...\nA) Variant 1\nB) Variant 2\nC) Variant 3\nD) Variant 4\n\n(Word, PDF yoki Telegramdan nusxalab tashlang)',
              )}
              onChange={(e) => onRawTextChange(e.target.value)}
            />
          </label>

          {/* Compact Bulk Answer-Key Input */}
          <label className="studio-field" htmlFor="fp-bulk-key">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <KeyRound size={14} aria-hidden="true" />
                {t('fp_bulk_key_label', 'Javob kalitlari (1-A, 2-B...)')}
              </span>
              {answerKeyText.trim() && (
                <button
                  type="button"
                  className="btn sm ghost"
                  disabled={disabled}
                  onClick={() => onAnswerKeyTextChange('')}
                >
                  <Trash2 size={12} aria-hidden="true" /> {t('fp_clear_keys', 'Kalitlarni tozalash')}
                </button>
              )}
            </div>
            <textarea
              id="fp-bulk-key"
              className="studio-mono st-fast-paster__keyinput"
              rows={2}
              maxLength={12000}
              disabled={disabled}
              value={answerKeyText}
              placeholder={t('fp_bulk_key_ph', '1-A, 2-B, 3-C, 4-D (yoki 1.A 2.B · kirillcha 1-А, 2-Б)')}
              onChange={(e) => onAnswerKeyTextChange(e.target.value)}
            />
          </label>
        </section>

        {/* RIGHT PANE: Real-Time Debounced Preview + Validation Pills + 1-Click Jump */}
        <section
          className={`st-card st-fast-paster__pane st-fast-paster__preview${mobilePane === 'left' ? ' is-hidden-mobile' : ''}`}
          aria-label={t('fp_right_pane', 'Jonli ko‘rish va diagnostika')}
        >
          {/* Top Validation Status Pills */}
          <div className="st-fast-paster__status-bar">
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="st-pill st-pill--emerald">
                {formatFastPasterReadyPill(t('fp_pill_ready', 'Tayyor: {n}'), readyCount)}
              </span>
              <span className={`st-pill ${issueCount > 0 ? 'st-pill--danger' : 'st-pill--neutral'}`}>
                {formatFastPasterIssuesPill(t('fp_pill_issues', 'Kalitsiz/Xato: {n}'), issueCount)}
              </span>
              {preview?.stats && (
                <span className="st-pill st-pill--indigo st-font-mono">
                  {preview.stats.elapsed_ms} ms
                </span>
              )}
              {previewLoading && (
                <span className="muted small" role="status">
                  {t('studio_parsing', 'Tahlil qilinmoqda...')}
                </span>
              )}
            </div>
          </div>

          {previewErr && (
            <div className="studio-alert is-bad" role="alert">
              <AlertTriangle size={16} aria-hidden="true" /> <span>{previewErr}</span>
            </div>
          )}

          {/* Explicit Key Reconciliation Alert (Missing / Conflicting — never guessed!) */}
          {recon?.provided && (recon.conflicting_questions.length > 0 || recon.invalid_key_options.length > 0 || recon.unmatched_keys.length > 0) && (
            <div className="studio-alert is-warn" role="status" style={{ flexDirection: 'column', gap: 4 }}>
              {recon.conflicting_questions.length > 0 && (
                <div>
                  <strong>{t('fp_conflict_title', 'Ziddiyatli javob kalitlari (avtomatik tanlanmadi)')}:</strong>{' '}
                  {recon.conflicting_questions.map((n) => `#${n}`).join(', ')}
                </div>
              )}
              {recon.invalid_key_options.length > 0 && (
                <div>
                  <strong>
                    {formatFastPasterInvalidKeyOpts(
                      t('fp_invalid_key_opts', 'Faqat berilgan variantlardan tanlang ({opts})'),
                      maxChoiceCount,
                    )}:
                  </strong>{' '}
                  {recon.invalid_key_options.map((n) => `#${n}`).join(', ')}
                </div>
              )}
              {recon.unmatched_keys.length > 0 && (
                <div>
                  <strong>{t('fp_unmatched_keys', 'Savoli topilmagan kalitlar')}:</strong>{' '}
                  {recon.unmatched_keys.map((n) => `#${n}`).join(', ')}
                </div>
              )}
            </div>
          )}

          {/* 1-Click Jump to Broken Item Diagnostic Strip */}
          {diagnostics && diagnostics.issues.length > 0 && (
            <div
              className="st-fast-paster__diagnostics"
              role="region"
              aria-label={formatFastPasterJumpHint(t('fp_jump_hint', 'Xato yoki kalitsiz savolga o‘tish uchun ustiga bosing:'))}
            >
              <span className="small muted" style={{ fontWeight: 700 }}>
                {formatFastPasterJumpHint(t('fp_jump_hint', 'Xato yoki kalitsiz savolga o‘tish uchun ustiga bosing:'))}
              </span>
              <div className="st-fast-paster__diag-pills">
                {diagnostics.issues.map((iss, idx) => {
                  const target = buildDiagnosticJumpTarget(iss, 'fast-paste');
                  return (
                    <button
                      key={`${iss.error_code}-${iss.question_number ?? idx}-${idx}`}
                      type="button"
                      className={`st-diag-btn is-${target.issueType}`}
                      onClick={() => jumpToDiagnostic(iss)}
                    >
                      {iss.question_number != null ? `#${iss.question_number}` : `B${Math.max(1, iss.block_index + 1)}`} ·{' '}
                      {t(`fp_err_${iss.error_code}`, iss.message)}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Parsed Question Cards */}
          <div className="st-fast-paster__cards">
            {!rawText.trim() ? (
              <div className="studio-empty">
                <p>{t('fp_empty_hint', 'Chap oynaga savollar matnini tashlang yoki namuna tugmasini bosing.')}</p>
              </div>
            ) : cards.length === 0 && !previewLoading ? (
              <div className="studio-empty">
                <p>{t('studio_parse_nothing', 'Matnda savollar topilmadi')}</p>
              </div>
            ) : (
              cards.map(({ itemIndex, blockIndex, questionIndex, block, question }) => {
                const targetId = `fp-card-item-${itemIndex}`;
                const summary = getCardDiagnosticSummary(diagnostics, recon, itemIndex, question.number);
                const isHighlighted = highlightedCardId === targetId;
                const answerVal = (question.answer || '').trim();
                const isWritten = block.type === 'written';
                const isMultipart = block.type === 'multipart';
                const mpAnsA = question.answers?.[0]?.trim() || '';
                const mpAnsB = question.answers?.[1]?.trim() || '';
                const hasCompleteAnswer = isMultipart ? Boolean(mpAnsA && mpAnsB) : Boolean(answerVal);
                const hasMcqChoices = block.type === 'mcq' && question.options.length > 0;
                const hasMatchingChoices = block.type === 'matching' && block.options.length > 0;
                const hasTfngChoices = block.type === 'tfng';
                const tfOptions = block.options.length ? block.options : ['TRUE', 'FALSE', 'NOT GIVEN'];
                const qChoices = hasMcqChoices ? question.options : hasMatchingChoices ? block.options : [];
                const selectedLetters = new Set(answerVal.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean));

                return (
                  <article
                    key={`${blockIndex}-${questionIndex}-${question.number}`}
                    id={targetId}
                    tabIndex={-1}
                    className={`st-fp-card${summary.hasConflict ? ' is-conflict' : summary.hasMissingKey || summary.hasInvalidKey ? ' is-missing' : summary.hasIssue ? ' is-error' : ' is-ready'}${isHighlighted ? ' is-highlighted' : ''}`}
                  >
                    <header className="st-fp-card__head">
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span className="st-pill st-pill--indigo st-font-mono">#{question.number}</span>
                        <span className="st-pill">{t(`studio_type_${block.type}`, block.type)}</span>
                      </div>
                      {isWritten ? (
                        <span className="st-pill st-pill--violet">{t('studio_type_written', 'Yozma ish')}</span>
                      ) : summary.hasConflict ? (
                        <span className="st-pill st-pill--danger">{t('fp_badge_conflict', 'Ziddiyatli kalit!')}</span>
                      ) : summary.hasInvalidKey ? (
                        <span className="st-pill st-pill--danger">{t('fp_badge_invalid_key', 'Noto‘g‘ri kalit')}</span>
                      ) : summary.hasMissingKey || !hasCompleteAnswer ? (
                        <span className="st-pill st-pill--amber">{t('fp_badge_missing', 'Kalitsiz')}</span>
                      ) : (
                        <span className="st-pill st-pill--emerald">
                          {t('fp_badge_key', 'Javob')}: {isMultipart ? `${mpAnsA} / ${mpAnsB}` : answerVal}
                        </span>
                      )}
                    </header>

                    {block.passage && questionIndex === 0 && (
                      <p className="st-fp-card__passage">{block.passage}</p>
                    )}

                    <p
                      id={`${targetId}-field-text`}
                      tabIndex={-1}
                      className={`st-fp-card__stem${summary.hasEmptyText ? ' is-empty-warn' : ''}`}
                      style={{ whiteSpace: 'pre-line' }}
                    >
                      {question.text || t('fp_missing_stem', '(Savol matni kiritilmagan)')}
                    </p>

                    {hasMcqChoices || hasMatchingChoices ? (
                      <div id={`${targetId}-field-answer`} tabIndex={-1} className="st-fp-card__opts">
                        {qChoices.map((opt, oi) => {
                          const letter = LETTERS[oi];
                          const isCorrect = selectedLetters.has(letter);
                          return (
                            <button
                              key={oi}
                              type="button"
                              disabled={disabled}
                              className={`st-fp-opt${isCorrect ? ' is-correct' : ''}`}
                              onClick={() =>
                                onAnswerKeyTextChange(
                                  upsertBulkAnswerKeyEntry(answerKeyText, question.number, letter),
                                )
                              }
                            >
                              <span className="st-fp-opt__letter">{letter}</span>
                              <span className="st-fp-opt__text">{opt || '…'}</span>
                            </button>
                          );
                        })}
                      </div>
                    ) : hasTfngChoices ? (
                      <div id={`${targetId}-field-answer`} tabIndex={-1} className="st-fp-card__opts">
                        {tfOptions.map((label) => {
                          const isCorrect = answerVal.toUpperCase() === label.toUpperCase();
                          return (
                            <button
                              key={label}
                              type="button"
                              disabled={disabled}
                              className={`st-fp-opt${isCorrect ? ' is-correct' : ''}`}
                              onClick={() =>
                                onAnswerKeyTextChange(
                                  upsertBulkAnswerKeyEntry(answerKeyText, question.number, label),
                                )
                              }
                            >
                              <span className="st-fp-opt__text">{label}</span>
                            </button>
                          );
                        })}
                      </div>
                    ) : isMultipart ? (
                      <div id={`${targetId}-field-answer`} tabIndex={-1} style={{ display: 'grid', gap: 8, marginTop: 6 }}>
                        {(['a', 'b'] as const).map((sub, sIdx) => (
                          <label key={sub} className="studio-field" style={{ margin: 0 }}>
                            <span className="small muted">
                              <strong>{question.number}{sub})</strong> {question.subparts?.[sIdx] || ''}
                            </span>
                            <input
                              type="text"
                              value={sIdx === 0 ? mpAnsA : mpAnsB}
                              disabled={disabled}
                              placeholder={`${question.number}${sub} ${t('studio_short_ph', 'Javob kalitini kiriting...')}`}
                              onChange={(e) =>
                                onAnswerKeyTextChange(
                                  upsertBulkAnswerKeyEntry(answerKeyText, question.number, e.target.value, sub),
                                )
                              }
                            />
                          </label>
                        ))}
                      </div>
                    ) : !isWritten ? (
                      <label className="studio-field" style={{ marginTop: 6 }}>
                        <span className="small muted">{t('studio_correct', 'To‘g‘ri javob')}</span>
                        <input
                          id={`${targetId}-field-answer`}
                          type="text"
                          value={answerVal}
                          disabled={disabled}
                          placeholder={t('studio_short_ph', 'Javob kalitini kiriting...')}
                          onChange={(e) =>
                            onAnswerKeyTextChange(
                              upsertBulkAnswerKeyEntry(answerKeyText, question.number, e.target.value),
                            )
                          }
                        />
                      </label>
                    ) : null}

                    {summary.issues.length > 0 && (
                      <ul className="st-fp-card__issues">
                        {summary.issues.map((iss, k) => (
                          <li key={k}>{t(`fp_err_${iss.error_code}`, iss.message)}</li>
                        ))}
                      </ul>
                    )}
                  </article>
                );
              })
            )}
          </div>

          {/* Footer Action Slot */}
          {renderActions && (
            <div className="st-fast-paster__footer">
              {renderActions({
                preview,
                blocks: preview?.blocks ?? [],
                hasIssues: issueCount > 0,
                hasConflicts,
                readyCount,
                issueCount,
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
