/**
 * apps/frontend/src/lib/featureFlags.ts
 *
 * Feature flags for Phase 4 — Minimal Startup UI.
 *
 * Unfinished / legacy pages (Arena, OMR, Learning Path, Smart Authoring 3.0,
 * duplicate KPI grids, etc.) are hidden behind these flags. Default: OFF.
 *
 * Flags can be overridden via localStorage key `grandec_feature_flags`
 * (JSON object) for local testing, or via the `GRANDec_FEATURE_FLAGS` env
 * variable at build time.
 */

const STORAGE_KEY = 'grandec_feature_flags';

const DEFAULTS: Record<string, boolean> = {
  // Unfinished / legacy — hidden by default
  arena: false,            // 1v1 Arena duel
  omr: false,              // OMR Titul Scanner
  learningPath: false,     // Learning Path
  smartAuthoring3: false,  // Smart Authoring 3.0 (legacy)
  duplicateKpiGrids: false,// Duplicate KPI grid cards
  repeatedConverterBanners:false, // Repeated AI Converter / Jonli Tablo banners
  blankChart: false,       // Blank axisless chart

  // Stable pages — always ON
  dashboard: true,
  tests: true,
  essays: true,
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
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        Object.assign(flags, parsed);
      }
    }
  } catch {
    // Ignore malformed storage — use defaults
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
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

/** Set a single flag (mainly for tests / local dev). */
export function setFeatureFlag(key: string, enabled: boolean): void {
  getFeatureFlags()[key] = enabled;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(getFeatureFlags()));
  } catch {
    // ignore
  }
}
