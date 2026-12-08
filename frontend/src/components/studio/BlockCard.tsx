import { useRef, useState, type ClipboardEvent } from 'react';
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronUp,
  Copy,
  GripVertical,
  ImagePlus,
  Music,
  Plus,
  Trash2,
  X,
} from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import { validateClipboardImageFile } from '../../lib/fastPaster';
import {
  BLOCK_TYPES,
  LETTERS,
  SECTION_CODES,
  StudioApi,
  TF_LABELS,
  TOPICS_BY_SUBJECT,
  YN_LABELS,
  convertBlock,
  gapQuestions,
  toggleCorrectChoice,
  type BlockType,
  type SectionCode,
  type StudioBlock,
  type StudioIssue,
  type StudioQuestion,
} from '../../lib/studio';

interface Props {
  block: StudioBlock;
  index: number;
  count: number;
  issues: StudioIssue[];
  nextNumber: number;
  onChange: (b: StudioBlock) => void;
  onRemove: () => void;
  onMove: (dir: -1 | 1) => void;
  /** Test subject; decides which topic list is offered across all 5 subjects. */
  subject?: string;
  /** Optional dynamic topics list from /teacher/studio/templates/ */
  topics?: readonly string[];
  /** Saved test ID for clipboard image & server-backed question actions */
  testId?: number;
  /** Test-wide selection state for bulk edit */
  selectedNumbers?: Set<number>;
  onToggleSelectNumber?: (questionNumber: number) => void;
  /** Optional server-backed duplicate & reorder hooks */
  onDuplicateQuestion?: (questionNumber: number) => void;
  highlightedCardId?: string | null;
}

const FORMULA_SYMBOLS = [
  '₂', '₃', '₄', '⁺', '⁻', '²⁺', '³⁺', '²⁻', '³⁻', '→', '⇌', 'Δ', '℃', '²', '³', 'π', '√', '±', 'α', 'β', 'γ', '≈', '≠', '≤', '≥',
];

const has = (issues: StudioIssue[], code: string, number: number | null = null, option: number | null = null) =>
  issues.some((i) => i.code === code && i.number === number && (option === null || i.option === option));

function extractPastedImageFile(e: ClipboardEvent<HTMLElement>): File | null {
  const items = e.clipboardData?.items;
  if (items) {
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i];
      if (item.kind === 'file' && item.type.startsWith('image/')) {
        const f = item.getAsFile();
        if (f) return f;
      }
    }
  }
  const files = e.clipboardData?.files;
  if (files && files.length > 0 && files[0].type.startsWith('image/')) {
    return files[0];
  }
  return null;
}

/** Smart Builder 3.0 Block Card: 5-subject topics, Ctrl+V clipboard images, multipart, drag/keyboard reorder & bulk select. */
export default function BlockCard({
  block,
  index,
  count,
  issues,
  nextNumber,
  onChange,
  onRemove,
  onMove,
  subject,
  topics,
  testId,
  selectedNumbers,
  onToggleSelectNumber,
  onDuplicateQuestion,
  highlightedCardId,
}: Props) {
  const { t } = useLang();
  const [uploading, setUploading] = useState<'audio' | 'image' | string | null>(null);
  const [uploadErr, setUploadErr] = useState<string | null>(null);
  const audioRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);
  const qImageInputRefs = useRef<Record<number, HTMLInputElement | null>>({});
  const rootRef = useRef<HTMLElement>(null);
  const formulaTarget = useRef<{ field: HTMLInputElement | HTMLTextAreaElement; number: number; option?: number } | null>(null);

  const set = (patch: Partial<StudioBlock>) => onChange({ ...block, ...patch });
  const setQ = (qi: number, patch: Partial<StudioQuestion>) =>
    set({ questions: block.questions.map((q, i) => (i === qi ? { ...q, ...patch } : q)) });

  const subjectTopics = topics ?? (subject ? TOPICS_BY_SUBJECT[subject] : undefined);

  function insertSymbol(symbol: string) {
    const target = formulaTarget.current;
    const qIndex = block.questions.findIndex(({ number }) => number === target?.number);
    if (!target || !target.field.isConnected || qIndex === -1) return;
    const { field, option } = target;
    const start = field.selectionStart ?? field.value.length;
    const end = field.selectionEnd ?? start;
    const value = `${field.value.slice(0, start)}${symbol}${field.value.slice(end)}`;
    const question = block.questions[qIndex];
    setQ(
      qIndex,
      option === undefined
        ? { text: value }
        : {
            options: question.options.map((choice, position) => (position === option ? value : choice)),
          },
    );
    requestAnimationFrame(() => {
      field.focus();
      field.setSelectionRange(start + symbol.length, start + symbol.length);
    });
  }

  const addQuestion = (focus = true) => {
    const q: StudioQuestion = {
      number: nextNumber,
      text: '',
      options: block.type === 'mcq' ? Array(Math.max(block.questions.at(-1)?.options.length ?? 4, 2)).fill('') : [],
      answer: '',
      ...(block.type === 'multipart' ? { subparts: ['', ''], answers: ['', ''] } : {}),
    };
    set({ questions: [...block.questions, q] });
    if (focus) {
      requestAnimationFrame(() => {
        const inputs = rootRef.current?.querySelectorAll<HTMLTextAreaElement>('.studio-q__text');
        inputs?.[inputs.length - 1]?.focus();
      });
    }
  };

  const duplicateQuestion = (qi: number) => {
    const orig = block.questions[qi];
    if (!orig) return;
    if (onDuplicateQuestion) {
      onDuplicateQuestion(orig.number);
      return;
    }
    const dup: StudioQuestion = {
      ...orig,
      id: undefined,
      number: nextNumber,
      options: [...orig.options],
      option_images: orig.option_images ? [...orig.option_images] : undefined,
      option_image_urls: orig.option_image_urls ? [...orig.option_image_urls] : undefined,
      subparts: orig.subparts ? [...orig.subparts] : undefined,
      answers: orig.answers ? [...orig.answers] : undefined,
    };
    const nextQs = [...block.questions];
    nextQs.splice(qi + 1, 0, dup);
    set({ questions: nextQs });
  };

  const reorderQuestion = (from: number, to: number) => {
    if (from === to || to < 0 || to >= block.questions.length) return;
    const nextQs = [...block.questions];
    const [moved] = nextQs.splice(from, 1);
    nextQs.splice(to, 0, moved);
    const numbers = block.questions.map((q) => q.number);
    set({ questions: nextQs.map((q, i) => ({ ...q, number: numbers[i] })) });
    setSelected((prev) => (prev.size ? new Set() : prev));
    setAnnounce(t('studio_moved_to').replace('{n}', String(to + 1)));
  };
  const moveQuestion = (qi: number, dir: -1 | 1) => reorderQuestion(qi, qi + dir);

  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkPoints, setBulkPoints] = useState('');
  const [announce, setAnnounce] = useState('');

  const toggleSelected = (qi: number, qNum: number) => {
    if (onToggleSelectNumber) {
      onToggleSelectNumber(qNum);
    }
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(qi)) next.delete(qi);
      else next.add(qi);
      return next;
    });
  };

  const bulkDelete = () => {
    if (selected.size >= block.questions.length) return;
    set({ questions: block.questions.filter((_, i) => !selected.has(i)) });
    setSelected(new Set());
  };
  const bulkDuplicate = () => {
    let n = nextNumber;
    const copies = block.questions
      .filter((_, i) => selected.has(i))
      .map((q) => ({ ...q, id: undefined, options: [...q.options], number: n++ }));
    set({ questions: [...block.questions, ...copies] });
    setSelected(new Set());
  };
  const bulkSetPoints = () => {
    const points = Number(bulkPoints);
    if (!Number.isFinite(points) || points < 1 || points > 100) return;
    set({ questions: block.questions.map((q, i) => (selected.has(i) ? { ...q, points } : q)) });
    setSelected(new Set());
    setBulkPoints('');
  };
  const bulkClearAnswers = () => {
    set({ questions: block.questions.map((q, i) => (selected.has(i) ? { ...q, answer: '' } : q)) });
    setSelected(new Set());
  };

  const uploadBlockMedia = async (file: File | undefined, kind: 'audio' | 'image') => {
    if (!file) return;
    setUploading(kind);
    setUploadErr(null);
    try {
      const res = await StudioApi.uploadMedia(file, kind);
      set(kind === 'audio' ? { audio_path: res.path, audio_url: res.url } : { image_path: res.path, image_url: res.url });
    } catch (e) {
      const code = (e as { code?: string }).code;
      setUploadErr(code ? t(`studio_err_${code}`, e instanceof Error ? e.message : t('err_retry_js')) : e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setUploading(null);
    }
  };

  const uploadClipboardForTarget = async (
    file: File,
    target: 'question' | 'option' | 'block',
    qi?: number,
    oi?: number,
  ) => {
    const check = validateClipboardImageFile(file);
    if (!check.ok) {
      setUploadErr(t(`studio_err_${check.errorCode}`, check.errorCode === 'media_too_large' ? 'Rasm hajmi 5 MB dan oshmasligi kerak.' : 'Faqat PNG, JPG yoki WEBP rasm ruxsat etiladi.'));
      return;
    }
    const busyKey = `${target}:${qi ?? 'b'}:${oi ?? 'q'}`;
    setUploading(busyKey);
    setUploadErr(null);
    try {
      const res = await StudioApi.uploadClipboardImage(file, { test_id: testId, target });
      if (target === 'block') {
        set({ image_path: res.path, image_url: res.url });
      } else if (target === 'question' && qi !== undefined) {
        setQ(qi, { image_path: res.path, image_url: res.url });
      } else if (target === 'option' && qi !== undefined && oi !== undefined) {
        const question = block.questions[qi];
        const nextPaths = [...(question.option_images ?? question.options.map(() => ''))];
        const nextUrls = [...(question.option_image_urls ?? question.options.map(() => ''))];
        while (nextPaths.length <= oi) nextPaths.push('');
        while (nextUrls.length <= oi) nextUrls.push('');
        nextPaths[oi] = res.path;
        nextUrls[oi] = res.url;
        setQ(qi, { option_images: nextPaths, option_image_urls: nextUrls });
      }
    } catch (e) {
      const code = (e as { code?: string }).code;
      setUploadErr(code ? t(`studio_err_${code}`, e instanceof Error ? e.message : t('err_retry_js')) : e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setUploading(null);
    }
  };

  const handlePasteMedia = (
    e: ClipboardEvent<HTMLElement>,
    target: 'question' | 'option' | 'block',
    qi?: number,
    oi?: number,
  ) => {
    const file = extractPastedImageFile(e);
    if (!file) return;
    e.preventDefault();
    e.stopPropagation();
    void uploadClipboardForTarget(file, target, qi, oi);
  };

  const blockIssue = (code: string) => has(issues, code);
  const gapQs = block.type === 'gap' ? gapQuestions(block.gap_text) : [];
  const tfLabels = block.options[0] === 'YES' ? YN_LABELS : TF_LABELS;

  return (
    <section
      ref={rootRef}
      className={`st-card studio-block${issues.length ? ' has-issues' : ''}`}
      id={`studio-block-${index}`}
      tabIndex={-1}
      aria-label={`${t('studio_block')} ${index + 1}`}
      onPaste={(e) => handlePasteMedia(e, 'block')}
    >
      <header className="studio-block__head">
        <span className="studio-block__num">{index + 1}</span>
        <select
          aria-label={t('studio_block_type')}
          value={block.type}
          onChange={(e) => onChange(convertBlock(block, e.target.value as BlockType))}
        >
          {BLOCK_TYPES.map((bt) => (
            <option key={bt} value={bt}>
              {t(`studio_type_${bt}`, bt)}
            </option>
          ))}
        </select>
        <select
          aria-label={t('studio_section')}
          value={block.section}
          onChange={(e) => set({ section: e.target.value as SectionCode })}
        >
          {SECTION_CODES.map((s) => (
            <option key={s} value={s}>
              {t(`studio_section_${s.toLowerCase()}`)}
            </option>
          ))}
        </select>
        <div className="studio-block__tools">
          <button type="button" className="studio-icon" onClick={() => onMove(-1)} disabled={index === 0} aria-label={t('studio_move_up')}>
            <ArrowUp size={16} aria-hidden="true" />
          </button>
          <button type="button" className="studio-icon" onClick={() => onMove(1)} disabled={index === count - 1} aria-label={t('studio_move_down')}>
            <ArrowDown size={16} aria-hidden="true" />
          </button>
          <button type="button" className="studio-icon is-danger" onClick={onRemove} aria-label={t('studio_remove_block')}>
            <Trash2 size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      {(blockIssue('no_questions') || blockIssue('gap_no_markers') || blockIssue('too_few_options')) && (
        <ul className="studio-block__issues">
          {['no_questions', 'gap_no_markers', 'too_few_options']
            .filter((c) => blockIssue(c))
            .map((c) => (
              <li key={c}>{t(`studio_issue_${c}`, c)}</li>
            ))}
        </ul>
      )}

      <div className="studio-grid2">
        <label className="studio-field">
          <span>{t('studio_block_title')}</span>
          <input value={block.title} onChange={(e) => set({ title: e.target.value })} maxLength={255} />
        </label>
        <label className="studio-field">
          <span>{t('studio_instructions')}</span>
          <input value={block.instructions} onChange={(e) => set({ instructions: e.target.value })} maxLength={3000} />
        </label>
      </div>

      {subjectTopics && subjectTopics.length > 0 && (
        <label className="studio-field">
          <span>{t('studio_topic', 'Mavzu (tahlil uchun)')}</span>
          <select value={block.topic ?? ''} onChange={(e) => set({ topic: e.target.value })}>
            <option value="">{t('studio_topic_none', '— tanlanmagan —')}</option>
            {subjectTopics.map((code) => (
              <option key={code} value={code}>
                {t(`topic_${code}`, code)}
              </option>
            ))}
          </select>
        </label>
      )}

      <label className="studio-field">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
          <span>{t('studio_passage')}</span>
          {block.stimulus_ref && (
            <span className="st-pill st-pill--indigo st-font-mono">{block.stimulus_ref}</span>
          )}
        </div>
        <textarea
          rows={block.passage ? 4 : 2}
          value={block.passage}
          placeholder={t('studio_passage_ph')}
          onChange={(e) => set({ passage: e.target.value })}
        />
      </label>

      {block.section === 'LISTENING' && (
        <div className="studio-grid2">
          <label className="studio-field">
            <span>{t('sb_audio_limit', 'Audio tinglash limiti (0 = cheklovsiz)')}</span>
            <input
              type="number"
              min={0}
              max={10}
              value={block.audio_play_limit ?? 0}
              onChange={(e) => set({ audio_play_limit: Math.max(0, Math.min(10, Number(e.target.value) || 0)) })}
            />
          </label>
          <label className="studio-field">
            <span>{t('sb_transcript', 'Audio transkripti (ixtiyoriy)')}</span>
            <input
              value={block.transcript ?? ''}
              onChange={(e) => set({ transcript: e.target.value })}
              placeholder={t('sb_transcript_ph', 'Audio matni...')}
            />
          </label>
        </div>
      )}

      <div className="studio-media">
        <input
          ref={audioRef}
          type="file"
          accept=".mp3,.m4a,.wav,.ogg,audio/*"
          hidden
          onChange={(e) => {
            void uploadBlockMedia(e.target.files?.[0], 'audio');
            e.target.value = '';
          }}
        />
        <input
          ref={imageRef}
          type="file"
          accept=".png,.jpg,.jpeg,.webp"
          hidden
          onChange={(e) => {
            void uploadBlockMedia(e.target.files?.[0], 'image');
            e.target.value = '';
          }}
        />
        <button
          type="button"
          className={`btn sm${blockIssue('audio_missing') ? ' is-invalid' : ''}`}
          onClick={() => audioRef.current?.click()}
          disabled={uploading !== null}
        >
          <Music size={14} aria-hidden="true" /> {uploading === 'audio' ? t('studio_uploading') : t('studio_audio_upload')}
        </button>
        {block.audio_path && (
          <span className="studio-chip">
            {t('studio_audio_linked')}
            <button type="button" aria-label={t('studio_remove_media')} onClick={() => set({ audio_path: '', audio_url: '' })}>
              <X size={12} aria-hidden="true" />
            </button>
          </span>
        )}
        <button type="button" className="btn sm" onClick={() => imageRef.current?.click()} disabled={uploading !== null}>
          <ImagePlus size={14} aria-hidden="true" /> {uploading === 'image' ? t('studio_uploading') : t('studio_image_upload')}
        </button>
        {block.image_path && (
          <span className="studio-chip">
            {t('studio_image_linked')}
            <button type="button" aria-label={t('studio_remove_media')} onClick={() => set({ image_path: '', image_url: '' })}>
              <X size={12} aria-hidden="true" />
            </button>
          </span>
        )}
        <span className="muted small">{t('sb_ctrl_v_hint', 'Ctrl+V: rasm/diagramma yopishtirish')}</span>
        {blockIssue('audio_missing') && <span className="studio-err-text">{t('studio_issue_audio_missing')}</span>}
        {uploadErr && <span className="studio-err-text" role="alert">{uploadErr}</span>}
      </div>

      {block.image_url && (
        <div className="st-clipboard-preview">
          <img src={block.image_url} alt={block.title || t('studio_image_linked')} />
          <button
            type="button"
            className="studio-icon is-danger"
            aria-label={t('studio_remove_media')}
            onClick={() => set({ image_path: '', image_url: '' })}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}

      {block.type === 'tfng' && (
        <label className="studio-field studio-field--inline">
          <span>{t('studio_tf_labels')}</span>
          <select
            value={tfLabels[0]}
            onChange={(e) =>
              set({
                options: e.target.value === 'YES' ? [...YN_LABELS] : [...TF_LABELS],
                questions: block.questions.map((q) => ({ ...q, answer: '' })),
              })
            }
          >
            <option value="TRUE">{TF_LABELS.join(' / ')}</option>
            <option value="YES">{YN_LABELS.join(' / ')}</option>
          </select>
        </label>
      )}

      {block.type === 'matching' && (
        <fieldset className="studio-options">
          <legend>{t('studio_shared_options')}</legend>
          {block.options.map((o, oi) => (
            <div key={oi} className="studio-opt">
              <span className="studio-opt__letter">{LETTERS[oi]}</span>
              <input
                className={has(issues, 'empty_option', null, oi) ? 'is-invalid' : ''}
                value={o}
                aria-label={`${t('studio_option')} ${LETTERS[oi]}`}
                onChange={(e) => set({ options: block.options.map((x, i) => (i === oi ? e.target.value : x)) })}
              />
              <button
                type="button"
                className="studio-icon"
                aria-label={t('studio_remove_option')}
                onClick={() => set({ options: block.options.filter((_, i) => i !== oi) })}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          ))}
          {block.options.length < 12 && (
            <button type="button" className="btn sm ghost" onClick={() => set({ options: [...block.options, ''] })}>
              <Plus size={14} aria-hidden="true" /> {t('studio_add_option')}
            </button>
          )}
        </fieldset>
      )}

      {block.type === 'gap' ? (
        <div className="studio-field">
          <label htmlFor={`gap-${index}`}>
            <span>{t('studio_gap_text')}</span>
          </label>
          <textarea
            id={`gap-${index}`}
            rows={5}
            className={`studio-mono${blockIssue('gap_no_markers') ? ' is-invalid' : ''}`}
            value={block.gap_text}
            placeholder={t('studio_gap_ph')}
            onChange={(e) => set({ gap_text: e.target.value, questions: gapQuestions(e.target.value) })}
          />
          <p className="studio-hint">{t('studio_gap_hint')}</p>
          {gapQs.length > 0 && (
            <ul className="studio-gaplist">
              {gapQs.map((q) => (
                <li
                  key={q.number}
                  className={has(issues, 'missing_answer', q.number) || has(issues, 'duplicate_number', q.number) ? 'is-invalid' : ''}
                >
                  <b>{q.number}</b> {q.answer ? q.answer.split('|').join(' / ') : t('studio_no_answer')}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <>
          <p className="sr-only" aria-live="polite">
            {announce}
          </p>
          {selected.size > 0 && (
            <div className="studio-bulk" role="toolbar" aria-label={t('studio_bulk_label')}>
              <strong>{t('studio_bulk_selected').replace('{n}', String(selected.size))}</strong>
              <label className="studio-bulk__points">
                {t('studio_q_points')}
                <input type="number" min={1} max={100} value={bulkPoints} onChange={(e) => setBulkPoints(e.target.value)} />
              </label>
              <button type="button" className="btn sm" onClick={bulkSetPoints} disabled={!bulkPoints}>
                {t('studio_bulk_points')}
              </button>
              <button type="button" className="btn sm" onClick={bulkDuplicate}>
                {t('studio_bulk_duplicate')}
              </button>
              <button type="button" className="btn sm" onClick={bulkClearAnswers}>
                {t('studio_bulk_clear')}
              </button>
              <button type="button" className="btn sm danger" onClick={bulkDelete} disabled={selected.size >= block.questions.length}>
                {t('studio_bulk_delete')}
              </button>
              <button type="button" className="btn sm ghost" onClick={() => setSelected(new Set())}>
                {t('cancel')}
              </button>
            </div>
          )}
          {subject === 'chemistry' && block.questions.length > 0 && (
            <details className="studio-formula">
              <summary>{t('next93_formula_symbols')}</summary>
              <p className="muted small">{t('next93_formula_target')}</p>
              <div>
                {FORMULA_SYMBOLS.map((symbol) => (
                  <button key={symbol} className="btn secondary sm" type="button" onClick={() => insertSymbol(symbol)}>
                    {symbol}
                  </button>
                ))}
              </div>
            </details>
          )}
          <ol className="studio-qs">
            {block.questions.map((q, qi) => {
              const cardId = `studio-q-${index}-${qi}`;
              const missing = has(issues, 'missing_answer', q.number);
              const multipleAnswers = q.multiple_answers ?? q.answer.includes(',');
              const correctChoices = q.answer.split(',');
              const isSelected = selected.has(qi) || Boolean(selectedNumbers?.has(q.number));
              const isHighlighted = highlightedCardId === cardId;
              const qImgUrl = q.image_url || '';
              const qSubparts = q.subparts ?? ['', ''];
              const qAnswers = q.answers ?? (q.answer ? q.answer.split('|') : ['', '']);

              return (
                <li
                  key={qi}
                  id={cardId}
                  tabIndex={-1}
                  className={`studio-q${missing || has(issues, 'duplicate_number', q.number) ? ' has-issue' : ''}${dragOver === qi ? ' is-drop' : ''}${isSelected ? ' is-selected' : ''}${isHighlighted ? ' is-highlighted' : ''}`}
                  onDragOver={(e) => {
                    if (dragFrom !== null) {
                      e.preventDefault();
                      setDragOver(qi);
                    }
                  }}
                  onDragLeave={() => setDragOver((v) => (v === qi ? null : v))}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (dragFrom !== null) reorderQuestion(dragFrom, qi);
                    setDragFrom(null);
                    setDragOver(null);
                  }}
                >
                  <div className="studio-q__row">
                    <input
                      type="checkbox"
                      className="studio-q__select"
                      checked={isSelected}
                      onChange={() => toggleSelected(qi, q.number)}
                      aria-label={t('studio_select_q').replace('{n}', String(q.number))}
                    />
                    <button
                      type="button"
                      className="studio-icon studio-q__grip"
                      draggable
                      onDragStart={(e) => {
                        setDragFrom(qi);
                        e.dataTransfer.effectAllowed = 'move';
                        e.dataTransfer.setData('text/plain', String(qi));
                      }}
                      onDragEnd={() => {
                        setDragFrom(null);
                        setDragOver(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
                          e.preventDefault();
                          const to = qi + (e.key === 'ArrowUp' ? -1 : 1);
                          reorderQuestion(qi, to);
                          requestAnimationFrame(() => {
                            rootRef.current?.querySelectorAll<HTMLButtonElement>('.studio-q__grip')[to]?.focus();
                          });
                        }
                      }}
                      aria-label={t('studio_reorder_handle').replace('{n}', String(q.number))}
                      aria-roledescription={t('studio_reorder_role')}
                    >
                      <GripVertical size={14} aria-hidden="true" />
                    </button>
                    <input
                      className={`studio-q__num${has(issues, 'duplicate_number', q.number) ? ' is-invalid' : ''}`}
                      type="number"
                      min={1}
                      max={999}
                      aria-label={t('studio_q_number')}
                      value={q.number}
                      onChange={(e) => setQ(qi, { number: Number(e.target.value) || 0 })}
                    />
                    <textarea
                      id={`${cardId}-field-text`}
                      className={`studio-q__text${has(issues, 'empty_question', q.number) ? ' is-invalid' : ''}`}
                      rows={1}
                      aria-label={`${t('studio_q_text')} ${q.number}`}
                      placeholder={t(block.type === 'matching' ? 'studio_prompt_ph' : 'studio_q_ph')}
                      value={q.text}
                      onPaste={(e) => handlePasteMedia(e, 'question', qi)}
                      onFocus={(event) => {
                        if (subject === 'chemistry') formulaTarget.current = { field: event.currentTarget, number: q.number };
                      }}
                      onChange={(e) => setQ(qi, { text: e.target.value })}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && !e.shiftKey && qi === block.questions.length - 1) {
                          e.preventDefault();
                          addQuestion();
                        }
                      }}
                    />
                    <div className="studio-q__actions" style={{ display: 'flex', gap: 2, alignItems: 'center' }}>
                      <input
                        ref={(el) => {
                          qImageInputRefs.current[qi] = el;
                        }}
                        type="file"
                        accept=".png,.jpg,.jpeg,.webp"
                        hidden
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = '';
                          if (file) void uploadClipboardForTarget(file, 'question', qi);
                        }}
                      />
                      <button
                        type="button"
                        className="studio-icon"
                        title={t('sb_attach_q_image', 'Savolga rasm biriktirish (yoki Ctrl+V)')}
                        aria-label={t('sb_attach_q_image', 'Savolga rasm biriktirish')}
                        disabled={uploading !== null}
                        onClick={() => qImageInputRefs.current[qi]?.click()}
                      >
                        <ImagePlus size={14} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className="studio-icon"
                        disabled={qi === 0}
                        aria-label={t('studio_move_up', 'Yuqoriga')}
                        onClick={() => moveQuestion(qi, -1)}
                      >
                        <ChevronUp size={14} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className="studio-icon"
                        disabled={qi === block.questions.length - 1}
                        aria-label={t('studio_move_down', 'Pastga')}
                        onClick={() => moveQuestion(qi, 1)}
                      >
                        <ChevronDown size={14} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className="studio-icon"
                        aria-label={t('studio_duplicate', 'Nusxalash')}
                        onClick={() => duplicateQuestion(qi)}
                      >
                        <Copy size={14} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className="studio-icon is-danger"
                        aria-label={t('studio_remove_question')}
                        onClick={() => set({ questions: block.questions.filter((_, i) => i !== qi) })}
                      >
                        <X size={14} aria-hidden="true" />
                      </button>
                    </div>
                  </div>

                  {/* Per-Question Clipboard Image Preview */}
                  {(qImgUrl || q.image_path) && (
                    <div className="st-clipboard-preview">
                      {qImgUrl ? (
                        <img src={qImgUrl} alt={`${t('cd_question', 'Savol')} ${q.number}`} />
                      ) : (
                        <span className="st-pill st-pill--emerald">{q.image_path}</span>
                      )}
                      <button
                        type="button"
                        className="studio-icon is-danger"
                        aria-label={t('studio_remove_media')}
                        onClick={() => setQ(qi, { image_path: '', image_url: '' })}
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                    </div>
                  )}

                  {/* Question Table Preview (Chemistry / Science) */}
                  {q.table && q.table.headers?.length > 0 && (
                    <div className="table-wrap" style={{ marginTop: 6 }}>
                      <table className="data" style={{ fontSize: '0.8rem' }}>
                        <thead>
                          <tr>
                            {q.table.headers.map((h, hi) => (
                              <th key={hi}>{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {(q.table.rows || []).map((row, ri) => (
                            <tr key={ri}>
                              {row.map((cell, ci) => (
                                <td key={ci}>{cell}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {block.type === 'mcq' && (
                    <div id={`${cardId}-field-options`} className="studio-q__opts">
                      <label className="studio-hint">
                        <input
                          type="checkbox"
                          checked={multipleAnswers}
                          onChange={(e) =>
                            setQ(qi, {
                              multiple_answers: e.target.checked,
                              answer: e.target.checked ? q.answer : correctChoices[0],
                            })
                          }
                        />{' '}
                        {t('studio_multiple_correct')}
                      </label>
                      <div id={`${cardId}-field-answer`} role={multipleAnswers ? 'group' : 'radiogroup'} aria-label={`${t('studio_correct')} ${q.number}`}>
                        {q.options.map((o, oi) => {
                          const optImgUrl = q.option_image_urls?.[oi] || '';
                          const optImgPath = q.option_images?.[oi] || '';
                          return (
                            <div key={oi} style={{ display: 'grid', gap: 4 }}>
                              <div className={`studio-opt${correctChoices.includes(LETTERS[oi]) ? ' is-correct' : ''}`}>
                                <label className="studio-opt__pick">
                                  <input
                                    type={multipleAnswers ? 'checkbox' : 'radio'}
                                    name={`ans-${block.key}-${qi}`}
                                    checked={correctChoices.includes(LETTERS[oi])}
                                    onChange={() =>
                                      setQ(qi, {
                                        answer: multipleAnswers ? toggleCorrectChoice(q.answer, LETTERS[oi]) : LETTERS[oi],
                                      })
                                    }
                                  />
                                  <span className="studio-opt__letter">{LETTERS[oi]}</span>
                                </label>
                                <input
                                  id={`${cardId}-field-options-opt-${oi}`}
                                  className={has(issues, 'empty_option', q.number, oi) ? 'is-invalid' : ''}
                                  value={o}
                                  placeholder={`${t('studio_option')} ${LETTERS[oi]} (Ctrl+V rasm)`}
                                  onPaste={(e) => handlePasteMedia(e, 'option', qi, oi)}
                                  onFocus={(event) => {
                                    if (subject === 'chemistry') formulaTarget.current = { field: event.currentTarget, number: q.number, option: oi };
                                  }}
                                  aria-label={`${t('studio_option')} ${LETTERS[oi]}`}
                                  onChange={(e) => setQ(qi, { options: q.options.map((x, i) => (i === oi ? e.target.value : x)) })}
                                />
                                <button
                                  type="button"
                                  className="studio-icon"
                                  aria-label={t('studio_remove_option')}
                                  onClick={() =>
                                    setQ(qi, {
                                      options: q.options.filter((_, i) => i !== oi),
                                      option_images: q.option_images?.filter((_, i) => i !== oi),
                                      option_image_urls: q.option_image_urls?.filter((_, i) => i !== oi),
                                      answer: correctChoices
                                        .filter((c) => c && c !== LETTERS[oi])
                                        .map((c) => LETTERS[LETTERS.indexOf(c) - Number(LETTERS.indexOf(c) > oi)])
                                        .join(','),
                                    })
                                  }
                                >
                                  <X size={14} aria-hidden="true" />
                                </button>
                              </div>
                              {(optImgUrl || optImgPath) && (
                                <div className="st-clipboard-preview st-clipboard-preview--opt">
                                  {optImgUrl ? (
                                    <img src={optImgUrl} alt={`${LETTERS[oi]}`} />
                                  ) : (
                                    <span className="st-pill st-pill--emerald">{optImgPath}</span>
                                  )}
                                  <button
                                    type="button"
                                    className="studio-icon is-danger"
                                    aria-label={t('studio_remove_media')}
                                    onClick={() => {
                                      const nextPaths = [...(q.option_images ?? [])];
                                      const nextUrls = [...(q.option_image_urls ?? [])];
                                      nextPaths[oi] = '';
                                      nextUrls[oi] = '';
                                      setQ(qi, { option_images: nextPaths, option_image_urls: nextUrls });
                                    }}
                                  >
                                    <X size={12} aria-hidden="true" />
                                  </button>
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                      {q.options.length < 12 && (
                        <button type="button" className="btn sm ghost" onClick={() => setQ(qi, { options: [...q.options, ''] })}>
                          <Plus size={14} aria-hidden="true" /> {t('studio_add_option')}
                        </button>
                      )}
                      {has(issues, 'too_few_options', q.number) && <span className="studio-err-text">{t('studio_issue_too_few_options')}</span>}
                    </div>
                  )}

                  {block.type === 'multipart' && (
                    <div id={`${cardId}-field-subparts`} className="studio-q__opts" style={{ display: 'grid', gap: 8 }}>
                      {[0, 1].map((spIdx) => (
                        <div key={spIdx} className="studio-grid2">
                          <label className="studio-field">
                            <span>{spIdx === 0 ? 'a)' : 'b)'} {t('sb_subpart_prompt', 'Qism savoli')}</span>
                            <input
                              value={qSubparts[spIdx] ?? ''}
                              onChange={(e) => {
                                const nextSp = [qSubparts[0] ?? '', qSubparts[1] ?? ''];
                                nextSp[spIdx] = e.target.value;
                                setQ(qi, { subparts: nextSp });
                              }}
                            />
                          </label>
                          <label className="studio-field">
                            <span>{spIdx === 0 ? 'a)' : 'b)'} {t('studio_correct', 'To‘g‘ri javob')}</span>
                            <input
                              value={qAnswers[spIdx] ?? ''}
                              onChange={(e) => {
                                const nextAns = [qAnswers[0] ?? '', qAnswers[1] ?? ''];
                                nextAns[spIdx] = e.target.value;
                                setQ(qi, {
                                  answers: nextAns,
                                  answer: `${nextAns[0]}|${nextAns[1]}`,
                                });
                              }}
                            />
                          </label>
                        </div>
                      ))}
                    </div>
                  )}

                  {(block.type === 'tfng' || block.type === 'matching') && (
                    <div id={`${cardId}-field-answer`} className="studio-q__answer">
                      <span>{t('studio_correct')}</span>
                      <div className="studio-seg" role="radiogroup">
                        {(block.type === 'tfng' ? tfLabels : block.options.map((_, i) => LETTERS[i])).map((label) => (
                          <button
                            key={label}
                            type="button"
                            role="radio"
                            aria-checked={q.answer === label}
                            className={q.answer === label ? 'is-on' : ''}
                            onClick={() => setQ(qi, { answer: label })}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {block.type === 'short' && (
                    <label className="studio-q__answer">
                      <span>{t('studio_correct')}</span>
                      <input
                        id={`${cardId}-field-answer`}
                        className={missing ? 'is-invalid' : ''}
                        value={q.answer}
                        placeholder={t('studio_short_ph')}
                        onChange={(e) => setQ(qi, { answer: e.target.value })}
                      />
                    </label>
                  )}

                  {block.type === 'written' && (
                    <div id={`${cardId}-field-word_limits`} className="studio-q__answer studio-written">
                      <span className="muted small">
                        {t('studio_written_hint', 'Graded by the teacher or AI in Essay Studio. The result stays pending until it is assessed.')}
                      </span>
                      <label>
                        <span>{t('studio_min_words', 'Minimum words')}</span>
                        <input
                          type="number"
                          min={0}
                          max={2000}
                          value={q.min_words || ''}
                          onChange={(e) => setQ(qi, { min_words: Math.max(0, Math.min(2000, Number(e.target.value) || 0)) })}
                        />
                      </label>
                      <label>
                        <span>{t('studio_max_words', 'Maximum words')}</span>
                        <input
                          type="number"
                          min={0}
                          max={2000}
                          value={q.max_words || ''}
                          onChange={(e) => setQ(qi, { max_words: Math.max(0, Math.min(2000, Number(e.target.value) || 0)) })}
                        />
                      </label>
                      {has(issues, 'word_limits', q.number) && (
                        <span className="studio-err-text">{t('studio_issue_word_limits', 'Minimum words cannot exceed the maximum.')}</span>
                      )}
                    </div>
                  )}

                  {has(issues, 'duplicate_option', q.number) && (
                    <span className="studio-err-text">{t('studio_issue_duplicate_option', 'Bir xil variantlar mavjud!')}</span>
                  )}
                  {missing && <span className="studio-err-text">{t('studio_issue_missing_answer')}</span>}
                  {has(issues, 'duplicate_number', q.number) && (
                    <span className="studio-err-text">{t('studio_issue_duplicate_number')}</span>
                  )}

                  <div className="studio-q__meta" style={{ display: 'flex', gap: 10, marginTop: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.85rem' }}>
                      <span className="muted">{t('studio_q_points', 'Ball')}:</span>
                      <input
                        type="number"
                        min={1}
                        max={100}
                        style={{ width: 56, padding: '3px 6px', borderRadius: 4, border: '1px solid var(--border)' }}
                        value={q.points || 1}
                        onChange={(e) => setQ(qi, { points: Math.max(1, Math.min(100, Number(e.target.value) || 1)) })}
                      />
                    </label>
                    <input
                      type="text"
                      placeholder={t('studio_q_explanation_ph', 'Tushuntirish / Izoh (ixtiyoriy)')}
                      style={{ flex: 1, minWidth: 160, padding: '3px 8px', fontSize: '0.85rem', borderRadius: 4, border: '1px solid var(--border)' }}
                      value={q.explanation || ''}
                      onChange={(e) => setQ(qi, { explanation: e.target.value })}
                    />
                  </div>
                </li>
              );
            })}
          </ol>
        </>
      )}

      {block.type !== 'gap' && (
        <button type="button" className="btn sm" onClick={() => addQuestion()}>
          <Plus size={14} aria-hidden="true" /> {t('studio_add_question')}
        </button>
      )}
    </section>
  );
}
