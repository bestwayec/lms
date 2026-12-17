import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Check,
  Copy,
  ExternalLink,
  Layers,
  Lock,
  QrCode,
  Send,
  ShieldAlert,
  Sparkles,
  Zap,
} from 'lucide-react';
import ClassroomQrModal from '../components/ClassroomQrModal';
import FastPasterWorkbench from '../components/studio/FastPasterWorkbench';
import { useLang } from '../i18n/LangContext';
import { api, type ApiError } from '../lib/api';
import {
  STUDIO_SUBJECTS,
  StudioApi,
  type FastPastePreviewResult,
  type RashLibraryEntry,
  type SectionCode,
  type StudioBlock,
} from '../lib/studio';
import AssignDialog from '../components/studio/AssignDialog';

const DRAFT_STORAGE_KEY = 'grandec_smart_test_draft_v2';

function nextWeekDueIso(): string {
  return new Date(Date.now() + 7 * 86400 * 1000).toISOString();
}

const SAMPLE_DEFAULT = `1. Alisher Navoiy qachon va qayerda tavallud topgan?
A) 1483-yil Andijonda
B) 1441-yil 9-fevralda Hirotda
C) 1336-yil Keshda
D) 1530-yil Kobulda

2. "O'tkan kunlar" romanining muallifi kim?
A) Cho'lpon
B) Fitrat
C) Abdulla Qodiriy
D) Oybek`;

interface SmartTestDraft {
  subject?: string;
  title?: string;
  timeLimit?: number;
  strictAntiCheat?: boolean;
  accessType?: 'PUBLIC' | 'PRO_ONLY' | 'STUDENTS_ONLY';
  assignedGroupId?: string;
  autoArchive?: boolean;
  accessPin?: string;
  customCode?: string;
  rawText?: string;
  answerKeyText?: string;
  savedAt?: number;
}

function loadDraft(): SmartTestDraft | null {
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SmartTestDraft;
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

export default function SmartTestCreate() {
  const { t } = useLang();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const paramGroupId = searchParams.get('groupId');

  const [initialDraft] = useState<SmartTestDraft | null>(() => loadDraft());
  const [draftNotice, setDraftNotice] = useState<boolean>(() => Boolean(initialDraft?.rawText));

  const [subject, setSubject] = useState<string>(
    initialDraft?.subject && STUDIO_SUBJECTS.includes(initialDraft.subject as (typeof STUDIO_SUBJECTS)[number])
      ? initialDraft.subject
      : 'uzbek',
  );
  const [title, setTitle] = useState(initialDraft?.title ?? '');
  const [timeLimit, setTimeLimit] = useState<number>(
    typeof initialDraft?.timeLimit === 'number' ? initialDraft.timeLimit : 30,
  );
  const [strictAntiCheat, setStrictAntiCheat] = useState(Boolean(initialDraft?.strictAntiCheat));
  const [accessType, setAccessType] = useState<'PUBLIC' | 'PRO_ONLY' | 'STUDENTS_ONLY'>(
    initialDraft?.accessType ?? 'PUBLIC',
  );
  const [assignedGroupId, setAssignedGroupId] = useState<string>(initialDraft?.assignedGroupId ?? '');
  const [groups, setGroups] = useState<{ id: number; name: string; student_count: number }[]>([]);
  const [autoArchive, setAutoArchive] = useState(Boolean(initialDraft?.autoArchive));
  const [accessPin, setAccessPin] = useState(initialDraft?.accessPin ?? '');
  const [customCode, setCustomCode] = useState(initialDraft?.customCode ?? '');
  const [section, setSection] = useState<SectionCode>('GENERAL');

  const [rawText, setRawText] = useState(initialDraft?.rawText ?? SAMPLE_DEFAULT);
  const [answerKeyText, setAnswerKeyText] = useState(initialDraft?.answerKeyText ?? '1-B, 2-C');
  const [preview, setPreview] = useState<FastPastePreviewResult | null>(null);

  const [busy, setBusy] = useState<'publish' | 'draft' | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [createdResult, setCreatedResult] = useState<{
    test_id: number;
    mock_code: string;
    share_url: string;
    title: string;
    questions_count: number;
  } | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [assignFor, setAssignFor] = useState<RashLibraryEntry | null>(null);
  const [assignLoading, setAssignLoading] = useState(false);

  useEffect(() => {
    api
      .get<{ id: number; name: string; student_count?: number }[]>('/api/v1/school/groups/')
      .then((res) => {
        if (Array.isArray(res)) {
          setGroups(res.map((g) => ({ id: g.id, name: g.name, student_count: g.student_count || 0 })));
          if (paramGroupId) {
            setAssignedGroupId(paramGroupId);
            setAccessType('STUDENTS_ONLY');
          } else if (res.length > 0 && !assignedGroupId) {
            setAssignedGroupId(String(res[0].id));
          }
        }
      })
      .catch(() => {});
  }, [paramGroupId, assignedGroupId]);

  useEffect(() => {
    if (createdResult) return undefined;
    const timer = window.setTimeout(() => {
      try {
        window.localStorage.setItem(
          DRAFT_STORAGE_KEY,
          JSON.stringify({
            subject,
            title,
            timeLimit,
            strictAntiCheat,
            accessType,
            assignedGroupId,
            autoArchive,
            accessPin,
            customCode,
            rawText,
            answerKeyText,
            savedAt: Date.now(),
          } satisfies SmartTestDraft),
        );
      } catch {
        /* ignore quota errors */
      }
    }, 600);
    return () => window.clearTimeout(timer);
  }, [
    subject,
    title,
    timeLimit,
    strictAntiCheat,
    accessType,
    assignedGroupId,
    autoArchive,
    accessPin,
    customCode,
    rawText,
    answerKeyText,
    createdResult,
  ]);

  const clearDraft = () => {
    setDraftNotice(false);
    setCreatedResult(null);
    setTitle('');
    setRawText('');
    setAnswerKeyText('');
    setCustomCode('');
    setAccessPin('');
    setErrorMsg(null);
    try {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch {
      /* ignore */
    }
  };

  const copyToClipboard = (text: string, type: 'link' | 'code') => {
    void navigator.clipboard.writeText(text);
    if (type === 'link') {
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2200);
    } else {
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2200);
    }
  };

  const resolveAudience = () =>
    accessType === 'STUDENTS_ONLY'
      ? ('GROUP_ONLY' as const)
      : accessType === 'PRO_ONLY'
      ? ('GROUP_AND_SUBSCRIBERS' as const)
      : ('PUBLIC_FREE' as const);

  const openInStudioBuilder = async (blocks: StudioBlock[]) => {
    if (!blocks.length || busy) return;
    setBusy('draft');
    setErrorMsg(null);
    try {
      const resolvedTitle =
        title.trim() || `${t(`studio_subject_${subject}`, subject)} — ${preview?.stats.total_questions ?? blocks.length}`;
      const detail = await StudioApi.create({
        title: resolvedTitle,
        subject,
        time_limit_minutes: Number(timeLimit) || 30,
        audience: resolveAudience(),
        blocks,
      });
      try {
        window.localStorage.removeItem(DRAFT_STORAGE_KEY);
      } catch {
        /* ignore */
      }
      navigate(`/teacher/studio/${detail.test.id}/edit`);
    } catch (e) {
      const apiErr = e as ApiError;
      setErrorMsg(apiErr?.message || t('err_retry_js'));
    } finally {
      setBusy(null);
    }
  };

  const handlePublish = async (blocks: StudioBlock[], hasIssues: boolean, hasConflicts: boolean) => {
    if (!blocks.length || busy) return;
    if (hasConflicts) {
      setErrorMsg(t('fp_block_conflicts', 'Ziddiyatli javob kalitlari bor! Avval o‘ng oynadagi qizil belgilangan savollarni hal qiling.'));
      return;
    }
    if (hasIssues) {
      setErrorMsg(t('fp_block_issues', 'Barcha savollarda matn va javob kaliti to‘liq bo‘lishi shart (taxminiy kalit qo‘yilmaydi).'));
      return;
    }

    setBusy('publish');
    setErrorMsg(null);
    const totalCount = blocks.reduce((acc, b) => acc + (b.questions?.length || 0), 0);
    const resolvedTitle = title.trim() || `${t(`studio_subject_${subject}`, subject)} — ${totalCount}`;

    const isPureSingleMcq =
      blocks.every((b) => b.type === 'mcq') &&
      blocks.every((b) => (b.questions || []).every((q) => !q.multiple_answers && !q.answer.includes(',')));

    try {
      if (isPureSingleMcq) {
        const flatQuestions = blocks.flatMap((b) =>
          (b.questions || []).map((q) => ({
            order: q.number,
            text: q.text,
            choices: q.options.map((text, idx) => ({ code: String.fromCharCode(65 + idx), text })),
            correct_answer: q.answer,
            explanation: q.explanation || '',
          })),
        );
        const passageText = blocks.map((b) => b.passage.trim()).filter(Boolean).join('\n\n');
        const res = await api.post<{
          success: boolean;
          test_id: number;
          mock_code: string;
          title: string;
          questions_count: number;
        }>('/api/tests/smart-create/', {
          test_title: resolvedTitle,
          subject,
          time_limit_minutes: Number(timeLimit) || 0,
          is_strict_mode: strictAntiCheat,
          strict_anti_cheat: strictAntiCheat,
          access_type: accessType,
          assigned_group_id: assignedGroupId ? Number(assignedGroupId) : undefined,
          auto_archive_on_completion: autoArchive,
          access_pin: accessPin.trim() || undefined,
          custom_code: customCode.trim() || undefined,
          reading_passage: passageText,
          questions: flatQuestions,
        });
        if (assignedGroupId) {
          await StudioApi.assign(res.test_id, { group_id: Number(assignedGroupId), due_at: nextWeekDueIso() }).catch(() => {});
        }
        setCreatedResult({
          test_id: res.test_id,
          mock_code: res.mock_code,
          share_url: `${window.location.origin}/tests/${res.test_id}`,
          title: res.title,
          questions_count: res.questions_count,
        });
        setQrOpen(true);
      } else {
        const created = await StudioApi.create({
          title: resolvedTitle,
          subject,
          time_limit_minutes: Number(timeLimit) || 30,
          audience: resolveAudience(),
          blocks,
        });
        const published = await StudioApi.publish(created.test.id);
        if (assignedGroupId) {
          await StudioApi.assign(published.test.id, { group_id: Number(assignedGroupId), due_at: nextWeekDueIso() }).catch(() => {});
        }
        setCreatedResult({
          test_id: published.test.id,
          mock_code: published.test.mock_code || published.links.join_code,
          share_url: `${window.location.origin}/tests/${published.test.id}`,
          title: published.test.title,
          questions_count: totalCount,
        });
        setQrOpen(true);
      }
      setDraftNotice(false);
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch (e) {
      const apiErr = e as ApiError;
      setErrorMsg(apiErr?.message || t('err_retry_js'));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="st-smart-create">
      <div style={{ maxWidth: 1400, margin: '0 auto', display: 'grid', gap: 18 }}>
        <header className="gx-page-header">
          <div>
            <Link to="/tests" className="muted small">
              <ArrowLeft size={14} aria-hidden="true" /> {t('tests')}
            </Link>
            <h1 className="st-font-display" style={{ fontSize: 'clamp(1.75rem, 3.2vw, 2.4rem)', margin: '4px 0 0' }}>
              {t('x_smart_title')}
            </h1>
          </div>
          <div className="gx-page-actions">
            <Link to="/teacher/studio" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm">
              {t('studio_title')}
            </Link>
            <Link to="/teacher/ai-converter" className="st-btn-3d st-btn-3d--indigo st-btn-3d--sm">
              {t('nav_converter')}
            </Link>
          </div>
        </header>

        {draftNotice && !createdResult && (
          <div className="studio-alert is-warn" role="status" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
            <span>💾 {t('fp_draft_restored', 'Avvalgi kiritilgan test qoralamasi avtomatik tiklandi.')}</span>
            <button type="button" className="btn sm ghost" onClick={clearDraft}>
              {t('studio_draft_discard_btn', 'Tozalash')}
            </button>
          </div>
        )}

        {createdResult && (
          <section className="st-card" style={{ borderColor: 'var(--st-emerald-border)', textAlign: 'center', display: 'grid', gap: 16 }}>
            <div style={{ display: 'inline-flex', margin: '0 auto', width: 56, height: 56, borderRadius: '50%', background: 'var(--st-emerald-soft)', color: 'var(--st-emerald)', alignItems: 'center', justifyContent: 'center' }}>
              <Check size={28} />
            </div>
            <h2 style={{ margin: 0 }}>{t('x_smart_published')}</h2>
            <p className="muted" style={{ margin: 0 }}>
              {createdResult.title} · {createdResult.questions_count} {t('converter_questions', 'ta savol')}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))', gap: 12 }}>
              <div className="st-card" style={{ background: 'var(--st-bg-elevated)' }}>
                <div className="muted small">{t('fp_mock_pin', 'Tezkor ulanish kodi')}</div>
                <div className="st-font-mono" style={{ fontSize: 24, fontWeight: 900, color: 'var(--st-emerald)', margin: '6px 0 10px' }}>
                  {createdResult.mock_code}
                </div>
                <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => copyToClipboard(createdResult.mock_code, 'code')}>
                  {copiedCode ? <Check size={14} /> : <Copy size={14} />}{' '}
                  {copiedCode ? t('copied', 'Nusxalandi!') : t('copy_code', 'Kodni nusxalash')}
                </button>
              </div>
              <div className="st-card" style={{ background: 'var(--st-bg-elevated)' }}>
                <div className="muted small">{t('fp_direct_link', 'To‘g‘ridan-to‘g‘ri havola')}</div>
                <div className="st-font-mono small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', margin: '8px 0 12px' }}>
                  {createdResult.share_url}
                </div>
                <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => copyToClipboard(createdResult.share_url, 'link')}>
                  {copiedLink ? <Check size={14} /> : <Copy size={14} />}{' '}
                  {copiedLink ? t('copied', 'Nusxalandi!') : t('copy_link', 'Havolani nusxalash')}
                </button>
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'center', gap: 10, flexWrap: 'wrap' }}>
              <a
                href={`https://t.me/share/url?url=${encodeURIComponent(createdResult.share_url)}&text=${encodeURIComponent(`${createdResult.title} · ${createdResult.mock_code}`)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="st-btn-3d st-btn-3d--indigo"
              >
                <Send size={15} /> {t('x_share_group')}
              </a>
              <button type="button" className="st-btn-3d st-btn-3d--amber" onClick={() => navigate(`/tests/${createdResult.test_id}`)}>
                {t('x_view_test')} <ExternalLink size={15} />
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--emerald" onClick={() => navigate(`/tests/${createdResult.test_id}/gradebook`)}>
                {t('x_view_gradebook')}
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={assignLoading}
                onClick={() => {
                  setAssignLoading(true);
                  void StudioApi.detail(createdResult.test_id)
                    .then((d) => setAssignFor({ id: d.test.id, title: d.test.title, links: d.links, assignments: d.assignments }))
                    .catch((e) => setErrorMsg(e instanceof Error ? e.message : t('err_retry_js')))
                    .finally(() => setAssignLoading(false));
                }}
              >
                <Send size={15} /> {assignLoading ? t('loading') : t('studio_assign')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={() => setQrOpen(true)}>
                <QrCode size={15} /> {t('x_class_qr')}
              </button>
              <button type="button" className="st-btn-3d st-btn-3d--neutral" onClick={clearDraft}>
                + {t('studio_new_test', 'Yangi test')}
              </button>
            </div>
          </section>
        )}

        {createdResult && qrOpen && (
          <ClassroomQrModal
            isOpen={qrOpen}
            onClose={() => setQrOpen(false)}
            title={createdResult.title}
            code={createdResult.mock_code}
            webUrl={createdResult.share_url}
            tmaUrl={`https://t.me/uz_essaygrader_bot/app?startapp=test_${createdResult.test_id}`}
            subtitle={t('x_class_qr_hint')}
          />
        )}

        {assignFor && (
          <AssignDialog
            testId={assignFor.id}
            testTitle={assignFor.title}
            links={assignFor.links}
            assignments={assignFor.assignments}
            onClose={() => setAssignFor(null)}
          />
        )}

        {/* Settings Card */}
        <section className="st-card" style={{ display: 'grid', gap: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 800 }}>
            <Sparkles size={16} color="var(--st-gold)" />
            <span>{t('x_test_settings')}</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(240px, 100%), 1fr))', gap: 14 }}>
            <label className="studio-field">
              <span>{t('studio_test_title', 'Test nomi')} *</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={t('studio_test_title_ph', 'Masalan: Kimyo — 15 talik oraliq nazorat')}
              />
            </label>
            <label className="studio-field">
              <span>{t('studio_minutes', 'Vaqt limiti (daqiqa)')}</span>
              <input
                type="number"
                min={0}
                max={600}
                value={timeLimit}
                onChange={(e) => setTimeLimit(Math.max(0, Math.min(600, Number(e.target.value) || 0)))}
              />
            </label>
            <label className="studio-field">
              <span>{t('fp_custom_code', 'Maxsus kod (ixtiyoriy)')}</span>
              <input
                type="text"
                value={customCode}
                onChange={(e) => setCustomCode(e.target.value.toUpperCase())}
                placeholder="#MOCK-15"
              />
            </label>
            <label className="studio-field">
              <span>{t('fp_access_pin', 'Kirish PIN (ixtiyoriy)')}</span>
              <div style={{ position: 'relative' }}>
                <input
                  type="text"
                  maxLength={4}
                  value={accessPin}
                  onChange={(e) => setAccessPin(e.target.value.replace(/\D/g, ''))}
                  placeholder="1234"
                  style={{ paddingLeft: 32 }}
                />
                <Lock size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--st-text-muted)' }} />
              </div>
            </label>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
            <div className="st-chip-row" role="group" aria-label={t('studio_audience', 'Kirish huquqi')}>
              {(
                [
                  { type: 'PUBLIC', label: t('fp_access_public', 'Ommaviy') },
                  { type: 'PRO_ONLY', label: t('fp_access_pro', 'Faqat PRO') },
                  { type: 'STUDENTS_ONLY', label: t('fp_access_group', 'Faqat guruhim') },
                ] as const
              ).map((item) => (
                <button
                  key={item.type}
                  type="button"
                  className={`st-chip${accessType === item.type ? ' is-active' : ''}`}
                  onClick={() => setAccessType(item.type)}
                >
                  {item.label}
                </button>
              ))}
            </div>

            {groups.length > 0 && (
              <select
                value={assignedGroupId}
                onChange={(e) => setAssignedGroupId(e.target.value)}
                aria-label={t('groups')}
                style={{ maxWidth: 280 }}
              >
                <option value="">{t('fp_no_group_assign', 'Guruhga biriktirish (ixtiyoriy)')}</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.student_count})
                  </option>
                ))}
              </select>
            )}

            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <label className="st-fast-paster__check">
                <input type="checkbox" checked={strictAntiCheat} onChange={(e) => setStrictAntiCheat(e.target.checked)} />
                <ShieldAlert size={14} /> <span>{t('fp_strict_mode', 'Strict Anti-Cheat')}</span>
              </label>
              <label className="st-fast-paster__check">
                <input type="checkbox" checked={autoArchive} onChange={(e) => setAutoArchive(e.target.checked)} />
                <span>{t('fp_auto_archive', 'Avto-arxivlash')}</span>
              </label>
            </div>
          </div>
        </section>

        {errorMsg && (
          <div className="studio-alert is-bad" role="alert">
            {errorMsg}
          </div>
        )}

        {/* Split-Screen Teacher Fast Paster */}
        <FastPasterWorkbench
          subject={subject}
          onSubjectChange={setSubject}
          title={title}
          timeLimitMinutes={timeLimit}
          rawText={rawText}
          onRawTextChange={setRawText}
          answerKeyText={answerKeyText}
          onAnswerKeyTextChange={setAnswerKeyText}
          section={section}
          onSectionChange={setSection}
          disabled={busy !== null}
          onPreviewChange={setPreview}
          onConverterHandoff={(res) => navigate(`/teacher/studio/${res.test_id}/edit`)}
          renderActions={({ blocks, hasIssues, hasConflicts }) => (
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'flex-end', width: '100%' }}>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--neutral"
                disabled={busy !== null || !blocks.length}
                onClick={() => void openInStudioBuilder(blocks)}
              >
                <Layers size={15} /> {t('fp_open_smart_builder', 'Smart Builder 3.0 da tahrirlash')}
              </button>
              <button
                type="button"
                className="st-btn-3d st-btn-3d--emerald"
                disabled={busy !== null || !blocks.length}
                onClick={() => void handlePublish(blocks, hasIssues, hasConflicts)}
              >
                <Zap size={15} /> {busy === 'publish' ? t('x_saving') : t('x_save_test_code')}
              </button>
            </div>
          )}
        />
      </div>
    </div>
  );
}
