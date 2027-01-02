import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Clock, FileJson, FileText, Radio } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { Alert, ConfirmDialog, Dropdown, Modal } from '../components/ui';
import ImpactPreviewDeleteModal from '../components/panel/ImpactPreviewDeleteModal';
import AdminForceDeleteModal from '../components/panel/AdminForceDeleteModal';
import TopicManagerModal from '../components/panel/TopicManagerModal';
import PanelExamControlTab from '../ecosystem/PanelExamControlTab';
import SmartPasteStudio from '../ecosystem/smartPaste/SmartPasteStudio';
import { useLang } from '../i18n/LangContext';
import { isPlatformAdmin, Panel } from '../lib/api';
import { isRaschEligibleSubject } from '../lib/panelGovernance';
import LiveHostConsole from './LiveHostConsole';
import PermanentDeletionReview from './PermanentDeletionReview';
import TestManagementReview from './TestManagementReview';

interface TestItem {
  id: number;
  title: string;
  description?: string;
  course_title?: string;
  subject?: string;
  exam_type?: string;
  is_english?: boolean;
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

const SUBJECT_CHIPS = ['', 'uzbek', 'chemistry', 'biology', 'law', 'english'] as const;

export default function PanelTests() {
  const { t } = useLang();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<'tests' | 'smart_paste' | 'control' | 'live_pin'>('tests');
  const [topicManagerOpen, setTopicManagerOpen] = useState(false);
  const [controlExamId] = useState<number | null>(null);
  const [smartPasteEditId, setSmartPasteEditId] = useState<number | null>(null);
  const [initialLivePin, setInitialLivePin] = useState<string | null>(null);
  const [impactTarget, setImpactTarget] = useState<TestItem | null>(null);
  const [forceDeleteTarget, setForceDeleteTarget] = useState<TestItem | null>(null);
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
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : t('error')))
      .finally(() => setLoading(false));
  }, [q, status, subject, audience, creator, page, t]);

  useEffect(() => {
    const id = setTimeout(load, 250);
    return () => clearTimeout(id);
  }, [load]);

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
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

    // Empty, zero-attempt tests can be quickly removed or archived with minimal friction
    // (full server-side audit logging remains intact).
    if (attempts === 0 && assignments === 0 && test.status !== 'published') {
      setSingleConfirm({
        test,
        mode: 'delete',
        message: t('panel_test_delete_confirm_msg').replace('{title}', test.title),
      });
      return;
    }

    if (isPlatformAdmin(user)) {
      setForceDeleteTarget(test);
      return;
    }

    if (attempts > 0 || assignments > 0 || test.status === 'published') {
      const msg = attempts > 0
        ? t('panel_test_archive_attempts_hint').replace('{n}', String(attempts))
        : assignments > 0
        ? t('panel_test_archive_assignments_hint').replace('{n}', String(assignments))
        : t('panel_test_archive_published_hint');

      setSingleConfirm({
        test,
        mode: 'archive',
        message: msg,
      });
      return;
    }

    setSingleConfirm({
      test,
      mode: 'delete',
      message: t('panel_test_delete_confirm_msg').replace('{title}', test.title),
    });
  };

  const confirmSingleAction = async () => {
    if (!singleConfirm) return;
    setSingleBusy(true);
    try {
      if (singleConfirm.mode === 'archive') {
        await Panel.archiveTest(singleConfirm.test.id);
        setSuccessMsg(t('rc_archived'));
      } else {
        await Panel.deleteTest(singleConfirm.test.id, isPlatformAdmin(user));
        setSuccessMsg(t('pt_deleted_permanently'));
      }
      setSingleConfirm(null);
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setSingleBusy(false);
    }
  };

  const publishSingle = async (id: number) => {
    try {
      await Panel.setTestStatus(id, 'published');
      setSuccessMsg(t('s2_publish_now'));
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error'));
    }
  };

  const restoreSingle = async (id: number) => {
    try {
      await Panel.restoreTest(id);
      setSuccessMsg(t('rc_restored'));
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error'));
    }
  };

  const unpublishSingle = async (id: number) => {
    try {
      await Panel.unpublishTest(id);
      setSuccessMsg(t('tm_done_unpublish'));
      load();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error'));
    }
  };

  const requestBulkAction = async (action: string) => {
    if (selectedIds.length === 0) {
      setErr(t('panel_select_at_least_one'));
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
        setSuccessMsg(`${selectedIds.length} ${t('panel_bulk_export')}`);
      } catch (e: unknown) {
        setErr(e instanceof Error ? e.message : t('error'));
      }
      return;
    }

    try {
      const preview = await Panel.bulkPreviewTests(selectedIds, action);
      setPreviewData(preview);
      setPendingAction(action);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t('error'));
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
        setSuccessMsg(`${del} ${t('pt_pv_safe')} · ${blk} ${t('pt_pv_retained')}`);
      } else {
        setSuccessMsg(t('rc_action_done'));
      }
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : t('error');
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
      setErr(e instanceof Error ? e.message : t('error'));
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
      setSuccessMsg(`${res.updated_count} → GROUP_ONLY`);
      setAuditConfirmPending(false);
      setAuditModalOpen(false);
      load();
    } catch (e) {
      const msg = e instanceof Error ? e.message : t('error');
      setAuditErr(msg);
      setErr(msg);
    } finally {
      setIsApplyingAudit(false);
    }
  };

  return (
    <div className="st-panel-page" style={{ padding: '16px' }}>
      <header className="st-panel-header">
        <div>
          <p className="muted small" style={{ margin: '0 0 4px' }}>
            <Link to="/panel">← {t('panel_back')}</Link>
          </p>
          <h1>{t('panel_test_control_center')}</h1>
          <p>{t('panel_tests_sub')}</p>
        </div>
        <div className="gx-page-actions" style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <Link className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" to="/panel/tests/new" style={{ minHeight: 40 }}>
            + {t('panel_new_test')}
          </Link>
          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            onClick={() => setActiveTab('smart_paste')}
          >
            <FileJson size={14} aria-hidden />
            <span>{t('sp_tab_label')}</span>
          </button>
          <button
            type="button"
            className="btn secondary sm"
            style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center', gap: 6 }}
            onClick={() => setActiveTab('live_pin')}
          >
            <Radio size={14} aria-hidden />
            <span>{t('panel_live_pin_cta')}</span>
          </button>
          <Dropdown
            trigger={
              <span className="btn ghost sm" style={{ minHeight: 40, display: 'inline-flex', alignItems: 'center' }}>
                {t('panel_more_tools_btn')} ▾
              </span>
            }
            items={[
              {
                id: 'topic-manager',
                label: t('pt_topic_manager_btn', 'Mavzular katalogi'),
                onClick: () => setTopicManagerOpen(true),
              },
              {
                id: 'visibility-audit',
                label: t('panel_visibility_audit'),
                onClick: () => void openVisibilityAudit(),
              },
              {
                id: 'grade-correction',
                label: t('panel_grade_correction_nav'),
                onClick: () => navigate('/panel/resources?resource=student_answers'),
              },
              {
                id: 'manual-results',
                label: t('panel_manual_results_nav'),
                onClick: () => navigate('/panel/resources?resource=manual_results'),
              },
              {
                id: 'certificates',
                label: t('panel_certificates_nav'),
                onClick: () => navigate('/panel/resources?resource=certificates'),
              },
            ]}
          />
        </div>
      </header>

      <div
        role="tablist"
        aria-label={t('panel_test_control_center')}
        className="flex flex-nowrap overflow-x-auto gap-2 border-b border-slate-200 dark:border-slate-800 pb-2 mb-3"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'tests'}
          onClick={() => setActiveTab('tests')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'tests'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <FileText size={14} aria-hidden />
          <span>{t('eco_pt_tab_tests', 'Barcha testlar')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'smart_paste'}
          onClick={() => setActiveTab('smart_paste')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'smart_paste'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <FileJson size={14} aria-hidden />
          <span>{t('sp_tab_label')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'control'}
          onClick={() => setActiveTab('control')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'control'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Clock size={14} aria-hidden />
          <span>{t('eco_pt_tab_control', 'Jonli vaqt va kalit/Regrade')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'live_pin'}
          onClick={() => setActiveTab('live_pin')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            activeTab === 'live_pin'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <Radio size={14} aria-hidden />
          <span>{t('eco_pt_tab_live_pin', 'Barcha PIN Live sessiyalar')}</span>
        </button>
      </div>

      {activeTab === 'smart_paste' ? (
        <SmartPasteStudio
          adminMode
          initialEditTestId={smartPasteEditId}
          onCancelEdit={() => setSmartPasteEditId(null)}
          onPublished={() => {
            setSmartPasteEditId(null);
            load();
          }}
          onLaunchedPinLive={(pin) => {
            setSmartPasteEditId(null);
            setInitialLivePin(pin);
            setActiveTab('live_pin');
            load();
          }}
        />
      ) : activeTab === 'control' ? (
        <PanelExamControlTab
          exams={tests.map((item) => ({ id: item.id, title: item.title, subject: item.subject }))}
          initialTestId={controlExamId}
        />
      ) : activeTab === 'live_pin' ? (
        <LiveHostConsole superadminMode initialPin={initialLivePin} />
      ) : (
        <>

      {/* Metrics Summary Header */}
      {!stats && <div className="pt-kpis pt-kpis--pending" aria-hidden="true">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="st-card pt-kpi" />)}</div>}
      {stats && (
        <div className="pt-kpis">
          {[
            { key: 'panel_total_tests', value: stats.total_count, tone: 'is-total' },
            { key: 'panel_published_tests', value: stats.published_count, tone: 'is-published' },
            { key: 'panel_draft_tests', value: stats.draft_count, tone: 'is-draft' },
            { key: 'panel_archived_tests', value: stats.archived_count, tone: 'is-archived' },
            { key: 'panel_attempted_tests', value: stats.attempted_count, tone: 'is-used' },
          ].map((k) => (
            <div key={k.key} className={`st-card pt-kpi ${k.tone}`}>
              <div className="muted small">{t(k.key)}</div>
              <div className="pt-kpi__value">{k.value}</div>
            </div>
          ))}
        </div>
      )}

      {err && <Alert tone="danger" onClose={() => setErr(null)}>{err}</Alert>}
      {successMsg && <Alert tone="success" onClose={() => setSuccessMsg(null)}>{successMsg}</Alert>}

      {/* 5-Subject Stitch Chip Row */}
      <nav className="st-chip-row" aria-label={t('subject')}>
        {SUBJECT_CHIPS.map((subj) => (
          <button
            key={subj || 'all'}
            type="button"
            className={`st-chip${subject === subj ? ' is-active' : ''}`}
            onClick={() => { setSubject(subj); setPage(1); }}
          >
            {subj ? t(`subject_${subj}`, subj) : t('all')}
          </button>
        ))}
      </nav>

      {/* Search and Filters Toolbar */}
      <div className="st-card" style={{ padding: 14 }}>
        <div className="toolbar" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <input
            style={{ flex: '1 1 220px' }}
            type="search"
            placeholder={t('panel_search_tests')}
            value={q}
            onChange={(e) => { setQ(e.target.value); setPage(1); }}
          />
          <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} style={{ minWidth: '150px' }}>
            <option value="">{t('all')}</option>
            {statuses.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
          {authors.length > 0 && (
            <select
              aria-label={t('panel_author')}
              value={creator}
              onChange={(event) => { setCreator(event.target.value); setPage(1); }}
            >
              <option value="">{t('panel_author')}</option>
              {authors.map((author) => (
                <option key={author.id} value={author.id}>
                  {`${author.first_name} ${author.last_name}`.trim() || author.email}
                </option>
              ))}
            </select>
          )}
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
            style={{
              marginTop: 12,
              paddingTop: 12,
              borderTop: '1px solid var(--st-border-subtle)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
            }}
          >
            <div style={{ fontWeight: 700 }}>
              {t('next93_selected').replace('{n}', String(selectedIds.length))}
              <button type="button" className="btn sm ghost" onClick={() => setSelectedIds([])} style={{ marginLeft: '10px' }}>
                {t('pt_cancel')}
              </button>
            </div>
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
              <button type="button" className="btn sm secondary" onClick={() => void requestBulkAction('archive')}>
                {t('panel_bulk_archive')}
              </button>
              <button type="button" className="btn sm secondary" onClick={() => void requestBulkAction('restore')}>
                {t('panel_bulk_restore')}
              </button>
              <button type="button" className="btn sm secondary" onClick={() => void requestBulkAction('unpublish')}>
                {t('panel_bulk_unpublish')}
              </button>
              <button type="button" className="btn sm secondary" onClick={() => void requestBulkAction('export')}>
                {t('panel_bulk_export')}
              </button>
              <button type="button" className="btn sm secondary" onClick={() => void requestBulkAction('delete_unused_drafts')}>
                {t('panel_bulk_clean_drafts')}
              </button>
              <button type="button" className="btn sm danger" onClick={() => void requestBulkAction('delete')}>
                {t('panel_bulk_delete_safe')}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Tests list */}
      {tests.length === 0 ? (
        <div className="st-card" style={{ textAlign: 'center', padding: '48px 20px' }}>
          <p style={{ fontSize: '18px', fontWeight: 700, margin: '0 0 8px' }}>
            {loading ? t('pt_loading') : t('pt_empty_title')}
          </p>
          <p className="muted small" style={{ marginBottom: '20px' }}>{t('pt_empty_hint')}</p>
          <Link className="st-btn-3d st-btn-3d--emerald" to="/panel/tests/new">
            {t('panel_new_test')}
          </Link>
        </div>
      ) : (
        <div className="st-card pt-list" style={{ padding: 0 }}>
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
                const statusInfo =
                  x.status === 'published' && x.is_active
                    ? { cls: 'st-pill--emerald', label: t('pt_status_published') }
                    : x.status === 'draft'
                    ? { cls: 'st-pill--amber', label: t('pt_status_draft') }
                    : { cls: '', label: t('pt_status_archived') };
                const subjectLabel = x.subject ? t(`subject_${x.subject}`, x.subject) : t('pt_subject_general');
                const raschEligible = isRaschEligibleSubject(x.subject, x.is_english, x.exam_type);
                const isEnglish = !raschEligible && (x.is_english || x.subject === 'english' || (x.exam_type || '').toLowerCase().includes('ielts') || (x.exam_type || '').toLowerCase().includes('cefr'));
                const attempts = x.attempts_count ?? 0;
                const tasks = x.assignments_count ?? 0;
                const menu = [
                  { id: 'edit', label: t('pt_edit'), onClick: () => navigate(`/panel/tests/${x.id}/edit`) },
                  {
                    id: 'edit-json',
                    label: t('sp_edit_json_btn'),
                    onClick: () => {
                      setSmartPasteEditId(x.id);
                      setActiveTab('smart_paste');
                    },
                  },
                  {
                    id: 'live-pin',
                    label: t('panel_assign_live_pin_action'),
                    onClick: () => {
                      setActiveTab('live_pin');
                    },
                  },
                  {
                    id: 'results',
                    label: t('panel_results_export_action'),
                    onClick: () => navigate(`/teacher/studio/${x.id}/results`),
                  },
                  ...(x.status !== 'published'
                    ? [{ id: 'publish', label: t('s2_publish_now'), onClick: () => void publishSingle(x.id) }]
                    : [{ id: 'unpub', label: t('panel_unpublish_test'), onClick: () => void unpublishSingle(x.id) }]),
                  ...(isPlatformAdmin(user)
                    ? [
                        { id: 'manage', label: t('tm_menu'), onClick: () => setManageTarget(x) },
                        {
                          id: 'force-delete',
                          label: t('pt_safe_force_delete'),
                          danger: true,
                          onClick: () => removeSingle(x),
                        },
                      ]
                    : [
                        ...(x.status !== 'archived'
                          ? [{ id: 'delete', label: t('pt_delete'), danger: true, onClick: () => removeSingle(x) }]
                          : [{ id: 'restore', label: t('s2_unarchive'), onClick: () => void restoreSingle(x.id) }]),
                      ]),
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
                        {isEnglish && <span className="st-pill st-pill--indigo">IELTS / CEFR</span>}
                        {raschEligible && <span className="st-pill st-pill--gold">Rasch 2.0</span>}
                        {x.course_title && <span>{t('pt_course')}: {x.course_title}</span>}
                        {x.creator_name && <span>{x.creator_name}</span>}
                      </div>
                    </td>
                    <td className="pt-c-status">
                      <span className={`st-pill ${statusInfo.cls}`}>{statusInfo.label}</span>
                    </td>
                    <td className="pt-c-num pt-c-q">{x.q_count ?? 0}</td>
                    <td className="pt-c-num pt-c-usage">
                      <span className={attempts > 0 ? 'pt-usage is-used' : 'pt-usage'}>
                        {attempts} {t('pt_attempts_n')} · {tasks} {t('pt_tasks_n')}
                      </span>
                    </td>
                    <td className="pt-c-actions">
                      <div className="pt-actions">
                        <button
                          type="button"
                          className="btn sm secondary"
                          onClick={() => {
                            setSmartPasteEditId(x.id);
                            setActiveTab('smart_paste');
                          }}
                        >
                          <FileJson size={13} aria-hidden /> {t('sp_edit_json_btn')}
                        </button>
                        <Link className="btn sm secondary" to={`/panel/tests/${x.id}/questions`}>
                          {t('pt_questions_btn')}
                        </Link>
                        {x.status !== 'published' && (
                          <button
                            type="button"
                            className="btn sm primary"
                            style={{ minHeight: 36 }}
                            onClick={() => void (x.status === 'archived' ? restoreSingle(x.id) : publishSingle(x.id))}
                          >
                            {x.status === 'archived' ? t('s2_unarchive') : t('s2_publish_now')}
                          </button>
                        )}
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
            <button type="button" className="btn sm secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              ← {t('pt_prev')}
            </button>
            <button type="button" className="btn sm secondary" disabled={page >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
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
        title={t('panel_preview_title')}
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
              onClick={() => void confirmBulkAction()}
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
        onClose={() => { if (!singleBusy) setSingleConfirm(null); }}
        onConfirm={() => void confirmSingleAction()}
        title={singleConfirm?.mode === 'archive' ? t('pt_dlg_archive_title') : t('pt_dlg_delete_title')}
        message={singleConfirm?.message ?? ''}
        confirmLabel={singleConfirm?.mode === 'archive' ? t('panel_archive_test') : t('pt_confirm_delete')}
        cancelLabel={t('pt_cancel')}
        danger={singleConfirm?.mode === 'delete'}
        loading={singleBusy}
      />

      {manageTarget && (
        <TestManagementReview
          key={`manage-${manageTarget.id}`}
          target={manageTarget}
          onClose={() => setManageTarget(null)}
          onChanged={() => load()}
          onReviewDeletion={() => { setImpactTarget(manageTarget); setManageTarget(null); }}
          onNewVersion={() => {
            const source = manageTarget;
            setManageTarget(null);
            Panel.duplicateTest(source.id)
              .then((copy) => navigate(`/panel/tests/${String(copy.id)}/questions`))
              .catch((e: unknown) => setErr(e instanceof Error ? e.message : t('error')));
          }}
        />
      )}

      {impactTarget && (
        <ImpactPreviewDeleteModal
          key={`impact-test-${impactTarget.id}`}
          resource="tests"
          row={{ id: impactTarget.id, title: impactTarget.title }}
          onClose={() => setImpactTarget(null)}
          onDeleted={() => {
            setSelectedIds((ids) => ids.filter((id) => id !== impactTarget.id));
            setImpactTarget(null);
            setSuccessMsg(t('pt_deleted_permanently'));
            load();
          }}
        />
      )}

      {forceDeleteTarget && (
        <AdminForceDeleteModal
          isOpen
          entityType="test"
          entityId={forceDeleteTarget.id}
          entityTitle={forceDeleteTarget.title}
          onClose={() => setForceDeleteTarget(null)}
          onDeleted={() => {
            setSelectedIds((ids) => ids.filter((id) => id !== forceDeleteTarget.id));
            setForceDeleteTarget(null);
            setSuccessMsg(t('pt_deleted_permanently'));
            load();
          }}
        />
      )}

      {permanentTarget && (
        <PermanentDeletionReview
          key={permanentTarget.id}
          resource="test"
          target={permanentTarget}
          onClose={() => setPermanentTarget(null)}
          onOpenResourceReview={() => {
            const next = permanentTarget;
            setPermanentTarget(null);
            setImpactTarget(next);
          }}
          onDeleted={() => {
            setPermanentTarget(null);
            setSelectedIds((ids) => ids.filter((id) => id !== permanentTarget.id));
            setSuccessMsg(t('pt_deleted_permanently'));
            load();
          }}
        />
      )}

      {/* Visibility Audit Modal */}
      <Modal
        open={auditModalOpen}
        onClose={() => {
          if (!isApplyingAudit) {
            setAuditModalOpen(false);
            setAuditConfirmPending(false);
          }
        }}
        title={t('panel_visibility_audit_title')}
        subtitle={t('panel_visibility_audit_desc')}
        maxWidth={860}
        footer={
          auditData && auditData.tests.length > 0 ? (
            <>
              <span className="muted small" style={{ marginRight: 'auto', alignSelf: 'center' }}>
                {selectedAuditIds.length} {t('next93_selected').replace('{n}', String(selectedAuditIds.length))}
              </span>
              <button
                type="button"
                className="btn secondary"
                onClick={() => {
                  if (auditConfirmPending) setAuditConfirmPending(false);
                  else setAuditModalOpen(false);
                }}
                disabled={isApplyingAudit}
              >
                {auditConfirmPending ? t('back') : t('close')}
              </button>
              <button
                type="button"
                className="btn primary"
                onClick={() => void handleApplyAudit()}
                disabled={selectedAuditIds.length === 0 || isApplyingAudit}
              >
                {isApplyingAudit
                  ? t('pt_processing')
                  : auditConfirmPending
                    ? `${t('confirm')} (${selectedAuditIds.length})`
                    : 'GROUP_ONLY'}
              </button>
            </>
          ) : (
            <button type="button" className="btn secondary" onClick={() => setAuditModalOpen(false)}>
              {t('close')}
            </button>
          )
        }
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
            <p className="muted">{t('loading')}</p>
          </div>
        ) : !auditData || auditData.tests.length === 0 ? (
          <Alert tone="success" title={t('panel_audit_all_protected_title')}>
            {t('panel_audit_all_protected_desc')}
          </Alert>
        ) : (
          <>
            <div style={{ marginBottom: 14 }}>
              <Alert tone="warning">
                <strong>{auditData.total_public_tests ?? auditData.total_public_studio_tests ?? auditData.tests.length}</strong> — GROUP_ONLY
              </Alert>
            </div>

            {auditConfirmPending && (
              <div style={{ marginBottom: 14 }}>
                <Alert tone="info" title={`${selectedAuditIds.length} → GROUP_ONLY`}>
                  {t('panel_visibility_audit_desc')}
                </Alert>
              </div>
            )}

            <div className="table-wrap" style={{ maxHeight: '360px', overflowY: 'auto' }}>
              <table className="data" style={{ fontSize: '0.85rem' }}>
                <thead>
                  <tr>
                    <th style={{ width: 40 }}>
                      <input
                        type="checkbox"
                        checked={selectedAuditIds.length === auditData.tests.length && auditData.tests.length > 0}
                        onChange={(e) => {
                          setAuditConfirmPending(false);
                          if (e.target.checked) setSelectedAuditIds(auditData.tests.map((x) => x.id));
                          else setSelectedAuditIds([]);
                        }}
                      />
                    </th>
                    <th>{t('th_test_name')}</th>
                    <th>{t('panel_author')}</th>
                    <th>{t('enterprise_title')}</th>
                    <th>{t('pt_tasks_n')}</th>
                    <th>{t('results')}</th>
                    <th>{t('rc_col_state')}</th>
                    <th>GROUP_ONLY</th>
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
                              prev.includes(item.id) ? prev.filter((id) => id !== item.id) : [...prev, item.id],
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
                      <td>{item.learning_center_name || '—'}</td>
                      <td>{item.active_assignments_count ?? item.active_assignments ?? 0}</td>
                      <td>{item.results_count ?? item.existing_attempts_count ?? item.existing_attempts ?? 0}</td>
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
          </>
        )}
      </Modal>
        </>
      )}
      <TopicManagerModal open={topicManagerOpen} onClose={() => setTopicManagerOpen(false)} />
    </div>
  );
}
