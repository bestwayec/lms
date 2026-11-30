import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { Alert, ConfirmDialog, Dropdown, Modal } from '../components/ui';
import { useLang } from '../i18n/LangContext';
import { isPlatformAdmin, Panel } from '../lib/api';
import PermanentDeletionReview from './PermanentDeletionReview';
import TestManagementReview from './TestManagementReview';

interface TestItem {
  id: number;
  title: string;
  description?: string;
  course_title?: string;
  subject?: string;
  difficulty?: string;
  status: string;
  is_active: boolean;
  q_count?: number;
  attempts_count?: number;
  assignments_count?: number;
  results_count?: number;
  creator_name?: string;
  created_at?: string;
  can_delete?: boolean;
  can_archive?: boolean;
}

interface TestStats {
  total_count: number;
  published_count: number;
  draft_count: number;
  archived_count: number;
  attempted_count: number;
}

interface BulkPreviewData {
  action: string;
  total_selected: number;
  drafts_count: number;
  published_count: number;
  archived_count: number;
  has_assignments_count: number;
  has_attempts_count: number;
  safe_to_delete_count: number;
  blocked_from_delete_count: number;
  retained_count: number;
  blocked_tests: {
    id: number;
    title: string;
    status: string;
    attempts_count: number;
    assignments_count: number;
    reason: string;
  }[];
}

export default function PanelTests() {
  const { t } = useLang();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [permanentTarget, setPermanentTarget] = useState<TestItem | null>(null);
  const [manageTarget, setManageTarget] = useState<TestItem | null>(null);
  const [tests, setTests] = useState<TestItem[]>([]);
  const [statuses, setStatuses] = useState<{ value: string; label: string }[]>([]);
  const [stats, setStats] = useState<TestStats | null>(null);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [subject, setSubject] = useState('');
  const [audience, setAudience] = useState('');
  const [creator, setCreator] = useState('');
  const [authors, setAuthors] = useState<NonNullable<Awaited<ReturnType<typeof Panel.tests>>['authors']>>([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);

  // Bulk preview modal state
  const [previewData, setPreviewData] = useState<BulkPreviewData | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [isProcessingBulk, setIsProcessingBulk] = useState(false);
  const [bulkModalErr, setBulkModalErr] = useState<string | null>(null);
  const [singleConfirm, setSingleConfirm] = useState<{
    test: TestItem;
    mode: 'delete' | 'archive';
    message: string;
  } | null>(null);
  const [singleBusy, setSingleBusy] = useState(false);

  // Visibility Audit state
  const [auditModalOpen, setAuditModalOpen] = useState(false);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditErr, setAuditErr] = useState<string | null>(null);
  const [auditConfirmPending, setAuditConfirmPending] = useState(false);
  const [auditData, setAuditData] = useState<Awaited<ReturnType<typeof Panel.visibilityAudit>> | null>(null);
  const [selectedAuditIds, setSelectedAuditIds] = useState<number[]>([]);
  const [isApplyingAudit, setIsApplyingAudit] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    Panel.tests({ q, status, subject, audience, creator_id: creator, page, page_size: 25 })
      .then((r) => {
        setTests(r.results as unknown as TestItem[]);
        if (r.statuses) setStatuses(r.statuses);
        setAuthors(r.authors ?? []);
        if (r.stats) setStats(r.stats);
        if (r.total !== undefined) setTotalCount(r.total);
        if (r.total_pages !== undefined) setTotalPages(r.total_pages);
        setErr(null);
      })
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : 'Yuklashda xatolik.'))
      .finally(() => setLoading(false));
  }, [q, status, subject, audience, creator, page]);

  useEffect(() => {
    const id = setTimeout(load, 250);
    return () => clearTimeout(id);
  }, [load]);

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const toggleSelectAll = () => {
    if (selectedIds.length === tests.length && tests.length > 0) {
      setSelectedIds([]);
    } else {
      setSelectedIds(tests.map((x) => x.id));
    }
  };

  const removeSingle = (test: TestItem) => {
    const attempts = test.attempts_count || test.results_count || 0;
    const assignments = test.assignments_count || 0;

    if (attempts > 0 || assignments > 0 || test.status === 'published') {
      const msg = attempts > 0
        ? `Ushbu testda ${attempts} ta o'quvchi urinishi mavjud! Tarixiy natijalarni saqlash uchun testni o'chirish o'rniga arxivlang.`
        : assignments > 0
        ? `Ushbu test ${assignments} ta faol topshiriqqa biriktirilgan. Avval topshiriqlarni bekor qiling yoki testni arxivlang.`
        : `E'lon qilingan testni to'g'ridan-to'g'ri o'chirib bo'lmaydi. Uni arxivlash tavsiya etiladi.`;

      setSingleConfirm({
        test,
        mode: 'archive',
        message: `${msg} Testni arxivga o'tkazishni xohlaysizmi?`,
      });
      return;
    }

    setSingleConfirm({
      test,
      mode: 'delete',
      message: `"${test.title}" testini butunlay o'chirmoqchimisiz?`,
    });
  };

  const confirmSingleAction = async () => {
    if (!singleConfirm) return;
    setSingleBusy(true);
    try {
      if (singleConfirm.mode === 'archive') {
        await Panel.archiveTest(singleConfirm.test.id);
        setSuccessMsg('Test arxivlandi.');
      } else {
        await Panel.deleteTest(singleConfirm.test.id);
        setSuccessMsg('Test muvaffaqiyatli o\'chirildi.');
      }
      setSingleConfirm(null);
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Amalni bajarishda xatolik yuz berdi.');
    } finally {
      setSingleBusy(false);
    }
  };

  const archiveSingle = async (id: number) => {
    try {
      await Panel.archiveTest(id);
      setSuccessMsg('Test arxivlandi.');
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Arxivlashda xatolik.');
    }
  };

  const restoreSingle = async (id: number) => {
    try {
      await Panel.restoreTest(id);
      setSuccessMsg('Test arxivdan qoralamaga qaytarildi.');
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Tiklashda xatolik.');
    }
  };

  const duplicateSingle = async (id: number) => {
    try {
      await Panel.duplicateTest(id);
      setSuccessMsg('Test nusxasi qoralama sifatida muvaffaqiyatli yaratildi.');
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Nusxa olishda xatolik.');
    }
  };

  const unpublishSingle = async (id: number) => {
    try {
      await Panel.unpublishTest(id);
      setSuccessMsg('Test e\'londan olindi (qoralamaga o\'tkazildi).');
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'E\'londan olishda xatolik.');
    }
  };

  // Request bulk action preview
  const requestBulkAction = async (action: string) => {
    if (selectedIds.length === 0) {
      setErr('Iltimos, avval kamida bitta testni tanlang.');
      return;
    }

    setErr(null);
    setBulkModalErr(null);

    if (action === 'export') {
      try {
        const res = await Panel.bulkActionTests(selectedIds, 'export_metadata');
        const blob = new Blob([JSON.stringify(res, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `tests-export-${new Date().toISOString().slice(0, 10)}.json`;
        a.click();
        URL.revokeObjectURL(url);
        setSuccessMsg(`${selectedIds.length} ta test ma'lumoti JSON formatida yuklab olindi.`);
      } catch (e: unknown) {
        setErr(e instanceof Error ? e.message : 'Eksport qilishda xatolik.');
      }
      return;
    }

    try {
      const preview = await Panel.bulkPreviewTests(selectedIds, action);
      setPreviewData(preview);
      setPendingAction(action);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : 'Amalni tekshirishda xatolik.');
    }
  };

  const confirmBulkAction = async () => {
    if (!pendingAction || selectedIds.length === 0) return;
    setIsProcessingBulk(true);
    setBulkModalErr(null);
    try {
      const res = await Panel.bulkActionTests(selectedIds, pendingAction);
      setPreviewData(null);
      setPendingAction(null);
      setSelectedIds([]);

      if (pendingAction === 'delete' || pendingAction === 'delete_unused_drafts') {
        const del = (res as { deleted_count?: number }).deleted_count || 0;
        const blk = (res as { blocked_count?: number }).blocked_count || 0;
        setSuccessMsg(`Amal yakunlandi: ${del} ta bo'sh qoralama o'chirildi, ${blk} ta test himoyalandi va saqlab qolindi.`);
      } else {
        setSuccessMsg('Guruhli amal muvaffaqiyatli bajarildi.');
      }
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Amalni bajarishda xatolik.';
      setBulkModalErr(msg);
      setErr(msg);
    } finally {
      setIsProcessingBulk(false);
    }
  };

  const openVisibilityAudit = async () => {
    setAuditModalOpen(true);
    setAuditLoading(true);
    setAuditErr(null);
    setAuditConfirmPending(false);
    try {
      const res = await Panel.visibilityAudit();
      setAuditData(res);
      setSelectedAuditIds(res.tests.map((x) => x.id));
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Audit maʼlumotlarini yuklashda xatolik');
      setAuditModalOpen(false);
    } finally {
      setAuditLoading(false);
    }
  };

  const handleApplyAudit = async () => {
    if (selectedAuditIds.length === 0) return;
    if (!auditConfirmPending) {
      setAuditConfirmPending(true);
      return;
    }
    setIsApplyingAudit(true);
    setAuditErr(null);
    try {
      const res = await Panel.applyVisibilityAudit(selectedAuditIds, 'GROUP_ONLY');
      setSuccessMsg(`${res.updated_count} ta test muvaffaqiyatli GROUP_ONLY rejimiga o'tkazildi!`);
      setAuditConfirmPending(false);
      setAuditModalOpen(false);
      load();
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Auditoriyani o\'zgartirishda xatolik yuz berdi';
      setAuditErr(msg);
      setErr(msg);
    } finally {
      setIsApplyingAudit(false);
    }
  };

  return (
    <div style={{ maxWidth: '1280px', margin: '0 auto', padding: '16px' }}>
      {/* Title & Top Action */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: '24px', fontWeight: 800 }}>
            {t('panel_test_control_center')}
          </h1>
          <p className="muted small" style={{ margin: 0 }}>
            Testlarni xavfsiz boshqarish, tahlil qilish va guruhli boshqaruv
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button type="button" className="btn secondary sm" onClick={() => void openVisibilityAudit()}>
            🛡️ {t('panel_visibility_audit', 'Auditoriya Auditi')}
          </button>
          <Link className="btn secondary sm" to="/teacher/ai-converter">
            ✨ AI Konvertor
          </Link>
          <Link className="btn primary sm" to="/panel/tests/new">
            + {t('panel_new_test')}
          </Link>
        </div>
      </div>

      {/* Metrics Summary Header */}
      {!stats && <div className="pt-kpis pt-kpis--pending" aria-hidden="true">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="card pt-kpi" />)}</div>}
      {stats && (
        <div className="pt-kpis">
          {[
            { key: 'panel_total_tests', value: stats.total_count, tone: 'is-total' },
            { key: 'panel_published_tests', value: stats.published_count, tone: 'is-published' },
            { key: 'panel_draft_tests', value: stats.draft_count, tone: 'is-draft' },
            { key: 'panel_archived_tests', value: stats.archived_count, tone: 'is-archived' },
            { key: 'panel_attempted_tests', value: stats.attempted_count, tone: 'is-used' },
          ].map((k) => (
            <div key={k.key} className={`card pt-kpi ${k.tone}`}>
              <div className="muted small">{t(k.key)}</div>
              <div className="pt-kpi__value">{k.value}</div>
            </div>
          ))}
        </div>
      )}

      {/* Notifications */}
      {err && (
        <div style={{ marginBottom: 16 }}>
          <Alert tone="danger" onClose={() => setErr(null)}>
            {err}
          </Alert>
        </div>
      )}
      {successMsg && (
        <div style={{ marginBottom: 16 }}>
          <Alert tone="success" onClose={() => setSuccessMsg(null)}>
            {successMsg}
          </Alert>
        </div>
      )}

      {/* Search and Filters Toolbar */}
      <div className="toolbar" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '14px' }}>
        <input
          style={{ flex: '1 1 220px' }}
          placeholder={t('panel_search_tests') || 'Nomi, tavsifi, muallif...'}
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }}
        />
        <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} style={{ minWidth: '150px' }}>
          <option value="">{t('all') || 'Barcha holatlar'}</option>
          {statuses.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
        <select aria-label={t('subject')} value={subject} onChange={(e) => { setSubject(e.target.value); setPage(1); }}>
          <option value="">{t('subject')}</option>
          {['uzbek', 'english', 'biology', 'chemistry', 'law'].map((value) => <option key={value} value={value}>{t(`subject_${value}`, value)}</option>)}
        </select>
        {authors.length > 0 && <select aria-label={t('panel_author', 'Author')} value={creator}
          onChange={(event) => { setCreator(event.target.value); setPage(1); }}>
          <option value="">{t('panel_author', 'Author')}</option>
          {authors.map((author) => <option key={author.id} value={author.id}>{`${author.first_name} ${author.last_name}`.trim() || author.email}</option>)}
        </select>}
        <select
          aria-label={t('panel_audience_filter')}
          value={audience}
          onChange={(e) => { setAudience(e.target.value); setPage(1); }}
          style={{ maxWidth: '100%' }}
        >
          <option value="">{t('panel_audience_filter')}</option>
          {['GROUP_ONLY', 'GROUP_AND_SUBSCRIBERS', 'SUBSCRIBERS_ONLY', 'PUBLIC_FREE'].map((mode) => (
            <option key={mode} value={mode}>{t(`panel_audience_${mode.toLowerCase()}`)}</option>
          ))}
        </select>
      </div>

      {/* Bulk Action Toolbar */}
      {selectedIds.length > 0 && (
        <div
          className="card"
          style={{
            padding: '12px 16px',
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-strong)',
            color: 'var(--text-primary)',
            marginBottom: '16px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <div style={{ fontWeight: 600 }}>
            📌 {selectedIds.length} ta test tanlandi
            <button className="btn sm ghost" onClick={() => setSelectedIds([])} style={{ marginLeft: '10px' }}>
              Bekor qilish
            </button>
          </div>
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            <button className="btn sm secondary" onClick={() => requestBulkAction('archive')}>
              📦 {t('panel_bulk_archive')}
            </button>
            <button className="btn sm secondary" onClick={() => requestBulkAction('restore')}>
              ↩️ {t('panel_bulk_restore')}
            </button>
            <button className="btn sm secondary" onClick={() => requestBulkAction('unpublish')}>
              📝 {t('panel_bulk_unpublish')}
            </button>
            <button className="btn sm secondary" onClick={() => requestBulkAction('export')}>
              📊 {t('panel_bulk_export')}
            </button>
            <button className="btn sm secondary" onClick={() => requestBulkAction('delete_unused_drafts')}>
              🧹 {t('panel_bulk_clean_drafts')}
            </button>
            <button className="btn sm danger" onClick={() => requestBulkAction('delete')}>
              🗑️ {t('panel_bulk_delete_safe')}
            </button>
          </div>
        </div>
      )}

      {/* Tests list — table on desktop, compact cards under 720px (pt-list.css) */}
      {tests.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', padding: '48px 20px' }}>
          <p style={{ fontSize: '18px', fontWeight: 700, margin: '0 0 8px' }}>
            {loading ? t('pt_loading') : t('pt_empty_title')}
          </p>
          <p className="muted small" style={{ marginBottom: '20px' }}>{t('pt_empty_hint')}</p>
          <Link className="btn primary" to="/panel/tests/new">
            {t('panel_new_test')}
          </Link>
        </div>
      ) : (
        <div className="card pt-list">
          <table className="pt-table">
            <thead>
              <tr>
                <th className="pt-c-check">
                  <label className="pt-check">
                    <input
                      type="checkbox"
                      checked={selectedIds.length === tests.length && tests.length > 0}
                      onChange={toggleSelectAll}
                    />
                    <span className="pt-check__label">{t('pt_select_all')}</span>
                  </label>
                </th>
                <th className="pt-c-title">{t('th_test_name')}</th>
                <th>{t('pt_col_status')}</th>
                <th className="pt-c-num">{t('pt_col_questions')}</th>
                <th className="pt-c-num">{t('pt_col_usage')}</th>
                <th className="pt-c-actions">{t('pt_col_actions')}</th>
              </tr>
            </thead>
            <tbody>
              {tests.map((x) => {
                const isSelected = selectedIds.includes(x.id);
                const status =
                  x.status === 'published' && x.is_active
                    ? { cls: 'is-published', label: t('pt_status_published') }
                    : x.status === 'draft'
                    ? { cls: 'is-draft', label: t('pt_status_draft') }
                    : { cls: 'is-archived', label: t('pt_status_archived') };
                const subjectLabel = x.subject ? t(`subject_${x.subject}`, x.subject) : t('pt_subject_general');
                const attempts = x.attempts_count ?? 0;
                const tasks = x.assignments_count ?? 0;
                const menu = [
                  { id: 'edit', label: t('pt_edit'), onClick: () => navigate(`/panel/tests/${x.id}/edit`) },
                  { id: 'preview', label: t('pt_preview_test', 'Preview test'), onClick: () => navigate(`/tests/${x.id}`) },
                  { id: 'results', label: t('pt_results_history', 'Result history'), onClick: () => navigate(`/tests/${x.id}/gradebook`) },
                  { id: 'dup', label: t('panel_duplicate_test'), onClick: () => void duplicateSingle(x.id) },
                  x.status === 'archived'
                    ? { id: 'restore', label: t('panel_restore_test'), onClick: () => void restoreSingle(x.id) }
                    : { id: 'archive', label: t('panel_archive_test'), onClick: () => void archiveSingle(x.id) },
                  ...(x.status === 'published'
                    ? [{ id: 'unpub', label: t('panel_unpublish_test'), onClick: () => void unpublishSingle(x.id) }]
                    : []),
                  ...(x.status !== 'archived'
                    ? [{ id: 'delete', label: t('pt_delete'), danger: true, onClick: () => removeSingle(x) }]
                    : []),
                  ...(isPlatformAdmin(user) ? [{
                    id: 'manage', label: t('tm_menu'), onClick: () => setManageTarget(x),
                  }, {
                    id: 'attempts', label: t('ta_title'), onClick: () => navigate(`/panel/tests/${x.id}/attempts`),
                  }, {
                    id: 'permanent-delete', label: t('pt_delete_review', 'Review permanent deletion'),
                    danger: true, onClick: () => setPermanentTarget(x),
                  }] : []),
                ];

                return (
                  <tr key={x.id} className={isSelected ? 'is-selected' : undefined}>
                    <td className="pt-c-check">
                      <label className="pt-check">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => toggleSelect(x.id)}
                          aria-label={`${t('pt_select_one')}: ${x.title}`}
                        />
                      </label>
                    </td>
                    <td className="pt-c-title">
                      <Link className="pt-title" to={`/panel/tests/${x.id}/questions`}>{x.title}</Link>
                      <div className="pt-meta">
                        <span>{subjectLabel}</span>
                        {x.course_title && <span>{t('pt_course')}: {x.course_title}</span>}
                        {x.creator_name && <span>{x.creator_name}</span>}
                      </div>
                    </td>
                    <td className="pt-c-status">
                      <span className={`pt-status ${status.cls}`}>{status.label}</span>
                    </td>
                    <td className="pt-c-num pt-c-q">{x.q_count ?? 0}</td>
                    <td className="pt-c-num pt-c-usage">
                      <span className={attempts > 0 ? 'pt-usage is-used' : 'pt-usage'}>
                        {attempts} {t('pt_attempts_n')} · {tasks} {t('pt_tasks_n')}
                      </span>
                    </td>
                    <td className="pt-c-actions">
                      <div className="pt-actions">
                        <Link className="btn sm secondary" to={`/panel/tests/${x.id}/questions`}>
                          {t('pt_questions_btn')}
                        </Link>
                        <Dropdown
                          trigger={
                            <span className="btn sm secondary pt-more" aria-label={`${t('pt_more_actions')}: ${x.title}`}>
                              ⋯
                            </span>
                          }
                          items={menu}
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <div className="pt-pager">
          <div className="muted small">
            {t('pt_page_info')
              .replace('{total}', String(totalCount))
              .replace('{page}', String(page))
              .replace('{pages}', String(totalPages))}
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button className="btn sm secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              ← {t('pt_prev')}
            </button>
            <button
              className="btn sm secondary"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              {t('pt_next')} →
            </button>
          </div>
        </div>
      )}

      {/* Safety Preview Modal */}
      <Modal
        open={Boolean(previewData)}
        onClose={() => {
          if (!isProcessingBulk) {
            setPreviewData(null);
            setPendingAction(null);
            setBulkModalErr(null);
          }
        }}
        title={`🛡️ ${t('panel_preview_title')}`}
        subtitle={t('panel_preview_notice')}
        maxWidth={580}
        footer={
          <>
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                setPreviewData(null);
                setPendingAction(null);
                setBulkModalErr(null);
              }}
              disabled={isProcessingBulk}
            >
              {t('pt_cancel')}
            </button>
            <button
              type="button"
              className={pendingAction === 'delete' || pendingAction === 'delete_unused_drafts' ? 'btn danger' : 'btn primary'}
              onClick={confirmBulkAction}
              disabled={isProcessingBulk}
            >
              {isProcessingBulk ? t('pt_processing') : t('pt_confirm_continue')}
            </button>
          </>
        }
      >
        {previewData && (
          <>
            {bulkModalErr && (
              <div style={{ marginBottom: 14 }}>
                <Alert tone="danger" onClose={() => setBulkModalErr(null)}>
                  {bulkModalErr}
                </Alert>
              </div>
            )}

            <dl className="pt-preview">
              <dt>{t('pt_pv_selected')}</dt><dd><strong>{previewData.total_selected}</strong></dd>
              <dt>{t('pt_pv_drafts')}</dt><dd>{previewData.drafts_count}</dd>
              <dt>{t('pt_pv_published')}</dt><dd>{previewData.published_count}</dd>
              <dt>{t('pt_pv_assigned')}</dt><dd>{previewData.has_assignments_count}</dd>
              <dt>{t('pt_pv_attempts')}</dt><dd>{previewData.has_attempts_count}</dd>
              <dt className="pt-preview__total">{t('pt_pv_safe')}</dt>
              <dd className="pt-preview__total is-danger">{previewData.safe_to_delete_count}</dd>
              <dt>{t('pt_pv_retained')}</dt><dd className="is-safe">{previewData.retained_count}</dd>
            </dl>

            {previewData.blocked_tests.length > 0 && (
              <div>
                <div className="pt-blocked__title">{t('pt_pv_blocked_title')}</div>
                <div
                  style={{
                    maxHeight: '140px',
                    overflowY: 'auto',
                    background: 'var(--danger-bg)',
                    border: '1px solid var(--danger-border)',
                    color: 'var(--danger-text)',
                    padding: '10px 12px',
                    borderRadius: '8px',
                    fontSize: '12px',
                  }}
                >
                  {previewData.blocked_tests.map((b) => (
                    <div key={b.id} style={{ marginBottom: '4px' }}>
                      • <strong>{b.title}</strong> — {b.reason}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </Modal>

      {/* Single Action Confirm Dialog */}
      <ConfirmDialog
        open={Boolean(singleConfirm)}
        onClose={() => {
          if (!singleBusy) setSingleConfirm(null);
        }}
        onConfirm={() => void confirmSingleAction()}
        title={singleConfirm?.mode === 'archive' ? t('pt_dlg_archive_title') : t('pt_dlg_delete_title')}
        message={singleConfirm?.message ?? ''}
        confirmLabel={singleConfirm?.mode === 'archive' ? t('panel_archive_test') : t('pt_confirm_delete')}
        cancelLabel={t('pt_cancel')}
        danger={singleConfirm?.mode === 'delete'}
        loading={singleBusy}
      />

      {manageTarget && <TestManagementReview
        key={`manage-${manageTarget.id}`}
        target={manageTarget}
        onClose={() => setManageTarget(null)}
        onChanged={() => load()}
        onReviewDeletion={() => { setPermanentTarget(manageTarget); setManageTarget(null); }}
        onNewVersion={() => {
          const source = manageTarget;
          setManageTarget(null);
          Panel.duplicateTest(source.id)
            .then((copy) => navigate(`/panel/tests/${String(copy.id)}/questions`))
            .catch((e: unknown) => setErr(e instanceof Error ? e.message : t('error')));
        }}
      />}
      {permanentTarget && <PermanentDeletionReview
        key={permanentTarget.id}
        resource="test"
        target={permanentTarget}
        onClose={() => setPermanentTarget(null)}
        onDeleted={() => {
          setPermanentTarget(null);
          setSelectedIds((ids) => ids.filter((id) => id !== permanentTarget.id));
          setSuccessMsg(t('pt_deleted_permanently', 'Test permanently deleted.'));
          load();
        }}
      />}

      {/* Visibility Audit Modal */}
      <Modal
        open={auditModalOpen}
        onClose={() => {
          if (!isApplyingAudit) {
            setAuditModalOpen(false);
            setAuditConfirmPending(false);
          }
        }}
        title={`🛡️ ${t('panel_visibility_audit_title', 'Ochiq Studio Testlari Auditi')}`}
        subtitle={t(
          'panel_visibility_audit_desc',
          'Eski ochiq (PUBLIC_FREE) o‘qituvchi testlarini aniqlash va ularni xavfsiz faqat guruh aʼzolari uchun (GROUP_ONLY) rejimiga o‘tkazish. O‘quvchilarning barcha mavjud urinishlari, topshiriqlari va natijalari 100% tegilmasdan saqlanadi.',
        )}
        maxWidth={860}
      >
        {auditErr && (
          <div style={{ marginBottom: 14 }}>
            <Alert tone="danger" onClose={() => setAuditErr(null)}>
              {auditErr}
            </Alert>
          </div>
        )}

        {auditLoading ? (
          <div style={{ padding: '32px', textAlign: 'center' }}>
            <p className="muted">{t('loading', 'Tekshirilmoqda...')}</p>
          </div>
        ) : !auditData || auditData.tests.length === 0 ? (
          <Alert tone="success" title="✅ Barcha Studio testlari himoyalangan!">
            Hozirda noo‘rin ochiq qolgan Studio testlari mavjud emas.
          </Alert>
        ) : (
          <>
            <div style={{ marginBottom: 14 }}>
              <Alert tone="warning">
                ⚠️ <strong>{auditData.total_public_tests ?? auditData.total_public_studio_tests ?? auditData.tests.length} ta</strong> ochiq test aniqlandi.
                Quyidagi jadvaldan keraklilarini tanlab, bir bosishda <strong>GROUP_ONLY</strong> ga o‘tkazishingiz mumkin.
              </Alert>
            </div>

            {auditConfirmPending && (
              <div style={{ marginBottom: 14 }}>
                <Alert
                  tone="info"
                  title={`${selectedAuditIds.length} ta test GROUP_ONLY rejimiga o'tkaziladi`}
                >
                  Tarixiy urinishlar va natijalar to'liq saqlanadi. Tasdiqlash uchun o'ngdagi tugmani qayta bosing.
                </Alert>
              </div>
            )}

            <div className="table-wrap" style={{ maxHeight: '360px', overflowY: 'auto', marginBottom: 16 }}>
              <table className="data" style={{ fontSize: '0.85rem' }}>
                <thead>
                  <tr>
                    <th style={{ width: 40 }}>
                      <input
                        type="checkbox"
                        checked={selectedAuditIds.length === auditData.tests.length && auditData.tests.length > 0}
                        onChange={(e) => {
                          setAuditConfirmPending(false);
                          if (e.target.checked) {
                            setSelectedAuditIds(auditData.tests.map((x) => x.id));
                          } else {
                            setSelectedAuditIds([]);
                          }
                        }}
                      />
                    </th>
                    <th>Test nomi</th>
                    <th>O‘qituvchi</th>
                    <th>Markaz</th>
                    <th>Topshiriq</th>
                    <th>Natijalar</th>
                    <th>Hozirgi</th>
                    <th>Taklif</th>
                  </tr>
                </thead>
                <tbody>
                  {auditData.tests.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedAuditIds.includes(item.id)}
                          onChange={() => {
                            setAuditConfirmPending(false);
                            setSelectedAuditIds((prev) =>
                              prev.includes(item.id)
                                ? prev.filter((id) => id !== item.id)
                                : [...prev, item.id],
                            );
                          }}
                        />
                      </td>
                      <td>
                        <strong>{item.title}</strong>
                        <div className="muted small">ID: {item.id}</div>
                      </td>
                      <td>
                        <div>{item.owner_name}</div>
                        <div className="muted small">{item.owner_email}</div>
                      </td>
                      <td>{item.learning_center_name || 'Mustaqil'}</td>
                      <td>{item.active_assignments_count ?? item.active_assignments ?? 0} ta</td>
                      <td>{item.results_count ?? item.existing_attempts_count ?? item.existing_attempts ?? 0} ta</td>
                      <td>
                        <span style={{ color: 'var(--warning-text)', fontWeight: 600 }}>
                          {item.current_audience_mode ?? item.access_policy ?? 'PUBLIC_FREE'}
                        </span>
                      </td>
                      <td>
                        <span style={{ color: 'var(--success-text)', fontWeight: 700 }}>
                          {item.proposed_audience_mode ?? item.proposed_access_policy ?? 'GROUP_ONLY'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
              <span className="muted small">
                {selectedAuditIds.length} ta test tanlandi
              </span>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => {
                    if (auditConfirmPending) {
                      setAuditConfirmPending(false);
                    } else {
                      setAuditModalOpen(false);
                    }
                  }}
                  disabled={isApplyingAudit}
                >
                  {auditConfirmPending ? 'Orqaga' : 'Yopish'}
                </button>
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => void handleApplyAudit()}
                  disabled={selectedAuditIds.length === 0 || isApplyingAudit}
                >
                  {isApplyingAudit
                    ? 'O‘tkazilmoqda...'
                    : auditConfirmPending
                    ? `Tasdiqlash (${selectedAuditIds.length} ta test)`
                    : 'GROUP_ONLY ga o‘tkazish'}
                </button>
              </div>
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}
