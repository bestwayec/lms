import { useRef, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, Copy, GripVertical, ImagePlus, Music, Plus, Trash2, X } from 'lucide-react';
import { useLang } from '../../i18n/LangContext';
import {
  BLOCK_TYPES,
  LETTERS,
  toggleCorrectChoice,
  SECTION_CODES,
  StudioApi,
  TOPICS_BY_SUBJECT,
  TF_LABELS,
  YN_LABELS,
  convertBlock,
  gapQuestions,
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
  /** Test subject; decides which topic list (if any) is offered. */
  subject?: string;
}

const FORMULA_SYMBOLS = ['₂', '₃', '₄', '⁺', '⁻', '²⁺', '³⁺', '²⁻', '³⁻', '→', '⇌', 'Δ', '℃', '²', '³', 'π', '√', '±', 'α', 'β', 'γ', '≈', '≠', '≤', '≥'];

const has = (issues: StudioIssue[], code: string, number: number | null = null, option: number | null = null) =>
  issues.some((i) => i.code === code && i.number === number && (option === null || i.option === option));

/** Editor for one block (one question group). Keyboard: Enter in the last question adds one. */
export default function BlockCard({ block, index, count, issues, nextNumber, onChange, onRemove, onMove, subject }: Props) {
  const { t } = useLang();
  const [uploading, setUploading] = useState<'audio' | 'image' | null>(null);
  const [uploadErr, setUploadErr] = useState<string | null>(null);
  const audioRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLElement>(null);
  const formulaTarget = useRef<{ field: HTMLInputElement | HTMLTextAreaElement; number: number; option?: number } | null>(null);

  const set = (patch: Partial<StudioBlock>) => onChange({ ...block, ...patch });
  const setQ = (qi: number, patch: Partial<StudioQuestion>) =>
    set({ questions: block.questions.map((q, i) => (i === qi ? { ...q, ...patch } : q)) });

  function insertSymbol(symbol: string) {
    const target = formulaTarget.current;
    const index = block.questions.findIndex(({ number }) => number === target?.number);
    if (!target || !target.field.isConnected || index === -1) return;
    const { field, option } = target;
    const start = field.selectionStart ?? field.value.length;
    const end = field.selectionEnd ?? start;
    const value = `${field.value.slice(0, start)}${symbol}${field.value.slice(end)}`;
    const question = block.questions[index];
    setQ(index, option === undefined ? { text: value } : {
      options: question.options.map((choice, position) => position === option ? value : choice),
    });
    requestAnimationFrame(() => {
      field.focus();
      field.setSelectionRange(start + symbol.length, start + symbol.length);
    });
  }

  const addQuestion = (focus = true) => {
    const q: StudioQuestion = {
      number: nextNumber,
      text: '',
      options: block.type === 'mcq' ? Array(Math.max(block.questions.at(-1)?.options.length ?? 3, 2)).fill('') : [],
      answer: '',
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
    const dup: StudioQuestion = {
      ...orig,
      number: nextNumber,
      options: [...orig.options],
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
    // Positions stay 1..n inside the block: keep the original number sequence.
    const numbers = block.questions.map((q) => q.number);
    set({ questions: nextQs.map((q, i) => ({ ...q, number: numbers[i] })) });
    setSelected((prev) => prev.size ? new Set() : prev);
    setAnnounce(t('studio_moved_to').replace('{n}', String(to + 1)));
  };
  const moveQuestion = (qi: number, dir: -1 | 1) => reorderQuestion(qi, qi + dir);

  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkPoints, setBulkPoints] = useState('');
  const [announce, setAnnounce] = useState('');
  const toggleSelected = (qi: number) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(qi)) next.delete(qi); else next.add(qi);
    return next;
  });
  const bulkDelete = () => {
    if (selected.size >= block.questions.length) return; // a block keeps at least one question
    set({ questions: block.questions.filter((_, i) => !selected.has(i)) });
    setSelected(new Set());
  };
  const bulkDuplicate = () => {
    let n = nextNumber;
    const copies = block.questions.filter((_, i) => selected.has(i)).map((q) => ({ ...q, options: [...q.options], number: n++ }));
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

  const upload = async (file: File | undefined, kind: 'audio' | 'image') => {
    if (!file) return;
    setUploading(kind);
    setUploadErr(null);
    try {
      const res = await StudioApi.uploadMedia(file, kind);
      set(kind === 'audio' ? { audio_path: res.path, audio_url: res.url } : { image_path: res.path, image_url: res.url });
    } catch (e) {
      const code = (e as { code?: string }).code;
      setUploadErr(code ? t(`studio_err_${code}`) : e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setUploading(null);
    }
  };

  const blockIssue = (code: string) => has(issues, code);
  const gapQs = block.type === 'gap' ? gapQuestions(block.gap_text) : [];
  const tfLabels = block.options[0] === 'YES' ? YN_LABELS : TF_LABELS;

  return (
    <section
      ref={rootRef}
      className={`studio-block${issues.length ? ' has-issues' : ''}`}
      id={`studio-block-${index}`}
      tabIndex={-1}
      aria-label={`${t('studio_block')} ${index + 1}`}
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
              {t(`studio_type_${bt}`)}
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
          <button
            type="button"
            className="studio-icon"
            onClick={() => onMove(1)}
            disabled={index === count - 1}
            aria-label={t('studio_move_down')}
          >
            <ArrowDown size={16} aria-hidden="true" />
          </button>
          <button type="button" className="studio-icon is-danger" onClick={onRemove} aria-label={t('studio_remove_block')}>
            <Trash2 size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      {(blockIssue('no_questions') || blockIssue('gap_no_markers') || blockIssue('too_few_options')) && (
        <ul className="studio-block__issues">
          {['no_questions', 'gap_no_markers', 'too_few_options'].filter((c) => blockIssue(c)).map((c) => (
            <li key={c}>{t(`studio_issue_${c}`)}</li>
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
      {subject && TOPICS_BY_SUBJECT[subject] && (
        <label className="studio-field">
          <span>{t('studio_topic', 'Mavzu (tahlil uchun)')}</span>
          <select value={block.topic ?? ''} onChange={(e) => set({ topic: e.target.value })}>
            <option value="">{t('studio_topic_none', '— tanlanmagan —')}</option>
            {TOPICS_BY_SUBJECT[subject].map((code) => (
              <option key={code} value={code}>
                {t(`topic_${code}`, code)}
              </option>
            ))}
          </select>
        </label>
      )}

      <label className="studio-field">
        <span>{t('studio_passage')}</span>
        <textarea
          rows={block.passage ? 5 : 2}
          value={block.passage}
          placeholder={t('studio_passage_ph')}
          onChange={(e) => set({ passage: e.target.value })}
        />
      </label>

      <div className="studio-media">
        <input
          ref={audioRef}
          type="file"
          accept=".mp3,.m4a,.wav,.ogg,audio/*"
          hidden
          onChange={(e) => {
            void upload(e.target.files?.[0], 'audio');
            e.target.value = '';
          }}
        />
        <input
          ref={imageRef}
          type="file"
          accept=".png,.jpg,.jpeg,.webp"
          hidden
          onChange={(e) => {
            void upload(e.target.files?.[0], 'image');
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
        {blockIssue('audio_missing') && <span className="studio-err-text">{t('studio_issue_audio_missing')}</span>}
        {uploadErr && <span className="studio-err-text" role="alert">{uploadErr}</span>}
      </div>

      {block.type === 'tfng' && (
        <label className="studio-field studio-field--inline">
          <span>{t('studio_tf_labels')}</span>
          <select value={tfLabels[0]} onChange={(e) => set({ options: e.target.value === 'YES' ? [...YN_LABELS] : [...TF_LABELS], questions: block.questions.map((q) => ({ ...q, answer: '' })) })}>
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
        <p className="sr-only" aria-live="polite">{announce}</p>
        {selected.size > 0 && (
          <div className="studio-bulk" role="toolbar" aria-label={t('studio_bulk_label')}>
            <strong>{t('studio_bulk_selected').replace('{n}', String(selected.size))}</strong>
            <label className="studio-bulk__points">
              {t('studio_q_points')}
              <input type="number" min={1} max={100} value={bulkPoints} onChange={(e) => setBulkPoints(e.target.value)} />
            </label>
            <button type="button" className="btn sm" onClick={bulkSetPoints} disabled={!bulkPoints}>{t('studio_bulk_points')}</button>
            <button type="button" className="btn sm" onClick={bulkDuplicate}>{t('studio_bulk_duplicate')}</button>
            <button type="button" className="btn sm" onClick={bulkClearAnswers}>{t('studio_bulk_clear')}</button>
            <button type="button" className="btn sm danger" onClick={bulkDelete}
              disabled={selected.size >= block.questions.length}>{t('studio_bulk_delete')}</button>
            <button type="button" className="btn sm ghost" onClick={() => setSelected(new Set())}>{t('cancel')}</button>
          </div>
        )}
        {subject === 'chemistry' && block.questions.length > 0 && <details className="studio-formula">
          <summary>{t('next93_formula_symbols')}</summary>
          <p className="muted small">{t('next93_formula_target')}</p>
          <div>{FORMULA_SYMBOLS.map((symbol) => (
            <button key={symbol} className="btn secondary sm" type="button" onClick={() => insertSymbol(symbol)}>{symbol}</button>
          ))}</div>
        </details>}
        <ol className="studio-qs">
          {block.questions.map((q, qi) => {
            const missing = has(issues, 'missing_answer', q.number);
            const multipleAnswers = q.multiple_answers ?? q.answer.includes(',');
            const correctChoices = q.answer.split(',');
            return (
              <li
                key={qi}
                className={`studio-q${missing || has(issues, 'duplicate_number', q.number) ? ' has-issue' : ''}${dragOver === qi ? ' is-drop' : ''}${selected.has(qi) ? ' is-selected' : ''}`}
                onDragOver={(e) => { if (dragFrom !== null) { e.preventDefault(); setDragOver(qi); } }}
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
                    checked={selected.has(qi)}
                    onChange={() => toggleSelected(qi)}
                    aria-label={t('studio_select_q').replace('{n}', String(q.number))}
                  />
                  <button
                    type="button"
                    className="studio-icon studio-q__grip"
                    draggable
                    onDragStart={(e) => { setDragFrom(qi); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(qi)); }}
                    onDragEnd={() => { setDragFrom(null); setDragOver(null); }}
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
                    className={`studio-q__text${has(issues, 'empty_question', q.number) ? ' is-invalid' : ''}`}
                    rows={1}
                    aria-label={`${t('studio_q_text')} ${q.number}`}
                    placeholder={t(block.type === 'matching' ? 'studio_prompt_ph' : 'studio_q_ph')}
                    value={q.text}
                    onFocus={(event) => { if (subject === 'chemistry') formulaTarget.current = { field: event.currentTarget, number: q.number }; }}
                    onChange={(e) => setQ(qi, { text: e.target.value })}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey && qi === block.questions.length - 1) {
                        e.preventDefault();
                        addQuestion();
                      }
                    }}
                  />
                  <div className="studio-q__actions" style={{ display: 'flex', gap: 2, alignItems: 'center' }}>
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

                {block.type === 'mcq' && (
                  <div className="studio-q__opts">
                    <label className="studio-hint">
                      <input
                        type="checkbox"
                        checked={multipleAnswers}
                        onChange={(e) => setQ(qi, {
                          multiple_answers: e.target.checked,
                          answer: e.target.checked ? q.answer : correctChoices[0],
                        })}
                      /> {t('studio_multiple_correct')}
                    </label>
                    <div role={multipleAnswers ? 'group' : 'radiogroup'} aria-label={`${t('studio_correct')} ${q.number}`}>
                    {q.options.map((o, oi) => (
                      <div key={oi} className={`studio-opt${correctChoices.includes(LETTERS[oi]) ? ' is-correct' : ''}`}>
                        <label className="studio-opt__pick">
                          <input
                            type={multipleAnswers ? 'checkbox' : 'radio'}
                            name={`ans-${block.key}-${qi}`}
                            checked={correctChoices.includes(LETTERS[oi])}
                            onChange={() => setQ(qi, {
                              answer: multipleAnswers ? toggleCorrectChoice(q.answer, LETTERS[oi]) : LETTERS[oi],
                            })}
                          />
                          <span className="studio-opt__letter">{LETTERS[oi]}</span>
                        </label>
                        <input
                          className={has(issues, 'empty_option', q.number, oi) ? 'is-invalid' : ''}
                          value={o}
                          onFocus={(event) => { if (subject === 'chemistry') formulaTarget.current = { field: event.currentTarget, number: q.number, option: oi }; }}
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
                              answer: correctChoices.filter((c) => c && c !== LETTERS[oi]).map((c) =>
                                LETTERS[LETTERS.indexOf(c) - Number(LETTERS.indexOf(c) > oi)],
                              ).join(','),
                            })
                          }
                        >
                          <X size={14} aria-hidden="true" />
                        </button>
                      </div>
                    ))}
                    </div>
                    {q.options.length < 12 && (
                      <button type="button" className="btn sm ghost" onClick={() => setQ(qi, { options: [...q.options, ''] })}>
                        <Plus size={14} aria-hidden="true" /> {t('studio_add_option')}
                      </button>
                    )}
                    {has(issues, 'too_few_options', q.number) && (
                      <span className="studio-err-text">{t('studio_issue_too_few_options')}</span>
                    )}
                  </div>
                )}

                {(block.type === 'tfng' || block.type === 'matching') && (
                  <div className="studio-q__answer">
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
                      className={missing ? 'is-invalid' : ''}
                      value={q.answer}
                      placeholder={t('studio_short_ph')}
                      onChange={(e) => setQ(qi, { answer: e.target.value })}
                    />
                  </label>
                )}
                {block.type === 'written' && (
                  <div className="studio-q__answer studio-written">
                    <span className="muted small">{t('studio_written_hint', 'Graded by the teacher or AI in Essay Studio. The result stays pending until it is assessed.')}</span>
                    <label>
                      <span>{t('studio_min_words', 'Minimum words')}</span>
                      <input type="number" min={0} max={2000} value={q.min_words || ''}
                        onChange={(e) => setQ(qi, { min_words: Math.max(0, Math.min(2000, Number(e.target.value) || 0)) })} />
                    </label>
                    <label>
                      <span>{t('studio_max_words', 'Maximum words')}</span>
                      <input type="number" min={0} max={2000} value={q.max_words || ''}
                        onChange={(e) => setQ(qi, { max_words: Math.max(0, Math.min(2000, Number(e.target.value) || 0)) })} />
                    </label>
                    {has(issues, 'word_limits', q.number) && <span className="studio-err-text">{t('studio_issue_word_limits', 'Minimum words cannot exceed the maximum.')}</span>}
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
