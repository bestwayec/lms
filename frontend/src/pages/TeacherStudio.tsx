import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Archive, BarChart3, Copy, Download, FileJson, FileText, KeyRound, PenLine, Plus, RotateCcw, Search, Share2, Trash2 } from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Panel, TeacherEssays, canReviewEssays, isPlatformAdmin, type ApiError, type TeacherEssayCard } from '../lib/api';
import {
  ASSESSMENT_CATEGORIES,
  STUDIO_SUBJECTS,
  StudioApi,
  type RashLibraryEntry,
  type StudioListItem,
} from '../lib/studio';
import AssignDialog from '../components/studio/AssignDialog';
import EssayReviewDrawer from '../components/studio/EssayReviewDrawer';
import ImpactPreviewDeleteModal from '../components/panel/ImpactPreviewDeleteModal';
import SmartPasteStudio from '../ecosystem/smartPaste/SmartPasteStudio';
import TeacherAccessCodesPanel from '../components/studio/TeacherAccessCodesPanel';
import {
  computeStudioStatusCounts,
  filterStudioTestsByStatus,
  getEssayQueueCardPresentation,
  getStudioCardCapabilities,
  type StudioStatusTab,
} from '../lib/phase4rHelpers';

/** Teacher Studio hub & Test Bank: my tests (search, filter, archive/restore, impact delete, duplicate, export, edit, assign, results) and essays waiting for review. */
export default function TeacherStudio() {
  const { t } = useLang();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [tests, setTests] = useState<StudioListItem[] | null>(null);
  const [essays, setEssays] = useState<TeacherEssayCard[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [assignFor, setAssignFor] = useState<(RashLibraryEntry & { rash?: boolean }) | null>(null);
  const [rashLibrary, setRashLibrary] = useState<RashLibraryEntry[]>([]);
  const [reviewId, setReviewId] = useState<number | null>(null);
  const [impactDeleteTarget, setImpactDeleteTarget] = useState<{ id: number; title: string } | null>(null);
  const [search, setSearch] = useState('');
  const [statusTab, setStatusTab] = useState<StudioStatusTab>('all');
  const [subjectFilter, setSubjectFilter] = useState<string>('all');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [busyId, setBusyId] = useState<number | null>(null);
  const [workspaceTab, setWorkspaceTab] = useState<'bank' | 'smart_paste' | 'access_codes'>('bank');
  const [smartPasteEditId, setSmartPasteEditId] = useState<number | null>(null);
  const reviewer = canReviewEssays(user);
  const adminUser = isPlatformAdmin(user);

  const loadTests = useCallback(() => {
    StudioApi.list({
      q: search.trim() || undefined,
      status: 'all',
      subject: subjectFilter,
      category: categoryFilter,
    })
      .then(setTests)
      .catch((e) => setErr(e instanceof Error ? e.message : t('err_retry_js')));
  }, [search, subjectFilter, categoryFilter, t]);

  const loadEssays = useCallback(() => {
    if (!reviewer) return;
    TeacherEssays.queue()
      .then((q) => setEssays([...q.student_requested, ...q.pending]))
      .catch(() => setEssays([]));
  }, [reviewer]);

  useEffect(() => {
    loadTests();
    loadEssays();
  }, [loadTests, loadEssays]);

  useEffect(() => {
    let active = true;
    StudioApi.rashLibrary().then((entries) => {
      if (active && Array.isArray(entries)) setRashLibrary(entries);
    }).catch(() => {});
    return () => { active = false; };
  }, []);

  const openAssign = async (id: number) => {
    try {
      const { test, links, assignments } = await StudioApi.detail(id);
      setAssignFor({ id: test.id, title: test.title, links, assignments });
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    }
  };

  const handleDuplicate = async (id: number, reorderQuestions = false) => {
    setBusyId(id);
    setErr(null);
    try {
      const variant = await StudioApi.duplicate(id, reorderQuestions);
      if (reorderQuestions) {
        navigate(`/teacher/studio/${variant.test.id}/edit`);
        return;
      }
      setNotice(t('studio_duplicated', 'Test nusxasi yaratildi (Qoralama)'));
      loadTests();
    } catch (e) {
      const failure = e as ApiError;
      setErr(t(`studio_err_${failure.code}`, failure.message || t('err_retry_js')));
    } finally {
      setBusyId(null);
    }
  };

  const handleArchive = async (id: number) => {
    setBusyId(id);
    setErr(null);
    try {
      await Panel.archiveTest(id);
      setNotice(t('studio_archived_ok', 'Test arxivlandi'));
      loadTests();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusyId(null);
    }
  };

  const handleRestore = async (id: number) => {
    setBusyId(id);
    setErr(null);
    try {
      await Panel.restoreTest(id);
      setNotice(t('studio_restored_ok', 'Test arxivdan qoralamaga qaytarildi'));
      loadTests();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('err_retry_js'));
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (id: number, title: string) => {
    if (!window.confirm(t('studio_delete_confirm', `"${title}" testini o'chirmoqchimisiz?`))) {
      return;
    }
    setBusyId(id);
    setErr(null);
    try {
      await StudioApi.delete(id);
      setNotice(t('studio_deleted', 'Test muvaffaqiyatli o‘chirildi'));
      loadTests();
    } catch (e) {
      const code = (e as { code?: string })?.code;
      if (code === 'has_attempts') {
        setErr(t('studio_err_has_attempts', 'Ushbu testni o‘chirib bo‘lmaydi: o‘quvchilar allaqachon topshirgan!'));
      } else {
        setErr(e instanceof Error ? e.message : t('err_retry_js'));
      }
    } finally {
      setBusyId(null);
    }
  };

  const statusCounts = useMemo(() => computeStudioStatusCounts(tests ?? []), [tests]);
  const visibleTests = useMemo(
    () => (tests === null ? null : filterStudioTestsByStatus(tests, statusTab)),
    [tests, statusTab],
  );

  return (
    <div className="studio-page st-studio-page">
      <header className="studio-hub__head st-card" style={{ padding: '18px 20px', marginBottom: 16 }}>
        <div>
          <span className="st-pill st-pill--indigo" style={{ marginBottom: 6 }}>
            {t('sb_hub_badge', 'Smart Builder 3.0 & Test Bank')}
          </span>
          <h1 className="studio-h1">{t('studio_title', 'Ustoz Test Banki & Studiyasi')}</h1>
          <p className="muted">{t('studio_subtitle', 'Savollar tuzing, guruhga biriktiring va natijalarni tahlil qiling')}</p>
        </div>
        <div className="st-header-actions" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/tests/create" className="st-btn-3d st-btn-3d--amber st-btn-3d--sm">
            {t('studio_quick_create_btn')}
          </Link>
          <Link to="/teacher/studio/new" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
            <Plus size={16} aria-hidden="true" /> {t('studio_new_test')}
          </Link>
        </div>
      </header>

      <div
        role="tablist"
        aria-label={t('studio_title', 'Ustoz Test Banki & Studiyasi')}
        className="flex flex-nowrap overflow-x-auto gap-2 border-b border-slate-200 dark:border-slate-800 pb-2 mb-4"
      >
        <button
          type="button"
          role="tab"
          aria-selected={workspaceTab === 'bank'}
          onClick={() => setWorkspaceTab('bank')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            workspaceTab === 'bank'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <FileText size={14} aria-hidden />
          <span>{t('studio_my_tests', 'Mening testlarim')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={workspaceTab === 'smart_paste'}
          onClick={() => setWorkspaceTab('smart_paste')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            workspaceTab === 'smart_paste'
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
          aria-selected={workspaceTab === 'access_codes'}
          onClick={() => setWorkspaceTab('access_codes')}
          className={`shrink-0 inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold cursor-pointer border-b-2 transition-colors ${
            workspaceTab === 'access_codes'
              ? 'bg-emerald-600 text-white border-emerald-700'
              : 'border-transparent text-slate-600 dark:text-slate-300'
          }`}
        >
          <KeyRound size={14} aria-hidden />
          <span>{t('tac_tab_label')}</span>
        </button>
      </div>

      {err && (
        <div className="studio-alert is-bad" role="alert">
          {err}
        </div>
      )}
      {notice && (
        <div className="studio-alert is-ok" role="status">
          {notice}
        </div>
      )}

      {workspaceTab === 'access_codes' ? (
        <TeacherAccessCodesPanel tests={tests ?? []} />
      ) : workspaceTab === 'smart_paste' ? (
        <SmartPasteStudio
          adminMode={adminUser}
          initialEditTestId={smartPasteEditId}
          onCancelEdit={() => setSmartPasteEditId(null)}
          onPublished={(res) => {
            setSmartPasteEditId(null);
            setNotice(t('sp_published_ok').replace('{title}', res.title));
            loadTests();
          }}
          onLaunchedPinLive={(pin) => {
            setSmartPasteEditId(null);
            loadTests();
            navigate(`/teacher/live?pin=${encodeURIComponent(pin)}`);
          }}
        />
      ) : (
        <>

      {rashLibrary.length > 0 && (
        <section className="st-card" style={{ marginBottom: 16 }}>
          <h2>{t('rash_premium_library')}</h2>
          <ul className="studio-assigned">
            {rashLibrary.map((entry) => (
              <li key={entry.id}>
                <strong>{entry.title}</strong>
                <div className="error-boundary-actions">
                  <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => setAssignFor({ ...entry, rash: true })}>
                    {t('studio_assign')}
                  </button>
                  {!!entry.assignments.length && (
                    <Link className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" to={`/tests/${entry.id}/gradebook`}>
                      {t('studio_results')}
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Test Bank Filter & Search Controls */}
      <section className="st-card studio-bank-bar" style={{ padding: '12px 16px', marginBottom: 16 }}>
        <div className="st-studio-toolbar">
          <div className="st-studio-toolbar__filters">
            <div className="st-studio-search-wrap">
              <Search size={15} style={{ position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)', color: 'var(--st-text-muted)', pointerEvents: 'none' }} aria-hidden="true" />
              <input
                type="search"
                className="st-studio-search-input"
                placeholder={t('studio_search_ph', 'Test nomi yoki kod bo‘yicha qidirish...')}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select
              style={{ height: 40, borderRadius: 10, border: '1px solid var(--st-border-strong)', background: 'var(--st-bg-surface)', color: 'var(--st-text-primary)', padding: '0 10px', fontSize: '0.9rem' }}
              value={subjectFilter}
              onChange={(e) => setSubjectFilter(e.target.value)}
              aria-label={t('filter_by_subject', 'Fan bo‘yicha filter')}
            >
              <option value="all">{t('all_subjects', 'Barcha fanlar')}</option>
              {STUDIO_SUBJECTS.map((sub) => (
                <option key={sub} value={sub}>
                  {t(`studio_subject_${sub}`, sub)}
                </option>
              ))}
            </select>
            <select
              style={{ height: 40, borderRadius: 10, border: '1px solid var(--st-border-strong)', background: 'var(--st-bg-surface)', color: 'var(--st-text-primary)', padding: '0 10px', fontSize: '0.9rem' }}
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              aria-label={t('filter_by_category', 'Kategoriya bo‘yicha filter')}
            >
              <option value="all">{t('all_categories', 'Barcha kategoriyalar')}</option>
              {ASSESSMENT_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {t(`studio_category_${cat}`, cat)}
                </option>
              ))}
            </select>
          </div>

          <div className="st-chip-row" role="tablist" aria-label={t('status', 'Holat')} style={{ alignItems: 'center' }}>
            <button
              type="button"
              role="tab"
              aria-selected={statusTab === 'all'}
              className={`st-chip ${statusTab === 'all' ? 'is-active' : ''}`}
              onClick={() => setStatusTab('all')}
            >
              {t('all', 'Barchasi')} ({statusCounts.all})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={statusTab === 'published'}
              className={`st-chip ${statusTab === 'published' ? 'is-active' : ''}`}
              onClick={() => setStatusTab('published')}
            >
              ● {t('studio_status_published', 'E’lon qilingan')} ({statusCounts.published})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={statusTab === 'draft'}
              className={`st-chip ${statusTab === 'draft' ? 'is-active' : ''}`}
              onClick={() => setStatusTab('draft')}
            >
              ✎ {t('studio_status_draft', 'Qoralama')} ({statusCounts.draft})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={statusTab === 'archived'}
              className={`st-chip ${statusTab === 'archived' ? 'is-active' : ''}`}
              onClick={() => setStatusTab('archived')}
            >
              📦 {t('studio_status_archived', 'Arxivlangan')} ({statusCounts.archived})
            </button>
          </div>
        </div>
      </section>

      <div className="studio-hub">
        <section className="st-card studio-hub__tests" aria-labelledby="studio-my-tests">
          <h2 id="studio-my-tests">{t('studio_my_tests', 'Mening testlarim')}</h2>
          {visibleTests === null ? (
            <div className="studio-skeleton" role="status" aria-label={t('loading')} />
          ) : visibleTests.length === 0 ? (
            <div className="studio-empty">
              <p>{t('studio_no_tests', 'Hozircha testlar mavjud emas')}</p>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                <Link to="/teacher/studio/new" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm">
                  {t('studio_new_test')}
                </Link>
              </div>
            </div>
          ) : (
            <ul className="studio-list">
              {visibleTests.map((test) => {
                const caps = getStudioCardCapabilities(test, { isAdmin: adminUser });
                return (
                  <li key={test.id} className="studio-list__item st-card--interactive" style={{ alignItems: 'flex-start', flexWrap: 'wrap', gap: 12, padding: '12px 14px', borderRadius: 12 }}>
                    <div className="studio-list__main" style={{ flex: '1 1 280px' }}>
                      <strong>{test.title}</strong>
                      <div className="muted small" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4, alignItems: 'center' }}>
                        <span className={`studio-status is-${test.status}`}>{t(`studio_status_${test.status}`, test.status)}</span>
                        <span>·</span>
                        <span>{t(`studio_subject_${test.subject}`, test.subject)}</span>
                        {test.assessment_category && (
                          <>
                            <span>·</span>
                            <span style={{ background: 'var(--st-bg-elevated)', padding: '1px 6px', borderRadius: 4, fontSize: '0.8rem' }}>
                              {t(`studio_category_${test.assessment_category}`, test.assessment_category)}
                            </span>
                          </>
                        )}
                        {test.is_timed === false && (
                          <>
                            <span>·</span>
                            <span style={{ color: 'var(--st-text-muted)', fontSize: '0.8rem' }}>{t('studio_time_untimed', 'Vaqt cheklovisiz')}</span>
                          </>
                        )}
                        <span>·</span>
                        <span>{t('studio_n_questions', '{n} ta savol').replace('{n}', String(test.questions))}</span>
                        <span>·</span>
                        <span>{t('studio_n_attempts', '{n} ta topshirish').replace('{n}', String(test.attempts))}</span>
                        {test.mock_code && (
                          <>
                            <span>·</span>
                            <code style={{ background: 'var(--st-bg-elevated)', padding: '2px 6px', borderRadius: 4 }}>{test.mock_code}</code>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="studio-list__actions" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      {caps.canEdit && (
                        <>
                          <button
                            type="button"
                            className="btn sm secondary"
                            onClick={() => {
                              setSmartPasteEditId(test.id);
                              setWorkspaceTab('smart_paste');
                            }}
                          >
                            <FileJson size={14} aria-hidden="true" /> {t('sp_edit_json_btn')}
                          </button>
                          <Link className="btn sm" to={`/teacher/studio/${test.id}/edit`}>
                            <PenLine size={14} aria-hidden="true" /> {t('studio_edit', 'Tahrirlash')}
                          </Link>
                        </>
                      )}
                      {caps.canView && (
                        <Link className="btn sm" to={`/teacher/studio/${test.id}/edit`}>
                          {t('studio_view', 'Ko‘rish')}
                        </Link>
                      )}
                      {!caps.canRestore && (
                        <button
                          type="button"
                          className="btn sm"
                          title={t('studio_duplicate', 'Nusxasini yaratish')}
                          disabled={busyId === test.id}
                          onClick={() => void handleDuplicate(test.id)}
                        >
                          <Copy size={14} aria-hidden="true" /> {t('studio_copy_btn', 'Nusxa')}
                        </button>
                      )}
                      {test.is_studio && !caps.canRestore && (
                        <button type="button" className="btn sm secondary" disabled={busyId === test.id} onClick={() => void handleDuplicate(test.id, true)}>
                          {t('studio_create_variant')}
                        </button>
                      )}
                      {caps.canAssign && (
                        <button type="button" className="btn sm primary" onClick={() => void openAssign(test.id)}>
                          <Share2 size={14} aria-hidden="true" /> {t('studio_assign', 'Biriktirish')}
                        </button>
                      )}
                      <a
                        href={StudioApi.exportUrl(test.id)}
                        download={`test_${test.id}.csv`}
                        className="btn sm ghost"
                        title={t('studio_export_csv', 'CSV yuklab olish')}
                      >
                        <Download size={14} aria-hidden="true" /> CSV
                      </a>
                      <Link className="btn sm" to={`/teacher/studio/${test.id}/results`}>
                        <BarChart3 size={14} aria-hidden="true" /> {t('studio_results', 'Natijalar')}
                      </Link>
                      {caps.canArchive && (
                        <button
                          type="button"
                          className="btn sm secondary"
                          disabled={busyId === test.id}
                          onClick={() => void handleArchive(test.id)}
                        >
                          <Archive size={14} aria-hidden="true" /> {t('studio_archive_btn', 'Arxivlash')}
                        </button>
                      )}
                      {caps.canRestore && (
                        <button
                          type="button"
                          className="btn sm primary"
                          disabled={busyId === test.id}
                          onClick={() => void handleRestore(test.id)}
                        >
                          <RotateCcw size={14} aria-hidden="true" /> {t('studio_restore_btn', 'Tiklash')}
                        </button>
                      )}
                      {caps.canImpactDelete && (
                        <button
                          type="button"
                          className="btn danger sm"
                          disabled={busyId === test.id}
                          onClick={() => setImpactDeleteTarget({ id: test.id, title: test.title })}
                        >
                          <Trash2 size={14} aria-hidden="true" /> {t('studio_permanent_delete_btn', 'Butunlay o‘chirish')}
                        </button>
                      )}
                      {caps.canDirectDelete && (
                        <button
                          type="button"
                          className="btn danger sm"
                          disabled={busyId === test.id}
                          title={t('delete', 'O‘chirish')}
                          onClick={() => void handleDelete(test.id, test.title)}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {reviewer && (
          <section className="st-card studio-hub__essays" aria-labelledby="studio-essays-h">
            <h2 id="studio-essays-h">{t('studio_essays_waiting', 'Tekshirish kutilayotgan esselar')}</h2>
            {essays === null ? (
              <div className="studio-skeleton" role="status" aria-label={t('loading')} />
            ) : essays.length === 0 ? (
              <p className="muted">{t('tr_no_items', 'Esselar mavjud emas')}</p>
            ) : (
              <ul className="studio-list">
                {essays.slice(0, 12).map((e) => {
                  const pres = getEssayQueueCardPresentation(e);
                  const displayTitle = pres.title ?? t('studio_essay_fallback_title', 'Esse topshirig‘i');
                  return (
                    <li key={e.id} className="studio-list__item">
                      <div className="studio-list__main">
                        <strong>{e.student}</strong>
                        <span className="muted small" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 2 }}>
                          <span>{displayTitle}</span>
                          <span>·</span>
                          {pres.hasAiScore ? (
                            <span>{t('tr_ai_score', 'AI ball')}: {pres.scoreText}</span>
                          ) : (
                            <span className="st-pill st-pill--amber">{t(pres.pendingPillKey, 'AI baholanmagan')}</span>
                          )}
                          {e.teacher_review_requested && (
                            <>
                              <span>·</span>
                              <span>{t('tr_requested', 'O‘quvchi so‘ragan')}</span>
                            </>
                          )}
                        </span>
                      </div>
                      <button type="button" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={() => setReviewId(e.id)}>
                        {t('studio_quick_review', 'Tekshirish')}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            <Link to="/teacher/essays" className="small">
              {t('view_all', 'Barchasini ko‘rish')} →
            </Link>
          </section>
        )}
      </div>
      </>
      )}

      {assignFor && (
        <AssignDialog
          testId={assignFor.id}
          testTitle={assignFor.title}
          links={assignFor.links}
          assignments={assignFor.assignments}
          rash={assignFor.rash}
          onClose={() => setAssignFor(null)}
          onAssigned={() => loadTests()}
        />
      )}
      {reviewId !== null && (
        <EssayReviewDrawer submissionId={reviewId} onClose={() => setReviewId(null)} onSaved={() => loadEssays()} />
      )}
      {impactDeleteTarget && (
        <ImpactPreviewDeleteModal
          resource="tests"
          row={impactDeleteTarget}
          onClose={() => setImpactDeleteTarget(null)}
          onDeleted={() => {
            setImpactDeleteTarget(null);
            setNotice(t('studio_deleted', 'Test muvaffaqiyatli o‘chirildi'));
            loadTests();
          }}
        />
      )}
    </div>
  );
}
