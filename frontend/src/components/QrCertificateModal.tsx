import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import QRCode from 'qrcode';
import { Award, Check, Copy, Download, ExternalLink, Send, ShieldCheck, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import type { QrCertificatePayload } from '../lib/api';
import { formatDateDMY } from '../lib/dateFormat';

interface QrCertificateModalProps {
  isOpen: boolean;
  onClose: () => void;
  certificate: QrCertificatePayload | null;
}

const CERT_W = 1200;
const CERT_H = 840;
const FONT_FAMILY = '"Plus Jakarta Sans", system-ui, -apple-system, "Segoe UI", sans-serif';

function truncateText(text: string, maxLen: number): string {
  const s = String(text || '').trim();
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  ctx.beginPath();
  if (typeof ctx.roundRect === 'function') {
    ctx.roundRect(x, y, w, h, r);
    return;
  }
  const rad = Math.min(r, w / 2, h / 2);
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

export default function QrCertificateModal({
  isOpen,
  onClose,
  certificate,
}: QrCertificateModalProps) {
  const { t } = useLang();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [renderedPng, setRenderedPng] = useState<{ code: string; url: string } | null>(null);
  const [copied, setCopied] = useState(false);

  const code = certificate?.verification_code || certificate?.certificate_number || '';
  const verifyUrl = useMemo(
    () => certificate?.verify_url || (code ? `https://grandec.uz/verify/${encodeURIComponent(code)}` : ''),
    [certificate?.verify_url, code],
  );
  const displayName = certificate?.display_name || certificate?.student_name || '';
  const examTitle = certificate?.exam_title || certificate?.test_title || '';
  const issuedDate = certificate?.issued_date || (certificate?.issued_at ? formatDateDMY(certificate.issued_at) : '');
  const pngDataUrl = isOpen && code && renderedPng?.code === code ? renderedPng.url : '';
  const rendering = Boolean(isOpen && certificate && code && verifyUrl && renderedPng?.code !== code);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (isOpen) {
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [isOpen]);

  const handleClose = useCallback(() => {
    setCopied(false);
    onClose();
  }, [onClose]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    const onNativeClose = () => handleClose();
    dlg.addEventListener('close', onNativeClose);
    return () => dlg.removeEventListener('close', onNativeClose);
  }, [handleClose]);

  useEffect(() => {
    if (!isOpen || !certificate || !code || !verifyUrl) {
      return;
    }
    let alive = true;

    (async () => {
      try {
        const qrUrl = await QRCode.toDataURL(verifyUrl, {
          width: 220,
          margin: 1,
          errorCorrectionLevel: 'M',
          color: { dark: '#0B1220', light: '#FFFFFF' },
        });
        const qrImg = await new Promise<HTMLImageElement>((resolve, reject) => {
          const img = new Image();
          img.onload = () => resolve(img);
          img.onerror = reject;
          img.src = qrUrl;
        });

        const canvas = document.createElement('canvas');
        canvas.width = CERT_W;
        canvas.height = CERT_H;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        // Deep academic obsidian & emerald-gold official background
        const bg = ctx.createLinearGradient(0, 0, CERT_W, CERT_H);
        bg.addColorStop(0, '#070B12');
        bg.addColorStop(0.55, '#0D1729');
        bg.addColorStop(1, '#06131A');
        ctx.fillStyle = bg;
        ctx.fillRect(0, 0, CERT_W, CERT_H);

        // Ambient emerald & gold aura
        const goldGlow = ctx.createRadialGradient(260, 180, 20, 260, 180, 420);
        goldGlow.addColorStop(0, 'rgba(245, 158, 11, 0.16)');
        goldGlow.addColorStop(1, 'rgba(245, 158, 11, 0)');
        ctx.fillStyle = goldGlow;
        ctx.fillRect(0, 0, CERT_W, CERT_H);

        const emGlow = ctx.createRadialGradient(960, 660, 20, 960, 660, 400);
        emGlow.addColorStop(0, 'rgba(16, 185, 129, 0.16)');
        emGlow.addColorStop(1, 'rgba(16, 185, 129, 0)');
        ctx.fillStyle = emGlow;
        ctx.fillRect(0, 0, CERT_W, CERT_H);

        // Double official border
        ctx.strokeStyle = 'rgba(245, 158, 11, 0.55)';
        ctx.lineWidth = 3;
        drawRoundedRect(ctx, 28, 28, CERT_W - 56, CERT_H - 56, 22);
        ctx.stroke();

        ctx.strokeStyle = 'rgba(16, 185, 129, 0.35)';
        ctx.lineWidth = 1.5;
        drawRoundedRect(ctx, 42, 42, CERT_W - 84, CERT_H - 84, 16);
        ctx.stroke();

        // Top header
        ctx.fillStyle = '#F59E0B';
        ctx.font = `800 26px ${FONT_FAMILY}`;
        ctx.fillText('GRANDEC', 76, 104);

        ctx.fillStyle = '#94A3B8';
        ctx.font = `600 16px ${FONT_FAMILY}`;
        ctx.fillText(t('nm_cert_official_header').toUpperCase(), 76, 134);

        // Verified seal pill on top right
        drawRoundedRect(ctx, CERT_W - 350, 76, 274, 44, 22);
        ctx.fillStyle = 'rgba(16, 185, 129, 0.16)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(16, 185, 129, 0.55)';
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.fillStyle = '#34D399';
        ctx.font = `700 16px ${FONT_FAMILY}`;
        ctx.fillText(`✓ ${code}`, CERT_W - 324, 104);

        // Student display name (ZERO PII)
        ctx.fillStyle = '#94A3B8';
        ctx.font = `600 16px ${FONT_FAMILY}`;
        ctx.fillText(t('nm_cert_awarded_to'), 76, 212);

        ctx.fillStyle = '#F8FAFC';
        ctx.font = `800 44px ${FONT_FAMILY}`;
        ctx.fillText(truncateText(displayName, 36), 76, 268);

        // Exam title
        ctx.fillStyle = '#CBD5E1';
        ctx.font = `600 22px ${FONT_FAMILY}`;
        ctx.fillText(truncateText(examTitle, 64), 76, 316);

        // Metric boxes row
        const metrics: Array<{ label: string; value: string; accent: string }> = [];
        if (certificate.rasch_score != null) {
          metrics.push({
            label: t('nm_rasch_score'),
            value: `${Number(certificate.rasch_score).toFixed(2)} / 75`,
            accent: '#34D399',
          });
        } else if (certificate.percentage != null) {
          metrics.push({
            label: t('score'),
            value: `${Number(certificate.percentage).toFixed(1)}%`,
            accent: '#34D399',
          });
        }
        if (certificate.grade && certificate.grade !== 'NO_CERT') {
          metrics.push({
            label: t('nm_grade_label'),
            value: certificate.grade,
            accent: '#FBBF24',
          });
        }
        if (certificate.republic_rank != null) {
          metrics.push({
            label: t('nm_republic_rank'),
            value: `#${certificate.republic_rank}`,
            accent: '#38BDF8',
          });
        }
        if (certificate.region_rank != null && certificate.region_label) {
          metrics.push({
            label: truncateText(certificate.region_label, 18),
            value: `#${certificate.region_rank}`,
            accent: '#A78BFA',
          });
        }
        if (metrics.length < 3 && certificate.percentage != null && certificate.rasch_score != null) {
          metrics.push({
            label: t('score'),
            value: `${Number(certificate.percentage).toFixed(1)}%`,
            accent: '#E2E8F0',
          });
        }

        const cardW = 240;
        const cardGap = 20;
        metrics.slice(0, 3).forEach((m, idx) => {
          const x = 76 + idx * (cardW + cardGap);
          const y = 372;
          drawRoundedRect(ctx, x, y, cardW, 134, 16);
          ctx.fillStyle = 'rgba(15, 23, 42, 0.85)';
          ctx.fill();
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.22)';
          ctx.lineWidth = 1.5;
          ctx.stroke();

          ctx.fillStyle = '#94A3B8';
          ctx.font = `600 15px ${FONT_FAMILY}`;
          ctx.fillText(truncateText(m.label, 22), x + 22, y + 40);

          ctx.fillStyle = m.accent;
          ctx.font = `800 34px ${FONT_FAMILY}`;
          ctx.fillText(truncateText(m.value, 14), x + 22, y + 96);
        });

        // Bottom info strip (left side)
        ctx.fillStyle = '#94A3B8';
        ctx.font = `600 16px ${FONT_FAMILY}`;
        ctx.fillText(`${t('date')}: ${issuedDate || '—'}`, 76, 616);
        ctx.fillText(`${t('nm_cert_verify_code')}: ${code}`, 76, 650);

        ctx.fillStyle = '#34D399';
        ctx.font = `700 16px ${FONT_FAMILY}`;
        ctx.fillText('grandec.uz/verify/' + code, 76, 694);

        ctx.fillStyle = '#64748B';
        ctx.font = `500 14px ${FONT_FAMILY}`;
        ctx.fillText(t('nm_cert_hmac_note'), 76, 738);

        // QR Code card on bottom-right
        const qrBoxX = CERT_W - 296;
        const qrBoxY = 528;
        drawRoundedRect(ctx, qrBoxX, qrBoxY, 220, 240, 18);
        ctx.fillStyle = '#FFFFFF';
        ctx.fill();
        ctx.drawImage(qrImg, qrBoxX + 16, qrBoxY + 14, 188, 188);

        ctx.fillStyle = '#0F172A';
        ctx.font = `700 13px ${FONT_FAMILY}`;
        ctx.textAlign = 'center';
        ctx.fillText(t('nm_cert_scan_qr'), qrBoxX + 110, qrBoxY + 224);
        ctx.textAlign = 'left';

        if (alive) {
          setRenderedPng({ code, url: canvas.toDataURL('image/png') });
        }
      } catch {
        if (alive) setRenderedPng({ code, url: '' });
      }
    })();

    return () => {
      alive = false;
    };
  }, [isOpen, certificate, code, verifyUrl, displayName, examTitle, issuedDate, t]);

  const handleDownloadPng = () => {
    if (!pngDataUrl || !code) return;
    const a = document.createElement('a');
    a.href = pngDataUrl;
    a.download = `GRANDEC-${code}.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const handleCopyLink = async () => {
    if (!verifyUrl) return;
    try {
      await navigator.clipboard.writeText(verifyUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* ignore clipboard error */
    }
  };

  const telegramShareHref = useMemo(() => {
    if (!verifyUrl) return '#';
    const scorePart =
      certificate?.rasch_score != null
        ? `Rasch ${Number(certificate.rasch_score).toFixed(2)}`
        : `${Number(certificate?.percentage ?? 0).toFixed(1)}%`;
    const gradePart = certificate?.grade && certificate.grade !== 'NO_CERT' ? ` (${certificate.grade})` : '';
    const text = `${t('nm_cert_share_text')} — ${examTitle}: ${scorePart}${gradePart}`;
    return `https://t.me/share/url?url=${encodeURIComponent(verifyUrl)}&text=${encodeURIComponent(text)}`;
  }, [verifyUrl, certificate, examTitle, t]);

  const handleBackdropClick = (e: React.MouseEvent<HTMLDialogElement>) => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    const rect = dlg.getBoundingClientRect();
    const outside =
      e.clientX < rect.left ||
      e.clientX > rect.right ||
      e.clientY < rect.top ||
      e.clientY > rect.bottom;
    if (outside) dlg.close();
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClick={handleBackdropClick}
      style={{
        padding: 0,
        border: '1px solid var(--st-border-subtle)',
        borderRadius: 20,
        background: 'var(--st-bg-card)',
        color: 'var(--st-text-primary)',
        maxWidth: 'min(740px, calc(100vw - 24px))',
        width: '100%',
        maxHeight: '92dvh',
        overflow: 'auto',
        overscrollBehavior: 'contain',
        boxShadow: '0 24px 64px rgba(0, 0, 0, 0.45)',
        margin: 'auto',
      }}
    >
      <div style={{ padding: '18px 20px', display: 'grid', gap: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
          <h1
            id={titleId}
            style={{
              margin: 0,
              fontSize: '1.1rem',
              fontWeight: 800,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <Award size={20} style={{ color: 'var(--st-emerald)' }} aria-hidden="true" />
            <span>{t('nm_cert_modal_title')}</span>
          </h1>
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            aria-label={t('close')}
            className="st-btn-3d st-btn-3d--neutral st-btn-3d--sm"
            style={{ minWidth: 44, minHeight: 44, padding: 8 }}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div
          style={{
            borderRadius: 14,
            overflow: 'hidden',
            border: '1px solid var(--st-border-subtle)',
            background: '#070B12',
            minHeight: 220,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {rendering ? (
            <p style={{ color: '#94A3B8', padding: 32, margin: 0 }}>{t('loading')}</p>
          ) : pngDataUrl ? (
            <img
              src={pngDataUrl}
              alt={`${t('nm_cert_modal_title')} — ${code}`}
              style={{ width: '100%', height: 'auto', display: 'block' }}
            />
          ) : (
            <p style={{ color: '#94A3B8', padding: 24, margin: 0 }}>{t('error')}</p>
          )}
        </div>

        {code && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 8,
              padding: '10px 14px',
              borderRadius: 12,
              background: 'var(--st-emerald-soft)',
              border: '1px solid var(--st-emerald-border)',
              fontSize: 13,
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, color: 'var(--st-emerald)' }}>
              <ShieldCheck size={16} aria-hidden="true" />
              <span>{t('nm_cert_verified_badge')} · {code}</span>
            </span>
            <Link
              to={`/verify/${encodeURIComponent(code)}`}
              onClick={() => dialogRef.current?.close()}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                fontWeight: 700,
                color: 'var(--st-emerald)',
                textDecoration: 'none',
              }}
            >
              <span>{t('nm_cert_open_verify')}</span>
              <ExternalLink size={14} aria-hidden="true" />
            </Link>
          </div>
        )}

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
          <button
            type="button"
            className="st-btn-3d st-btn-3d--emerald"
            disabled={!pngDataUrl || rendering}
            onClick={handleDownloadPng}
            style={{ flex: '1 1 180px', minHeight: 44 }}
          >
            <Download size={16} aria-hidden="true" />
            <span>{t('nm_cert_download_png')}</span>
          </button>

          <a
            href={telegramShareHref}
            target="_blank"
            rel="noopener noreferrer"
            className="st-btn-3d st-btn-3d--neutral"
            style={{ flex: '1 1 180px', minHeight: 44, textDecoration: 'none' }}
          >
            <Send size={16} aria-hidden="true" />
            <span>{t('nm_cert_share_telegram')}</span>
          </a>

          <button
            type="button"
            className="st-btn-3d st-btn-3d--neutral"
            onClick={handleCopyLink}
            style={{ flex: '0 1 auto', minHeight: 44 }}
          >
            {copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
            <span>{copied ? t('nm_cert_link_copied') : t('nm_cert_copy_link')}</span>
          </button>
        </div>
      </div>
    </dialog>
  );
}
