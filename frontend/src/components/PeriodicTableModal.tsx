import { useState, useRef } from 'react';
import { X, ZoomIn, ZoomOut, RotateCcw, Search } from 'lucide-react';
import { useLang } from '../i18n/LangContext';
import { PERIODIC_ELEMENTS, type ElementCategory, type ElementInfo } from '../data/periodicElements';

interface PeriodicTableModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const CATEGORY_COLORS: Record<ElementCategory, { bg: string; border: string; text: string }> = {
  alkali: { bg: 'rgba(239, 68, 68, 0.2)', border: '#ef4444', text: '#fca5a5' },
  alkaline: { bg: 'rgba(249, 115, 22, 0.2)', border: '#f97316', text: '#fdba74' },
  transition: { bg: 'rgba(234, 179, 8, 0.2)', border: '#eab308', text: '#fde047' },
  'post-trans': { bg: 'rgba(34, 197, 94, 0.2)', border: '#22c55e', text: '#86efac' },
  metalloid: { bg: 'rgba(20, 184, 166, 0.2)', border: '#14b8a6', text: '#5eead4' },
  nonmetal: { bg: 'rgba(59, 130, 246, 0.2)', border: '#3b82f6', text: '#93c5fd' },
  halogen: { bg: 'rgba(168, 85, 247, 0.2)', border: '#a885f7', text: '#d8b4fe' },
  noble: { bg: 'rgba(236, 72, 153, 0.2)', border: '#ec4899', text: '#f472b6' },
  lanthanide: { bg: 'rgba(147, 51, 234, 0.2)', border: '#9333ea', text: '#c084fc' },
  actinide: { bg: 'rgba(219, 39, 119, 0.2)', border: '#db2777', text: '#f472b6' },
};

const CAT_LABEL_KEYS: Record<ElementCategory, [string, string]> = {
  alkali: ['chem_cat_alkali', 'Ishqoriy metall'],
  alkaline: ['chem_cat_alkaline', 'Ishqoriy-yer metall'],
  transition: ['chem_cat_transition', "O'tish metalli"],
  'post-trans': ['chem_cat_post_trans', "O'tishdan keyingi metall"],
  metalloid: ['chem_cat_metalloid', 'Yarim metall (Metalloid)'],
  nonmetal: ['chem_cat_nonmetal', 'Metallmas'],
  halogen: ['chem_cat_halogen', 'Galogen'],
  noble: ['chem_cat_noble', 'Inert (Asil) gaz'],
  lanthanide: ['chem_cat_lanthanide', 'Lantanoid'],
  actinide: ['chem_cat_actinide', 'Aktinoid'],
};

const ANIONS = ['OH⁻', 'NO₃⁻', 'Cl⁻', 'Br⁻', 'I⁻', 'S²⁻', 'SO₃²⁻', 'SO₄²⁻', 'CO₃²⁻', 'SiO₃²⁻', 'PO₄³⁻'];
const CATIONS = ['H⁺', 'Li⁺', 'Na⁺', 'K⁺', 'NH₄⁺', 'Ba²⁺', 'Ca²⁺', 'Mg²⁺', 'Al³⁺', 'Zn²⁺', 'Fe²⁺', 'Fe³⁺', 'Cu²⁺', 'Ag⁺', 'Pb²⁺'];

// Solubility codes: E (soluble), O (slightly soluble), M (insoluble/precipitate), - (hydrolyzes/decomposes/does not exist)
const SOLUBILITY_DATA: Record<string, Record<string, string>> = {
  'H⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'E', 'SO₄²⁻': 'E', 'CO₃²⁻': 'E', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'E' },
  'Li⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'E', 'SO₄²⁻': 'E', 'CO₃²⁻': 'O', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Na⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'E', 'SO₄²⁻': 'E', 'CO₃²⁻': 'E', 'SiO₃²⁻': 'E', 'PO₄³⁻': 'E' },
  'K⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'E', 'SO₄²⁻': 'E', 'CO₃²⁻': 'E', 'SiO₃²⁻': 'E', 'PO₄³⁻': 'E' },
  'NH₄⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'E', 'SO₄²⁻': 'E', 'CO₃²⁻': 'E', 'SiO₃²⁻': '-', 'PO₄³⁻': 'E' },
  'Ba²⁺': { 'OH⁻': 'E', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'E', 'SO₃²⁻': 'M', 'SO₄²⁻': 'M', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Ca²⁺': { 'OH⁻': 'O', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': '-', 'SO₃²⁻': 'M', 'SO₄²⁻': 'O', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Mg²⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': '-', 'SO₃²⁻': 'O', 'SO₄²⁻': 'E', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Al³⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': '-', 'SO₃²⁻': '-', 'SO₄²⁻': 'E', 'CO₃²⁻': '-', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Zn²⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'M', 'SO₃²⁻': 'M', 'SO₄²⁻': 'E', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Fe²⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': 'E', 'S²⁻': 'M', 'SO₃²⁻': 'M', 'SO₄²⁻': 'E', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Fe³⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': '-', 'S²⁻': '-', 'SO₃²⁻': '-', 'SO₄²⁻': 'E', 'CO₃²⁻': '-', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Cu²⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'E', 'Br⁻': 'E', 'I⁻': '-', 'S²⁻': 'M', 'SO₃²⁻': '-', 'SO₄²⁻': 'E', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Ag⁺': { 'OH⁻': '-', 'NO₃⁻': 'E', 'Cl⁻': 'M', 'Br⁻': 'M', 'I⁻': 'M', 'S²⁻': 'M', 'SO₃²⁻': 'M', 'SO₄²⁻': 'O', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
  'Pb²⁺': { 'OH⁻': 'M', 'NO₃⁻': 'E', 'Cl⁻': 'O', 'Br⁻': 'O', 'I⁻': 'M', 'S²⁻': 'M', 'SO₃²⁻': 'M', 'SO₄²⁻': 'M', 'CO₃²⁻': 'M', 'SiO₃²⁻': 'M', 'PO₄³⁻': 'M' },
};

function localizedElementName(el: ElementInfo, lang: string): string {
  if (lang === 'ru') return el.nameRu;
  if (lang === 'en') return el.nameEn;
  return el.name;
}

export default function PeriodicTableModal({ isOpen, onClose }: PeriodicTableModalProps) {
  const { t, lang } = useLang();
  const [tab, setTab] = useState<'periodic' | 'solubility'>('periodic');
  const [zoom, setZoom] = useState(1);
  const [query, setQuery] = useState('');
  const [ionQuery, setIonQuery] = useState('');
  const [selectedEl, setSelectedEl] = useState<ElementInfo | null>(null);

  const initialPinchDistRef = useRef<number | null>(null);
  const initialZoomRef = useRef<number>(1);

  if (!isOpen) return null;

  const handleTouchStart = (e: React.TouchEvent) => {
    if (e.touches.length === 2) {
      initialPinchDistRef.current = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY,
      );
      initialZoomRef.current = zoom;
    }
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (e.touches.length === 2 && initialPinchDistRef.current !== null) {
      const dist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY,
      );
      setZoom(Math.min(2.0, Math.max(0.6, initialZoomRef.current * (dist / initialPinchDistRef.current))));
    }
  };

  const q = query.trim().toLowerCase();
  const filteredElements = q
    ? PERIODIC_ELEMENTS.filter(
        (el) =>
          el.sym.toLowerCase().includes(q) ||
          el.name.toLowerCase().includes(q) ||
          el.nameRu.toLowerCase().includes(q) ||
          el.nameEn.toLowerCase().includes(q) ||
          String(el.num) === q ||
          String(el.num).includes(q),
      )
    : PERIODIC_ELEMENTS;

  const iq = ionQuery.trim().toUpperCase();

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t('chem_modal_title', "Kimyo ma'lumotnomasi")}
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0, 0, 0, 0.82)',
        backdropFilter: 'blur(8px)',
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '8px 10px',
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: 'var(--bg-surface, #0f172a)',
          color: 'var(--text-primary, #f8fafc)',
          borderRadius: 16,
          width: '100%',
          maxWidth: 1120,
          maxHeight: '94dvh',
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '0 24px 60px rgba(0,0,0,0.65)',
          border: '1px solid var(--border-strong, rgba(245, 158, 11, 0.35))',
          overflow: 'hidden',
        }}
        onClick={(e) => e.stopPropagation()}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={() => { initialPinchDistRef.current = null; }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderBottom: '1px solid var(--border-subtle, rgba(255,255,255,0.1))',
            flexWrap: 'wrap',
            gap: 10,
            background: 'var(--bg-elevated, #0f172a)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 20 }} aria-hidden="true">🧪</span>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800 }}>
                {t('chem_modal_title', "Kimyo ma'lumotnomasi")}
              </h3>
              <p className="muted" style={{ margin: 0, fontSize: 11.5 }}>
                {t('chem_modal_sub', '118 ta element davriy jadvali va eruvchanlik jadvali')}
              </p>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 4, background: 'var(--bg-surface)', padding: 3, borderRadius: 10, border: '1px solid var(--border-subtle)' }}>
            <button
              type="button"
              onClick={() => setTab('periodic')}
              style={{
                padding: '6px 12px',
                borderRadius: 7,
                border: 'none',
                fontSize: 12.5,
                fontWeight: 700,
                cursor: 'pointer',
                background: tab === 'periodic' ? 'var(--brand-primary, #f59e0b)' : 'transparent',
                color: tab === 'periodic' ? '#fff' : 'inherit',
              }}
            >
              {t('chem_tab_periodic', 'Davriy jadval (118)')}
            </button>
            <button
              type="button"
              onClick={() => setTab('solubility')}
              style={{
                padding: '6px 12px',
                borderRadius: 7,
                border: 'none',
                fontSize: 12.5,
                fontWeight: 700,
                cursor: 'pointer',
                background: tab === 'solubility' ? 'var(--brand-primary, #f59e0b)' : 'transparent',
                color: tab === 'solubility' ? '#fff' : 'inherit',
              }}
            >
              {t('chem_tab_solubility', 'Eruvchanlik jadvali')}
            </button>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 2, background: 'var(--bg-surface)', border: '1px solid var(--border-subtle)', borderRadius: 8, padding: 2 }}>
              <button type="button" onClick={() => setZoom((z) => Math.max(0.6, z - 0.15))} aria-label={t('chem_zoom_out', 'Kichraytirish')} className="g-icon-btn" style={{ width: 28, height: 28 }}>
                <ZoomOut size={14} />
              </button>
              <span className="tabular-nums" style={{ fontSize: 11, minWidth: 34, textAlign: 'center', fontWeight: 700 }}>{Math.round(zoom * 100)}%</span>
              <button type="button" onClick={() => setZoom((z) => Math.min(2.0, z + 0.15))} aria-label={t('chem_zoom_in', 'Kattalashtirish')} className="g-icon-btn" style={{ width: 28, height: 28 }}>
                <ZoomIn size={14} />
              </button>
              <button type="button" onClick={() => setZoom(1)} aria-label={t('chem_zoom_reset', 'Asliga qaytarish')} className="g-icon-btn" style={{ width: 28, height: 28 }}>
                <RotateCcw size={13} />
              </button>
            </div>

            <button type="button" onClick={onClose} aria-label={t('close', 'Yopish')} className="g-icon-btn">
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflow: 'auto', padding: 14, WebkitOverflowScrolling: 'touch' }}>
          {tab === 'periodic' ? (
            <div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
                <div style={{ position: 'relative', flex: '1 1 220px', maxWidth: 320 }}>
                  <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', opacity: 0.55 }} aria-hidden="true" />
                  <input
                    type="text"
                    placeholder={t('chem_search_placeholder', 'Element izlash (Fe, Temir, 26)...')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    style={{
                      width: '100%',
                      padding: '8px 10px 8px 32px',
                      borderRadius: 10,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-elevated)',
                      color: 'inherit',
                      fontSize: 13,
                    }}
                  />
                </div>
                <span className="muted tabular-nums" style={{ fontSize: 12 }}>
                  {filteredElements.length} / {PERIODIC_ELEMENTS.length}
                </span>
              </div>

              <div
                style={{
                  transform: `scale(${zoom})`,
                  transformOrigin: 'top left',
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fill, minmax(84px, 1fr))',
                  gap: 6,
                  paddingBottom: selectedEl ? 150 : 24,
                }}
              >
                {filteredElements.map((el) => {
                  const colors = CATEGORY_COLORS[el.cat];
                  const isSel = selectedEl?.num === el.num;
                  const elName = localizedElementName(el, lang);
                  return (
                    <button
                      type="button"
                      key={el.num}
                      onClick={() => setSelectedEl(el)}
                      style={{
                        padding: '6px 7px',
                        borderRadius: 10,
                        background: isSel ? 'rgba(245,158,11,0.28)' : colors.bg,
                        border: `1.5px solid ${isSel ? '#f59e0b' : colors.border}`,
                        cursor: 'pointer',
                        display: 'flex',
                        flexDirection: 'column',
                        justifyContent: 'space-between',
                        minHeight: 74,
                        color: 'inherit',
                        textAlign: 'center',
                      }}
                    >
                      <div className="tabular-nums" style={{ display: 'flex', justifyContent: 'space-between', width: '100%', fontSize: 9.5, opacity: 0.85, fontWeight: 700 }}>
                        <span>{el.num}</span>
                        <span>P{el.period}·G{el.group}</span>
                      </div>
                      <div style={{ fontSize: 19, fontWeight: 900, color: colors.text, lineHeight: 1.1 }}>{el.sym}</div>
                      <div style={{ fontSize: 10, fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', width: '100%' }}>
                        {elName}
                      </div>
                      <div className="tabular-nums" style={{ fontSize: 9.5, opacity: 0.78, fontWeight: 600 }}>{el.mass}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div style={{ transform: `scale(${zoom})`, transformOrigin: 'top left', paddingBottom: 24 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
                <div style={{ position: 'relative', flex: '1 1 200px', maxWidth: 280 }}>
                  <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', opacity: 0.55 }} aria-hidden="true" />
                  <input
                    type="text"
                    placeholder={t('chem_ion_placeholder', 'Ionni izlash (Ca, SO4, Cl)...')}
                    value={ionQuery}
                    onChange={(e) => setIonQuery(e.target.value)}
                    style={{
                      width: '100%',
                      padding: '8px 10px 8px 32px',
                      borderRadius: 10,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-elevated)',
                      color: 'inherit',
                      fontSize: 13,
                    }}
                  />
                </div>
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: 12 }}>
                  <span><strong style={{ color: '#22c55e' }}>E</strong> — {t('chem_sol_e', 'Eruvchan')}</span>
                  <span><strong style={{ color: '#f59e0b' }}>O</strong> — {t('chem_sol_o', 'Oz eruvchan')}</span>
                  <span><strong style={{ color: '#ef4444' }}>M</strong> — {t('chem_sol_m', "Cho'kma (erimas)")}</span>
                  <span><strong style={{ color: '#94a3b8' }}>-</strong> — {t('chem_sol_dash', 'Parchalanadi / mavjud emas')}</span>
                </div>
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table className="tabular-nums" style={{ borderCollapse: 'collapse', width: '100%', fontSize: 12, textAlign: 'center' }}>
                  <thead>
                    <tr>
                      <th style={{ padding: '8px 10px', border: '1px solid var(--border-subtle)', background: 'var(--bg-elevated)', fontWeight: 800 }}>
                        {t('chem_cation_anion', 'Kation \\ Anion')}
                      </th>
                      {ANIONS.map((an) => (
                        <th key={an} style={{ padding: '8px 6px', border: '1px solid var(--border-subtle)', background: iq && an.toUpperCase().includes(iq) ? 'rgba(16,185,129,0.28)' : 'var(--bg-elevated)', fontWeight: 700 }}>
                          {an}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {CATIONS.map((cat) => (
                      <tr key={cat}>
                        <td style={{ padding: '6px 10px', border: '1px solid var(--border-subtle)', fontWeight: 800, background: iq && cat.toUpperCase().includes(iq) ? 'rgba(16,185,129,0.28)' : 'var(--bg-elevated)', position: 'sticky', left: 0 }}>
                          {cat}
                        </td>
                        {ANIONS.map((an) => {
                          const val = SOLUBILITY_DATA[cat]?.[an] || '-';
                          const hit = iq && (cat.toUpperCase().includes(iq) || an.toUpperCase().includes(iq));
                          let cellBg = 'rgba(148, 163, 184, 0.12)';
                          let cellColor = '#94a3b8';
                          let label = t('chem_sol_dash', 'Parchalanadi / mavjud emas');
                          if (val === 'E') { cellBg = 'rgba(34, 197, 94, 0.18)'; cellColor = '#22c55e'; label = t('chem_sol_e', 'Eruvchan'); }
                          else if (val === 'O') { cellBg = 'rgba(245, 158, 11, 0.22)'; cellColor = '#f59e0b'; label = t('chem_sol_o', 'Oz eruvchan'); }
                          else if (val === 'M') { cellBg = 'rgba(239, 68, 68, 0.22)'; cellColor = '#ef4444'; label = t('chem_sol_m', "Cho'kma (erimas)"); }
                          return (
                            <td
                              key={an}
                              title={`${cat} + ${an} → ${label}`}
                              style={{
                                padding: '6px 5px',
                                border: '1px solid var(--border-subtle)',
                                background: hit ? 'rgba(16, 185, 129, 0.35)' : cellBg,
                                color: cellColor,
                                fontWeight: 800,
                              }}
                            >
                              {val}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        {/* Selected Element Detail Drawer */}
        {selectedEl && (
          <div
            style={{
              background: 'var(--bg-elevated, #0f172a)',
              borderTop: `2px solid ${CATEGORY_COLORS[selectedEl.cat].border}`,
              padding: '12px 16px',
              display: 'grid',
              gap: 10,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <div
                  style={{
                    width: 44,
                    height: 44,
                    borderRadius: 10,
                    background: CATEGORY_COLORS[selectedEl.cat].bg,
                    border: `1.5px solid ${CATEGORY_COLORS[selectedEl.cat].border}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontWeight: 900,
                    fontSize: 20,
                    color: CATEGORY_COLORS[selectedEl.cat].text,
                  }}
                >
                  {selectedEl.sym}
                </div>
                <div>
                  <h4 style={{ margin: 0, fontSize: 15.5, fontWeight: 800 }}>
                    {localizedElementName(selectedEl, lang)}{' '}
                    <span className="muted tabular-nums" style={{ fontSize: 12 }}>#{selectedEl.num}</span>
                  </h4>
                  <span style={{ fontSize: 12, fontWeight: 700, color: CATEGORY_COLORS[selectedEl.cat].text }}>
                    {t(CAT_LABEL_KEYS[selectedEl.cat][0], CAT_LABEL_KEYS[selectedEl.cat][1])}
                  </span>
                </div>
              </div>
              <button type="button" className="btn secondary sm" onClick={() => setSelectedEl(null)}>
                {t('close', 'Yopish')}
              </button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8 }}>
              <div className="st-card" style={{ padding: '6px 10px' }}>
                <span className="muted" style={{ fontSize: 10.5, display: 'block' }}>{t('chem_atomic_mass', 'Atom massasi (Ar)')}</span>
                <strong className="tabular-nums" style={{ fontSize: 14 }}>{selectedEl.mass}</strong>
              </div>
              <div className="st-card" style={{ padding: '6px 10px' }}>
                <span className="muted" style={{ fontSize: 10.5, display: 'block' }}>{t('chem_valency', 'Valentligi')}</span>
                <strong style={{ fontSize: 14 }}>{selectedEl.valency}</strong>
              </div>
              <div className="st-card" style={{ padding: '6px 10px' }}>
                <span className="muted" style={{ fontSize: 10.5, display: 'block' }}>{t('chem_oxidation', 'Oksidlanish darajalari')}</span>
                <strong className="tabular-nums" style={{ fontSize: 13 }}>{selectedEl.oxidation}</strong>
              </div>
              <div className="st-card" style={{ padding: '6px 10px' }}>
                <span className="muted" style={{ fontSize: 10.5, display: 'block' }}>{t('chem_period_group', 'Davr / Guruh')}</span>
                <strong className="tabular-nums" style={{ fontSize: 14 }}>{selectedEl.period} / {selectedEl.group}</strong>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
