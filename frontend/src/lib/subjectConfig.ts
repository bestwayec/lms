/**
 * Single source of truth for the four 1PL RASH subject hubs
 * (uzbek, chemistry, biology, law). English is intentionally separate
 * (IELTS / CEFR Multilevel in EnglishCenter.tsx).
 *
 * Mirrors backend taxonomies:
 *  - topics: apps/tests/studio_service.py TOPICS_BY_SUBJECT
 *  - areas:  apps/tests/subject_center.py SUBJECT_AREAS (TOPIC_AREAS roll-up)
 */

export type RashSubject = 'uzbek' | 'chemistry' | 'biology' | 'law';

export const RASH_SUBJECTS: readonly RashSubject[] = ['uzbek', 'chemistry', 'biology', 'law'] as const;

export type SubjectToolKind = 'link' | 'modal';

export interface SubjectTool {
  key: string;
  kind: SubjectToolKind;
  /** Route for link tools. */
  to?: string;
  labelKey: string;
  fallback: string;
}

export interface RashSubjectConfig {
  key: RashSubject;
  route: string;
  profileKey: string;
  titleKey: string;
  titleFallback: string;
  subtitleKey: string;
  subtitleFallback: string;
  shortLabelKey: string;
  shortFallback: string;
  engineKey: string;
  engineFallback: string;
  /** Accent used for the hub badge/dot (CSS color). */
  accent: string;
  /** True only for Ona tili: optional 24-point AI essay block. */
  hasEssay: boolean;
  topics: readonly string[];
  areas: readonly string[];
  tools: readonly SubjectTool[];
}

const RESULTS_TOOL: SubjectTool = { key: 'results', kind: 'link', to: '/results', labelKey: 'uzc_tool_results', fallback: 'Natijalar' };

function learningTools(subject: RashSubject): SubjectTool[] {
  return [
    { key: 'revision', kind: 'link', to: `/learning?subject=${subject}`, labelKey: 'uzc_tool_revision', fallback: 'Smart takrorlash' },
    { key: 'path', kind: 'link', to: `/learning?subject=${subject}`, labelKey: 'uzc_tool_path', fallback: "O'quv yo'li" },
  ];
}

export const SUBJECT_CONFIG: Record<RashSubject, RashSubjectConfig> = {
  uzbek: {
    key: 'uzbek',
    route: '/uzbek',
    profileKey: 'ms_uzbek',
    titleKey: 'uzc_title',
    titleFallback: 'Ona tili va adabiyot markazi',
    subtitleKey: 'uzc_subtitle',
    subtitleFallback: "Milliy sertifikat va attestatsiya mashqlari, mavzuli testlar, esse va takrorlash bir joyda.",
    shortLabelKey: 'subject_uzbek',
    shortFallback: 'Ona tili',
    engineKey: 'hub_engine_uzbek',
    engineFallback: '1PL RASH: T = 50 + 10θ · A+…C darajalar · ixtiyoriy 24 ballik AI esse',
    accent: '#0ea5e9',
    hasEssay: true,
    topics: [
      'fonetika', 'leksikologiya', 'morfologiya', 'sintaksis', 'imlo', 'punktuatsiya', 'uslubiyat',
      'matn_tahlili', 'adabiyot', 'sheriy_tahlil', 'grammatika', 'yozma_nutq', 'milliy_sertifikat', 'aralash',
    ],
    areas: ['grammar', 'spelling', 'literature', 'reading', 'writing', 'mixed', 'other'],
    tools: [
      { key: 'essay', kind: 'link', to: '/essays/studio', labelKey: 'uzc_tool_essay', fallback: 'Esse studiyasi' },
      { key: 'omr', kind: 'link', to: '/tests/scan-omr', labelKey: 'uzc_tool_omr', fallback: 'OMR skaner' },
      RESULTS_TOOL,
      ...learningTools('uzbek'),
    ],
  },
  chemistry: {
    key: 'chemistry',
    route: '/chemistry',
    profileKey: 'ms_chemistry',
    titleKey: 'hub_title_chemistry',
    titleFallback: 'Kimyo markazi',
    subtitleKey: 'hub_sub_chemistry',
    subtitleFallback: "Milliy sertifikat uchun 1PL RASH mashqlari, formula va hisob-kitob savollari, davriy jadval va kalkulyator bir joyda.",
    shortLabelKey: 'subject_chemistry',
    shortFallback: 'Kimyo',
    engineKey: 'hub_engine_chemistry',
    engineFallback: '1PL RASH: T = 50 + 10θ · A+…C darajalar · formula va raqam normalizatori',
    accent: '#10b981',
    hasEssay: false,
    topics: [
      'umumiy_kimyo', 'anorganik_kimyo', 'organik_kimyo', 'stexiometriya', 'eritmalar',
      'kimyoviy_muvozanat', 'elektrokimyo', 'termokimyo', 'aralash',
    ],
    areas: ['general', 'inorganic', 'organic', 'calculation', 'physical', 'mixed', 'other'],
    tools: [
      { key: 'periodic', kind: 'modal', labelKey: 'uzc_tool_periodic', fallback: 'Davriy jadval' },
      { key: 'solubility', kind: 'modal', labelKey: 'uzc_tool_solubility', fallback: 'Eruvchanlik jadvali' },
      { key: 'calculator', kind: 'modal', labelKey: 'uzc_tool_calculator', fallback: 'Kalkulyator' },
      RESULTS_TOOL,
      ...learningTools('chemistry'),
    ],
  },
  biology: {
    key: 'biology',
    route: '/biology',
    profileKey: 'ms_biology',
    titleKey: 'hub_title_biology',
    titleFallback: 'Biologiya markazi',
    subtitleKey: 'hub_sub_biology',
    subtitleFallback: "Milliy sertifikat uchun 1PL RASH mashqlari, genetika va nisbat savollari, bo'limlar tahlili va xatolar daftari bir joyda.",
    shortLabelKey: 'subject_biology',
    shortFallback: 'Biologiya',
    engineKey: 'hub_engine_biology',
    engineFallback: '1PL RASH: T = 50 + 10θ · A+…C darajalar · genetika va nisbat normalizatori',
    accent: '#14b8a6',
    hasEssay: false,
    topics: [
      'sitologiya', 'genetika', 'botanika', 'zoologiya', 'anatomiya', 'ekologiya', 'evolyutsiya', 'biokimyo', 'aralash',
    ],
    areas: ['cell', 'genetics', 'botany', 'zoology', 'human', 'ecology', 'evolution', 'mixed', 'other'],
    tools: [RESULTS_TOOL, ...learningTools('biology')],
  },
  law: {
    key: 'law',
    route: '/law',
    profileKey: 'ms_law',
    titleKey: 'hub_title_law',
    titleFallback: 'Huquqshunoslik markazi',
    subtitleKey: 'hub_sub_law',
    subtitleFallback: "Huquqshunoslik bo'yicha kazus va situatsion 1PL RASH mashqlari, bo'limlar tahlili va xatolar daftari bir joyda.",
    shortLabelKey: 'subject_law',
    shortFallback: 'Huquq',
    engineKey: 'hub_engine_law',
    engineFallback: '1PL RASH: T = 50 + 10θ · A+…C darajalar · kazus va situatsion normalizator',
    accent: '#8b5cf6',
    hasEssay: false,
    topics: [
      'konstitutsiyaviy_huquq', 'fuqarolik_huquqi', 'jinoyat_huquqi', 'mehnat_huquqi', 'mamuriy_huquq',
      'oila_huquqi', 'davlat_nazariyasi', 'xalqaro_huquq', 'aralash',
    ],
    areas: ['public', 'civil', 'criminal', 'theory', 'mixed', 'other'],
    tools: [RESULTS_TOOL, ...learningTools('law')],
  },
};

export function isRashSubject(value: string | null | undefined): value is RashSubject {
  return value === 'uzbek' || value === 'chemistry' || value === 'biology' || value === 'law';
}

export function getSubjectConfig(subject?: string | null): RashSubjectConfig {
  return isRashSubject(subject) ? SUBJECT_CONFIG[subject] : SUBJECT_CONFIG.uzbek;
}

/** Maps legacy area buckets so older rows (e.g. "other") always have a label key. */
export function areaLabelKey(area: string): string {
  return `uzc_area_${area}`;
}
