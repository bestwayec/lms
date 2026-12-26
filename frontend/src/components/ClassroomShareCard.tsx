import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Check, Copy, Maximize2, QrCode, Send, X } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { sanitizeSvg } from '../lib/sanitize';
import { buildTelegramShareUrl } from '../lib/shareHelpers';

interface ClassroomShareCardProps {
  /** Direct join URL encoded in the QR code and Copy/Telegram actions */
  joinUrl: string;
  /** Localized text body pre-filled when sharing to Telegram */
  telegramText: string;
  /** Short badge code displayed next to QR (e.g. 6-digit PIN or #GR-102) */
  codeLabel?: string;
  /** Optional heading override */
  heading?: string;
  /** Render compact inline bar with toggleable QR (great for Group cards) */
  compact?: boolean;
  /** Optional callback after copying link */
  onCopied?: () => void;
}

export default function ClassroomShareCard({
  joinUrl,
  telegramText,
  codeLabel,
  heading,
  compact = false,
  onCopied,
}: ClassroomShareCardProps) {
  const { t } = useLang();
  const [svgMarkup, setSvgMarkup] = useState('');
  const [copied, setCopied] = useState(false);
  const [qrExpanded, setQrExpanded] = useState(!compact);
  const [projectorOpen, setProjectorOpen] = useState(false);

  const shouldRenderQr = qrExpanded || projectorOpen;

  useEffect(() => {
    if (!shouldRenderQr || !joinUrl) return;
    let alive = true;
    QRCode.toString(joinUrl, {
      type: 'svg',
      margin: 1,
      errorCorrectionLevel: 'M',
      color: {
        dark: '#0f172a',
        light: '#ffffff',
      },
    })
      .then((svg) => {
        if (alive) setSvgMarkup(svg);
      })
      .catch(() => {
        if (alive) setSvgMarkup('');
      });
    return () => {
      alive = false;
    };
  }, [joinUrl, shouldRenderQr]);

  useEffect(() => {
    if (!projectorOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setProjectorOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [projectorOpen]);

  const telegramShareHref = buildTelegramShareUrl(joinUrl, telegramText);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(joinUrl);
      setCopied(true);
      onCopied?.();
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      /* ignore */
    }
  };

  return (
    <>
      <div
        className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-900/60 p-3.5 sm:p-4 space-y-3"
        data-share-card="classroom"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="text-xs font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-300">
              {heading || t('share_classroom_title')}
            </div>
            <div className="text-xs text-slate-500 dark:text-slate-400 truncate max-w-full" title={joinUrl}>
              {joinUrl}
            </div>
          </div>
          {codeLabel && (
            <span className="inline-flex items-center rounded-lg bg-emerald-500/12 border border-emerald-500/30 px-2.5 py-1 text-xs font-black tabular-nums text-emerald-700 dark:text-emerald-300">
              {codeLabel}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-800 dark:text-slate-100 text-xs font-bold px-3 py-2 min-h-[38px] cursor-pointer"
          >
            {copied ? <Check size={14} className="text-emerald-600 dark:text-emerald-400" aria-hidden /> : <Copy size={14} aria-hidden />}
            <span>{copied ? t('share_copied_toast') : t('share_copy_link_btn')}</span>
          </button>

          <a
            href={telegramShareHref}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#1F6391] hover:bg-[#19537a] text-white text-xs font-bold px-3.5 py-2 min-h-[38px] no-underline"
          >
            <Send size={13} aria-hidden />
            <span>{t('share_telegram_btn')}</span>
          </a>

          {compact ? (
            <button
              type="button"
              onClick={() => setQrExpanded((v) => !v)}
              aria-expanded={qrExpanded}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-800 dark:text-slate-100 text-xs font-bold px-3 py-2 min-h-[38px] cursor-pointer"
            >
              <QrCode size={14} aria-hidden />
              <span>{qrExpanded ? t('share_hide_qr_btn') : t('share_show_qr_btn')}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setProjectorOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-800 dark:text-slate-100 text-xs font-bold px-3 py-2 min-h-[38px] cursor-pointer"
            >
              <Maximize2 size={13} aria-hidden />
              <span>{t('share_projector_qr_btn')}</span>
            </button>
          )}
        </div>

        {qrExpanded && (
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              onClick={() => setProjectorOpen(true)}
              aria-label={t('share_projector_qr_btn')}
              className="p-2 bg-white rounded-xl border border-slate-200 shadow-sm cursor-pointer shrink-0"
              style={{ width: 112, height: 112 }}
            >
              {svgMarkup ? (
                <div
                  className="w-full h-full [&>svg]:w-full [&>svg]:h-full"
                  dangerouslySetInnerHTML={{ __html: sanitizeSvg(svgMarkup) }}
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-[11px] text-slate-500">
                  QR
                </div>
              )}
            </button>
            <div className="space-y-1 text-xs text-slate-600 dark:text-slate-300 min-w-0 flex-1">
              <p className="m-0 font-semibold">{t('share_qr_scan_hint')}</p>
              {compact && (
                <button
                  type="button"
                  onClick={() => setProjectorOpen(true)}
                  className="inline-flex items-center gap-1 text-xs font-bold text-indigo-600 dark:text-indigo-400 bg-transparent border-0 p-0 cursor-pointer"
                >
                  <Maximize2 size={12} aria-hidden />
                  <span>{t('share_projector_qr_btn')}</span>
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {projectorOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t('share_projector_qr_btn')}
          onClick={() => setProjectorOpen(false)}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 p-6 text-center space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between gap-2">
              <strong className="text-base font-extrabold text-slate-900 dark:text-slate-100">
                {heading || t('share_classroom_title')}
              </strong>
              <button
                type="button"
                onClick={() => setProjectorOpen(false)}
                aria-label={t('close')}
                className="p-2 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <X size={18} aria-hidden />
              </button>
            </div>
            <div className="mx-auto p-4 bg-white rounded-2xl border border-slate-200 inline-flex items-center justify-center">
              {svgMarkup && (
                <div
                  className="w-60 h-60 sm:w-72 sm:h-72 [&>svg]:w-full [&>svg]:h-full"
                  dangerouslySetInnerHTML={{ __html: sanitizeSvg(svgMarkup) }}
                />
              )}
            </div>
            {codeLabel && (
              <div className="text-3xl font-black tracking-[0.18em] tabular-nums text-emerald-600 dark:text-emerald-400">
                {codeLabel}
              </div>
            )}
            <p className="text-xs text-slate-600 dark:text-slate-300 m-0 break-all">{joinUrl}</p>
          </div>
        </div>
      )}
    </>
  );
}
