import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Award,
  Calendar,
  CheckCircle2,
  Clock,
  MapPin,
  PlayCircle,
  Radio,
  ShieldCheck,
  Trophy,
  Users,
} from 'lucide-react';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import {
  Certificates,
  NationalMocks,
  type ApiError,
  type NationalMockEventItem,
  type NationalMockLeaderboardResponse,
  type NationalMockRegionOption,
  type QrCertificatePayload,
} from '../lib/api';
import QrCertificateModal from './QrCertificateModal';

interface NationalMockPanelProps {
  subject?: string;
}

function formatCountdown(targetIso: string, nowMs: number): string {
  const diffSec = Math.max(0, Math.floor((Date.parse(targetIso) - nowMs) / 1000));
  const days = Math.floor(diffSec / 86400);
  const hrs = Math.floor((diffSec % 86400) / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  const secs = diffSec % 60;
  const hh = String(hrs).padStart(2, '0');
  const mm = String(mins).padStart(2, '0');
  const ss = String(secs).padStart(2, '0');
  return days > 0 ? `${days}d ${hh}:${mm}:${ss}` : `${hh}:${mm}:${ss}`;
}

export default function NationalMockPanel({ subject }: NationalMockPanelProps) {
  const { t } = useLang();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [events, setEvents] = useState<NationalMockEventItem[]>([]);
  const [regions, setRegions] = useState<NationalMockRegionOption[]>([]);
  const [selectedRegion, setSelectedRegion] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [clockOffsetMs, setClockOffsetMs] = useState(0);
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Leaderboard state
  const [openLbEventId, setOpenLbEventId] = useState<number | null>(null);
  const [lbRegion, setLbRegion] = useState<string>('');
  const [lbPage, setLbPage] = useState<number>(1);
  const [lbData, setLbData] = useState<NationalMockLeaderboardResponse | null>(null);
  const [lbLoading, setLbLoading] = useState(false);

  // QR Certificate Modal state
  const [certModalOpen, setCertModalOpen] = useState(false);
  const [activeCert, setActiveCert] = useState<QrCertificatePayload | null>(null);
  const [certBusyId, setCertBusyId] = useState<number | null>(null);

  const isAdmin = user?.role === 'admin' || Boolean((user as { is_staff?: boolean } | null)?.is_staff);

  const fetchMocks = useCallback(async () => {
    const res = await NationalMocks.list(subject);
    setEvents(res.results ?? []);
    setRegions(res.regions ?? []);
    if (res.server_time) {
      const srv = Date.parse(res.server_time);
      if (!Number.isNaN(srv)) {
        setClockOffsetMs(srv - Date.now());
      }
    }
  }, [subject]);

  const loadMocks = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      await fetchMocks();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setLoading(false);
    }
  }, [fetchMocks, t]);

  useEffect(() => {
    let alive = true;
    fetchMocks()
      .then(() => {
        if (alive) setErr(null);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : t('error'));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [fetchMocks, t]);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now() + clockOffsetMs), 1000);
    return () => window.clearInterval(id);
  }, [clockOffsetMs]);

  const loadLeaderboard = useCallback(async (eventId: number, region: string, page: number) => {
    setLbLoading(true);
    try {
      const data = await NationalMocks.leaderboard(eventId, { region, page, page_size: 20 });
      setLbData(data);
    } catch {
      setLbData(null);
    } finally {
      setLbLoading(false);
    }
  }, []);

  const toggleLeaderboard = (eventId: number) => {
    if (openLbEventId === eventId) {
      setOpenLbEventId(null);
      setLbData(null);
      return;
    }
    setOpenLbEventId(eventId);
    setLbRegion('');
    setLbPage(1);
    void loadLeaderboard(eventId, '', 1);
  };

  const handleRegister = async (ev: NationalMockEventItem) => {
    setBusyId(ev.id);
    setActionErr((prev) => ({ ...prev, [ev.id]: '' }));
    try {
      await NationalMocks.register(ev.id, selectedRegion || ev.my_registration?.region || '');
      await loadMocks();
    } catch (e) {
      const apiErr = e as ApiError;
      setActionErr((prev) => ({ ...prev, [ev.id]: apiErr.detail || apiErr.message || t('error') }));
    } finally {
      setBusyId(null);
    }
  };

  const handleStart = async (ev: NationalMockEventItem) => {
    setBusyId(ev.id);
    setActionErr((prev) => ({ ...prev, [ev.id]: '' }));
    try {
      const res = await NationalMocks.start(ev.id, selectedRegion || ev.my_registration?.region || '');
      navigate(`/take/${res.attempt_id}`);
    } catch (e) {
      const apiErr = e as ApiError;
      const msg =
        apiErr.code === 'MOCK_NOT_STARTED'
          ? t('nm_err_not_started')
          : apiErr.code === 'MOCK_ENDED'
            ? t('nm_err_ended')
            : apiErr.code === 'MOCK_ALREADY_ATTEMPTED'
              ? t('nm_err_already_attempted')
              : apiErr.detail || apiErr.message || t('error');
      setActionErr((prev) => ({ ...prev, [ev.id]: msg }));
    } finally {
      setBusyId(null);
    }
  };

  const handleFinalize = async (ev: NationalMockEventItem) => {
    setBusyId(ev.id);
    setActionErr((prev) => ({ ...prev, [ev.id]: '' }));
    try {
      await NationalMocks.finalize(ev.id, false);
      await loadMocks();
    } catch (e) {
      const apiErr = e as ApiError;
      setActionErr((prev) => ({ ...prev, [ev.id]: apiErr.detail || apiErr.message || t('error') }));
    } finally {
      setBusyId(null);
    }
  };

  const handleOpenCertificate = async (ev: NationalMockEventItem) => {
    const code = ev.my_registration?.verification_code;
    const resultId = ev.my_registration?.result_id;
    setCertBusyId(ev.id);
    try {
      let payload: QrCertificatePayload;
      if (code) {
        payload = await Certificates.verify(code);
      } else if (resultId) {
        payload = await Certificates.issueForResult(resultId);
      } else {
        return;
      }
      setActiveCert(payload);
      setCertModalOpen(true);
    } catch (e) {
      const apiErr = e as ApiError;
      setActionErr((prev) => ({ ...prev, [ev.id]: apiErr.detail || apiErr.message || t('error') }));
    } finally {
      setCertBusyId(null);
    }
  };

  const statusPill = (st: NationalMockEventItem['status']) => {
    if (st === 'live') {
      return (
        <span className="st-pill st-pill--emerald" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Radio size={13} aria-hidden="true" />
          {t('nm_status_live')}
        </span>
      );
    }
    if (st === 'scheduled') {
      return (
        <span className="st-pill st-pill--amber" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Clock size={13} aria-hidden="true" />
          {t('nm_status_scheduled')}
        </span>
      );
    }
    if (st === 'grading') {
      return <span className="st-pill">{t('nm_status_grading')}</span>;
    }
    return (
      <span className="st-pill st-pill--indigo" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
        <Trophy size={13} aria-hidden="true" />
        {t('nm_status_published')}
      </span>
    );
  };

  if (loading) {
    return (
      <div className="st-card" style={{ padding: 28, textAlign: 'center', color: 'var(--st-text-muted)' }}>
        {t('loading')}
      </div>
    );
  }

  if (err) {
    return (
      <div className="st-card" style={{ padding: 20, borderColor: 'var(--st-danger-border)' }}>
        <p style={{ margin: '0 0 10px', color: 'var(--st-danger)' }}>{err}</p>
        <button type="button" className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm" onClick={() => void loadMocks()} style={{ minHeight: 44 }}>
          {t('error_retry')}
        </button>
      </div>
    );
  }

  return (
    <section aria-label={t('nm_tab_label')} style={{ display: 'grid', gap: 16 }}>
      <div
        className="st-card"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 12,
          borderColor: 'var(--st-emerald-border)',
          background: 'var(--st-emerald-soft)',
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Trophy size={18} style={{ color: 'var(--st-emerald)' }} aria-hidden="true" />
            <span>{t('nm_banner_title')}</span>
          </h2>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            {t('nm_banner_desc')}
          </p>
        </div>

        {regions.length > 0 && (
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600 }}>
            <MapPin size={15} aria-hidden="true" />
            <span className="sr-only">{t('nm_select_region')}</span>
            <select
              value={selectedRegion}
              onChange={(e) => setSelectedRegion(e.target.value)}
              aria-label={t('nm_select_region')}
              style={{
                minHeight: 44,
                padding: '6px 12px',
                borderRadius: 10,
                border: '1px solid var(--st-border-subtle)',
                background: 'var(--st-bg-card)',
                color: 'var(--st-text-primary)',
                fontSize: 13.5,
              }}
            >
              <option value="">{t('nm_region_optional')}</option>
              {regions.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {events.length === 0 ? (
        <div className="st-card" style={{ padding: 32, textAlign: 'center' }}>
          <Trophy size={32} style={{ color: 'var(--st-text-muted)', marginBottom: 8 }} aria-hidden="true" />
          <h3 style={{ margin: '0 0 6px', fontSize: '1rem' }}>{t('nm_empty_title')}</h3>
          <p className="muted small" style={{ margin: 0 }}>{t('nm_empty_desc')}</p>
        </div>
      ) : (
        <div style={{ display: 'grid', gap: 14 }}>
          {events.map((ev) => {
            const reg = ev.my_registration;
            const isRegistered = Boolean(reg?.registered);
            const hasCert = Boolean(reg?.verification_code || reg?.result_id);
            const countdownLabel =
              ev.status === 'scheduled'
                ? `${t('nm_starts_in')} ${formatCountdown(ev.starts_at, nowMs)}`
                : ev.status === 'live'
                  ? `${t('nm_ends_in')} ${formatCountdown(ev.ends_at, nowMs)}`
                  : null;

            return (
              <article key={ev.id} className="st-card" style={{ display: 'grid', gap: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 10 }}>
                  <div style={{ minWidth: 0, flex: '1 1 220px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                      {statusPill(ev.status)}
                      <span className="st-pill">
                        {ev.is_free ? t('nm_badge_free') : t('nm_badge_pro')}
                      </span>
                      <span className="st-pill tabular-nums" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        <Users size={12} aria-hidden="true" />
                        {t('nm_participants_count').replace('{n}', String(ev.participant_count))}
                      </span>
                    </div>
                    <h3 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800 }}>{ev.title}</h3>
                    <p className="muted small" style={{ margin: '4px 0 0', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        <Calendar size={13} aria-hidden="true" />
                        {ev.starts_date_dmy} – {ev.ends_date_dmy}
                      </span>
                      {ev.time_limit_minutes > 0 && (
                        <span>· {ev.time_limit_minutes} {t('minutes_short', 'daq')}</span>
                      )}
                    </p>
                  </div>

                  {countdownLabel && (
                    <div
                      className="st-font-mono tabular-nums"
                      style={{
                        padding: '8px 14px',
                        borderRadius: 12,
                        background: 'var(--st-bg-elevated)',
                        border: '1px solid var(--st-border-subtle)',
                        fontWeight: 800,
                        fontSize: 13.5,
                        color: ev.status === 'live' ? 'var(--st-emerald)' : 'var(--st-streak)',
                      }}
                    >
                      {countdownLabel}
                    </div>
                  )}
                </div>

                {reg && ev.status === 'published' && reg.republic_rank != null && (
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
                      gap: 8,
                      padding: 12,
                      borderRadius: 12,
                      background: 'var(--st-bg-elevated)',
                      border: '1px solid var(--st-border-subtle)',
                    }}
                  >
                    <div>
                      <span className="muted small" style={{ display: 'block' }}>{t('nm_rasch_score')}</span>
                      <strong className="st-font-mono" style={{ fontSize: '1.05rem', color: 'var(--st-emerald)' }}>
                        {reg.rasch_score != null ? Number(reg.rasch_score).toFixed(2) : '—'}
                      </strong>
                    </div>
                    <div>
                      <span className="muted small" style={{ display: 'block' }}>{t('nm_grade_label')}</span>
                      <strong className="st-font-mono" style={{ fontSize: '1.05rem', color: 'var(--st-streak)' }}>
                        {reg.rasch_grade && reg.rasch_grade !== 'NO_CERT' ? reg.rasch_grade : '—'}
                      </strong>
                    </div>
                    <div>
                      <span className="muted small" style={{ display: 'block' }}>{t('nm_republic_rank')}</span>
                      <strong className="st-font-mono" style={{ fontSize: '1.05rem' }}>#{reg.republic_rank}</strong>
                    </div>
                    {reg.region_rank != null && (
                      <div>
                        <span className="muted small" style={{ display: 'block' }}>{t('nm_region_rank')}</span>
                        <strong className="st-font-mono" style={{ fontSize: '1.05rem' }}>#{reg.region_rank}</strong>
                      </div>
                    )}
                    {reg.percentile != null && (
                      <div>
                        <span className="muted small" style={{ display: 'block' }}>{t('nm_percentile')}</span>
                        <strong className="st-font-mono" style={{ fontSize: '1.05rem' }}>
                          {Number(reg.percentile).toFixed(1)}%
                        </strong>
                      </div>
                    )}
                  </div>
                )}

                {actionErr[ev.id] && (
                  <p role="alert" style={{ margin: 0, color: 'var(--st-danger)', fontSize: 13, fontWeight: 600 }}>
                    {actionErr[ev.id]}
                  </p>
                )}

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                  {ev.status === 'scheduled' && (
                    <button
                      type="button"
                      className={`st-btn-3d st-btn-3d--sm ${isRegistered ? 'st-btn-3d--neutral' : 'st-btn-3d--emerald'}`}
                      disabled={busyId === ev.id}
                      onClick={() => void handleRegister(ev)}
                      style={{ minHeight: 44 }}
                    >
                      <CheckCircle2 size={16} aria-hidden="true" />
                      <span>{isRegistered ? t('nm_registered_update') : t('nm_register_btn')}</span>
                    </button>
                  )}

                  {ev.status === 'live' && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                      disabled={busyId === ev.id}
                      onClick={() => void handleStart(ev)}
                      style={{ minHeight: 44 }}
                    >
                      <PlayCircle size={16} aria-hidden="true" />
                      <span>
                        {reg?.attempt_id && reg.attempt_status === 'in_progress'
                          ? t('tl_resume')
                          : t('nm_start_btn')}
                      </span>
                    </button>
                  )}

                  {ev.status === 'published' && hasCert && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--emerald st-btn-3d--sm"
                      disabled={certBusyId === ev.id}
                      onClick={() => void handleOpenCertificate(ev)}
                      style={{ minHeight: 44 }}
                    >
                      <Award size={16} aria-hidden="true" />
                      <span>{certBusyId === ev.id ? t('loading') : t('nm_cert_download_share_btn')}</span>
                    </button>
                  )}

                  {reg?.result_id && (
                    <Link
                      to={`/results/${reg.result_id}`}
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      style={{ minHeight: 44, textDecoration: 'none' }}
                    >
                      {t('tl_view_result')}
                    </Link>
                  )}

                  {ev.status === 'published' && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                      onClick={() => toggleLeaderboard(ev.id)}
                      style={{ minHeight: 44 }}
                    >
                      <Trophy size={15} aria-hidden="true" />
                      <span>
                        {openLbEventId === ev.id ? t('nm_hide_leaderboard') : t('nm_show_leaderboard')}
                      </span>
                    </button>
                  )}

                  {isAdmin && ev.status === 'grading' && (
                    <button
                      type="button"
                      className="st-btn-3d st-btn-3d--amber st-btn-3d--sm"
                      disabled={busyId === ev.id}
                      onClick={() => void handleFinalize(ev)}
                      style={{ minHeight: 44 }}
                    >
                      <ShieldCheck size={15} aria-hidden="true" />
                      <span>{t('nm_admin_finalize_btn')}</span>
                    </button>
                  )}
                </div>

                {openLbEventId === ev.id && (
                  <div
                    style={{
                      marginTop: 6,
                      paddingTop: 14,
                      borderTop: '1px solid var(--st-border-subtle)',
                      display: 'grid',
                      gap: 10,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                      <strong style={{ fontSize: '0.95rem' }}>{t('nm_leaderboard_title')}</strong>
                      <select
                        value={lbRegion}
                        aria-label={t('nm_filter_region')}
                        onChange={(e) => {
                          const nextRegion = e.target.value;
                          setLbRegion(nextRegion);
                          setLbPage(1);
                          void loadLeaderboard(ev.id, nextRegion, 1);
                        }}
                        style={{
                          minHeight: 44,
                          padding: '6px 12px',
                          borderRadius: 10,
                          border: '1px solid var(--st-border-subtle)',
                          background: 'var(--st-bg-elevated)',
                          color: 'var(--st-text-primary)',
                          fontSize: 13,
                        }}
                      >
                        <option value="">{t('nm_all_republic')}</option>
                        {regions.map((r) => (
                          <option key={r.code} value={r.code}>
                            {r.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    {lbLoading ? (
                      <p className="muted small" style={{ margin: 0 }}>{t('loading')}</p>
                    ) : !lbData || lbData.results.length === 0 ? (
                      <p className="muted small" style={{ margin: 0 }}>{t('nm_leaderboard_empty')}</p>
                    ) : (
                      <>
                        <div
                          tabIndex={0}
                          role="region"
                          aria-label={t('nm_leaderboard_title')}
                          style={{ overflowX: 'auto', maxWidth: '100%' }}
                        >
                          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
                            <thead>
                              <tr style={{ borderBottom: '1px solid var(--st-border-subtle)', textAlign: 'left' }}>
                                <th style={{ padding: '8px 10px' }}>#</th>
                                <th style={{ padding: '8px 10px' }}>{t('th_student')}</th>
                                <th style={{ padding: '8px 10px' }}>{t('nm_region_col')}</th>
                                <th style={{ padding: '8px 10px' }}>{t('nm_rasch_score')}</th>
                                <th style={{ padding: '8px 10px' }}>{t('nm_grade_label')}</th>
                              </tr>
                            </thead>
                            <tbody>
                              {lbData.results.map((row, idx) => (
                                <tr
                                  key={`${row.republic_rank}-${idx}`}
                                  style={{
                                    borderBottom: '1px solid var(--st-border-subtle)',
                                    background: row.is_me ? 'var(--st-emerald-soft)' : undefined,
                                    fontWeight: row.is_me ? 700 : 400,
                                  }}
                                >
                                  <th scope="row" className="st-font-mono" style={{ padding: '8px 10px', textAlign: 'left', whiteSpace: 'nowrap' }}>
                                    #{lbRegion ? (row.region_rank ?? row.republic_rank) : row.republic_rank}
                                  </th>
                                  <td style={{ padding: '8px 10px', minWidth: 130 }}>{row.display_name}</td>
                                  <td style={{ padding: '8px 10px', color: 'var(--st-text-secondary)', whiteSpace: 'nowrap' }}>
                                    {row.region_label || '—'}
                                  </td>
                                  <td className="st-font-mono" style={{ padding: '8px 10px', fontWeight: 700, whiteSpace: 'nowrap' }}>
                                    {row.rasch_score != null ? Number(row.rasch_score).toFixed(2) : '—'}
                                  </td>
                                  <td className="st-font-mono" style={{ padding: '8px 10px', whiteSpace: 'nowrap' }}>
                                    {row.rasch_grade && row.rasch_grade !== 'NO_CERT' ? row.rasch_grade : '—'}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>

                        {(lbData.has_previous || lbData.has_next) && (
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                            <button
                              type="button"
                              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                              disabled={!lbData.has_previous}
                              onClick={() => {
                                const p = Math.max(1, lbPage - 1);
                                setLbPage(p);
                                void loadLeaderboard(ev.id, lbRegion, p);
                              }}
                              style={{ minHeight: 44 }}
                            >
                              ← {t('nm_prev_page')}
                            </button>
                            <span className="muted small st-font-mono">{lbPage}</span>
                            <button
                              type="button"
                              className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
                              disabled={!lbData.has_next}
                              onClick={() => {
                                const p = lbPage + 1;
                                setLbPage(p);
                                void loadLeaderboard(ev.id, lbRegion, p);
                              }}
                              style={{ minHeight: 44 }}
                            >
                              {t('nm_next_page')} →
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      <QrCertificateModal
        isOpen={certModalOpen}
        onClose={() => setCertModalOpen(false)}
        certificate={activeCert}
      />
    </section>
  );
}
