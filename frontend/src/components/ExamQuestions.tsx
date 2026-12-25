import { useState, useRef } from 'react';
import { useLang } from '../i18n/LangContext';
import { ClockIcon } from './icons';

export interface GapDef {
  position: number;
}

export interface MatchingPromptDef {
  id: number;
  text: string;
  position: number;
}

export interface MatchingOptionDef {
  id: number;
  text: string;
}

export interface PassageDef {
  id: number;
  title: string;
  content: string;
  source?: string;
  order: number;
}

export interface SectionDef {
  id: number;
  name: string;
  code: string;
  order: number;
  duration_minutes: number;
  weight: string;
}

export interface SectionProgressDef {
  section_id: number;
  remaining_seconds: number | null;
  is_expired: boolean;
  completed: boolean;
}

export function AutosaveStatus({ saved, error }: { saved: boolean; error?: string }) {
  const { t } = useLang();
  if (error) return <span className="error small">{error}</span>;
  return (
    <span className="muted small">{saved ? `✓ ${t('essay_js_saved')}` : t('save')}</span>
  );
}

export interface HighlightItem {
  text: string;
  color: 'yellow' | 'green';
}

export function PassageCard({ passage }: { passage: PassageDef }) {
  const { t } = useLang();
  const [collapsed, setCollapsed] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth < 768 : false
  );
  const [fontSize, setFontSize] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem('grandec_passage_font_size'));
      return saved >= 13 && saved <= 22 ? saved : 15.5;
    } catch {
      return 15.5;
    }
  });
  const [activeColor, setActiveColor] = useState<'yellow' | 'green'>('yellow');
  const [highlights, setHighlights] = useState<HighlightItem[]>(() => {
    try {
      const saved = localStorage.getItem(`grandec_passage_highlights_${passage.id}`);
      if (!saved) return [];
      const parsed = JSON.parse(saved);
      if (!Array.isArray(parsed)) return [];
      return parsed.map((item: any) =>
        typeof item === 'string' ? { text: item, color: 'yellow' } : item
      );
    } catch {
      return [];
    }
  });
  const [markerActive, setMarkerActive] = useState(false);
  const [selectedText, setSelectedText] = useState('');

  const saveHighlights = (next: HighlightItem[]) => {
    setHighlights(next);
    try {
      localStorage.setItem(`grandec_passage_highlights_${passage.id}`, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const handleZoom = (delta: number) => {
    setFontSize((prev) => {
      const next = Math.max(13, Math.min(21, prev + delta));
      try {
        localStorage.setItem('grandec_passage_font_size', String(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const addHighlight = (textToAdd?: string, colorToUse?: 'yellow' | 'green') => {
    const txt = (textToAdd || selectedText || '').trim();
    if (txt && txt.length >= 2) {
      const col = colorToUse || activeColor;
      const filtered = highlights.filter((h) => h.text.toLowerCase() !== txt.toLowerCase());
      const next: HighlightItem[] = [...filtered, { text: txt, color: col }];
      saveHighlights(next);
      setSelectedText('');
    }
  };

  const clearHighlights = () => {
    saveHighlights([]);
    setSelectedText('');
  };

  const handleMouseUp = () => {
    const sel = window.getSelection()?.toString().trim();
    if (sel && sel.length >= 2 && sel.length <= 400) {
      setSelectedText(sel);
      if (markerActive) {
        addHighlight(sel, activeColor);
      }
    } else {
      setSelectedText('');
    }
  };

  const renderContentWithHighlights = () => {
    if (!highlights.length) {
      return passage.content;
    }
    try {
      const sorted = [...highlights].sort((a, b) => b.text.length - a.text.length);
      const escaped = sorted.map((h) => h.text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
      const regex = new RegExp(`(${escaped})`, 'gi');
      const parts = passage.content.split(regex);
      return parts.map((part, idx) => {
        const hit = sorted.find((h) => h.text.toLowerCase() === part.toLowerCase());
        if (hit) {
          const isGreen = hit.color === 'green';
          return (
            <mark
              key={idx}
              className="cbt-highlight"
              style={{
                background: isGreen ? 'rgba(134, 239, 172, 0.45)' : 'rgba(250, 204, 21, 0.4)',
                color: 'inherit',
                padding: '2px 4px',
                borderRadius: '3px',
                borderBottom: isGreen ? '2px solid #22c55e' : '2px solid #eab308',
                fontWeight: 600,
              }}
              title={`Ajratilgan matn (${isGreen ? 'Yashil' : 'Sariq'})`}
            >
              {part}
            </mark>
          );
        }
        return part;
      });
    } catch {
      return passage.content;
    }
  };

  return (
    <div className="card passage-card sticky-passage" style={{ marginBottom: 12 }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 10,
          borderBottom: '1px solid var(--border)',
          paddingBottom: 8,
          flexWrap: 'wrap',
          gap: 6,
        }}
      >
        <p className="small" style={{ margin: 0, fontWeight: 800, color: 'var(--warning-text)', fontSize: '0.95rem' }}>
          📖 {t('exam_passage_title') || "Matnni ko'rish (Qismlar bo'yicha)"}
          {passage.title ? ` · ${passage.title}` : ''}
        </p>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {/* Zoom controls */}
          <div style={{ display: 'inline-flex', alignItems: 'center', borderRadius: 8, border: '1px solid var(--border)', overflow: 'hidden' }}>
            <button
              type="button"
              className="btn sm ghost"
              onClick={() => handleZoom(-1.5)}
              style={{ fontSize: '0.74rem', padding: '3px 7px', border: 'none' }}
              title="Shriftni kichraytirish (A-)"
            >
              A-
            </button>
            <span style={{ fontSize: '0.7rem', padding: '0 4px', color: 'var(--muted)', fontWeight: 700 }}>
              {Math.round(fontSize)}
            </span>
            <button
              type="button"
              className="btn sm ghost"
              onClick={() => handleZoom(1.5)}
              style={{ fontSize: '0.74rem', padding: '3px 7px', border: 'none' }}
              title="Shriftni kattalashtirish (A+)"
            >
              A+
            </button>
          </div>

          {/* Yellow marker button */}
          <button
            type="button"
            className="btn sm"
            onClick={() => {
              setActiveColor('yellow');
              setMarkerActive(markerActive && activeColor === 'yellow' ? false : true);
            }}
            style={{
              fontSize: '0.74rem',
              padding: '3px 8px',
              background: markerActive && activeColor === 'yellow' ? 'rgba(250, 204, 21, 0.3)' : 'transparent',
              borderColor: '#facc15',
              color: '#ca8a04',
              fontWeight: 700,
            }}
            title={t('cbt_hl_yellow_title', 'Sariq highlighter')}
          >
            🖍 {t('cbt_hl_yellow', 'Sariq')}
          </button>

          {/* Green marker button */}
          <button
            type="button"
            className="btn sm"
            onClick={() => {
              setActiveColor('green');
              setMarkerActive(markerActive && activeColor === 'green' ? false : true);
            }}
            style={{
              fontSize: '0.74rem',
              padding: '3px 8px',
              background: markerActive && activeColor === 'green' ? 'rgba(134, 239, 172, 0.35)' : 'transparent',
              borderColor: '#4ade80',
              color: 'var(--success-text)',
              fontWeight: 700,
            }}
            title={t('cbt_hl_green_title', 'Yashil highlighter')}
          >
            🖍 {t('cbt_hl_green', 'Yashil')}
          </button>

          {/* Clear button */}
          {highlights.length > 0 && (
            <button
              type="button"
              className="btn sm ghost"
              onClick={clearHighlights}
              style={{ fontSize: '0.74rem', padding: '3px 8px', color: 'var(--danger-text)' }}
              title={t('cbt_hl_clear', 'Tozalash')}
            >
              🗑 {t('cbt_hl_clear', 'Tozalash')} ({highlights.length})
            </button>
          )}

          {/* Collapse button */}
          <button
            type="button"
            className="btn sm ghost"
            onClick={() => setCollapsed(!collapsed)}
            style={{ fontSize: '0.74rem', padding: '3px 8px' }}
          >
            {collapsed ? `📖 ${t('read_full_passage') || 'Matnni ochish'}` : `🔼 ${t('collapse_passage') || 'Yopish'}`}
          </button>
        </div>
      </div>

      {selectedText && !markerActive && (
        <div
          style={{
            marginBottom: 8,
            padding: '4px 8px',
            background: 'rgba(245, 158, 11, 0.1)',
            border: '1px dashed #f59e0b',
            borderRadius: 6,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
          }}
        >
          <span style={{ fontSize: '0.8rem', color: 'var(--warning-text)' }}>
            {t('cbt_hl_selected', 'Tanlangan matn')}: &quot;{selectedText.length > 40 ? selectedText.slice(0, 40) + '…' : selectedText}&quot;
          </span>
          <div style={{ display: 'flex', gap: 4 }}>
            <button
              type="button"
              className="btn sm"
              onClick={() => addHighlight(selectedText, 'yellow')}
              style={{ fontSize: '0.74rem', padding: '2px 8px', background: '#facc15', color: '#713f12', border: 'none', fontWeight: 700 }}
            >
              {t('cbt_hl_yellow', 'Sariq')}
            </button>
            <button
              type="button"
              className="btn sm"
              onClick={() => addHighlight(selectedText, 'green')}
              style={{ fontSize: '0.74rem', padding: '2px 8px', background: '#4ade80', color: '#064e3b', border: 'none', fontWeight: 700 }}
            >
              {t('cbt_hl_green', 'Yashil')}
            </button>
          </div>
        </div>
      )}

      {!collapsed ? (
        <div
          className="passage-content-scroll"
          onMouseUp={handleMouseUp}
          style={{
            whiteSpace: 'pre-line',
            lineHeight: 1.75,
            fontSize: `${fontSize}px`,
            color: 'var(--ink)',
            userSelect: 'text',
          }}
        >
          {renderContentWithHighlights()}
        </div>
      ) : (
        <div
          onClick={() => setCollapsed(false)}
          style={{
            whiteSpace: 'pre-line',
            lineHeight: 1.6,
            fontSize: `${fontSize * 0.9}px`,
            color: 'var(--muted)',
            cursor: 'pointer',
            padding: '6px 8px',
            background: 'rgba(255, 255, 255, 0.02)',
            borderRadius: 6,
          }}
        >
          {passage.content.slice(0, 180)}... <span style={{ color: 'var(--warning-text)', fontWeight: 600 }}>[To'liq matnni o'qish →]</span>
        </div>
      )}

      {passage.source && (
        <p className="muted small" style={{ marginTop: 10, borderTop: '1px dashed var(--border)', paddingTop: 6 }}>
          <em>{passage.source}</em>
        </p>
      )}
    </div>
  );
}

export function SectionNav({
  sections,
  progress,
  counts,
  onSelectSection,
  activeSectionId,
}: {
  sections: SectionDef[];
  progress: SectionProgressDef[];
  counts: Record<number, { answered: number; total: number }>;
  onSelectSection?: (sectionId: number) => void;
  activeSectionId?: number | null;
}) {
  const { t } = useLang();
  if (sections.length === 0) return null;
  const progBySection = new Map(progress.map((p) => [p.section_id, p]));
  return (
    <div className="toolbar" style={{ marginBottom: 12 }} aria-label={t('exam_sections')}>
      {sections.map((s) => {
        const c = counts[s.id] ?? { answered: 0, total: 0 };
        const p = progBySection.get(s.id);
        const isActive = activeSectionId === s.id;
        const className = `badge blue${isActive ? ' active-section' : ''}`;
        if (onSelectSection) {
          return (
            <button
              type="button"
              key={s.id}
              onClick={() => onSelectSection(s.id)}
              className={className}
              style={{
                cursor: 'pointer',
                border: isActive ? '2px solid #3b82f6' : '1px solid transparent',
                transform: isActive ? 'scale(1.05)' : 'none',
                transition: 'all 0.15s ease',
              }}
            >
              {s.name} · {c.answered}/{c.total}
              {p && p.remaining_seconds !== null && (
                <span style={{ marginLeft: 6 }}>
                  <ClockIcon size={12} className="ico" /> {Math.floor(p.remaining_seconds / 60)}:
                  {String(p.remaining_seconds % 60).padStart(2, '0')}
                </span>
              )}
            </button>
          );
        }
        return (
          <a key={s.id} href={`#section-${s.id}`} className={className}>
            {s.name} · {c.answered}/{c.total}
            {p && p.remaining_seconds !== null && (
              <span style={{ marginLeft: 6 }}>
                <ClockIcon size={12} className="ico" /> {Math.floor(p.remaining_seconds / 60)}:
                {String(p.remaining_seconds % 60).padStart(2, '0')}
              </span>
            )}
          </a>
        );
      })}
    </div>
  );
}

export function GapFillInput({
  text,
  gaps,
  values,
  disabled,
  onChange,
}: {
  text: string;
  gaps: GapDef[];
  values: Record<string, string>;
  disabled: boolean;
  onChange: (position: number, value: string) => void;
}) {
  const parts = text.split(/_{2,}/);
  const positions = [...gaps].map((g) => g.position).sort((a, b) => a - b);
  return (
    <div style={{ marginTop: 8, lineHeight: 2.2 }}>
      {parts.map((part, i) => (
        <span key={i}>
          {part}
          {i < parts.length - 1 && (
            <input
              aria-label={`gap-${positions[i] ?? i}`}
              disabled={disabled}
              value={values[String(positions[i] ?? i)] ?? ''}
              onChange={(e) => onChange(positions[i] ?? i, e.target.value)}
              placeholder={`(${positions[i] != null ? positions[i] + 1 : i + 1})`}
              style={{
                display: 'inline-block',
                width: 140,
                height: 36,
                padding: '4px 10px',
                margin: '0 6px',
                borderRadius: 8,
                border: '1.5px solid var(--border-subtle, #cbd5e1)',
                background: 'var(--bg-surface, #ffffff)',
                color: 'var(--text-primary, #0f172a)',
                fontFamily: 'var(--font-mono, monospace)',
                fontWeight: 700,
                fontSize: '0.9rem',
                verticalAlign: 'middle',
              }}
            />
          )}
        </span>
      ))}
      {parts.length === 1 &&
        (positions.length > 0 ? (
          positions.map((pos) => (
            <span key={pos} style={{ display: 'block', marginTop: 8 }}>
              <input
                aria-label={`gap-${pos}`}
                disabled={disabled}
                value={values[String(pos)] ?? ''}
                onChange={(e) => onChange(pos, e.target.value)}
                placeholder={`Javobingizni kiriting... (${pos + 1})`}
                style={{
                  width: '100%',
                  minHeight: 44,
                  padding: '10px 14px',
                  borderRadius: 10,
                  border: '1px solid var(--border)',
                  background: 'var(--card)',
                  color: 'var(--ink)',
                }}
              />
            </span>
          ))
        ) : (
          <span style={{ display: 'block', marginTop: 8 }}>
            <input
              aria-label="gap-0"
              disabled={disabled}
              value={values['0'] ?? values['1'] ?? ''}
              onChange={(e) => onChange(0, e.target.value)}
              placeholder="Javobingizni kiriting..."
              style={{
                width: '100%',
                minHeight: 44,
                padding: '10px 14px',
                borderRadius: 10,
                border: '1px solid var(--border)',
                background: 'var(--card)',
                color: 'var(--ink)',
              }}
            />
          </span>
        ))}
    </div>
  );
}

export function MatchingInput({
  prompts,
  options,
  values,
  disabled,
  onChange,
}: {
  prompts: MatchingPromptDef[];
  options: MatchingOptionDef[];
  values: Record<string, number | null>;
  disabled: boolean;
  onChange: (promptId: number, optionId: number | null) => void;
}) {
  const { t } = useLang();
  return (
    <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
      {prompts.map((p) => (
        <div key={p.id} className="toolbar" style={{ justifyContent: 'space-between' }}>
          <span style={{ fontWeight: 600 }}>{p.text}</span>
          <select
            aria-label={`match-${p.id}`}
            disabled={disabled}
            value={values[String(p.id)] ?? ''}
            onChange={(e) =>
              onChange(p.id, e.target.value === '' ? null : Number(e.target.value))
            }
          >
            <option value="">— {t('exam_choose')} —</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.text}
              </option>
            ))}
          </select>
        </div>
      ))}
    </div>
  );
}

export function WrittenInput({
  value,
  minWords,
  maxWords,
  disabled,
  placeholder,
  onChange,
  onBlur,
}: {
  value: string;
  minWords: number;
  maxWords: number;
  disabled: boolean;
  placeholder: string;
  onChange: (value: string) => void;
  onBlur: () => void;
}) {
  const { t } = useLang();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);

  const words = value.trim() === '' ? 0 : value.trim().split(/\s+/).filter(Boolean).length;
  const targetMin = minWords > 0 ? minWords : 200;
  const targetMax = maxWords > 0 ? maxWords : 500;

  const handlePhotoSelect = (file: File | null) => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPhotoPreview(url);
    const tag = `[Qo'lyozma rasm biriktirildi: ${file.name}]`;
    if (!value.includes(tag)) {
      const nextVal = value.trim() ? `${value}\n\n${tag}` : tag;
      onChange(nextVal);
    }
  };

  const isUnder = words < targetMin;
  const isOver = targetMax > 0 && words > targetMax;
  const isIdeal = !isUnder && !isOver;

  return (
    <div style={{ marginTop: 10 }}>
      {/* Word counter badge & photo upload button bar */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 10,
          marginBottom: 10,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span
            style={{
              padding: '6px 14px',
              borderRadius: 8,
              fontSize: '0.85rem',
              fontWeight: 700,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              background: isUnder
                ? 'rgba(245, 158, 11, 0.15)'
                : isIdeal
                  ? 'rgba(16, 185, 129, 0.16)'
                  : 'rgba(239, 68, 68, 0.18)',
              color: isUnder ? '#f59e0b' : isIdeal ? '#10b981' : '#ef4444',
              border: `1px solid ${
                isUnder
                  ? 'rgba(245, 158, 11, 0.4)'
                  : isIdeal
                    ? 'rgba(16, 185, 129, 0.45)'
                    : 'rgba(239, 68, 68, 0.5)'
              }`,
              transition: 'all 0.2s ease',
            }}
          >
            <span>{isUnder ? '⚠️' : isIdeal ? '✓' : '❌'}</span>
            <span>
              {isUnder && (t('word_counter_under') ? t('word_counter_under').replace('{count}', String(words)).replace('{min}', String(targetMin)) : `Yetarli emas: ${words}/${targetMin} so'z`)}
              {isIdeal && (t('word_counter_ideal') ? t('word_counter_ideal').replace('{count}', String(words)) : `Ideal hajm: ${words} so'z ✓`)}
              {isOver && (t('word_counter_over') ? t('word_counter_over').replace('{count}', String(words)).replace('{max}', String(targetMax)) : `Hajm oshib ketdi: ${words}/${targetMax} so'z`)}
            </span>
          </span>
        </div>

        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            style={{ display: 'none' }}
            disabled={disabled}
            onChange={(e) => handlePhotoSelect(e.target.files?.[0] ?? null)}
          />
          <button
            type="button"
            className="btn sm ghost"
            disabled={disabled}
            onClick={() => fileInputRef.current?.click()}
            style={{
              fontSize: '0.82rem',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              borderColor: '#f59e0b',
              color: 'var(--warning-text)',
            }}
          >
            <span>📷</span>
            <span>{t('essay_ocr_upload_btn')}</span>
          </button>
        </div>
      </div>

      {photoPreview && (
        <div
          style={{
            marginBottom: 10,
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: 10,
            background: 'rgba(255, 255, 255, 0.04)',
            borderRadius: 10,
            border: '1px solid var(--border)',
          }}
        >
          <img
            src={photoPreview}
            alt="Handwritten essay preview"
            style={{ width: 64, height: 64, objectFit: 'cover', borderRadius: 8, border: '1px solid var(--border)' }}
          />
          <div style={{ flex: 1 }}>
            <span style={{ fontSize: '0.86rem', color: 'var(--success-text)', fontWeight: 700, display: 'block' }}>
              {t('essay_ocr_photo_attached')}
            </span>
            <button
              type="button"
              className="btn sm ghost"
              onClick={() => fileInputRef.current?.click()}
              style={{ padding: '3px 8px', fontSize: '0.75rem', marginTop: 4 }}
            >
              {t('essay_ocr_change_photo')}
            </button>
          </div>
        </div>
      )}

      <textarea
        rows={14}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
        placeholder={placeholder}
        style={{
          width: '100%',
          lineHeight: 1.7,
          fontSize: '0.96rem',
          padding: '14px 16px',
          borderRadius: 10,
          border: '1px solid var(--border)',
          background: 'var(--card)',
          color: 'var(--ink)',
        }}
      />
      <p className="muted small" style={{ marginTop: 8 }}>
        {t('exam_words')}: <strong>{words}</strong>
        {' · '}
        {t('cbt_chars')}: <strong>{value.length}</strong>
        {targetMin > 0 ? ` · ${t('exam_min')}: ${targetMin}` : ''}
        {maxWords > 0 ? ` · ${t('exam_max')}: ${maxWords}` : ''}
      </p>
    </div>
  );
}
