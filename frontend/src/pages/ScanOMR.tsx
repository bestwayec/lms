import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  ScanLine,
  Upload,
} from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { useSubject } from '../lib/useSubject';
import {
  canTeach,
  OmrApi,
  type ApiError,
  type OmrAvailableTest,
  type OmrMarkStatus,
  type OmrReviewItem,
  type OmrScanReview,
  type TitulBatchScanResponse,
} from '../lib/api';

const ACCEPT = 'image/jpeg,image/png,image/webp';
const STATUS_BADGE: Record<OmrMarkStatus, string> = {
  clear: 'green',
  blank: 'blue',
  multiple: 'amber',
  unread: 'rose',
};

/**
 * Paper answer sheet check in three steps: photo → the student reviews and
 * corrects what was read → the confirmed answers are graded exactly like an
 * online attempt and the regular result page opens. Unread or ambiguous
 * marks are never filled in automatically.
 */
export default function ScanOMR() {
  const { user } = useAuth();
  const isTeacher = canTeach(user);
  const { t } = useLang();
  const navigate = useNavigate();
  const subject = useSubject();
  const subjectRef = useRef(subject);
  useEffect(() => {
    subjectRef.current = subject;
  }, [subject]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const batchInputRef = useRef<HTMLInputElement | null>(null);

  const [teacherMode, setTeacherMode] = useState<'single' | 'batch'>('single');
  const [batchFiles, setBatchFiles] = useState<File[]>([]);
  const [batchGradingMode, setBatchGradingMode] = useState<'milliy_45' | 'dtm_100'>('milliy_45');
  const [batchResult, setBatchResult] = useState<TitulBatchScanResponse | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchErr, setBatchErr] = useState<string | null>(null);
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [editName, setEditName] = useState('');
  const [editVariant, setEditVariant] = useState('1');
  const [savingEdit, setSavingEdit] = useState(false);

  const [tests, setTests] = useState<OmrAvailableTest[]>([]);
  const [testLoadError, setTestLoadError] = useState(false);
  const [testLoading, setTestLoading] = useState(true);
  const [testReload, setTestReload] = useState(0);
  const [testId, setTestId] = useState<number | null>(null);
  const [query, setQuery] = useState('');
  const [examType, setExamType] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState<'scan' | 'confirm' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [review, setReview] = useState<OmrScanReview | null>(null);
  const [values, setValues] = useState<Record<number, string>>({});
  const [resolved, setResolved] = useState<Set<number>>(new Set());

  // React-recommended pattern for adjusting state when prop/subject changes
  const [prevSubject, setPrevSubject] = useState(subject);
  if (prevSubject !== subject) {
    setPrevSubject(subject);
    setTestId(null);
    setExamType('');
    setQuery('');
    setFile(null);
    setPreviewUrl(null);
    setReview(null);
    setError(null);
    setBatchResult(null);
    setBatchErr(null);
  }

  useEffect(() => {
    let active = true;
    OmrApi.getAvailableTests()
      .then((data) => { if (active) { setTests(data.tests || []); setTestLoadError(false); } })
      .catch(() => { if (active) { setTests([]); setTestLoadError(true); } })
      .finally(() => { if (active) setTestLoading(false); });
    return () => { active = false; };
  }, [testReload]);

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  const subjectTests = useMemo(() => tests.filter((test) => test.subject === subject), [tests, subject]);
  const examTypes = useMemo(() => [...new Set(subjectTests.map((test) => test.exam_type).filter(Boolean))], [subjectTests]);
  const filteredTests = useMemo(() => {
    const q = query.trim().toLowerCase();
    return subjectTests.filter((test) =>
      (!examType || test.exam_type === examType) &&
      (!q || test.title.toLowerCase().includes(q) || (test.mock_code || '').toLowerCase().includes(q)),
    );
  }, [subjectTests, query, examType]);
  const selectedIsVisible = testId !== null && filteredTests.some((test) => test.id === testId);

  const errorText = (err: unknown) => {
    const e = err as ApiError;
    if (e?.code) return t(`omr_err_${e.code}`, e.message);
    return e instanceof Error ? e.message : t('omr_err_scan_failed');
  };

  const handleBatchScan = async () => {
    if (!testId || !selectedIsVisible || batchFiles.length === 0) return;
    setBatchBusy(true);
    setBatchErr(null);
    const fd = new FormData();
    fd.append('test_id', String(testId));
    fd.append('mode', batchGradingMode);
    fd.append('subject', subject);
    for (const f of batchFiles) {
      fd.append('files', f);
    }
    try {
      const res = await OmrApi.scanBatch(fd);
      setBatchResult(res);
    } catch (err) {
      setBatchErr(errorText(err));
    } finally {
      setBatchBusy(false);
    }
  };

  const handleSaveBatchOverride = async (itemIndex: number) => {
    if (!batchResult) return;
    setSavingEdit(true);
    setBatchErr(null);
    try {
      const updated = await OmrApi.updateBatchItem(batchResult.batch_id, itemIndex, {
        student_name: editName,
        variant: editVariant,
      });
      setBatchResult({ ...batchResult, scored: updated.scored });
      setEditingIdx(null);
    } catch (err) {
      setBatchErr(errorText(err));
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDownloadBatchReport = async (fmt: 'pdf' | 'xlsx') => {
    if (!batchResult) return;
    setBatchErr(null);
    try {
      const blob = await OmrApi.downloadBatchReport(batchResult.batch_id, fmt);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `Titul_${batchResult.batch_id}_hisobot.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setBatchErr(errorText(err));
    }
  };

  const pickFile = (selected: File | undefined) => {
    if (!selected) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(selected.type) || selected.size > 8 * 1024 * 1024) {
      setFile(null);
      setPreviewUrl(null);
      setReview(null);
      setError(t('omr_invalid_file', 'JPG, PNG yoki WEBP rasmini tanlang (8 MB gacha).'));
      return;
    }
    setFile(selected);
    setPreviewUrl(URL.createObjectURL(selected));
    setError(null);
    setReview(null);
  };

  const handleScan = async () => {
    if (!file || !testId || !selectedIsVisible) return;
    const scanSubject = subject;
    setBusy('scan');
    setError(null);
    setReview(null);
    const fd = new FormData();
    fd.append('image', file);
    fd.append('test_id', String(testId));
    try {
      const res = await OmrApi.scan(fd);
      if (subjectRef.current !== scanSubject) return;
      setReview(res);
      setValues(Object.fromEntries(res.items.map((i) => [i.question_id, i.value])));
      setResolved(new Set());
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  const needsDecision = (item: OmrReviewItem) =>
    (item.status === 'unread' || item.status === 'multiple') && !resolved.has(item.question_id);

  const setAnswer = (item: OmrReviewItem, value: string) => {
    setValues((prev) => ({ ...prev, [item.question_id]: value }));
    setResolved((prev) => new Set(prev).add(item.question_id));
  };

  const pending = review ? review.items.filter(needsDecision).length : 0;

  const handleConfirm = async () => {
    if (!review || review.subject !== subject || pending) return;
    setBusy('confirm');
    setError(null);
    try {
      const res = await OmrApi.confirm(review.test_id, values);
      navigate(res.result_id ? `/results/${res.result_id}` : '/results');
    } catch (err) {
      setError(errorText(err));
      setBusy(null);
    }
  };

  const reset = () => {
    setReview(null);
    setFile(null);
    setPreviewUrl(null);
    setError(null);
  };

  const groups = useMemo(() => {
    const out: { code: string; items: OmrReviewItem[] }[] = [];
    for (const item of review?.items ?? []) {
      const last = out[out.length - 1];
      if (last && last.code === item.section_code) last.items.push(item);
      else out.push({ code: item.section_code, items: [item] });
    }
    return out;
  }, [review]);

  return (
    <div className="omr-page">
      <header className="omr-head">
        <h1>{t('omr_title')}</h1>
        <p className="muted">{t('omr_subtitle')}</p>
        {isTeacher && (
          <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
            <button
              type="button"
              className={`btn sm ${teacherMode === 'single' ? 'primary' : 'ghost'}`}
              onClick={() => setTeacherMode('single')}
            >
              1 ta varaq
            </button>
            <button
              type="button"
              className={`btn sm ${teacherMode === 'batch' ? 'primary' : 'ghost'}`}
              onClick={() => setTeacherMode('batch')}
            >
              Guruh / PDF (1PL Rasch)
            </button>
          </div>
        )}
      </header>

      {isTeacher && teacherMode === 'batch' && (
        <section className="card omr-card" style={{ display: 'grid', gap: 14 }}>
          <h2>Guruhli Titul Varaq Skaneri (Albom / PDF → 1PL Rasch)</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
            <select
              className="omr-input"
              aria-label={t('omr_choose_test', 'Testni tanlang')}
              value={testId ?? ''}
              onChange={(e) => setTestId(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">{t('omr_choose_test', 'Testni tanlang')}</option>
              {filteredTests.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.title} · {x.total_questions} savol
                </option>
              ))}
            </select>
            <select
              className="omr-input"
              aria-label="Baholash rejimi"
              value={batchGradingMode}
              onChange={(e) => setBatchGradingMode(e.target.value as 'milliy_45' | 'dtm_100')}
            >
              <option value="milliy_45">Milliy Sertifikat (1PL Rasch JMLE)</option>
              <option value="dtm_100">100% DTM / Maxsus rejim</option>
            </select>
          </div>

          <button
            type="button"
            className="omr-drop"
            onClick={() => batchInputRef.current?.click()}
          >
            <Upload size={24} aria-hidden />
            <strong>
              {batchFiles.length > 0
                ? `${batchFiles.length} ta fayl tanlandi`
                : 'JPG/PNG rasmlar (10 tagacha) yoki ko‘p sahifali PDF (100 sahifagacha) tanlang'}
            </strong>
            <span className="muted small">Avtomatik 1PL Rasch qayta hisoblash + 2 sahifali PDF & 2 varaqli Excel</span>
          </button>
          <input
            ref={batchInputRef}
            type="file"
            multiple
            accept="image/jpeg,image/png,image/webp,application/pdf"
            hidden
            onChange={(e) => setBatchFiles(Array.from(e.target.files ?? []))}
          />

          {batchErr && (
            <div className="omr-error" role="alert">
              <AlertCircle size={16} aria-hidden />
              <span>{batchErr}</span>
            </div>
          )}

          <button
            type="button"
            className="btn primary omr-wide"
            disabled={!selectedIsVisible || batchFiles.length === 0 || batchBusy}
            onClick={handleBatchScan}
          >
            {batchBusy ? <RefreshCw size={16} className="animate-spin" /> : <ScanLine size={16} />}
            {batchBusy ? 'Skanerlanmoqda va Rasch hisoblanmoqda...' : 'Partiyani skanerlash'}
          </button>

          {batchResult && (
            <div style={{ display: 'grid', gap: 12, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <strong>
                    Natijalar ({batchResult.scored.cohort_size} o‘quvchi) · O‘rtacha: {batchResult.scored.summary.average.toFixed(1)} · Mediana: {batchResult.scored.summary.median.toFixed(1)}
                  </strong>
                  {batchResult.scored.small_group_stabilized && (
                    <span className="badge blue" style={{ marginLeft: 8 }}>N&lt;20 stabilizator</span>
                  )}
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn sm primary"
                    onClick={() => void handleDownloadBatchReport('pdf')}
                  >
                    <FileText size={14} /> 2 sahifali PDF
                  </button>
                  <button
                    type="button"
                    className="btn sm ghost"
                    onClick={() => void handleDownloadBatchReport('xlsx')}
                  >
                    <FileSpreadsheet size={14} /> 2 varaqli Excel (.xlsx)
                  </button>
                </div>
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border)' }}>
                      <th style={{ padding: '6px 8px' }}>№</th>
                      <th style={{ padding: '6px 8px' }}>O‘quvchi</th>
                      <th style={{ padding: '6px 8px' }}>Var.</th>
                      <th style={{ padding: '6px 8px' }}>To‘g‘ri</th>
                      <th style={{ padding: '6px 8px' }}>Ball</th>
                      <th style={{ padding: '6px 8px' }}>Daraja</th>
                      <th style={{ padding: '6px 8px' }}>Tahrir</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batchResult.scored.results.map((r) => (
                      <tr key={r.index} style={{ borderBottom: '1px solid var(--border)' }}>
                        <td style={{ padding: '6px 8px', fontWeight: 700 }}>{r.rank}</td>
                        <td style={{ padding: '6px 8px' }}>
                          {editingIdx === r.index ? (
                            <input
                              className="omr-input"
                              value={editName}
                              onChange={(e) => setEditName(e.target.value)}
                              aria-label="O'quvchi ismi"
                              style={{ minWidth: 160 }}
                            />
                          ) : (
                            r.student_name
                          )}
                        </td>
                        <td style={{ padding: '6px 8px' }}>
                          {editingIdx === r.index ? (
                            <input
                              className="omr-input"
                              value={editVariant}
                              onChange={(e) => setEditVariant(e.target.value)}
                              aria-label="Variant"
                              style={{ width: 52 }}
                            />
                          ) : (
                            r.variant
                          )}
                        </td>
                        <td style={{ padding: '6px 8px' }}>{r.raw_correct}/{r.total_items}</td>
                        <td style={{ padding: '6px 8px', fontWeight: 700 }}>{r.rasch_score.toFixed(1)}</td>
                        <td style={{ padding: '6px 8px' }}>
                          <span className={`badge ${r.grade === 'NC' ? 'rose' : 'green'}`}>{r.grade}</span>
                        </td>
                        <td style={{ padding: '6px 8px' }}>
                          {editingIdx === r.index ? (
                            <div style={{ display: 'flex', gap: 6 }}>
                              <button
                                type="button"
                                className="btn sm primary"
                                disabled={savingEdit}
                                onClick={() => void handleSaveBatchOverride(r.index)}
                              >
                                Saqlash
                              </button>
                              <button
                                type="button"
                                className="btn sm ghost"
                                onClick={() => setEditingIdx(null)}
                              >
                                Bekor
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              className="btn sm ghost"
                              onClick={() => {
                                setEditingIdx(r.index);
                                setEditName(r.student_name);
                                setEditVariant(r.variant);
                              }}
                            >
                              ✏️ Tahrirlash
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      )}

      {(!isTeacher || teacherMode === 'single') && !review && (
        <div className="omr-grid">
          <section className="card omr-card">
            <h2>{t('omr_step_test')}</h2>
            {examTypes.length > 1 && (
              <select className="omr-input" aria-label={t('omr_exam_type', 'Imtihon turi')}
                value={examType} onChange={(e) => { setExamType(e.target.value); setTestId(null); }}>
                <option value="">{t('omr_all_exam_types', 'Barcha imtihon turlari')}</option>
                {examTypes.map((type) => <option key={type} value={type}>{type}</option>)}
              </select>
            )}
            {subjectTests.length > 5 && (
              <input
                className="omr-input"
                type="search"
                placeholder={t('omr_search_test')}
                value={query}
                onChange={(e) => { setQuery(e.target.value); setTestId(null); }}
              />
            )}
            {testLoading ? <p className="muted small" role="status">{t('loading', 'Yuklanmoqda...')}</p> : testLoadError ? (
              <div role="alert"><p>{t('omr_tests_load_error', 'Testlarni yuklab bo‘lmadi.')}</p>
                <button type="button" onClick={() => setTestReload((n) => n + 1)}>{t('retry', 'Qayta urinish')}</button></div>
            ) : filteredTests.length === 0 ? (
              <p className="muted small" role="status">{subjectTests.length
                ? t('omr_no_test_matches', 'No eligible tests match these filters. Try a different exam type or search.')
                : t('omr_no_tests_subject', 'No eligible answer-sheet tests for this subject. Select another subject or publish a compatible test.')}</p>
            ) : (
              <select
                className="omr-input"
                aria-label={t('omr_choose_test', 'Testni tanlang')}
                value={testId ?? ''}
                onChange={(e) => setTestId(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">{t('omr_choose_test', 'Testni tanlang')}</option>
                {filteredTests.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.title} · {t('omr_questions_count').replace('{n}', String(x.total_questions))}
                  </option>
                ))}
              </select>
            )}

            <h2>{t('omr_step_photo')}</h2>
            <button
              type="button"
              className="omr-drop"
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                pickFile(e.dataTransfer.files?.[0]);
              }}
            >
              {previewUrl ? (
                <>
                  <img src={previewUrl} alt={t('omr_photo_alt')} />
                  <span className="muted small">{t('omr_photo_change')}</span>
                </>
              ) : (
                <>
                  <Camera size={28} aria-hidden />
                  <strong>{t('omr_photo_pick')}</strong>
                  <span className="muted small">{t('omr_photo_formats')}</span>
                </>
              )}
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPT}
              capture="environment"
              hidden
              onChange={(e) => pickFile(e.target.files?.[0])}
            />

            {error && (
              <div className="omr-error" role="alert">
                <AlertCircle size={16} aria-hidden />
                <span>{error}</span>
              </div>
            )}

            <button
              type="button"
              className="btn primary omr-wide"
              disabled={!file || !selectedIsVisible || busy !== null}
              onClick={handleScan}
            >
              {busy === 'scan' ? <RefreshCw size={16} className="animate-spin" /> : <ScanLine size={16} />}
              {busy === 'scan' ? t('omr_scanning') : t('omr_scan')}
            </button>
          </section>

          <section className="card omr-card">
            <h2>{t('omr_tips_title')}</h2>
            <ol className="omr-tips">
              <li>{t('omr_tip_light')}</li>
              <li>{t('omr_tip_whole')}</li>
              <li>{t('omr_tip_marks')}</li>
              <li>{t('omr_tip_review')}</li>
            </ol>
          </section>
        </div>
      )}

      {review && (
        <section className="card omr-card">
          <div className="omr-review-head">
            <div>
              <h2>{t('omr_review_title')}</h2>
              <p className="muted small">{review.test_title}</p>
            </div>
            <div className="omr-counts">
              {(['clear', 'blank', 'multiple', 'unread'] as OmrMarkStatus[]).map((s) => (
                <span key={s} className={`badge ${STATUS_BADGE[s]}`}>
                  {t(`omr_status_${s}`)}: {review.counts[s]}
                </span>
              ))}
            </div>
          </div>
          <p className="omr-note">{t('omr_review_hint')}</p>

          {groups.map((g) => (
            <div key={g.code || 'all'} className="omr-section">
              {g.code && <h3>{t(`omr_section_${g.code}`, g.code)}</h3>}
              <div className="omr-rows">
                {g.items.map((item) => {
                  const value = values[item.question_id] ?? '';
                  const flagged = needsDecision(item);
                  return (
                    <div key={item.question_id} className={`omr-row${flagged ? ' flagged' : ''}`}>
                      <span className="omr-num">{item.number}</span>
                      {item.kind === 'choice' ? (
                        <div className="omr-options" role="group" aria-label={t('omr_question_n').replace('{n}', item.key)}>
                          {item.options.map((opt) => (
                            <button
                              key={opt}
                              type="button"
                              className={`omr-opt${value === opt ? ' on' : ''}`}
                              aria-pressed={value === opt}
                              onClick={() => setAnswer(item, opt)}
                            >
                              {opt}
                            </button>
                          ))}
                          <button
                            type="button"
                            className={`omr-opt${value === '' && !flagged ? ' on' : ''}`}
                            aria-pressed={value === '' && !flagged}
                            title={t('omr_mark_blank')}
                            onClick={() => setAnswer(item, '')}
                          >
                            —
                          </button>
                        </div>
                      ) : (
                        <>
                          <input
                            className="omr-input omr-text"
                            value={value}
                            placeholder={t(item.kind === 'dual' ? 'omr_dual_placeholder' : 'omr_text_placeholder')}
                            aria-label={t('omr_question_n').replace('{n}', item.key)}
                            onChange={(e) => setAnswer(item, e.target.value)}
                          />
                          <button
                            type="button"
                            className={`omr-opt${value === '' && !flagged ? ' on' : ''}`}
                            aria-pressed={value === '' && !flagged}
                            title={t('omr_mark_blank')}
                            onClick={() => setAnswer(item, '')}
                          >
                            —
                          </button>
                        </>
                      )}
                      {item.status !== 'clear' && (
                        <span className={`badge ${STATUS_BADGE[item.status]}`}>{t(`omr_status_${item.status}`)}</span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}

          {error && (
            <div className="omr-error" role="alert">
              <AlertCircle size={16} aria-hidden />
              <span>{error}</span>
            </div>
          )}

          <p className="muted small">{t('omr_no_xp_note')}</p>
          <div className="omr-actions">
            <button type="button" className="btn ghost" onClick={reset} disabled={busy !== null}>
              <RefreshCw size={15} /> {t('omr_rescan')}
            </button>
            <button
              type="button"
              className="btn primary"
              disabled={pending > 0 || busy !== null}
              onClick={handleConfirm}
            >
              <CheckCircle2 size={16} />
              {pending > 0
                ? t('omr_pending_left').replace('{n}', String(pending))
                : busy === 'confirm'
                  ? t('omr_confirming')
                  : t('omr_confirm')}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
