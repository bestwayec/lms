import { useMemo, useState } from 'react';
import { FlaskConical, Search, X } from 'lucide-react';
import { PERIODIC_ELEMENTS, type ElementInfo } from '../../data/periodicElements';
import { useLang } from '../../i18n/LangContext';

interface ChemistryReferenceModalProps {
  open: boolean;
  onClose: () => void;
}

const CATIONS = ['H⁺', 'Li⁺', 'Na⁺', 'K⁺', 'NH₄⁺', 'Mg²⁺', 'Ca²⁺', 'Ba²⁺', 'Zn²⁺', 'Fe²⁺', 'Fe³⁺', 'Cu²⁺', 'Ag⁺', 'Al³⁺'];
const ANIONS = ['OH⁻', 'Cl⁻', 'Br⁻', 'I⁻', 'NO₃⁻', 'SO₄²⁻', 'CO₃²⁻', 'PO₄³⁻', 'S²⁻'];

// Standard school solubility codes: E = soluble, O = slightly, M = insoluble, - = hydrolyzes/none
const SOLUBILITY_MATRIX: Record<string, string[]> = {
  'H⁺': ['E', 'E', 'E', 'E', 'E', 'E', 'E', 'E', 'E'],
  'Li⁺': ['E', 'E', 'E', 'E', 'E', 'E', 'O', 'M', '-'],
  'Na⁺': ['E', 'E', 'E', 'E', 'E', 'E', 'E', 'E', 'E'],
  'K⁺': ['E', 'E', 'E', 'E', 'E', 'E', 'E', 'E', 'E'],
  'NH₄⁺': ['E', 'E', 'E', 'E', 'E', 'E', 'E', 'E', 'E'],
  'Mg²⁺': ['M', 'E', 'E', 'E', 'E', 'E', 'M', 'M', '-'],
  'Ca²⁺': ['O', 'E', 'E', 'E', 'E', 'O', 'M', 'M', '-'],
  'Ba²⁺': ['E', 'E', 'E', 'E', 'E', 'M', 'M', 'M', '-'],
  'Zn²⁺': ['M', 'E', 'E', 'E', 'E', 'E', 'M', 'M', 'M'],
  'Fe²⁺': ['M', 'E', 'E', 'E', 'E', 'E', 'M', 'M', 'M'],
  'Fe³⁺': ['M', 'E', 'E', '-', 'E', 'E', '-', 'M', '-'],
  'Cu²⁺': ['M', 'E', 'E', '-', 'E', 'E', '-', 'M', 'M'],
  'Ag⁺': ['-', 'M', 'M', 'M', 'E', 'O', 'M', 'M', 'M'],
  'Al³⁺': ['M', 'E', 'E', 'E', 'E', 'E', '-', 'M', '-'],
};

const CODE_CLASS: Record<string, string> = {
  E: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
  O: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  M: 'bg-rose-500/15 text-rose-700 dark:text-rose-300',
  '-': 'bg-slate-200/70 dark:bg-slate-800 text-slate-500',
};

const CAT_CLASS: Record<string, string> = {
  alkali: 'border-rose-400/50 bg-rose-500/10',
  alkaline: 'border-orange-400/50 bg-orange-500/10',
  transition: 'border-sky-400/40 bg-sky-500/8',
  'post-trans': 'border-teal-400/40 bg-teal-500/8',
  metalloid: 'border-amber-400/50 bg-amber-500/10',
  nonmetal: 'border-emerald-400/50 bg-emerald-500/10',
  halogen: 'border-indigo-400/50 bg-indigo-500/10',
  noble: 'border-purple-400/50 bg-purple-500/10',
  lanthanide: 'border-pink-400/40 bg-pink-500/8',
  actinide: 'border-fuchsia-400/40 bg-fuchsia-500/8',
};

function localizedElName(el: ElementInfo, lang: string): string {
  if (lang === 'ru') return el.nameRu;
  if (lang === 'en') return el.nameEn;
  return el.name;
}

export default function ChemistryReferenceModal({ open, onClose }: ChemistryReferenceModalProps) {
  const { t, lang } = useLang();
  const [tab, setTab] = useState<'periodic' | 'solubility'>('periodic');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<ElementInfo | null>(PERIODIC_ELEMENTS[0] ?? null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return PERIODIC_ELEMENTS;
    return PERIODIC_ELEMENTS.filter(
      (el) =>
        String(el.num) === q ||
        el.sym.toLowerCase().includes(q) ||
        el.name.toLowerCase().includes(q) ||
        el.nameRu.toLowerCase().includes(q) ||
        el.nameEn.toLowerCase().includes(q),
    );
  }, [query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-xs p-3"
      role="dialog"
      aria-modal="true"
      aria-label={t('eco_chem_modal_title', 'Davriy va eruvchanlik jadvali')}
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl max-h-[90vh] flex flex-col rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <FlaskConical size={18} className="text-sky-500" />
            <h2 className="text-sm sm:text-base font-extrabold text-slate-900 dark:text-slate-100 m-0">
              {t('eco_chem_modal_title', 'Davriy va eruvchanlik jadvali')}
            </h2>
          </div>

          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 p-0.5 text-xs font-bold">
              <button
                type="button"
                onClick={() => setTab('periodic')}
                className={`px-3 py-1 rounded-lg cursor-pointer ${
                  tab === 'periodic' ? 'bg-sky-600 text-white' : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {t('eco_chem_tab_periodic', 'Davriy jadval (118)')}
              </button>
              <button
                type="button"
                onClick={() => setTab('solubility')}
                className={`px-3 py-1 rounded-lg cursor-pointer ${
                  tab === 'solubility' ? 'bg-sky-600 text-white' : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {t('eco_chem_tab_solubility', 'Eruvchanlik jadvali')}
              </button>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label={t('close', 'Yopish')}
              className="w-8 h-8 rounded-lg border border-slate-200 dark:border-slate-700 inline-flex items-center justify-center cursor-pointer"
            >
              <X size={16} />
            </button>
          </div>
        </header>

        <div className="p-4 overflow-y-auto space-y-3">
          {tab === 'periodic' ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="relative flex-1 min-w-[200px]">
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    type="search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder={t('eco_chem_search', 'Element nomi, belgisi yoki raqami...')}
                    className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-transparent pl-8 pr-3 py-1.5 text-xs"
                  />
                </label>
                {selected && (
                  <div className="text-xs rounded-xl border border-slate-200 dark:border-slate-800 px-3 py-1.5 tabular-nums">
                    <strong>
                      {selected.num}. {selected.sym} — {localizedElName(selected, lang)}
                    </strong>{' '}
                    · Ar = {selected.mass} · G{selected.group}/P{selected.period}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-9 lg:grid-cols-10 gap-1.5 tabular-nums">
                {filtered.map((el) => (
                  <button
                    key={el.num}
                    type="button"
                    onClick={() => setSelected(el)}
                    className={`rounded-lg border p-1.5 text-left cursor-pointer transition-transform hover:scale-[1.03] ${
                      CAT_CLASS[el.cat] || 'border-slate-200 dark:border-slate-700'
                    } ${selected?.num === el.num ? 'ring-2 ring-sky-500' : ''}`}
                  >
                    <div className="text-[9px] font-bold opacity-70">{el.num}</div>
                    <div className="text-sm font-black leading-tight">{el.sym}</div>
                    <div className="text-[9px] truncate opacity-80">{el.mass}</div>
                  </button>
                ))}
              </div>
            </>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2 text-[11px] font-bold">
                <span className={`px-2 py-0.5 rounded-md ${CODE_CLASS.E}`}>E — {t('eco_sol_e', 'Eruvchan')}</span>
                <span className={`px-2 py-0.5 rounded-md ${CODE_CLASS.O}`}>O — {t('eco_sol_o', 'Oz eruvchan')}</span>
                <span className={`px-2 py-0.5 rounded-md ${CODE_CLASS.M}`}>M — {t('eco_sol_m', 'Erimaydigan')}</span>
                <span className={`px-2 py-0.5 rounded-md ${CODE_CLASS['-']}`}>- — {t('eco_sol_d', 'Gidroliz / mavjud emas')}</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-xs text-center tabular-nums">
                  <thead>
                    <tr>
                      <th className="p-1.5 border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900">
                        {t('chem_ion_header', 'Ion')}
                      </th>
                      {ANIONS.map((an) => (
                        <th key={an} className="p-1.5 border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 font-bold">
                          {an}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {CATIONS.map((cat) => (
                      <tr key={cat}>
                        <th className="p-1.5 border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 font-bold">
                          {cat}
                        </th>
                        {(SOLUBILITY_MATRIX[cat] || []).map((code, idx) => (
                          <td key={`${cat}-${idx}`} className={`p-1.5 border border-slate-200 dark:border-slate-800 font-extrabold ${CODE_CLASS[code] || ''}`}>
                            {code}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
