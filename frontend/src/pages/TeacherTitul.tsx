import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Alert } from '../components/ui';
import { api } from '../lib/api';
import { useCapabilities } from '../lib/entitlements';
import { formatDateDMY } from '../lib/dateFormat';
import { useLang } from '../i18n/LangContext';

type Tab = 'keys' | 'pdf' | 'ingest' | 'review' | 'rasch';

interface OmrTestOption {
  id: number;
  title: string;
  subject: string;
  total_questions: number;
}

interface OmrReviewItem {
  question_id: number;
  key: string;
  number: number;
  kind: string;
  options: string[];
  status: string;
  value: string;
}

interface OmrScanResponse {
  ok: boolean;
  test_id: number;
  test_title: string;
  items: OmrReviewItem[];
  counts?: Record<string, number>;
}

export default function TeacherTitul() {
  const { caps, loading } = useCapabilities();
  const { t, lang } = useLang();
  const [tab, setTab] = useState<Tab>('pdf');
  const [tests, setTests] = useState<OmrTestOption[]>([]);
  const [testId, setTestId] = useState('');
  const [bubbles, setBubbles] = useState('35');
  const [options, setOptions] = useState<'4' | '5'>('4');
  const [bulkText, setBulkText] = useState('');
  const [scanFile, setScanFile] = useState<File | null>(null);
  const [reviewItems, setReviewItems] = useState<OmrReviewItem[]>([]);
  const [reviewDraft, setReviewDraft] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!caps?.can_use_titul_omr) return;
    let active = true;
    api<{ tests?: OmrTestOption[] }>('/api/v1/tests/scan-omr/')
      .then((res) => {
        if (!active) return;
        const list = res.tests ?? [];
        setTests(list);
        if (list.length > 0) {
          setTestId((prev) => prev || String(list[0].id));
        }
      })
      .catch(() => {
        if (active) setTests([]);
      });
    return () => {
      active = false;
    };
  }, [caps?.can_use_titul_omr]);

  if (loading) {
    return <div className="g-skeleton" style={{ height: 120, margin: 24 }} aria-busy="true" />;
  }

  if (!caps?.can_use_titul_omr) {
    return (
      <div className="st-page" style={{ maxWidth: 640, margin: '32px auto' }}>
        <Alert tone="warning" title={t('titul_denied_title', 'Ruxsat cheklangan')}>
          {t('titul_denied_desc', "Bu funksiya faqat admin ruxsati berilgan ustozlar uchun ochiq. Ruxsat olish uchun administrator bilan bog'laning.")}
        </Alert>
        <div style={{ marginTop: 12 }}>
          <Link to="/teacher" className="btn secondary sm">{t('titul_back_teacher', 'Ustoz paneliga qaytish')}</Link>
        </div>
      </div>
    );
  }

  const tabs: { key: Tab; label: string }[] = [
    { key: 'keys', label: t('titul_tab_keys', '1. Test & Kalit') },
    { key: 'pdf', label: t('titul_tab_pdf', '2. Titul PDF') },
    { key: 'ingest', label: t('titul_tab_ingest', "3. Javob yig'ish") },
    { key: 'review', label: `${t('titul_tab_review', '4. Tekshiruv navbati')}${reviewItems.length ? ` (${reviewItems.length})` : ''}` },
    { key: 'rasch', label: t('titul_tab_rasch', '5. Rasch & Excel') },
  ];

  async function handleBulkSubmit(e: FormEvent) {
    e.preventDefault();
    if (!testId.trim() || !bulkText.trim()) return;
    setBusy(true);
    setErr('');
    setMsg('');
    try {
      const rows = bulkText
        .split('\n')
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
          const [namePart, ansPart] = line.split('|').map((s) => (s || '').trim());
          return { student_name: namePart || "Noma'lum", answers: ansPart || '' };
        });
      const res = await api<{ created_count: number; scoring_mode: string }>(
        `/api/v1/tests/${encodeURIComponent(testId.trim())}/titul-bulk-entry/`,
        { method: 'POST', body: JSON.stringify({ rows }) },
      );
      setMsg(`${res.created_count} ta urinish saqlandi (rejim: ${res.scoring_mode}).`);
    } catch (error: unknown) {
      setErr(error instanceof Error ? error.message : "Ma'lumotni saqlab bo'lmadi.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePhotoScan(e: FormEvent) {
    e.preventDefault();
    if (!testId.trim() || !scanFile) return;
    setBusy(true);
    setErr('');
    setMsg('');
    try {
      const fd = new FormData();
      fd.append('image', scanFile);
      fd.append('test_id', testId.trim());
      const res = await api<OmrScanResponse>('/api/v1/tests/scan-omr/', {
        method: 'POST',
        body: fd,
      });
      const items = res.items ?? [];
      setReviewItems(items);
      const nextDraft: Record<number, string> = {};
      for (const it of items) {
        nextDraft[it.question_id] = it.value || '';
      }
      setReviewDraft(nextDraft);
      setTab('review');
      setMsg(`${items.length} ta savol o'qildi. Tasdiqlashdan oldin tekshiring.`);
    } catch (error: unknown) {
      setErr(error instanceof Error ? error.message : "Varaqni skanerlab bo'lmadi.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmReview() {
    if (!testId.trim() || reviewItems.length === 0) return;
    setBusy(true);
    setErr('');
    setMsg('');
    try {
      const answers: Record<string, string> = {};
      for (const it of reviewItems) {
        const val = (reviewDraft[it.question_id] ?? '').trim();
        if (val) answers[String(it.question_id)] = val;
      }
      const res = await api<{ attempt_id: number; percentage: number }>('/api/v1/tests/scan-omr/confirm/', {
        method: 'POST',
        body: JSON.stringify({ test_id: Number(testId.trim()), answers }),
      });
      setMsg(`Tasdiqlandi! Urinish #${res.attempt_id} — Natija: ${res.percentage}%`);
      setReviewItems([]);
      setReviewDraft({});
      setScanFile(null);
    } catch (error: unknown) {
      setErr(error instanceof Error ? error.message : "Javoblarni tasdiqlab bo'lmadi.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRecalculate() {
    if (!testId.trim()) return;
    setBusy(true);
    setErr('');
    setMsg('');
    try {
      const res = await api<{ completed_attempts: number; threshold: number; scoring_mode: string }>(
        `/api/v1/tests/${encodeURIComponent(testId.trim())}/titul-recalculate/`,
        { method: 'POST' },
      );
      setMsg(`Urinishlar: ${res.completed_attempts}/${res.threshold} — Rejim: ${res.scoring_mode}`);
    } catch (error: unknown) {
      setErr(error instanceof Error ? error.message : "Qayta hisoblab bo'lmadi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="st-page" style={{ display: 'grid', gap: 16 }}>
      <header className="gx-page-header">
        <div>
          <h1>{t('titul_page_title', 'Titul va OMR boshqaruvi')}</h1>
          <p className="muted small tabular-nums" style={{ margin: '4px 0 0' }}>
            {t('titul_limit_label', 'Oylik limit')}: {caps.titul_monthly_scan_limit ?? t('titul_unlimited', 'Cheksiz')}{' '}
            ({t('titul_used_label', 'ishlatilgan')}: {caps.titul_scans_used})
            {caps.titul_expires_at ? ` · ${t('titul_expires_label', 'Tugash sanasi')}: ${formatDateDMY(caps.titul_expires_at)}` : ''}
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {tests.length > 0 && (
            <select
              className="input"
              style={{ minHeight: 40, maxWidth: 260 }}
              value={testId}
              onChange={(e) => setTestId(e.target.value)}
              aria-label={t('titul_select_test', 'Testni tanlang')}
            >
              {tests.map((item) => (
                <option key={item.id} value={String(item.id)}>
                  #{item.id} · {item.title} ({item.total_questions})
                </option>
              ))}
            </select>
          )}
          <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span className="small muted">ID:</span>
            <input
              className="input tabular-nums"
              style={{ width: 90, minHeight: 40 }}
              value={testId}
              onChange={(e) => setTestId(e.target.value)}
              placeholder="28"
            />
          </label>
        </div>
      </header>

      <div className="g-tabs" role="tablist" aria-label={t('titul_tabs_aria', "Titul bo'limlari")}>
        {tabs.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={`g-tab${tab === item.key ? ' is-active' : ''}`}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {err && <Alert tone="danger">{err}</Alert>}
      {msg && <Alert tone="success">{msg}</Alert>}

      {tab === 'keys' && (
        <section className="card" style={{ padding: 18 }}>
          <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>{t('titul_keys_title', 'Test va javob kalitlari')}</h2>
          <p className="muted small">
            {t('titul_keys_desc', "Barcha Titul/OMR varaqlari platformaning yagona Test va Attempt bazasiga bog'lanadi. Test yaratish va kalit kiritish uchun Ustoz Studiyasidan foydalaning.")}
          </p>
          <Link to="/teacher/studio" className="btn primary sm">{t('titul_open_studio', 'Ustoz Studiyasini ochish')}</Link>
        </section>
      )}

      {tab === 'pdf' && (
        <section className="card" style={{ padding: 18, display: 'grid', gap: 12, maxWidth: 520 }}>
          <h2 style={{ margin: 0, fontSize: '1.05rem' }}>{t('titul_pdf_title', 'A4 Titul PDF yaratish')}</h2>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <label>
              <span className="small muted">{t('titul_bubbles_label', 'Savollar soni')}</span>
              <select className="input" style={{ minHeight: 40, display: 'block' }} value={bubbles} onChange={(e) => setBubbles(e.target.value)}>
                {['30', '35', '40', '44', '45', '50'].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <label>
              <span className="small muted">{t('titul_options_label', 'Variantlar')}</span>
              <select className="input" style={{ minHeight: 40, display: 'block' }} value={options} onChange={(e) => setOptions(e.target.value as '4' | '5')}>
                <option value="4">A - D</option>
                <option value="5">A - E</option>
              </select>
            </label>
          </div>
          {testId.trim() ? (
            <a
              className="btn primary sm"
              href={`/api/v1/tests/${encodeURIComponent(testId.trim())}/titul-pdf/?bubbles=${bubbles}&options=${options}&lang=${lang}`}
              target="_blank"
              rel="noreferrer"
            >
              {t('titul_pdf_download', 'Titul PDF yuklab olish')}
            </a>
          ) : (
            <p className="muted small" style={{ margin: 0 }}>{t('titul_enter_id_hint', 'Avval yuqorida Test ID kiriting.')}</p>
          )}
        </section>
      )}

      {tab === 'ingest' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <section className="card" style={{ padding: 18 }}>
            <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>{t('titul_scan_title', 'Rasm (OMR) skanerlash')}</h2>
            <form onSubmit={handlePhotoScan} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={(e) => setScanFile(e.target.files?.[0] ?? null)}
              />
              <button type="submit" className="btn primary sm" disabled={busy || !testId.trim() || !scanFile}>
                {busy ? t('titul_scanning', "O'qilmoqda...") : t('titul_scan_btn', "Rasmni o'qish")}
              </button>
            </form>
          </section>

          <section className="card" style={{ padding: 18 }}>
            <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>{t('titul_bulk_title', "Tezkor jadval / qo'lda javob kiritish")}</h2>
            <p className="muted small">
              {t('titul_bulk_hint', 'Har bir qatorda:')} <code>F.I.Sh. | 1A 2B 3C ... 36a: javob</code>
            </p>
            <form onSubmit={handleBulkSubmit} style={{ display: 'grid', gap: 10 }}>
              <textarea
                className="input"
                rows={6}
                value={bulkText}
                onChange={(e) => setBulkText(e.target.value)}
                placeholder={'Ali Valiyev | 1A 2B 3C 4D\nDilnoza Karimova | 1A 2C 3C 4B'}
              />
              <button type="submit" className="btn primary sm" disabled={busy || !testId.trim() || !bulkText.trim()}>
                {busy ? t('saving', 'Saqlanmoqda...') : t('titul_bulk_save', 'Urinishlarni saqlash')}
              </button>
            </form>
          </section>
        </div>
      )}

      {tab === 'review' && (
        <section className="card" style={{ padding: 18, display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>{t('titul_review_title', 'Tekshiruv navbati')}</h2>
            {reviewItems.length > 0 && (
              <button type="button" className="btn primary sm" disabled={busy} onClick={() => void handleConfirmReview()}>
                {busy ? t('titul_confirming', 'Tasdiqlanmoqda...') : t('titul_confirm_btn', 'Javoblarni tasdiqlash')}
              </button>
            )}
          </div>
          <p className="muted small" style={{ margin: 0 }}>
            {t('titul_review_desc', "Noaniq (bo'sh yoki ikki marta belgilangan) varaqlar bu yerda tasdiqlanadi. AI OCR ishlamasa, javob hech qachon taxmin qilinmaydi.")}
          </p>
          {reviewItems.length === 0 ? (
            <p className="muted small" style={{ margin: 0 }}>{t('titul_review_empty', "Hozircha tasdiqlash kutilayotgan skaner natijasi yo'q.")}</p>
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>{t('titul_col_q', 'Savol')}</th>
                    <th>{t('titul_col_status', 'Holat')}</th>
                    <th>{t('titul_col_ans', 'Javob')}</th>
                  </tr>
                </thead>
                <tbody>
                  {reviewItems.map((it) => (
                    <tr key={it.question_id}>
                      <td><strong>{it.key || it.number}</strong></td>
                      <td><span className={`badge ${it.status === 'ok' ? 'green' : 'amber'}`}>{it.status}</span></td>
                      <td>
                        <input
                          className="input"
                          style={{ width: 96, minHeight: 34 }}
                          value={reviewDraft[it.question_id] ?? ''}
                          onChange={(e) => setReviewDraft((prev) => ({ ...prev, [it.question_id]: e.target.value }))}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === 'rasch' && (
        <section className="card" style={{ padding: 18, display: 'grid', gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: '1.05rem' }}>{t('titul_rasch_title', '1PL Rasch va Excel hisobot')}</h2>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button type="button" className="btn secondary sm" disabled={busy || !testId.trim()} onClick={() => void handleRecalculate()}>
              {t('titul_recalc_btn', 'Rasch qayta hisoblash')}
            </button>
            {testId.trim() && (
              <a
                className="btn primary sm"
                href={`/api/v1/tests/${encodeURIComponent(testId.trim())}/export-excel/?lang=${lang}`}
                download
              >
                {t('titul_excel_btn', 'Excel (3 varaq) yuklab olish')}
              </a>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
