/**
 * frontend/src/lib/featureFlags.ts
 *
 * Feature flags — Minimal Startup UI & Enterprise Clutter Gate.
 *
 * Non-essential / legacy / enterprise pages (Arena, OMR, Learning Path,
 * Subject Centers, Group Ranking, Enterprise Org/Branches/Resources/Tuition,
 * Smart Authoring 3.0, duplicate KPI grids, etc.) are OFF by default.
 *
 * Flags can be overridden via localStorage key `grandec_feature_flags`
 * (JSON object) for local testing or tests.
 */

const STORAGE_KEY = 'grandec_feature_flags';

const DEFAULTS: Record<string, boolean> = {
  // Unfinished / legacy / clutter — hidden by default
  arena: false,                    // 1v1 Arena duel
  omr: false,                      // Student-visible OMR Titul Scanner
  learningPath: false,             // Learning Path
  subjectCenters: false,           // Subject Hub / Fan markazlari
  groupRanking: false,             // Student Guruhim va Reyting
  games: false,                    // Mini-games
  enterpriseOrg: false,            // O'quv markazlari, Filiallar, Resurslar markazi, Kurs to'lovlari
  smartAuthoring3: false,          // Smart Authoring 3.0 (legacy)
  duplicateKpiGrids: false,        // Duplicate KPI grid cards
  repeatedConverterBanners: false, // Repeated AI Converter / Jonli Tablo banners
  blankChart: false,               // Blank axisless chart

  // Stable core pillars — always ON
  dashboard: true,
  tests: true,
  essays: true,
  results: true,
  profile: true,
  teacher: true,
  teacherGroups: true,
  teacherTests: true,
  teacherEssays: true,
  panel: true,
  panelExams: true,
  panelEssays: true,
  panelUsers: true,
  panelSettings: true,
};

function readFlags(): Record<string, boolean> {
  const flags = { ...DEFAULTS };
  try {
    if (typeof localStorage !== 'undefined') {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object') {
          Object.assign(flags, parsed);
        }
      }
    }
  } catch {
    // Ignore malformed or unavailable storage — use defaults
  }
  return flags;
}

let flags: Record<string, boolean> | null = null;

/** Get all feature flags (memoized). */
export function getFeatureFlags(): Record<string, boolean> {
  if (!flags) {
    flags = readFlags();
  }
  return flags;
}

/** Check if a single feature flag is enabled. */
export function isFeatureEnabled(key: string): boolean {
  return !!getFeatureFlags()[key];
}

/** Reset flags (mainly for tests). */
export function resetFeatureFlags(): void {
  flags = null;
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // ignore
  }
}

/** Set a single flag (mainly for tests / local dev). */
export function setFeatureFlag(key: string, enabled: boolean): void {
  getFeatureFlags()[key] = enabled;
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(getFeatureFlags()));
    }
  } catch {
    // ignore
  }
}
