import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Award, CheckCircle2, MapPin, ShieldAlert, ShieldCheck, Trophy } from 'lucide-react';
import Brand from '../components/Brand';
import FooterCredit from '../components/FooterCredit';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { Certificates, apiBlob, type ApiError, type QrCertificatePayload } from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';

/** Backend verify answers 404 {valid:false} when missing and 422 when
 *  HMAC checksum fails or certificate is revoked — unpack structured JSON body. */
function asVerifyResult(err: unknown): QrCertificatePayload | null {
  const detail = err instanceof Error ? (err as ApiError).detail ?? err.message : '';
  if (!detail) return null;
  try {
    const body = JSON.parse(detail) as QrCertificatePayload;
    if (typeof body === 'object' && body !== null && ('valid' in body || 'verified' in body || 'error' in body)) {
      return body;
    }
  } catch {
    /* not a JSON body — a real request failure */
  }
  return null;
}

export default function VerifyCertificate() {
  const params = useParams();
  const initialCode = params.code ?? params.number ?? '';
  const { t } = useLang();
  const { user } = useAuth();
  const [input, setInput] = useState(initialCode);
  const [out, setOut] = useState<QrCertificatePayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [certId, setCertId] = useState<number | null>(null);
  const [downloading, setDownloading] = useState(false);

  const verify = async (rawCode: string) => {
    const clean = rawCode.trim();
    if (!clean) return;
    setBusy(true);
    setErr(null);
    setOut(null);
    setCertId(null);
    try {
      const res = await Certificates.verify(clean);
      setOut(res);
    } catch (e) {
      const structured = asVerifyResult(e);
      if (structured) {
        setOut(structured);
      } else {
        setErr(e instanceof Error ? e.message : t('error'));
      }
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    setInput(initialCode);
    if (initialCode) void verify(initialCode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialCode]);

  useEffect(() => {
    setCertId(null);
    if (!out?.valid || !user || user.role !== 'student' || !out.certificate_number) return;
    if (out.kind === 'grandec_qr_cert') return;
    Certificates.mine()
      .then((page) => {
        const match = page.results.find(
          (r) => String(r.certificate_number) === String(out.certificate_number),
        );
        if (match && typeof match.id === 'number') setCertId(match.id);
      })
      .catch(() => {
        /* non-student role or no legacy PDF cert */
      });
  }, [out, user]);

  const download = async () => {
    if (certId === null || !out?.certificate_number) return;
    setDownloading(true);
    try {
      const blob = await apiBlob(`/api/certificates/${certId}/download/`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${out.certificate_number}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      setErr(e instanceof Error ? e.message : t('error'));
    } finally {
      setDownloading(false);
    }
  };

  const isVerified = Boolean(out && (out.verified || out.valid));
  const codeShown = out?.verification_code || out?.certificate_number || '';
  const holderName = out?.display_name || out?.student_name || '';
  const examTitle = out?.exam_title || out?.test_title || '';
  const gradeShown = (out?.grade || out?.level || '').trim();
  const issuedDmy = out?.issued_date || (out?.issued_at ? formatDateDMY(out.issued_at) : '');

  return (
    <div className="auth-wrap" style={{ padding: '20px 14px' }}>
      <div className="auth-card" style={{ maxWidth: 560, width: '100%' }}>
        <div className="auth-brand"><Brand /></div>
        <h1 style={{ fontSize: 'clamp(1.3rem, 3.5vw, 1.65rem)', marginBottom: 6 }}>{t('cert_verify_title')}</h1>
        <p className="muted" style={{ marginTop: 0 }}>{t('cert_verify_subtitle')}</p>

        <div className="form">
          <div className="floating">
            <input
              id="cert-num"
              placeholder="GRC-XXXXXXXX"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void verify(input);
              }}
              style={{ minHeight: 48 }}
            />
            <label htmlFor="cert-num">{t('nm_cert_code_placeholder')}</label>
          </div>
          <button
            type="button"
            className="btn primary"
            disabled={busy}
            onClick={() => void verify(input)}
            style={{ minHeight: 46 }}
          >
            {busy ? t('loading') : t('cert_verify_button')}
          </button>
        </div>

        {err && <p className="error" role="alert">{err}</p>}

        {out && isVerified && (
          <div
            className="st-card"
            role="status"
            style={{
              marginTop: 18,
              textAlign: 'left',
              borderColor: 'var(--st-emerald-border)',
              background: 'var(--st-bg-elevated)',
              display: 'grid',
              gap: 14,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
              <span
                className="st-pill st-pill--emerald"
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 800 }}
              >
                <ShieldCheck size={15} aria-hidden="true" />
                <span>{t('nm_cert_verified_badge')}</span>
              </span>
              <span className="st-font-mono" style={{ fontSize: 13, fontWeight: 800, color: 'var(--st-emerald)' }}>
                {codeShown}
              </span>
            </div>

            <div>
              <span className="muted small" style={{ display: 'block' }}>{t('nm_cert_awarded_to')}</span>
              <strong style={{ fontSize: '1.2rem', display: 'block', marginTop: 2 }}>{holderName}</strong>
              {examTitle && (
                <p style={{ margin: '4px 0 0', fontSize: 14, color: 'var(--st-text-secondary)' }}>{examTitle}</p>
              )}
              {out.course_title && (
                <p className="muted small" style={{ margin: '2px 0 0' }}>{out.course_title}</p>
              )}
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
                gap: 8,
              }}
            >
              {out.rasch_score != null && (
                <div style={{ padding: 10, borderRadius: 10, border: '1px solid var(--st-border-subtle)', background: 'var(--st-bg-card)' }}>
                  <span className="muted small" style={{ display: 'block' }}>{t('nm_rasch_score')}</span>
                  <strong className="st-font-mono" style={{ fontSize: '1.08rem', color: 'var(--st-emerald)' }}>
                    {Number(out.rasch_score).toFixed(2)}
                  </strong>
                </div>
              )}

              {gradeShown && gradeShown !== 'NO_CERT' && (
                <div style={{ padding: 10, borderRadius: 10, border: '1px solid var(--st-border-subtle)', background: 'var(--st-bg-card)' }}>
                  <span className="muted small" style={{ display: 'block' }}>{t('nm_grade_label')}</span>
                  <strong className="st-font-mono" style={{ fontSize: '1.08rem', color: 'var(--st-streak)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <Award size={15} aria-hidden="true" />
                    {gradeShown}
                  </strong>
                </div>
              )}

              {out.percentage !== undefined && out.percentage !== null && (
                <div style={{ padding: 10, borderRadius: 10, border: '1px solid var(--st-border-subtle)', background: 'var(--st-bg-card)' }}>
                  <span className="muted small" style={{ display: 'block' }}>{t('score')}</span>
                  <strong className="st-font-mono" style={{ fontSize: '1.08rem' }}>{Number(out.percentage).toFixed(1)}%</strong>
                </div>
              )}

              {out.republic_rank != null && (
                <div style={{ padding: 10, borderRadius: 10, border: '1px solid var(--st-border-subtle)', background: 'var(--st-bg-card)' }}>
                  <span className="muted small" style={{ display: 'block' }}>{t('nm_republic_rank')}</span>
                  <strong className="st-font-mono" style={{ fontSize: '1.08rem', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <Trophy size={14} aria-hidden="true" />
                    #{out.republic_rank}
                  </strong>
                </div>
              )}

              {out.region_rank != null && (
                <div style={{ padding: 10, borderRadius: 10, border: '1px solid var(--st-border-subtle)', background: 'var(--st-bg-card)' }}>
                  <span className="muted small" style={{ display: 'block' }}>{out.region_label || t('nm_region_rank')}</span>
                  <strong className="st-font-mono" style={{ fontSize: '1.08rem', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <MapPin size={14} aria-hidden="true" />
                    #{out.region_rank}
                  </strong>
                </div>
              )}
            </div>

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 8,
                paddingTop: 10,
                borderTop: '1px solid var(--st-border-subtle)',
                fontSize: 13,
              }}
            >
              <span className="muted">
                {t('date')}: <strong className="st-font-mono">{issuedDmy || '—'}</strong>
              </span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: 'var(--st-emerald)', fontWeight: 700 }}>
                <CheckCircle2 size={14} aria-hidden="true" />
                {t('nm_cert_hmac_verified')}
              </span>
            </div>

            {certId !== null && (
              <button
                type="button"
                className="btn primary"
                style={{ minHeight: 44 }}
                disabled={downloading}
                onClick={() => void download()}
              >
                {downloading ? t('loading') : t('mc_download')}
              </button>
            )}
          </div>
        )}

        {out && !isVerified && (
          <div
            className="st-card"
            role="alert"
            style={{
              marginTop: 18,
              borderColor: 'var(--st-danger-border)',
              display: 'grid',
              gap: 6,
            }}
          >
            <p className="error" style={{ margin: 0, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6, fontWeight: 700 }}>
              <ShieldAlert size={18} aria-hidden="true" />
              <span>
                {out.status === 'superseded'
                  ? t('rash_certificate_superseded')
                  : out.status === 'revoked'
                    ? t('rash_certificate_revoked')
                    : out.status === 'tampered' || out.code === 'INVALID_SIGNATURE'
                      ? t('nm_cert_tampered_err')
                      : out.error || t('cert_verify_not_found')}
              </span>
            </p>
            {codeShown && (
              <p className="muted small st-font-mono" style={{ margin: 0 }}>{codeShown}</p>
            )}
          </div>
        )}

        <p className="muted" style={{ marginTop: 16 }}>
          <Link to="/">{t('back_home')}</Link>
        </p>
        <FooterCredit compact />
      </div>
    </div>
  );
}
