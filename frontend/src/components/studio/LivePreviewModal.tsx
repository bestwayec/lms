import { useEffect, useState } from 'react';
import { Eye, Monitor, Smartphone } from 'lucide-react';
import { Modal } from '../ui';
import { useLang } from '../../i18n/LangContext';
import {
  LETTERS,
  StudioApi,
  type LiveStudentPreviewResponse,
  type StudioBlock,
} from '../../lib/studio';
import StudentPreview from './StudentPreview';

/**
 * Live Student Preview Modal:
 * When the test is saved & clean, fetches GET /api/v1/teacher/studio/tests/<test_id>/preview/
 * (zero answer keys or is_correct flags returned by the server). When unsaved/dirty,
 * renders the local keyless StudentPreview directly.
 */
export default function LivePreviewModal({
  open,
  testId,
  dirty,
  title,
  blocks,
  onClose,
}: {
  open: boolean;
  testId?: number;
  dirty: boolean;
  title: string;
  blocks: StudioBlock[];
  onClose: () => void;
}) {
  const { t } = useLang();
  const [device, setDevice] = useState<'desktop' | 'mobile'>('desktop');
  const [loadedState, setLoadedState] = useState<{
    testId: number;
    data: LiveStudentPreviewResponse | null;
    error: string | null;
  } | null>(null);

  const shouldFetchServer = Boolean(open && testId && !dirty);
  const serverPreview = shouldFetchServer && loadedState && loadedState.testId === testId ? loadedState.data : null;
  const err = shouldFetchServer && loadedState && loadedState.testId === testId ? loadedState.error : null;
  const loading = shouldFetchServer && loadedState?.testId !== testId;

  useEffect(() => {
    if (!shouldFetchServer || !testId) return;
    let alive = true;
    StudioApi.livePreview(testId)
      .then((res) => {
        if (alive) setLoadedState({ testId, data: res, error: null });
      })
      .catch((e) => {
        if (alive) {
          setLoadedState({
            testId,
            data: null,
            error: e instanceof Error ? e.message : t('err_retry_js'),
          });
        }
      });
    return () => {
      alive = false;
    };
  }, [shouldFetchServer, testId, t]);

  if (!open) return null;

  return (
    <Modal
      open={open}
      title={t('sb_live_preview_title', 'Jonli o‘quvchi ko‘rinishi')}
      subtitle={
        serverPreview
          ? `${serverPreview.test.title} · ${serverPreview.question_count} ${t('converter_questions', 'ta savol')}`
          : title || t('studio_untitled')
      }
      maxWidth={920}
      onClose={onClose}
      footer={
        <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={onClose}>
          {t('close', 'Yopish')}
        </button>
      }
    >
      <div style={{ display: 'grid', gap: 14 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
          <span className="st-pill st-pill--emerald">
            <Eye size={13} aria-hidden="true" />{' '}
            {serverPreview
              ? t('sb_preview_zero_leak', 'Server ko‘rinishi (kalitsiz xavfsiz rejim)')
              : t('sb_preview_local', 'Joriy tahrir ko‘rinishi (kalitsiz)')}
          </span>

          {serverPreview && (
            <div className="studio-seg" role="group" aria-label={t('studio_preview_device')}>
              <button
                type="button"
                className={device === 'desktop' ? 'is-on' : ''}
                onClick={() => setDevice('desktop')}
              >
                <Monitor size={14} aria-hidden="true" /> {t('studio_desktop')}
              </button>
              <button
                type="button"
                className={device === 'mobile' ? 'is-on' : ''}
                onClick={() => setDevice('mobile')}
              >
                <Smartphone size={14} aria-hidden="true" /> {t('studio_mobile')}
              </button>
            </div>
          )}
        </div>

        {loading && <p className="muted" role="status">{t('loading')}</p>}
        {err && <p className="studio-err-text" role="alert">{err}</p>}

        {serverPreview ? (
          <div className={`studio-preview__frame is-${device}`}>
            <div className="studio-preview__screen">
              {serverPreview.passages.map((p) => (
                <article key={p.id} className="st-card" style={{ padding: 14 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                    <strong>{p.title}</strong>
                    {p.stimulus_ref && <span className="st-pill st-pill--indigo st-font-mono">{p.stimulus_ref}</span>}
                  </div>
                  <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{p.content}</p>
                </article>
              ))}

              {serverPreview.questions.map((q, idx) => {
                const cfg = (q.config || {}) as Record<string, unknown>;
                const num = (cfg.number as number) ?? idx + 1;
                const qImg = typeof cfg.image_url === 'string' ? cfg.image_url : '';
                const subparts = Array.isArray(cfg.subparts) ? (cfg.subparts as string[]) : [];
                const table = cfg.table as { headers?: string[]; rows?: string[][] } | undefined;
                return (
                  <article key={q.id} className="st-card" style={{ padding: 14 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                      <span className="st-pill st-pill--indigo st-font-mono">#{num}</span>
                      <span className="st-pill">{q.points} {t('studio_q_points', 'ball')}</span>
                    </div>
                    <p style={{ margin: '0 0 10px', fontWeight: 600 }}>{q.text}</p>
                    {qImg && <img className="cd-image" src={qImg} alt={`#${num}`} style={{ maxHeight: 220, borderRadius: 10, marginBottom: 10 }} />}
                    {table?.headers?.length ? (
                      <div className="table-wrap" style={{ marginBottom: 10 }}>
                        <table className="data" style={{ fontSize: '0.8rem' }}>
                          <thead><tr>{table.headers.map((h, hi) => <th key={hi}>{h}</th>)}</tr></thead>
                          <tbody>{(table.rows || []).map((r, ri) => <tr key={ri}>{r.map((c, ci) => <td key={ci}>{c}</td>)}</tr>)}</tbody>
                        </table>
                      </div>
                    ) : null}
                    {q.choices && q.choices.length > 0 && (
                      <div style={{ display: 'grid', gap: 6 }}>
                        {q.choices.map((ch, ci) => (
                          <div key={ch.id} className="st-fp-opt" style={{ cursor: 'default' }}>
                            <span className="st-fp-opt__letter">{LETTERS[ci]}</span>
                            <span className="st-fp-opt__text">{ch.text}</span>
                          </div>
                        ))}
                      </div>
                    )}
                    {subparts.length > 0 && (
                      <div style={{ display: 'grid', gap: 6 }}>
                        {subparts.map((sp, si) => (
                          <div key={si} className="small muted">{sp} [______]</div>
                        ))}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          </div>
        ) : (
          <StudentPreview title={title} blocks={blocks} />
        )}
      </div>
    </Modal>
  );
}
