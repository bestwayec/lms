import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, ChevronLeft, Copy, FileJson, FlaskConical, QrCode, Radio, ScanText } from 'lucide-react';
import { Modal } from '../ui';
import { MockTests, type MockTestCreateResponse } from '../../lib/api';
import { useLang } from '../../i18n/LangContext';

export type TeacherTestWizardMode = 'quick' | 'rash' | 'ai';

// Quick answer-key mock: all 5 subjects; the 1PL RASH toggle is offered for the 4 RASH subjects.
const QUICK_MOCK_SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law', 'english'] as const;
const QUICK_RASH_SUBJECTS = ['uzbek', 'chemistry', 'biology', 'law'] as const;

interface TeacherTestWizardProps {
  open: boolean;
  onClose: () => void;
  /** Pre-selects the group the new test / homework will be attached to. */
  groupId?: number | null;
  onQuickMockCreated?: (mock: MockTestCreateResponse) => void;
  onOpenClassroom?: (mock: MockTestCreateResponse) => void;
  onViewLeaderboard?: (testId: number) => void;
}

/**
 * Teacher Studio "one button, three modes" wizard.
 * Replaces every scattered "create test" entry in the teacher cabinet:
 *   1) Tez JSON / Oddiy test  → /tests/create (SmartTestCreate)
 *   2) RASH Mock              → 1PL RASH Builder or quick answer-key mock
 *   3) AI Konverter           → /teacher/ai-converter
 */
export default function TeacherTestWizard({
  open,
  onClose,
  groupId,
  onQuickMockCreated,
  onOpenClassroom,
  onViewLeaderboard,
}: TeacherTestWizardProps) {
  const { t } = useLang();
  const [mode, setMode] = useState<TeacherTestWizardMode | null>(null);
  // Quick answer-key mock state (lives in the RASH mode).
  const [mockTitle, setMockTitle] = useState('');
  const [mockKeys, setMockKeys] = useState('');
  const [mockTime, setMockTime] = useState(60);
  // 5-subject parity: any subject can use the quick mock; RASH subjects can toggle 1PL RASH.
  const [mockSubject, setMockSubject] = useState<(typeof QUICK_MOCK_SUBJECTS)[number]>('uzbek');
  const [mockRash, setMockRash] = useState(false);
  const [mockBusy, setMockBusy] = useState(false);
  const [mockErr, setMockErr] = useState<string | null>(null);
  const [mockCreated, setMockCreated] = useState<MockTestCreateResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const mockSubjectSupportsRash = (QUICK_RASH_SUBJECTS as readonly string[]).includes(mockSubject);

  // Reset the wizard every time it closes so the next teacher starts from the
  // 3-mode chooser. The reset is derived from `open`, so it belongs in render.
  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    if (!open) {
      setMode(null);
      setMockErr(null);
      setMockBusy(false);
    }
  }

  const createQuickMock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mockKeys.trim()) return;
    setMockBusy(true);
    setMockErr(null);
    setMockCreated(null);
    try {
      const res = await MockTests.create({
        title: mockTitle.trim() || undefined,
        keys: mockKeys.trim(),
        time_limit: mockTime,
        subject: mockSubject,
        enable_rash: mockSubjectSupportsRash ? mockRash : false,
      });
      setMockCreated(res);
      setMockKeys('');
      setMockTitle('');
      onQuickMockCreated?.(res);
    } catch (e2) {
      setMockErr(e2 instanceof Error ? e2.message : t('tw_mock_error', 'Mock test yaratishda xatolik yuz berdi.'));
    } finally {
      setMockBusy(false);
    }
  };

  const copyCode = (code: string) => {
    void navigator.clipboard?.writeText(code).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const quickHref = groupId ? `/tests/create?groupId=${groupId}` : '/tests/create';

  const modes: {
    key: TeacherTestWizardMode;
    title: string;
    desc: string;
    bullets: string[];
    Icon: typeof FileJson;
  }[] = [
    {
      key: 'quick',
      title: t('tw_mode_quick_title', 'Tez JSON / Oddiy test'),
      desc: t('tw_mode_quick_desc', 'Tayyor savollarni JSON yoki matn qilib joylang — test bir necha soniyada tayyor.'),
      bullets: [
        t('tw_mode_quick_b1', 'JSON, Word/Telegram matni yoki Fast Paster'),
        t('tw_mode_quick_b2', 'Variantli, ochiq va moslashtirish savollari'),
        t('tw_mode_quick_b3', 'Guruhga biriktirish va 1-toggle RASH'),
      ],
      Icon: FileJson,
    },
    {
      key: 'rash',
      title: t('tw_mode_rash_title', 'RASH Mock'),
      desc: t('tw_mode_rash_desc', "1PL RASH imtihoni: 4 RASH fani (Ona tili, Kimyo, Biologiya, Huquq) uchun T = 50 + 10θ va A+…C daraja."),
      bullets: [
        t('tw_mode_rash_b1', 'RASH Builder: paket, kalibratsiya, kalitlar'),
        t('tw_mode_rash_b2', 'Tezkor mock: javob kalitidan 1 soniyada'),
        t('tw_mode_rash_b3', 'enable_rash 1-toggle barcha 4 fanda'),
      ],
      Icon: FlaskConical,
    },
    {
      key: 'ai',
      title: t('tw_mode_ai_title', 'AI Konverter'),
      desc: t('tw_mode_ai_desc', "Qog'oz, PDF yoki rasmni yuklang — Vision AI savollarni va javob kalitini o'zi ajratadi."),
      bullets: [
        t('tw_mode_ai_b1', 'PDF / rasm / skan → tuzilgan test'),
        t('tw_mode_ai_b2', 'Javob kalitini avtomatik taqsimlaydi'),
        t('tw_mode_ai_b3', 'Tekshirib nashr etish bir oynada'),
      ],
      Icon: ScanText,
    },
  ];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t('tw_title', '+ Yangi test')}
      subtitle={t('tw_subtitle', '3 ta rejimdan birini tanlang — test, RASH mock yoki AI konverter.')}
      maxWidth={680}
      footer={
        <button type="button" className="btn secondary" onClick={onClose}>
          {t('close', 'Yopish')}
        </button>
      }
    >
      {!mode ? (
        <div className="ttw-modes" role="radiogroup" aria-label={t('tw_title', '+ Yangi test')}>
          {modes.map(({ key, title, desc, bullets, Icon }) => (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={false}
              className="ttw-mode"
              onClick={() => setMode(key)}
              data-mode={key}
            >
              <span className="ttw-mode__icon" aria-hidden="true"><Icon size={20} /></span>
              <span className="ttw-mode__body">
                <strong className="ttw-mode__title">{title}</strong>
                <span className="ttw-mode__desc">{desc}</span>
                <ul className="ttw-mode__bullets">
                  {bullets.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              </span>
              <span className="ttw-mode__cta" aria-hidden="true">→</span>
            </button>
          ))}
        </div>
      ) : (
        <div className="ttw-panel">
          <button type="button" className="btn ghost sm ttw-back" onClick={() => setMode(null)}>
            <ChevronLeft size={15} /> {t('tw_change_mode', 'Rejimni almashtirish')}
          </button>

          {mode === 'quick' && (
            <div className="ttw-detail" data-panel="quick">
              <h3>{t('tw_mode_quick_title', 'Tez JSON / Oddiy test')}</h3>
              <p className="muted small">{t('tw_mode_quick_desc', 'Tayyor savollarni JSON yoki matn qilib joylang — test bir necha soniyada tayyor.')}</p>
              <ul className="ttw-detail__list">
                <li>{t('tw_mode_quick_b1', 'JSON, Word/Telegram matni yoki Fast Paster')}</li>
                <li>{t('tw_mode_quick_b2', 'Variantli, ochiq va moslashtirish savollari')}</li>
                <li>{t('tw_mode_quick_b3', 'Guruhga biriktirish va 1-toggle RASH')}</li>
              </ul>
              {groupId && (
                <p className="small"><strong>{t('tw_group_preselected', 'Guruh tanlangan')}: #{groupId}</strong></p>
              )}
              <Link to={quickHref} className="st-btn-3d st-btn-3d--emerald" onClick={onClose}>
                {t('tw_quick_cta', 'Tez test yaratish')} →
              </Link>
            </div>
          )}

          {mode === 'rash' && (
            <div className="ttw-detail" data-panel="rash">
              <h3>{t('tw_mode_rash_title', 'RASH Mock')}</h3>
              <p className="muted small">{t('tw_mode_rash_desc', '1PL RASH imtihoni: 4 RASH fani (Ona tili, Kimyo, Biologiya, Huquq) uchun T = 50 + 10θ va A+…C daraja.')}</p>

              <div className="ttw-rash-options">
                <div className="ttw-rash-option">
                  <strong>{t('tw_rash_builder_title', 'RASH Builder (to‘liq 1PL paket)')}</strong>
                  <p className="muted small">
                    {t('tw_rash_builder_desc', 'Savollar, kalitlar, kalibratsiya va nashr — bitta ustoz studiyasida.')}
                  </p>
                  <Link to="/teacher/rash-builder" className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm" onClick={onClose}>
                    <FlaskConical size={15} /> {t('tw_rash_builder_cta', 'RASH Builder ochish')} →
                  </Link>
                </div>

                <form className="ttw-rash-option" onSubmit={createQuickMock}>
                  <strong>{t('tw_quick_mock_title', 'Tezkor Mock (javob kaliti bilan)')}</strong>
                  <p className="muted small">
                    {t('tw_quick_mock_desc', 'Javoblar kalitini joylang — mock test, kod va sinfxona QR bir zumda tayyor.')}
                  </p>
                  <div className="ttw-grid-2">
                    <label className="small">
                      {t('tw_mock_subject_label', 'Fan')}
                      <select
                        value={mockSubject}
                        onChange={(e) => {
                          const next = e.target.value as (typeof QUICK_MOCK_SUBJECTS)[number];
                          setMockSubject(next);
                          if (!(QUICK_RASH_SUBJECTS as readonly string[]).includes(next)) setMockRash(false);
                        }}
                        data-testid="quick-mock-subject"
                      >
                        {QUICK_MOCK_SUBJECTS.map((subj) => (
                          <option key={subj} value={subj}>
                            {t(`subject_${subj}`, subj)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="small">
                      {t('tw_mock_time_label', 'Vaqt (daqiqa)')}
                      <input
                        type="number"
                        min={5}
                        max={300}
                        value={mockTime}
                        onChange={(e) => setMockTime(Number(e.target.value))}
                      />
                    </label>
                    <label className="small">
                      {t('tw_mock_title_label', 'Mock nomi (ixtiyoriy)')}
                      <input
                        value={mockTitle}
                        onChange={(e) => setMockTitle(e.target.value)}
                        placeholder={t('tw_mock_title_ph', 'Milliy Sertifikat Mock #1')}
                      />
                    </label>
                  </div>
                  {mockSubjectSupportsRash ? (
                    <label
                      className="small"
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        marginTop: 8,
                        padding: '8px 10px',
                        borderRadius: 10,
                        border: `1px solid ${mockRash ? 'rgba(16, 185, 129, 0.5)' : 'var(--border-subtle, var(--border))'}`,
                        background: mockRash ? 'rgba(16, 185, 129, 0.1)' : 'transparent',
                        cursor: 'pointer',
                        fontWeight: 700,
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={mockRash}
                        onChange={(e) => setMockRash(e.target.checked)}
                        data-testid="quick-mock-rash"
                      />
                      <span>{t('tw_mock_rash_label', '1PL RASH baholashni yoqish (T = 50 + 10θ · A+…C)')}</span>
                    </label>
                  ) : (
                    <p className="muted small" style={{ margin: '8px 0 0' }}>
                      {t('tw_mock_english_note', 'Ingliz tili mocklari IELTS/CEFR band bilan baholanadi (1PL RASH emas).')}
                    </p>
                  )}
                  <label className="small" style={{ display: 'block', marginTop: 8 }}>
                    {t('tw_mock_keys_label', 'To‘g‘ri javoblar kaliti')}
                    <textarea
                      rows={2}
                      value={mockKeys}
                      onChange={(e) => setMockKeys(e.target.value)}
                      placeholder="1a2b3c4d... yoki 1:A, 2:B, 3:C..."
                      required
                      style={{ fontFamily: 'monospace', fontSize: '0.9rem', marginTop: 4 }}
                    />
                  </label>
                  <div className="flex gap-2 items-center flex-wrap" style={{ marginTop: 10 }}>
                    <button type="submit" className="btn primary sm" disabled={mockBusy}>
                      {mockBusy ? t('tw_mock_busy', 'Yaratilmoqda…') : t('tw_mock_submit', '⚡ Mock test yaratish')}
                    </button>
                    {mockErr && <span className="error small" role="alert">{mockErr}</span>}
                  </div>
                </form>
              </div>

              {mockCreated && (
                <div className="ttw-success" role="status">
                  <div>
                    <strong style={{ display: 'block' }}>{t('tw_mock_created', 'Mock test tayyor!')}</strong>
                    <span className="small muted">
                      {mockCreated.title} · {mockCreated.questions_count} {t('questions_short', 'savol')} · {mockCreated.time_limit} {t('minutes_short', 'daq')}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <code className="ttw-code">{mockCreated.mock_code}</code>
                    <button type="button" className="btn sm secondary" onClick={() => copyCode(mockCreated.mock_code)}>
                      {copied ? <Check size={14} /> : <Copy size={14} />}
                      {copied ? t('tw_copied', 'Nusxalandi') : t('tw_copy_code', 'Kodni nusxalash')}
                    </button>
                    {onOpenClassroom && (
                      <button type="button" className="btn sm secondary" onClick={() => { onOpenClassroom(mockCreated); onClose(); }}>
                        <QrCode size={14} /> QR
                      </button>
                    )}
                    {onViewLeaderboard && (
                      <button type="button" className="btn sm secondary" onClick={() => { onViewLeaderboard(mockCreated.test_id); onClose(); }}>
                        <Radio size={14} /> {t('tw_live_board', 'Jonli natijalar')}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {mode === 'ai' && (
            <div className="ttw-detail" data-panel="ai">
              <h3>{t('tw_mode_ai_title', 'AI Konverter')}</h3>
              <p className="muted small">{t('tw_mode_ai_desc', "Qog'oz, PDF yoki rasmni yuklang — Vision AI savollarni va javob kalitini o'zi ajratadi.")}</p>
              <ul className="ttw-detail__list">
                <li>{t('tw_mode_ai_b1', 'PDF / rasm / skan → tuzilgan test')}</li>
                <li>{t('tw_mode_ai_b2', 'Javob kalitini avtomatik taqsimlaydi')}</li>
                <li>{t('tw_mode_ai_b3', 'Tekshirib nashr etish bir oynada')}</li>
              </ul>
              <Link to="/teacher/ai-converter" className="st-btn-3d st-btn-3d--emerald" onClick={onClose}>
                {t('tw_ai_cta', 'AI Konverterni ochish')} →
              </Link>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
