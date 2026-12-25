/**
 * Lightweight QueryClient & Query Key Factory for GRANDEC Test Ecosystem 2.0.
 *
 * Implements the standard `queryClient.clear()` contract so switching the
 * active subject wipes every cached query immediately with zero stale leakage.
 */

type Listener = () => void;

export type QueryKey = readonly unknown[];

export function serializeQueryKey(key: QueryKey): string {
  return JSON.stringify(key);
}

export const ecosystemKeys = {
  all: ['ecosystem'] as const,
  activeSubject: () => ['ecosystem', 'active-subject'] as const,
  resultsSummary: (subjectCode: string) => ['ecosystem', subjectCode, 'results-summary'] as const,
  resultsHistory: (subjectFilter = 'all') => ['ecosystem', 'results-history', subjectFilter] as const,
  resultDetail: (id: number) => ['ecosystem', 'result-detail', id] as const,
  panelSubjectProfiles: () => ['ecosystem', 'panel-subject-profiles'] as const,
};

export class EcosystemQueryClient {
  private cache = new Map<string, { data: unknown; updatedAt: number }>();
  private listeners = new Set<Listener>();
  private version = 0;

  getQueryData<T>(key: QueryKey): T | undefined {
    const entry = this.cache.get(serializeQueryKey(key));
    return entry ? (entry.data as T) : undefined;
  }

  setQueryData<T>(key: QueryKey, data: T): void {
    this.cache.set(serializeQueryKey(key), { data, updatedAt: Date.now() });
    this.version += 1;
    this.emit();
  }

  invalidateQueries(prefix?: QueryKey): void {
    if (!prefix || prefix.length === 0) {
      this.clear();
      return;
    }
    const targetPrefix = serializeQueryKey(prefix).slice(0, -1); // drop trailing ]
    for (const k of Array.from(this.cache.keys())) {
      if (k.startsWith(targetPrefix)) {
        this.cache.delete(k);
      }
    }
    this.version += 1;
    this.emit();
  }

  /** Complete cache wipe — called on every active-subject switch. */
  clear(): void {
    this.cache.clear();
    this.version += 1;
    this.emit();
  }

  get size(): number {
    return this.cache.size;
  }

  getVersion(): number {
    return this.version;
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(): void {
    for (const listener of this.listeners) {
      listener();
    }
  }
}

export const queryClient = new EcosystemQueryClient();
