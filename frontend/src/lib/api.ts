/**
 * LMS API client — JWT (access 60m / refresh 7d with rotation).
 * Matches config/settings/base.py SIMPLE_JWT + apps/accounts/urls.py.
 *
 * Tokens live in sessionStorage (cleared on tab close). All calls go
 * same-origin (Vite proxy in dev, nginx in prod) so no CORS is needed.
 */

import { translate, type AppLang } from '../i18n/LangContext';
import type { HomeworkAssignmentItem } from './school';
import {
  isApiPath,
  isJsonContentType,
  makeRequestId,
  makeTranslatedApiError,
  parseErrorBody,
  parseJsonSuccess,
  redirectedToLogin,
  toApiError,
  type ApiError,
} from './httpClient';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

const ACCESS_KEY = 'lms_access';
const REFRESH_KEY = 'lms_refresh';

export class AuthExpiredError extends Error {
  constructor() {
    super('Session expired — please log in again.');
  }
}

export function getTokens(): { access: string | null; refresh: string | null } {
  return {
    access: sessionStorage.getItem(ACCESS_KEY),
    refresh: sessionStorage.getItem(REFRESH_KEY),
  };
}

export function setTokens(access: string, refresh: string): void {
  sessionStorage.setItem(ACCESS_KEY, access);
  sessionStorage.setItem(REFRESH_KEY, refresh);
}

// ── Early session restore ───────────────────────────────────────────────────
// main.tsx starts GET /api/auth/me/ from the entry chunk so it runs in
// parallel with route chunks instead of after them. The result is consumed at
// most once, and only if it was requested with the same access token.
let prefetchedMe: { token: string; promise: Promise<AuthUser> } | null = null;

export function prefetchCurrentUser(): void {
  const { access } = getTokens();
  if (!access || prefetchedMe) return;
  const promise = api<Record<string, unknown>>('/api/auth/me/').then((raw) => normalizeUser(raw));
  promise.catch(() => undefined);
  prefetchedMe = { token: access, promise };
}

async function takePrefetchedMe(): Promise<AuthUser | null> {
  const hit = prefetchedMe;
  prefetchedMe = null;
  if (!hit || hit.token !== getTokens().access) return null;
  return hit.promise;
}

export function clearTokens(): void {
  sessionStorage.removeItem(ACCESS_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
  // Isolate account sessions on shared devices: scrub cached exam drafts, answers, highlights & notes on logout.
  const prefixes = ['cd-exam:', 'cd-pos:', 'cd-flags:', 'cd-highlights:', 'cd-notes:', 'cd-queue:', 'grandec_attempt_', 'tma_pending_', 'exam_queue_', 'writing_studio_draft_', 'rash-builder-draft:'];
  for (const store of [typeof localStorage !== 'undefined' ? localStorage : null, typeof sessionStorage !== 'undefined' ? sessionStorage : null]) {
    if (!store) continue;
    try {
      for (let i = store.length - 1; i >= 0; i--) {
        const k = store.key(i);
        if (k && prefixes.some((p) => k.startsWith(p))) {
          store.removeItem(k);
        }
      }
    } catch {
      /* ignore storage errors */
    }
  }
}

// Cross-tab sync: keep sessionStorage as store, listen for lms_access changes via storage event
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (e) => {
    if (e.key === ACCESS_KEY) {
      if (e.newValue) sessionStorage.setItem(ACCESS_KEY, e.newValue);
      else sessionStorage.removeItem(ACCESS_KEY);
    }
    if (e.key === REFRESH_KEY) {
      if (e.newValue) sessionStorage.setItem(REFRESH_KEY, e.newValue);
      else sessionStorage.removeItem(REFRESH_KEY);
    }
  });
}

let refreshAttempt: Promise<string> | null = null;

async function refreshTokens(): Promise<string> {
  // Single-flight: concurrent 401s share one refresh so rotation does not
  // blacklist the refresh token out from under a parallel caller.
  if (refreshAttempt) return refreshAttempt;
  refreshAttempt = (async () => {
    const { refresh } = getTokens();
    if (!refresh) throw new AuthExpiredError();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    let res: Response;
    try {
      res = await fetch(`${API_BASE}/api/auth/token/refresh/`, {
        method: 'POST',
        credentials: 'omit',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timeout);
    }
    if (!res.ok) {
      clearTokens();
      throw new AuthExpiredError();
    }
    // Rotation: backend returns a NEW pair — replace both (old refresh is blacklisted).
    const data = (await res.json()) as { access: string; refresh: string };
    setTokens(data.access, data.refresh);
    return data.access;
  })();
  try {
    return await refreshAttempt;
  } finally {
    refreshAttempt = null;
  }
}

export type { ApiError };

const trUi = (key: string): string => translate(key, currentLang());

/** ApiError for transport-level or protocol failures, translated into the UI language. */
function networkError(status: number, key: string, requestId?: string): ApiError {
  return makeTranslatedApiError(status, key, trUi, requestId);
}

function currentLang(): AppLang {
  try {
    const v = localStorage.getItem('i18nextLng') || localStorage.getItem('lms_lang');
    if (v === 'ru' || v === 'en') return v;
  } catch {
    /* ignore */
  }
  return 'uz';
}

export function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

/** Try silent Telegram WebApp re-auth when JWT expired inside an active TMA WebView. */
async function tryTmaReauth(): Promise<string | null> {
  try {
    const wa = (typeof window !== 'undefined' ? window.Telegram?.WebApp : undefined) as
      | { initData?: string }
      | undefined;
    const initData = wa?.initData || '';
    if (!initData) return null;
    const data = await TelegramAuth.loginWithInitData(initData);
    if (data?.tokens?.access && data?.tokens?.refresh) {
      setTokens(data.tokens.access, data.tokens.refresh);
      return data.tokens.access;
    }
  } catch {
    /* fall through to AuthExpiredError */
  }
  return null;
}

/** Authenticated fetch with Content-Type guards, correlation IDs, and automatic 401 refresh. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const requestId = makeRequestId();
  if (!isApiPath(path)) {
    // Fail fast: a non-API path is served the SPA HTML shell in production.
    console.error('[api] refusing non-API path', { path, method, requestId });
    throw makeTranslatedApiError(400, 'error_invalid_server_response', trUi, requestId);
  }

  const doFetch = async (access: string | null): Promise<Response> => {
    const headers = new Headers(init.headers);
    if (access) headers.set('Authorization', `Bearer ${access}`);
    const csrfToken = getCsrfToken();
    if (csrfToken && !headers.has('X-CSRFToken')) {
      headers.set('X-CSRFToken', csrfToken);
    }
    if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    if (!headers.has('X-Request-ID')) {
      headers.set('X-Request-ID', requestId);
    }
    const lang = currentLang();
    if (!headers.has('Accept-Language')) {
      headers.set('Accept-Language', lang);
    }
    try {
      return await fetch(`${API_BASE}${path}`, {
        credentials: init.credentials ?? 'same-origin',
        ...init,
        headers,
      });
    } catch (e) {
      if (init.signal?.aborted) throw e;
      if (method === 'GET' || method === 'HEAD') {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          return await fetch(`${API_BASE}${path}`, {
            credentials: init.credentials ?? 'same-origin',
            ...init,
            headers,
          });
        } catch {
          /* fall through to the friendly error */
        }
      }
      throw networkError(0, 'error_network', requestId);
    }
  };

  let res = await doFetch(getTokens().access);
  if (res.status === 401 && getTokens().refresh) {
    try {
      const access = await refreshTokens();
      res = await doFetch(access);
    } catch (e) {
      if (e instanceof AuthExpiredError) {
        const recovered = await tryTmaReauth();
        if (recovered) {
          res = await doFetch(recovered);
        } else {
          throw e;
        }
      } else {
        throw e;
      }
    }
  } else if (res.status === 401) {
    const recovered = await tryTmaReauth();
    if (recovered) {
      res = await doFetch(recovered);
    }
  }
  if (res.status === 401 || redirectedToLogin(res)) {
    clearTokens();
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('grandec:auth-expired', { detail: { path, status: res.status } }));
    }
    throw new AuthExpiredError();
  }
  if (!res.ok) {
    throw await toApiError(res, path, method, requestId, trUi);
  }
  return parseJsonSuccess<T>(res, path, method, requestId, trUi);
}

api.get = <T>(path: string, init?: RequestInit): Promise<T> =>
  api<T>(path, { ...init, method: 'GET' });

api.post = <T>(path: string, body?: unknown, init?: RequestInit): Promise<T> =>
  api<T>(path, {
    ...init,
    method: 'POST',
    body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    headers:
      body instanceof FormData
        ? init?.headers
        : { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  });

api.patch = <T>(path: string, body?: unknown, init?: RequestInit): Promise<T> =>
  api<T>(path, {
    ...init,
    method: 'PATCH',
    body: body !== undefined ? JSON.stringify(body) : undefined,
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  });

api.delete = <T>(path: string, init?: RequestInit): Promise<T> =>
  api<T>(path, { ...init, method: 'DELETE' });

// ---------------------------------------------------------------------------
// Typed endpoints (mirrors apps/*/urls.py + serializers)
// ---------------------------------------------------------------------------

export interface TokenPair {
  access: string;
  refresh: string;
}

export interface AuthUser {
  id: number;
  email: string;
  role: 'student' | 'teacher' | 'admin' | 'parent' | 'center_admin';
  full_name: string;
  is_active: boolean;
  first_name?: string;
  last_name?: string;
  language?: string;
  is_staff?: boolean;
  is_superuser?: boolean;
  is_platform_admin?: boolean;
  avatar?: string;
  active_subject?: 'uzbek' | 'english' | 'biology' | 'chemistry' | 'law';
  english_track?: 'ielts_academic' | 'ielts_general' | 'cefr_multilevel' | 'general_english';
  target_band?: number | string | null;
  target_cefr_level?: string;
  exam_target?: 'national_certificate' | 'attestation' | 'ielts' | 'multilevel' | 'milliy_sertifikat' | 'cefr' | 'attestatsiya' | 'other' | 'undecided' | string;
  target_exam?: string;
  sub_subject?: string;
  level?: string;
  daily_goal_minutes?: number;
  reminder_slot?: string;
  referral_source?: string;
  main_goal?: string;
  target_timeline_months?: number;
  target_grade?: string;
  placement_score?: number | string | null;
  onboarding_completed?: boolean;
  daily_plan_summary?: Record<string, unknown>;
  telegram_chat_id?: number | null;
  telegram_username?: string;
  telegram_linked?: boolean;
  has_usable_password?: boolean;
  needs_subject_onboarding?: boolean;
  is_new_user?: boolean;
  telegram_identity_verified_at?: string | null;
  primary_group_id?: number | null;
  enrolled_subjects?: string[];
  active_subject_code?: string;
  subject_capabilities?: {
    subject_code: string;
    legacy_subject?: string;
    title?: string;
    has_essay_module: boolean;
    default_rasch_duration_minutes?: number;
    allowed_duration_presets?: number[];
    allow_custom_duration?: boolean;
    allow_unlimited_practice?: boolean;
    badge_label?: string;
  };
  plan?: string;
  is_paid?: boolean;
  tariff?: string;
  is_premium?: boolean;
  has_pro_access?: boolean;
  referral_code?: string;
  subscription_expires_at?: string | null;
  days_until_expiration?: number | null;
  is_expiring_soon?: boolean;
}

/**
 * Platform admin = active + (superuser or role==admin)
 * (mirrors apps/accounts/access.py). is_staff alone is NOT admin: it only
 * opens Django /admin/.
 */
export function isPlatformAdmin(u: AuthUser | null | undefined): boolean {
  if (!u || u.is_active === false) return false;
  return u.is_platform_admin === true || adminShape(u);
}

/** Admin by raw account fields (works on API payloads before normalizing). */
function adminShape(raw: { is_superuser?: unknown; is_platform_admin?: unknown; role?: unknown }): boolean {
  return (
    raw.is_superuser === true ||
    raw.is_platform_admin === true ||
    raw.role === 'admin'
  );
}

/** Where to land after sign-in: admins get the control panel, everyone else the student dashboard. */
export function landingFor(u: AuthUser | null | undefined): string {
  return isPlatformAdmin(u) ? '/panel' : '/dashboard';
}

/** School/teacher area access (mirrors webapi IsTeacherOrAdmin: teacher/platform-admin). */
export function canTeach(u: AuthUser | null | undefined): boolean {
  if (!u) return false;
  return u.role === 'teacher' || isPlatformAdmin(u);
}

/** Essay review access (mirrors essays teacher_required: teacher/platform-admin only). */
export function canReviewEssays(u: AuthUser | null | undefined): boolean {
  if (!u) return false;
  return u.role === 'teacher' || isPlatformAdmin(u);
}

export { formatDisplayName, initialsOf } from './displayName';

/** Parent portal access (mirrors school parent_overview_view). */
export function canViewParent(u: AuthUser | null | undefined): boolean {
  if (!u) return false;
  return u.role === 'parent' || isPlatformAdmin(u);
}

/**
 * Backend user shapes differ per endpoint:
 * - POST /api/auth/login/      → { id, email, role, full_name, is_active }
 * - POST /api/auth/register/   → UserProfileSerializer (first/last_name, no full_name)
 * - GET  /api/auth/me/         → UserProfileSerializer (first/last_name, no full_name)
 * Normalize every shape into AuthUser so consumers (Layout avatar, guards)
 * never crash on a missing full_name.
 */
export function normalizeUser(raw: Record<string, unknown>): AuthUser {
  const first = typeof raw.first_name === 'string' ? raw.first_name : '';
  const last = typeof raw.last_name === 'string' ? raw.last_name : '';
  const full =
    (typeof raw.full_name === 'string' && raw.full_name.trim()) ||
    `${first} ${last}`.trim() ||
    (typeof raw.email === 'string' ? raw.email : '');
  const validSubs = ['uzbek', 'english', 'biology', 'chemistry', 'law'];
  const active_subject =
    validSubs.includes(String(raw.active_subject))
      ? (raw.active_subject as SubjectSlug)
      : 'uzbek';
  const isAdmin = adminShape(raw);
  return {
    id: Number(raw.id),
    email: typeof raw.email === 'string' ? raw.email : '',
    role: (raw.role as AuthUser['role']) ?? 'student',
    full_name: full,
    is_active: typeof raw.is_active === 'boolean' ? raw.is_active : true,
    active_subject,
    ...(typeof raw.english_track === 'string'
      ? { english_track: raw.english_track as AuthUser['english_track'] }
      : {}),
    ...(raw.target_band !== undefined ? { target_band: raw.target_band as number | string | null } : {}),
    ...(typeof raw.target_cefr_level === 'string' ? { target_cefr_level: raw.target_cefr_level } : {}),
    ...(first ? { first_name: first } : {}),
    ...(last ? { last_name: last } : {}),
    ...(typeof raw.language === 'string' ? { language: raw.language } : {}),
    ...(typeof raw.is_staff === 'boolean' ? { is_staff: raw.is_staff } : {}),
    ...(typeof raw.is_superuser === 'boolean' ? { is_superuser: raw.is_superuser } : {}),
    ...(typeof raw.is_platform_admin === 'boolean'
      ? { is_platform_admin: raw.is_platform_admin }
      : {}),
    ...(typeof raw.avatar === 'string' && raw.avatar ? { avatar: raw.avatar } : {}),
    ...(typeof raw.picture === 'string' && raw.picture ? { avatar: raw.picture } : {}),
    exam_target: (raw.exam_target as AuthUser['exam_target']) ?? 'undecided',
    target_timeline_months: typeof raw.target_timeline_months === 'number' ? raw.target_timeline_months : 3,
    target_grade: typeof raw.target_grade === 'string' ? raw.target_grade : 'A',
    placement_score: raw.placement_score !== undefined ? (raw.placement_score as number) : null,
    onboarding_completed: typeof raw.onboarding_completed === 'boolean' ? raw.onboarding_completed : false,
    ...(typeof raw.daily_goal_minutes === 'number' ? { daily_goal_minutes: raw.daily_goal_minutes } : {}),
    ...(typeof raw.target_exam === 'string' ? { target_exam: raw.target_exam } : {}),
    ...(typeof raw.sub_subject === 'string' ? { sub_subject: raw.sub_subject } : {}),
    ...(typeof raw.level === 'string' ? { level: raw.level } : {}),
    ...(typeof raw.reminder_slot === 'string' ? { reminder_slot: raw.reminder_slot } : {}),
    ...(typeof raw.referral_source === 'string' ? { referral_source: raw.referral_source } : {}),
    ...(typeof raw.main_goal === 'string' ? { main_goal: raw.main_goal } : {}),
    daily_plan_summary:
      typeof raw.daily_plan_summary === 'object' && raw.daily_plan_summary
        ? (raw.daily_plan_summary as Record<string, unknown>)
        : {},
    telegram_chat_id: typeof raw.telegram_chat_id === 'number' ? raw.telegram_chat_id : null,
    telegram_identity_verified_at:
      typeof raw.telegram_identity_verified_at === 'string' ? raw.telegram_identity_verified_at : null,
    primary_group_id:
      typeof raw.primary_group_id === 'number' ? raw.primary_group_id : null,
    enrolled_subjects: Array.isArray(raw.enrolled_subjects)
      ? raw.enrolled_subjects.filter((s): s is string => typeof s === 'string')
      : [],
    active_subject_code:
      typeof raw.active_subject_code === 'string' && raw.active_subject_code
        ? raw.active_subject_code
        : undefined,
    subject_capabilities:
      typeof raw.subject_capabilities === 'object' && raw.subject_capabilities !== null
        ? (raw.subject_capabilities as AuthUser['subject_capabilities'])
        : undefined,
    plan:
      isAdmin
        ? 'ADMIN_UNLIMITED'
        : typeof raw.plan === 'string' && raw.plan
        ? raw.plan.toUpperCase()
        : typeof raw.tariff === 'string' && raw.tariff
        ? raw.tariff.toUpperCase()
        : 'FREE',
    tariff:
      isAdmin
        ? 'ADMIN'
        : typeof raw.tariff === 'string' && raw.tariff
        ? raw.tariff.toUpperCase()
        : typeof raw.plan === 'string' && raw.plan
        ? raw.plan.toUpperCase()
        : 'FREE',
    is_paid:
      isAdmin
        ? true
        : typeof raw.is_paid === 'boolean'
        ? raw.is_paid
        : typeof raw.is_premium === 'boolean'
        ? raw.is_premium
        : false,
    is_premium:
      isAdmin
        ? true
        : typeof raw.is_premium === 'boolean'
        ? raw.is_premium
        : typeof raw.is_paid === 'boolean'
        ? raw.is_paid
        : false,
    has_pro_access:
      isAdmin
        ? true
        : Boolean(raw.has_pro_access || raw.is_paid || raw.is_premium),
  };
}

/** Turn a DRF error body into a human-readable message (field errors joined). */
async function throwForResponse(res: Response, fallback: string): Promise<never> {
  let detail = fallback;
  const ct = res.headers.get('content-type') || '';
  if (!ct || isJsonContentType(ct)) {
    try {
      const text = await res.text();
      if (text.trim() && !text.trimStart().startsWith('<')) {
        detail = parseErrorBody(JSON.parse(text), fallback);
      }
    } catch {
      /* keep fallback */
    }
  }
  throw new Error(detail);
}

export async function register(payload: {
  email: string;
  password: string;
  password_confirm: string;
  first_name: string;
  last_name: string;
  role?: string;
}): Promise<{ user: AuthUser; tokens: TokenPair }> {
  const res = await fetch(`${API_BASE}/api/auth/register/`, {
    method: 'POST',
    credentials: 'omit',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await throwForResponse(res, 'Registration failed — check the form.');
  const data = (await res.json()) as { user: Record<string, unknown>; tokens: TokenPair };
  setTokens(data.tokens.access, data.tokens.refresh);
  return { user: normalizeUser(data.user), tokens: data.tokens };
}

export async function login(
  email: string,
  password: string,
): Promise<{ user: AuthUser; tokens: TokenPair }> {
  const res = await fetch(`${API_BASE}/api/auth/login/`, {
    method: 'POST',
    credentials: 'omit',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) await throwForResponse(res, 'Invalid email or password.');
  const data = (await res.json()) as { user: Record<string, unknown>; tokens: TokenPair };
  setTokens(data.tokens.access, data.tokens.refresh);
  return { user: normalizeUser(data.user), tokens: data.tokens };
}

export async function logout(): Promise<void> {
  let { access, refresh } = getTokens();
  try {
    // If the access token expired but the refresh token is still valid,
    // rotate once so the server can actually blacklist the refresh token
    // (otherwise it would stay usable for its full 7d lifetime).
    if (!access && refresh) {
      try {
        access = await refreshTokens();
        refresh = getTokens().refresh;
      } catch {
        /* fall through — still clear everything client-side */
      }
    }
    // Close the Django session too (arena WS + session JSON use the cookie;
    // JWT blacklist alone would leave it authenticated).
    try {
      const headers: Record<string, string> = {};
      if (access) headers.Authorization = `Bearer ${access}`;
      const csrf = getCookie('csrftoken');
      if (csrf) headers['X-CSRFToken'] = csrf;
      await fetch(`${API_BASE}/api/auth/session/logout/`, {
        method: 'POST',
        credentials: 'include',
        headers,
      });
    } catch {
      /* best-effort */
    }
    if (access && refresh) {
      await fetch(`${API_BASE}/api/auth/logout/`, {
        method: 'POST',
        credentials: 'omit',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${access}`,
        },
        body: JSON.stringify({ refresh }),
      });
    }
  } finally {
    clearTokens();
  }
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface TestSummary {
  id: number;
  title: string;
  // List serializer fields vary — keep open for backend evolution.
  [key: string]: unknown;
}

export interface Attempt {
  id: number;
  status: string;
  [key: string]: unknown;
}

export const Auth = {
  me: async () => (await takePrefetchedMe()) ?? normalizeUser((await api<Record<string, unknown>>('/api/auth/me/'))),
  updateProfile: async (data: Record<string, unknown>) =>
    normalizeUser(await api.patch<Record<string, unknown>>('/api/auth/me/', data)),
  saveOnboarding: async (data: Record<string, unknown>) => {
    const response = await api<{ onboarding_completed: boolean; user: Record<string, unknown> }>('/api/auth/onboarding/', {
      method: 'POST',
      body: JSON.stringify(data),
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(15_000),
    });
    if (!response.onboarding_completed || !response.user) throw new Error(translate('plan_save_error', currentLang()));
    return normalizeUser(response.user);
  },
  requestPasswordReset: async (email: string) => {
    const res = await fetch(`${API_BASE}/api/auth/password-reset/`, {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    });
    if (!res.ok) throw new Error(`Request failed (${res.status})`);
  },
  confirmPasswordReset: async (payload: {
    uid: string;
    token: string;
    new_password1: string;
    new_password2: string;
  }) => {
    const res = await fetch(`${API_BASE}/api/auth/password-reset/confirm/`, {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) await throwForResponse(res, 'Reset failed.');
  },
};

/**
 * Authenticated binary download (e.g. certificate PDFs) with the same
 * JWT refresh-and-retry semantics as api(). A plain <a href> cannot send
 * the Bearer header, so binary endpoints need this instead of downloadUrl
 * links whenever the user has a JWT session but no Django session cookie.
 */
export async function apiBlob(path: string, init: RequestInit = {}): Promise<Blob> {
  const doFetch = async (access: string | null): Promise<Response> => {
    const headers = new Headers(init.headers);
    if (access) headers.set('Authorization', `Bearer ${access}`);
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };

  let res = await doFetch(getTokens().access);
  if (res.status === 401 && getTokens().refresh) {
    try {
      const access = await refreshTokens();
      res = await doFetch(access);
    } catch (e) {
      if (e instanceof AuthExpiredError) throw e;
      throw e;
    }
  }
  if (res.status === 401) {
    clearTokens();
    throw new AuthExpiredError();
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      detail = parseErrorBody(await res.json(), detail);
    } catch {
      /* keep default (probably a binary error page) */
    }
    const err = new Error(detail) as ApiError;
    err.status = res.status;
    err.detail = detail;
    throw err;
  }
  return res.blob();
}

/** Download an authenticated private file (JWT header) and save it under `filename`. */
export async function downloadPrivateFile(path: string, filename: string): Promise<void> {
  const blob = await apiBlob(path);
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export type SubjectSlug = 'uzbek' | 'english' | 'biology' | 'chemistry' | 'law';

export interface SubjectItem {
  slug: SubjectSlug;
  name: string;
  description: string;
  icon: string;
  is_active: boolean;
}

export const ProfileApi = {
  subjects: () => api<SubjectItem[]>('/api/v1/subjects/'),
  switchSubject: (subject: SubjectSlug, exam_target?: string) =>
    api<{
      ok: boolean;
      active_subject: SubjectSlug;
      exam_target: string;
      target_grade: string;
      daily_plan_summary: Record<string, unknown>;
    }>('/api/v1/profile/switch-subject/', {
      method: 'POST',
      body: JSON.stringify({ subject, exam_target }),
    }),
  linkTelegram: (telegram_chat_id: number) =>
    api<{ ok: boolean; telegram_chat_id: number; message: string }>('/api/v1/accounts/link-telegram/', {
      method: 'POST',
      body: JSON.stringify({ telegram_chat_id }),
    }),
};

export const Tests = {
  list: (params?: { subject?: string; category?: string }) => {
    const qs = new URLSearchParams();
    if (params?.subject) qs.set('subject', params.subject);
    if (params?.category) qs.set('category', params.category);
    const query = qs.toString() ? `?${qs.toString()}` : '';
    return api<Paginated<TestSummary>>(`/api/tests/${query}`);
  },
  detail: (id: string) => api<Record<string, unknown>>(`/api/tests/${id}/`),
  start: (id: string, mode: 'strict' | 'practice' = 'strict', pin?: string, trial = false) =>
    api<Attempt | { attempt_id: number }>(`/api/tests/${id}/start/`, {
      method: 'POST',
      body: JSON.stringify({ mode, pin: pin || undefined, trial: trial || undefined }),
    }),
  attempt: (id: string) => api<Attempt>(`/api/tests/attempts/${id}/`),
  saveAnswer: (
    attemptId: string,
    payload: {
      question_id: number;
      choice_ids?: number[];
      text_answer?: string;
      gap_answers?: Record<string, string>;
      matching?: Record<string, number | null>;
      written_text?: string;
      test_id?: number | string;
      selected_option_id?: number | null;
      selected_choice_id?: number | null;
      revision?: number;
      session_token?: string;
      annotations?: Record<string, unknown>;
      time_spent_ms?: number;
      answer_changes?: number;
    },
  ) =>
    api<unknown>(`/api/tests/attempts/${attemptId}/save-answer/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  takeoverSession: (attemptId: string, channel: 'web' | 'tma' = 'web') =>
    api<{
      attempt_id: number;
      session_token: string;
      last_revision: number;
      attempt_last_revision?: number;
      confirmed_question_ids?: number[];
      previous_token_invalidated?: boolean;
      remaining_seconds: number | null;
      deadline?: string | null;
      server_time: string;
    }>(`/api/tests/attempts/${attemptId}/session-takeover/`, {
      method: 'POST',
      body: JSON.stringify({ channel }),
    }),
  heartbeat: (
    attemptId: string,
    payload: { session_token?: string; channel?: 'web' | 'tma' } = {},
  ) =>
    api<{
      attempt_id: number;
      status: string;
      session_valid: boolean;
      remaining_seconds: number | null;
      deadline?: string | null;
      server_time: string;
      attempt_last_revision?: number;
      confirmed_question_ids?: number[];
      channel?: string;
    }>(`/api/tests/attempts/${attemptId}/heartbeat/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  saveBatch: (
    attemptId: string,
    payload: {
      attempt_id?: number | string;
      session_token?: string;
      ignore_stale?: boolean;
      answers: Array<Record<string, unknown>>;
    },
  ) =>
    api<{
      confirmed: boolean;
      saved_count: number;
      attempt_last_revision?: number;
      confirmed_question_ids?: number[];
      confirmed_blank_keys?: string[];
      confirmed_matching_prompt_ids?: number[];
      confirmed_keys?: string[];
      remaining_seconds?: number | null;
      deadline?: string | null;
      server_time?: string;
    }>(`/api/tests/attempts/${attemptId}/save-batch/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  uploadSpeakingAnswer: (attemptId: string | number, questionId: number, formData: FormData) =>
    api<{
      ok: boolean;
      duplicate?: boolean;
      submission_id: number;
      status: string;
      decoded_duration_ms?: number | null;
      is_verified_audio?: boolean;
      audio_hash?: string;
    }>(`/api/tests/attempts/${attemptId}/questions/${questionId}/speaking/`, {
      method: 'POST',
      body: formData,
    }),
  listeningSchedule: (attemptId: string, partId: number) =>
    api<{
      attempt_id: number;
      part_id: number;
      audio_play_limit: number;
      plays_used: number;
      remaining_plays: number | null;
      can_play: boolean;
      reading_ends_at?: string | null;
    }>(`/api/tests/attempts/${attemptId}/listening/${partId}/play/`),
  listeningAudio: (attemptId: string, partId: number, signal: AbortSignal) =>
    apiBlob(`/api/tests/attempts/${attemptId}/listening/${partId}/audio/`, { signal }),
  listeningPlay: (attemptId: string, partId: number, durationSeconds?: number) =>
    api<{
      attempt_id: number;
      part_id: number;
      audio_play_limit: number;
      plays_used: number;
      remaining_plays: number | null;
      can_play: boolean;
      reading_ends_at?: string | null;
    }>(`/api/tests/attempts/${attemptId}/listening/${partId}/play/`, {
      method: 'POST',
      body: JSON.stringify(durationSeconds ? { duration_seconds: durationSeconds } : {}),
    }),
  submit: (attemptId: string, idempotencyKey?: string, sessionToken?: string) => {
    const bodyObj: Record<string, string> = {};
    if (idempotencyKey) bodyObj.idempotency_key = idempotencyKey;
    if (sessionToken) bodyObj.session_token = sessionToken;
    return api<unknown>(`/api/tests/attempts/${attemptId}/submit/`, {
      method: 'POST',
      ...(Object.keys(bodyObj).length ? { body: JSON.stringify(bodyObj) } : {}),
    });
  },
  finalize: (attemptId: string) =>
    api<unknown>(`/api/tests/attempts/${attemptId}/finalize/`, {
      method: 'POST',
    }),
  reportViolation: (attemptId: string | number, type = 'tab_switch') =>
    api<{
      attempt_id: number;
      violation_count: number;
      max_violations: number;
      cheating_detected: boolean;
      terminated: boolean;
      status: string;
      result_id?: number | null;
      message: string;
    }>(`/api/tests/attempts/${attemptId}/report-violation/`, {
      method: 'POST',
      body: JSON.stringify({ type }),
    }),
  /** On-demand AI explanation for one question of a finished attempt (paid tiers, daily cap). */
  socraticTutor: (payload: { question_id: number; result_id?: number; user_answer?: string; selected_choice_id?: number }) =>
    api<{ success: boolean; explanation: string; question_id: number; subject?: string; cached?: boolean }>(
      '/api/tests/socratic-tutor/',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  explainResultQuestion: (resultId: number, questionId: number, lang: string) =>
    api<{ text?: string; code?: string; cached?: boolean; used?: number; limit?: number; remaining?: number }>(
      `/api/tests/results/${resultId}/questions/${questionId}/explain/`,
      { method: 'POST', body: JSON.stringify({ lang }) },
    ),
  explainMistake: (questionId: number, selectedChoiceId?: number, attemptId?: number) =>
    api<Record<string, unknown>>(`/api/tests/questions/${questionId}/explain-mistake/`, {
      method: 'POST',
      body: JSON.stringify({
        selected_choice_id: selectedChoiceId,
        attempt_id: attemptId,
      }),
    }),
  evaluateWriting: (payload: { essay_text: string; topic_title?: string; exam_type?: string; task_type?: string }) =>
    api<Record<string, unknown>>(`/api/tests/writing/evaluate/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  certificateCard: (attemptId: string | number) =>
    api<Record<string, unknown>>(`/api/tests/attempts/${attemptId}/certificate-card/`),
};

export interface StudentInsightSubject {
  subject: string;
  attempts: number;
  passed: number;
  pass_rate: number;
  avg_percentage: number;
  best_percentage: number;
  eligible: boolean;
}

export interface StudentInsightsResponse {
  has_sufficient_data: boolean;
  min_subject_samples: number;
  min_trend_samples: number;
  total_test_attempts: number;
  subjects: StudentInsightSubject[];
  strongest_subject: StudentInsightSubject | null;
  weakest_subject: StudentInsightSubject | null;
  improvement_trend: {
    recent_avg: number;
    prior_avg: number;
    delta_percentage: number;
    direction: 'up' | 'down' | 'steady';
    sample_size: number;
  } | null;
  assignments: {
    active_total: number;
    completed: number;
    pending: number;
    completion_rate: number | null;
  };
  essays: {
    total_submitted: number;
    graded_or_reviewed: number;
    open_appeals: number;
    recent_teacher_feedback: Array<{
      submission_id: number;
      topic_title: string;
      final_score: number;
      converted_score: number | null;
      teacher_name: string;
      comments: string;
      has_voice_feedback: boolean;
      voice_duration_seconds: number;
      reviewed_at: string | null;
    }>;
  };
}

export const Results = {
  mine: () => api<Paginated<Record<string, unknown>>>('/api/results/my-results/'),
  stats: () => api<Record<string, unknown>>('/api/results/stats/'),
  insights: () => api<StudentInsightsResponse>('/api/results/insights/'),
  detail: (id: string | number) =>
    api<Record<string, unknown>>(`/api/results/${id}/detail/`),
  pdfUrl: (id: string | number) =>
    `${API_BASE}/api/results/${id}/pdf/`,
};

export interface QrCertificatePayload {
  verified: boolean;
  valid: boolean;
  status: string;
  certificate_number: string;
  verification_code: string;
  verify_url?: string;
  display_name?: string;
  student_name?: string;
  exam_title?: string;
  test_title?: string;
  course_title?: string;
  subject?: string;
  rasch_score?: number | null;
  percentage?: number | string;
  grade?: string;
  level?: string | null;
  percentile?: number | null;
  republic_rank?: number | null;
  region?: string;
  region_label?: string;
  region_rank?: number | null;
  national_mock_event_id?: number | null;
  issued_at?: string | null;
  issued_date?: string;
  hmac_verified?: boolean;
  kind?: string;
  error?: string;
  code?: string;
  anti_fraud?: { verified?: boolean; reason?: string };
  [key: string]: unknown;
}

export const Certificates = {
  mine: () =>
    api<Paginated<Record<string, unknown>>>('/api/certificates/my-certificates/'),
  verify: (code: string) =>
    api<QrCertificatePayload>(`/api/v1/certificates/verify/${encodeURIComponent(code.trim())}/`),
  issueForResult: (resultId: number) =>
    api<QrCertificatePayload>(`/api/v1/results/${resultId}/certificate/`, {
      method: 'POST',
    }),
  downloadUrl: (id: string | number) =>
    `${API_BASE}/api/certificates/${id}/download/`,
};

export interface MockTestCreateResponse {
  ok: boolean;
  test_id: number;
  mock_code: string;
  title: string;
  questions_count: number;
  time_limit: number;
  passing_score: number;
}

export interface MockTestJoinResponse {
  ok?: boolean;
  success?: boolean;
  message?: string;
  test_id?: number;
  test?: {
    id: number;
    title: string;
    mock_code: string;
    time_limit: number;
    questions_count: number;
  };
  attempt_id: number;
}

export interface MockLeaderboardResponse {
  test_id: number;
  title: string;
  mock_code: string;
  total_participants: number;
  bmb_summary: Record<string, number>;
  leaderboard: Array<{
    rank: number;
    student_name: string;
    score: number;
    max_score: number;
    percentage: number;
    bmb_grade: string;
    bmb_title: string;
    passed: boolean;
    date: string;
  }>;
}

export const MockTests = {
  create: (payload: {
    title?: string;
    keys: string;
    time_limit?: number;
    passing_score?: number;
    subject?: string;
    enable_rash?: boolean;
  }) =>
    api<MockTestCreateResponse>('/api/tests/mock/create/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  join: (mock_code: string) => {
    const clean = (mock_code || '').trim();
    return api<MockTestJoinResponse>('/api/tests/mock/join/', {
      method: 'POST',
      body: JSON.stringify({ code: clean, mock_code: clean, auto_start: true }),
    });
  },
  leaderboard: (testId: number | string) =>
    api<MockLeaderboardResponse>(`/api/tests/mock/${testId}/leaderboard/`),
  gradebook: (testId: number | string) =>
    api<GradebookResponse>(`/api/tests/${testId}/gradebook/`),
  itemAnalysis: (testId: number | string) =>
    api<ItemAnalysisResponse>(`/api/tests/${testId}/item-analysis/`),
};

export interface GradebookStudent {
  rank: number;
  attempt_id: number;
  student_id: number;
  student_name: string;
  username: string;
  avatar?: string | null;
  raw_score: string;
  raw_score_num: number;
  total_questions: number;
  percentage: number;
  rasch_score: number;
  rasch_grade: string;
  badge_class: string;
  time_spent_seconds: number;
  time_spent_formatted: string;
  completed_at: string;
  status: string;
  is_in_progress?: boolean;
  status_label?: string;
  answers_count?: number;
  progress_percentage?: number;
}

export interface GradebookHardestQuestion {
  question_id: number;
  question_number: number;
  text: string;
  correct_percentage: number;
  rasch_weight: number;
}

export interface GradebookResponse {
  test_id: number;
  test_title: string;
  mock_code: string;
  subject: string;
  teacher_name: string;
  total_questions: number;
  total_students: number;
  avg_raw_score: number;
  avg_rasch_score: number;
  avg_percentage: number;
  hardest_question: GradebookHardestQuestion | null;
  created_at: string;
  students: GradebookStudent[];
}

export interface ItemAnalysisChoice {
  id: number;
  text: string;
  pick_count: number;
  pick_percentage: number;
}

export interface ItemAnalysisQuestion {
  question_id: number;
  question_number: number;
  text: string;
  question_type: string;
  total_attempts: number;
  correct_attempts: number;
  correct_percentage: number;
  rasch_weight: number;
  difficulty_logit: number;
  most_distracting_choice: ItemAnalysisChoice | null;
}

export interface ItemAnalysisResponse {
  test_id: number;
  test_title: string;
  total_questions: number;
  items: ItemAnalysisQuestion[];
}

export interface AttemptQuestionChoice {
  id: number;
  text: string;
  is_correct: boolean;
  is_selected: boolean;
}

export interface AttemptQuestionDetail {
  question_id: number;
  question_number: number;
  question_label?: string;
  topic?: string;
  fragment?: string;
  question_text: string;
  passage?: string;
  question_type: string;
  points: number;
  rasch_weight: number;
  explanation: string;
  answered: boolean;
  is_correct: boolean;
  student_text_answer: string;
  correct_text: string;
  choices: AttemptQuestionChoice[];
  ai_feedback?: Record<string, unknown>;
}

export interface TeacherAttemptDetailsResponse {
  attempt_id: number;
  test_id: number;
  test_title: string;
  mock_code: string;
  student: {
    id: number;
    full_name: string;
    username: string;
    email: string;
  };
  status: string;
  raw_score: number;
  total_questions: number;
  percentage: number;
  rasch_score: number;
  rasch_grade: string;
  correct_count: number;
  mistake_count: number;
  unanswered_count: number;
  time_spent_formatted: string;
  started_at: string;
  completed_at: string;
  questions: AttemptQuestionDetail[];
}

export interface QuestionAnalyticsItem {
  question_id: number;
  question_number: number;
  text: string;
  question_type: string;
  points: number;
  rasch_weight: number;
  total_attempts: number;
  correct_attempts: number;
  failure_count: number;
  accuracy_percentage: number;
  failure_percentage: number;
}

export interface TeacherTestAnalyticsResponse {
  test_id: number;
  test_title: string;
  mock_code: string;
  subject: string;
  total_questions: number;
  total_attempts: number;
  questions: QuestionAnalyticsItem[];
  top_5_hardest: QuestionAnalyticsItem[];
}

export const TeacherGradebookApi = {
  gradebook: (testId: number | string) =>
    api<GradebookResponse>(`/api/tests/${testId}/gradebook/`),
  itemAnalysis: (testId: number | string) =>
    api<ItemAnalysisResponse>(`/api/tests/${testId}/item-analysis/`),
  testAnalytics: (testId: number | string) =>
    api<TeacherTestAnalyticsResponse>(`/api/v1/teacher/tests/${testId}/analytics/`),
  attemptDetails: (attemptId: number | string) =>
    api<TeacherAttemptDetailsResponse>(`/api/v1/teacher/attempts/${attemptId}/details/`),
};

export interface WeakTopicItem {
  topic: string;
  category: string;
  incorrect_count: number;
  severity: 'high' | 'medium' | 'low';
  recommendation: string;
}

export interface ResultDiagnosticsResponse {
  result_id: number;
  score: number;
  max_score: number;
  percentage: number;
  bmb_grade: string;
  bmb_title: string;
  total_questions: number;
  incorrect_count: number;
  weak_topics: WeakTopicItem[];
  general_advice: string;
}

export interface QuestionMistakeExplanation {
  ok: boolean;
  question_id: number;
  question_text: string;
  selected_choice: string | null;
  correct_choice: string;
  why_wrong: string;
  correct_rule: string;
  memory_tip: string;
}

export const AiTutor = {
  getDiagnostics: (resultId: number | string) =>
    api<ResultDiagnosticsResponse>(`/api/tests/results/${resultId}/diagnostics/`),
  explainMistake: (
    questionId: number | string,
    payload: { selected_choice_id?: number | null; attempt_id?: number | null } = {},
  ) =>
    api<QuestionMistakeExplanation>(
      `/api/tests/questions/${questionId}/explain-mistake/`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),
};

// ---------------------------------------------------------------------------
// Web Push (apps/notifications push_* views, JWT via api()).
// Opt-in: call Push.subscribe() from a user gesture after Notification
// permission is granted. The service worker (/sw.js) shows incoming pushes.
// ---------------------------------------------------------------------------

function urlBase64ToUint8Array(base64: string): Uint8Array {
  const padding = '='.repeat((4 - (base64.length % 4)) % 4);
  const raw = window.atob((base64 + padding).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}


export interface FeedbackPayload {
  rating: number;
  category: 'feedback' | 'suggestion' | 'bug' | 'praise';
  message: string;
  name?: string;
  /** The author agrees to be shown publicly as "Komiljon R." once an admin approves. */
  consent_public?: boolean;
  /** Honeypot: must stay empty. */
  website?: string;
  context?: Record<string, string | undefined>;
}

export interface MyFeedbackItem {
  id: number;
  rating: number;
  category: string;
  message: string;
  status: 'new' | 'seen' | 'in_progress' | 'resolved';
  admin_reply: string;
  replied_at: string | null;
  created_at: string;
}

export interface AdminFeedbackItem extends MyFeedbackItem {
  user_id: number | null;
  reason?: string;
  question_id?: number | null;
  name: string;
  context: Record<string, string>;
  consent_public: boolean;
  is_published: boolean;
}

export interface AdminFeedbackList {
  count: number;
  page: number;
  page_size: number;
  results: AdminFeedbackItem[];
  stats: {
    total: number;
    average_rating: number;
    by_status: Record<string, number>;
    by_category: Record<string, number>;
  };
}

export interface QuestionIssueGroup {
  question_id: number;
  test_id: number;
  test: string;
  text: string;
  total: number;
  active: number;
  needs_review: boolean;
  reasons: Record<string, number>;
  latest: string | null;
  edit_path: string;
}

export interface PublicFeedbackItem {
  id: number;
  name: string;
  role: string;
  rating: number;
  category: string;
  category_display?: string;
  message: string;
  created_at: string;
}

export const FeedbackApi = {
  submit: (data: FeedbackPayload) =>
    api<{ success: boolean; message: string; id: number }>('/api/v1/feedback/', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  listPublic: () =>
    api<{ results: PublicFeedbackItem[]; count: number }>('/api/v1/feedback/public/'),
  questionIssue: (payload: { question_id: number; reason: string; comment?: string; given?: string }) =>
    api<{ success: boolean; id: number; duplicate?: boolean; needs_review?: boolean }>(
      '/api/v1/feedback/question-issue/',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  adminQuestionIssues: () =>
    api<{ results: QuestionIssueGroup[]; threshold: number }>('/api/v1/panel/feedback/questions/'),
  mine: () => api<{ results: MyFeedbackItem[] }>('/api/v1/feedback/mine/'),
  adminList: (params: Record<string, string>) =>
    api<AdminFeedbackList>(`/api/v1/panel/feedback/?${new URLSearchParams(params).toString()}`),
  adminUpdate: (id: number, patch: { status?: string; admin_reply?: string; is_published?: boolean }) =>
    api<AdminFeedbackItem>(`/api/v1/panel/feedback/${id}/`, { method: 'PATCH', body: JSON.stringify(patch) }),
};

export const Push = {
  supported: () =>
    'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window,
  vapidKey: () =>
    api<{ public_key: string }>('/api/notifications/push/vapid-key/'),
  subscribe: async (): Promise<boolean> => {
    if (!Push.supported()) return false;
    const permission = await Notification.requestPermission();
    if (permission !== 'granted') return false;
    const reg = await navigator.serviceWorker.ready;
    const existing = await reg.pushManager.getSubscription();
    if (existing) return true;
    const { public_key } = await Push.vapidKey();
    if (!public_key) return false;
    const sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(public_key).buffer as ArrayBuffer,
    });
    const keys = sub.toJSON().keys ?? {};
    await api('/api/notifications/push/subscribe/', {
      method: 'POST',
      body: JSON.stringify({
        endpoint: sub.endpoint,
        p256dh: keys.p256dh ?? '',
        auth: keys.auth ?? '',
      }),
    });
    return true;
  },
  unsubscribe: async (): Promise<void> => {
    if (!Push.supported()) return;
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription();
    const endpoint = sub?.endpoint ?? '';
    if (sub) await sub.unsubscribe();
    await api('/api/notifications/push/unsubscribe/', {
      method: 'POST',
      body: JSON.stringify({ endpoint }),
    });
  },
};

// ---------------------------------------------------------------------------
// Django session bridge (for WS arena + session-only JSON endpoints).
// The WS consumer uses AuthMiddlewareStack (session cookie only — JWT in a
// header cannot authenticate a WebSocket). After JWT login we ALSO establish
// a Django session via the JSON bridge POST /api/auth/session/ same-origin
// (Vite proxy / nginx forward cookies). Non-blocking: JWT flows work
// without it; arena/session features degrade gracefully.
// ---------------------------------------------------------------------------

export function getCookie(name: string): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return m ? decodeURIComponent(m[1]) : null;
}

/** Probe whether the Django session cookie is currently valid. */
async function probeSession(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/auth/session/status/`, {
      credentials: 'include',
    });
    if (!res.ok) return false;
    const data = (await res.json()) as { authenticated?: boolean };
    return data.authenticated === true;
  } catch {
    return false;
  }
}

/** Best-effort Django session login (no-op now that WS and APIs use JWT). */
export function ensureSession(_email?: string, _password?: string): Promise<boolean> {
  return Promise.resolve(true);
}

/** Same-origin session-authenticated fetch (cookies incl. CSRF for POST). */
export async function sessionApi<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const requestId = makeRequestId();
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (!headers.has('X-Request-ID')) {
    headers.set('X-Request-ID', requestId);
  }
  const unsafe = !['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method);
  if (unsafe) {
    let csrf = getCookie('csrftoken');
    if (!csrf) {
      await probeSession();
      csrf = getCookie('csrftoken');
    }
    if (csrf && !headers.has('X-CSRFToken')) {
      headers.set('X-CSRFToken', csrf);
    }
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });
  } catch (e) {
    if (init.signal?.aborted) throw e;
    throw networkError(0, 'error_network', requestId);
  }
  if (res.status === 401) {
    try {
      const ok = await probeSession();
      if (ok) {
        const refreshedCsrf = getCookie('csrftoken');
        if (unsafe && refreshedCsrf) headers.set('X-CSRFToken', refreshedCsrf);
        res = await fetch(`${API_BASE}${path}`, {
          ...init,
          headers,
          credentials: 'include',
        });
        if (res.ok) return parseJsonSuccess<T>(res, path, method, requestId, trUi);
      }
    } catch (e) {
      if (e instanceof AuthExpiredError) throw e;
    }
    throw new AuthExpiredError();
  }
  if (!res.ok) await throwForResponse(res, `Request failed (${res.status})`);
  return parseJsonSuccess<T>(res, path, method, requestId, trUi);
}

/** WebSocket URL for the arena (same host, ws/wss matching page protocol). */
export function arenaSocketUrl(roomCode?: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const base = `${proto}://${window.location.host}/ws/arena/`;
  const url = roomCode ? `${base}${roomCode}/` : base;
  const token = getTokens().access;
  return token ? `${url}?token=${encodeURIComponent(token)}` : url;
}

export interface TeacherAccessCodeItem {
  id: number;
  code: string;
  teacher_id: number;
  teacher_name: string;
  test_id: number | null;
  test_title: string;
  scope: 'single_test' | 'all_teacher_tests';
  max_uses: number | null;
  uses_count: number;
  expires_at: string | null;
  is_active: boolean;
  is_expired: boolean;
  is_exhausted: boolean;
  is_redeemable: boolean;
  note: string;
  target_group_id?: number | null;
  target_group_name?: string;
  created_at: string | null;
}

export interface AccessBonusInfo {
  is_teacher_bonus: boolean;
  teacher_id?: number | null;
  teacher_name: string;
  group_id?: number | null;
  group_name?: string;
  original_is_paid?: boolean;
  source?: string;
}

export interface RedeemAccessCodeResponse {
  status: string;
  already_redeemed: boolean;
  message: string;
  code: string;
  scope: 'single_test' | 'all_teacher_tests';
  test_id: number | null;
  test_title: string;
  teacher_id: number;
  teacher_name?: string;
  unlocked_test_count?: number;
  joined_group?: { id: number; name: string } | null;
  expires_at: string | null;
  subscription_price_uzs: number;
}

export const TeacherAccessCodesApi = {
  redeem: (code: string) =>
    api<RedeemAccessCodeResponse>('/api/v1/tests/access-codes/redeem/', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
  list: (testId?: number, groupId?: number) => {
    const params = new URLSearchParams();
    if (testId) params.set('test_id', String(testId));
    if (groupId) params.set('group_id', String(groupId));
    const qs = params.toString();
    return api<{ results: TeacherAccessCodeItem[]; subscription_price_uzs: number }>(
      `/api/v1/teacher/access-codes/${qs ? `?${qs}` : ''}`,
    );
  },
  create: (payload: {
    test_id?: number | null;
    target_group_id?: number | null;
    group_id?: number | null;
    max_uses?: number | null;
    expires_in_days?: number | null;
    code?: string;
    note?: string;
  }) =>
    api<TeacherAccessCodeItem>('/api/v1/teacher/access-codes/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deactivate: (codeId: number) =>
    api<TeacherAccessCodeItem>(`/api/v1/teacher/access-codes/${codeId}/deactivate/`, {
      method: 'POST',
    }),
};

export interface TelegramAuthStart {
  token: string;
  deep_link: string;
  expires_in: number;
}

export type TelegramAuthStatus =
  | { status: 'pending' }
  | { status: 'verified'; user_id: number; user_name: string; login_url: string }
  | { status: 'expired'; error?: string }
  | { status: 'invalid' | 'throttled'; error?: string };

export interface TelegramAuthLogin {
  status: string;
  redirect: string;
  user_name: string;
  user: Record<string, unknown>;
  tokens: TokenPair;
}

/**
 * Web login via Telegram bot (mirrors apps/notifications/telegram_auth.py).
 * Session-cookie bound (same session must start → poll → login), so every
 * call uses credentials:include. Successful logins return a JWT pair that
 * the SPA adopts exactly like an email/password login (the Django session
 * login in the same response additionally powers arena WS + session APIs).
 */
export interface TelegramAuthConfig {
  bot_username: string;
  widget_enabled: boolean;
  deeplink_enabled: boolean;
}

export interface TelegramBotSessionStart {
  session_token: string;
  bot_url: string;
  bot_username: string;
  expires_in: number;
  status: string;
}

export interface TelegramBotSessionPoll {
  status:
    | 'PENDING'
    | 'APPROVED'
    | 'LINKED'
    | 'CONSUMED'
    | 'EXPIRED'
    | 'NOT_FOUND'
    | 'RATE_LIMITED'
    | 'DISABLED';
  tokens?: TokenPair;
  user?: Record<string, unknown>;
  is_new_user?: boolean;
  telegram_linked?: boolean;
  telegram_chat_id?: number | null;
  telegram_username?: string;
  error?: string;
  code?: string;
  httpStatus?: number;
}

export const TelegramAuth = {
  getConfig: async (): Promise<TelegramAuthConfig> => {
    const res = await fetch(`${API_BASE}/api/v1/auth/telegram/config/`, {
      method: 'GET',
      credentials: 'include',
    });
    if (!res.ok) await throwForResponse(res, 'Telegram config error');
    return (await res.json()) as TelegramAuthConfig;
  },
  createBotSession: async (lang?: string): Promise<TelegramBotSessionStart> => {
    let resolvedLang = (lang || '').trim().toLowerCase();
    if (resolvedLang !== 'uz' && resolvedLang !== 'ru' && resolvedLang !== 'en') {
      try {
        const stored = localStorage.getItem('lms_lang');
        resolvedLang = stored === 'ru' || stored === 'en' ? stored : 'uz';
      } catch {
        resolvedLang = 'uz';
      }
    }
    const res = await fetch(`${API_BASE}/api/v1/auth/telegram/bot-session/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lang: resolvedLang }),
    });
    if (res.status === 429) {
      const err = new Error(trUi('tg_auth_rate_limited')) as Error & { status?: number; code?: string };
      err.status = 429;
      err.code = 'RATE_LIMITED';
      throw err;
    }
    if (!res.ok) await throwForResponse(res, trUi('tg_auth_err_generic'));
    return (await res.json()) as TelegramBotSessionStart;
  },
  exchangeBotCode: async (code: string): Promise<TelegramAuthLogin & { is_new_user?: boolean }> => {
    const res = await fetch(`${API_BASE}/api/v1/auth/telegram/bot-exchange/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    });
    if (res.status === 429) {
      const err = new Error(trUi('tg_auth_rate_limited')) as Error & { status?: number; code?: string };
      err.status = 429;
      err.code = 'RATE_LIMITED';
      throw err;
    }
    if (!res.ok) await throwForResponse(res, trUi('tg_auth_expired'));
    return (await res.json()) as TelegramAuthLogin & { is_new_user?: boolean };
  },
  pollBotSession: async (token: string): Promise<TelegramBotSessionPoll> => {
    const res = await fetch(
      `${API_BASE}/api/v1/auth/telegram/bot-session/${encodeURIComponent(token)}/`,
      { method: 'GET', credentials: 'include' },
    );
    const data = (await res.json().catch(() => ({}))) as TelegramBotSessionPoll;
    if (res.status === 410) {
      return { status: data.status || 'EXPIRED', error: data.error, code: data.code, httpStatus: 410 };
    }
    if (res.status === 429) {
      return { status: 'RATE_LIMITED', error: data.error, code: data.code || 'RATE_LIMITED', httpStatus: 429 };
    }
    if (res.status === 403) {
      return { status: 'DISABLED', error: data.error, code: data.code || 'ACCOUNT_DISABLED', httpStatus: 403 };
    }
    if (res.status === 404) {
      return { status: 'NOT_FOUND', error: data.error, code: data.code, httpStatus: 404 };
    }
    if (!res.ok) throw new Error(data.error || trUi('tg_auth_err_generic'));
    return { ...data, httpStatus: res.status };
  },
  loginWithWidgetV1: async (data: Record<string, unknown>): Promise<TelegramAuthLogin> => {
    const res = await fetch(`${API_BASE}/api/v1/auth/telegram/widget/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) await throwForResponse(res, trUi('tg_auth_err_generic'));
    return (await res.json()) as TelegramAuthLogin;
  },
  startLinkSession: () =>
    api<TelegramBotSessionStart>('/api/v1/auth/telegram/link/start/', { method: 'POST' }),
  linkWithWidget: (data: Record<string, unknown>) =>
    api<{
      status: string;
      telegram_linked: boolean;
      telegram_chat_id: number | null;
      telegram_username: string;
      can_unlink: boolean;
    }>('/api/v1/auth/telegram/link/widget/', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  unlink: () =>
    api<{
      status: string;
      telegram_linked: boolean;
      telegram_chat_id: number | null;
      telegram_username: string;
      can_unlink: boolean;
    }>('/api/v1/auth/telegram/unlink/', { method: 'POST' }),
  start: () =>
    sessionApi<TelegramAuthStart>('/api/notifications/telegram/auth/start/', {
      method: 'POST',
    }),
  status: (token: string) =>
    sessionApi<TelegramAuthStatus>(
      `/api/notifications/telegram/auth/${encodeURIComponent(token)}/status/`,
    ),
  loginWithToken: (token: string) =>
    sessionApi<TelegramAuthLogin>(
      `/api/notifications/telegram/auth/${encodeURIComponent(token)}/login/`,
      { method: 'POST' },
    ),
  loginWithCode: async (code: string) => {
    // Same-origin session POST: Django CSRF applies. The cookie is planted
    // by telegram_auth_start (get_token) or any earlier session endpoint.
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    const csrf = getCookie('csrftoken');
    if (csrf) headers['X-CSRFToken'] = csrf;
    const res = await fetch(`${API_BASE}/api/notifications/telegram/auth/code/login/`, {
      method: 'POST',
      credentials: 'include',
      headers,
      body: JSON.stringify({ code }),
    });
    if (!res.ok) await throwForResponse(res, 'Kod noto‘g‘ri yoki eskirgan.');
    return (await res.json()) as TelegramAuthLogin;
  },
  loginWithWidget: async (data: Record<string, unknown>) => {
    const res = await fetch(`${API_BASE}/api/auth/telegram/widget/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) await throwForResponse(res, 'Telegram orqali kirishda xatolik yuz berdi.');
    return (await res.json()) as TelegramAuthLogin;
  },
  /**
   * Single-flight: the backend accepts each initData hash once (replay
   * guard), and both AuthContext and the Login page try to sign in on mount
   * inside the Mini App. Sharing one request means the second caller gets
   * the same tokens instead of a 401.
   */
  loginWithInitData: (initData: string): Promise<TelegramAuthLogin> => {
    if (inflightInitData && inflightInitData.key === initData) return inflightInitData.promise;
    let promise!: Promise<TelegramAuthLogin>;
    promise = (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/telegram/webapp/`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ init_data: initData }),
        });
        if (!res.ok) await throwForResponse(res, 'Telegram WebApp avtorizatsiyasida xatolik.');
        return await parseJsonSuccess<TelegramAuthLogin>(res, '/api/v1/auth/telegram/webapp/', 'POST', 'tma-auth', trUi);
      } finally {
        if (inflightInitData?.promise === promise) inflightInitData = null;
      }
    })();
    inflightInitData = { key: initData, promise };
    return promise;
  },
};

let inflightInitData: { key: string; promise: Promise<TelegramAuthLogin> } | null = null;

export interface GoogleAuthVerifyResponse {
  status: string;
  redirect: string;
  user: Record<string, unknown>;
  tokens: TokenPair;
}

export interface SessionStatusResponse {
  authenticated: boolean;
  user: Record<string, unknown> | null;
  tokens: TokenPair | null;
}

export const GoogleAuth = {
  startUrl: `${API_BASE}/api/v1/auth/google/`,
  getConfig: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/google/config/`);
      if (!res.ok) return { client_id: '', enabled: false };
      return (await res.json()) as { client_id: string; enabled: boolean };
    } catch {
      return { client_id: '', enabled: false };
    }
  },
  verify: async (credential: string) => {
    const res = await fetch(`${API_BASE}/api/v1/auth/google/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ credential }),
    });
    if (!res.ok) await throwForResponse(res, 'Google orqali kirishda xatolik yuz berdi.');
    return (await res.json()) as GoogleAuthVerifyResponse;
  },
};

export const SessionAuth = {
  status: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/auth/session/status/`, {
        method: 'GET',
        credentials: 'include',
      });
      if (!res.ok) return { authenticated: false, user: null, tokens: null } as SessionStatusResponse;
      return (await res.json()) as SessionStatusResponse;
    } catch {
      return { authenticated: false, user: null, tokens: null } as SessionStatusResponse;
    }
  },
};

// ---------------------------------------------------------------------------
// React SPA API (/api/v1/ — apps/webapi, JWT via api())
// ---------------------------------------------------------------------------

export const Games = {
  hub: () => api<{
    games: Record<string, unknown>[];
    scores: Record<string, unknown>[];
    stats: { total_xp: number; total_coins: number };
    recent_badges: { name: string; emoji: string }[];
    leaderboard: Record<string, unknown>[];
  }>('/api/v1/games/'),
  leaderboard: () => api<{ leaderboard: Record<string, unknown>[]; my_stats: unknown }>('/api/v1/games/leaderboard/'),
  play: (slug: string, level?: number) =>
    api<{
      game: Record<string, unknown>;
      level: { id: number; title: string; difficulty: number; hint: string; time_limit_seconds: number };
      levels: { id: number; title: string; difficulty: number }[];
      content: Record<string, unknown>;
      my_score: Record<string, unknown> | null;
    }>(`/api/v1/games/${slug}/play/${level ? `?level=${level}` : ''}`),
  check: (slug: string, payload: Record<string, unknown>) =>
    api<{
      is_correct: boolean;
      combo: number;
      answer: Record<string, unknown>;
      xp_earned: number;
      coins_earned: number;
      total_xp: number;
      total_coins: number;
      streak: number;
      new_badges: { name: string; emoji: string }[];
    }>(`/api/v1/games/${slug}/check/`, { method: 'POST', body: JSON.stringify(payload) }),
};

export interface CohortAnalyticsResponse {
  total_onboarded: number;
  segmentation: {
    national_certificate: { count: number; percentage: number; label: string };
    attestation: { count: number; percentage: number; label: string };
    undecided: { count: number; percentage: number; label: string };
  };
  avg_placement_score: number;
  timeline_breakdown: {
    months_1: { count: number; label: string };
    months_3: { count: number; label: string };
    months_6: { count: number; label: string };
  };
}

export interface PanelDashboardResponse {
  tests: { total: number; published: number; draft: number; archived: number };
  questions: number;
  essay_topics: number;
  users: { total: number; active: number; blocked: number };
  new_users_today: number;
  attempts: { total: number; today: number };
  essays: { total: number; pending_ai: number; awaiting_review: number };
  pending_payments: number;
  active_subscriptions: number;
  role_breakdown: { key: string; count: number }[];
  subject_breakdown?: PanelSubjectBreakdownItem[];
  recent_tests: Record<string, unknown>[];
  recent_topics: Record<string, unknown>[];
  cohort_analytics?: CohortAnalyticsResponse;
}

export interface PanelSubjectBreakdownItem {
  subject: string;
  students: number;
  onboarded: number;
  exam_targets: { key: string; count: number }[];
  groups: number;
  tests: number;
  published_tests: number;
  attempts: number;
}

export interface PlacementQuestion {
  id: number;
  text: string;
  passage?: string;
  choices: Array<{ id: number; text: string }>;
}

export interface PlacementQuizResponse {
  ok: boolean;
  target: string;
  time_limit_seconds: number;
  total_questions: number;
  questions: PlacementQuestion[];
}

export interface PlacementSubmitPayload {
  target: string;
  target_timeline_months: number;
  target_grade: string;
  answers: Array<{ question_id: number; selected_choice_id: number }>;
}

export interface PlacementSubmitResponse {
  ok: boolean;
  score: number;
  total: number;
  percentage: number;
  initial_level: string;
  target: string;
  target_timeline_months: number;
  target_grade: string;
  daily_plan: {
    schedule_label?: string;
    tests_per_day?: number;
    essays_per_week?: number;
    daily_minutes?: number;
    focus_areas?: string[];
    recommended_actions?: Array<{ title: string; badge: string; link: string }>;
    advice?: string;
  };
  onboarding_completed: boolean;
  message?: string;
}

export const PlacementQuiz = {
  get: (target = 'national_certificate') =>
    api<PlacementQuizResponse>(`/api/v1/tests/placement-quiz/?target=${encodeURIComponent(target)}`),
  submit: (payload: PlacementSubmitPayload) =>
    api<PlacementSubmitResponse>('/api/v1/tests/placement-quiz/submit/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export interface PanelAiMetricsResponse {
  total_calls: number;
  total_cost_usd: number;
  features: Record<
    string,
    {
      circuit_open: boolean;
      recent_failures: number;
      usage?: { calls?: number; success?: number; failures?: number; cost_usd?: number; avg_latency_ms?: number };
    }
  >;
}

export interface PanelUser {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
  role: string;
  is_active: boolean;
  is_superuser: boolean;
  center: string;
  branch: string;
  date_joined: string;
  plan: string;
  subscription_expires_at: string | null;
  subscription_active: boolean;
  telegram_status?: 'unlinked' | 'unverified' | 'verified';
  telegram_linked?: boolean;
  telegram_username?: string;
  teacher_quota?: { pro: number; premium: number } | null;
  anonymized_at?: string | null;
  is_system_account?: boolean;
}

export type AccountLifecycleAction = 'archive' | 'restore' | 'revoke_sessions';
export type AccountResolution = AccountLifecycleAction | 'anonymize' | 'reassign' | 'telegram' | 'transfer';

export interface AccountDeletionPreview {
  eligible: boolean;
  code: string;
  impact: { groups: number; tests: number; assignments: number; students: number };
  dependencies: {
    type: string; count: number; policy: string;
    can_remove: boolean; can_transfer: boolean; can_anonymize: boolean;
  }[];
  actions: AccountResolution[];
  system: { kind: 'arena'; fallback_enabled: boolean } | null;
}

export interface AccountAnonymizationReview {
  eligible: boolean;
  code: 'eligible' | 'protected_account' | 'already_anonymized' | 'owns_resources' | 'system_account';
  owned: { groups: number; tests: number; courses: number };
  retained: { attempts: number; results: number; submissions: number; payments: number };
}

export interface TeacherReassignmentPreview {
  owned: { groups: number; tests: number; courses: number };
  candidates: { id: number; name: string; email: string }[];
}

export interface ManagedPerson {
  id: number;
  name: string;
  email: string;
  role: string;
}

export interface AdminAttemptRow {
  id: number;
  status: string;
  started_at: string;
  completed_at: string | null;
  voided_at: string | null;
  student: { id: number; name: string; email: string };
  score: string | null;
  max_score: string | null;
  percentage: string | null;
  grading_status: string | null;
}

export interface AdminAttemptPage {
  test: { id: number; title: string };
  results: AdminAttemptRow[];
  page: number;
  total_pages: number;
  total: number;
}

export interface AdminAttemptReview {
  attempt: {
    id: number; status: string; voided_at: string | null; void_reason: string; started_at: string; completed_at: string | null;
    student: { id: number; name: string }; test: { id: number; title: string; subject: string };
  };
  result: Record<string, string | number | boolean> | null;
  answers: { question_id: number; position: number; question: string; type: string; selected: string[]; text_answer: string; is_correct: boolean | null }[];
  history: { action: string; reason: string; actor_id: number; created_at: string; details: Record<string, unknown> }[];
  can_void: boolean;
  can_regrade: boolean;
}

export interface TestManagementPlan {
  test: { id: number; title: string; status: string; subject: string };
  owner: ManagedPerson | null;
  impact: {
    questions_count: number;
    attempts_count: number;
    results_count: number;
    assignments_count: number;
    in_progress_attempts: number;
    removable_assignments: number;
    retained_assignments: number;
    classroom_link: boolean;
  };
  removable_assignments: { id: number; title: string; group: string | null; status: string }[];
  blockers: string[];
  options: Record<
    'archive' | 'restore' | 'unpublish' | 'transfer_owner' | 'new_version' | 'remove_assignments' | 'permanent_delete',
    boolean
  >;
  delete_detail: string;
  candidate_owners: ManagedPerson[];
}

/* ── Superadmin Resource Center ─────────────────────────────────────────── */
export interface ResourceCatalogueItem {
  key: string;
  count: number;
  archivable: boolean;
  transferable: boolean;
  creatable: boolean;
  create_integer_fields?: string[];
  editable: string[];
  list_fields: string[];
}
export interface ResourceRow {
  id: number;
  title: string;
  state: 'active' | 'archived' | 'draft';
  fields: Record<string, string | number | boolean | null | { id: number; label: string }>;
  editable: Record<string, string | number | boolean>;
  owner?: { id: number; label: string } | null;
  editor?: string;
  actions?: string[];
}
export interface ResourceDependency {
  category: 'removed' | 'detached' | 'reassigned' | 'selected' | 'history' | 'financial' | 'audit' | 'identity' | 'protected' | 'guard';
  model: string;
  name: string;
  links?: boolean;
  count: number;
  samples: { id: number; label: string }[];
  detail?: string;
}
export interface ResourceDeletionPlan {
  resource: string;
  id: number;
  title: string;
  state: string;
  eligible: boolean;
  confirmation: string;
  dependencies: ResourceDependency[];
  blockers: ResourceDependency[];
  remedies: string[];
  retention: string[];
  exam_records?: boolean;
  can_select_exam_records?: boolean;
  remove_assignments?: boolean;
  can_remove_assignments?: boolean;
  dependency_mode?: 'default' | 'detach' | 'reassign' | 'cascade' | string;
  reassign_to_id?: number | null;
  supported_modes?: ('default' | 'detach' | 'reassign' | 'cascade')[];
  impact_summary?: {
    affected_total: number;
    removed_count: number;
    detached_count: number;
    reassigned_count: number;
    selected_count: number;
    blocked_count: number;
    by_model: Record<string, number>;
  };
  impact_digest?: string;
  review_token?: string;
  effects?: Record<string, number>;
  recent_auth_verified?: boolean;
  reauth_required?: boolean;
  requires_password?: boolean;
}
type DestructivePayload = {
  reason: string;
  confirmation: string;
  password: string;
  exam_records?: boolean;
  remove_assignments?: boolean;
  review_token?: string;
  review_tokens?: Record<string, string>;
  dependency_mode?: string;
  reassign_to_id?: number | null;
  strict_review?: boolean;
  purge_finance_and_audit?: boolean;
};
const rcBase = (key: string) => `/api/v1/panel/resources/${encodeURIComponent(key)}`;
const postJson = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) });

export const Resources = {
  search: (query: string) => api.get<{ results: Record<string, { count: number; results: ResourceRow[] }> }>(
    `/api/v1/panel/resources/search/?q=${encodeURIComponent(query)}`,
  ),
  detail: (key: string, id: number) => api.get<ResourceRow & {
    audit: { actor_id: number; action: string; reason: string; created_at: string }[];
  }>(`${rcBase(key)}/${id}/`),
  catalogue: () => api<{ resources: ResourceCatalogueItem[] }>('/api/v1/panel/resources/'),
  list: (key: string, params: { q?: string; state?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') sp.set(k, String(v)); });
    return api<{ count: number; page: number; page_size: number; results: ResourceRow[] }>(`${rcBase(key)}/?${sp}`);
  },
  create: (key: string, fields: Record<string, unknown>, reason: string) =>
    api<ResourceRow>(`${rcBase(key)}/`, postJson({ fields, reason })),
  update: (key: string, id: number, fields: Record<string, unknown>, reason: string) =>
    api<ResourceRow>(`${rcBase(key)}/${id}/`, { method: 'PATCH', body: JSON.stringify({ fields, reason }) }),
  setState: (key: string, id: number, action: 'archive' | 'restore', reason: string) =>
    api<ResourceRow>(`${rcBase(key)}/${id}/${action}/`, postJson({ reason })),
  owners: (key: string, id: number, q = '') =>
    api<{ owners: { id: number; label: string; role: string }[] }>(`${rcBase(key)}/${id}/transfer/?q=${encodeURIComponent(q)}`),
  transfer: (key: string, id: number, ownerId: number, reason: string) =>
    api<ResourceRow>(`${rcBase(key)}/${id}/transfer/`, postJson({ owner_id: ownerId, reason })),
  action: (key: string, id: number, name: string, reason: string) =>
    api<{ outcome: Record<string, unknown> }>(`${rcBase(key)}/${id}/actions/${encodeURIComponent(name)}/`, postJson({ reason })),
  confirmAction: (key: string, id: number, name: string, payload: DestructivePayload) =>
    api<{ outcome: Record<string, unknown> }>(`${rcBase(key)}/${id}/actions/${encodeURIComponent(name)}/`, postJson(payload)),
  deletionPlan: (
    key: string,
    id: number,
    examRecordsOrOpts: boolean | {
      examRecords?: boolean;
      assignments?: boolean;
      dependencyMode?: string;
      reassignToId?: number | null;
    } = false,
    assignments = false,
  ) => {
    const opts = typeof examRecordsOrOpts === 'object' && examRecordsOrOpts !== null
      ? examRecordsOrOpts
      : { examRecords: examRecordsOrOpts, assignments };
    const sp = new URLSearchParams({
      exam_records: String(Number(Boolean(opts.examRecords))),
      remove_assignments: String(Number(Boolean(opts.assignments))),
    });
    if (opts.dependencyMode && opts.dependencyMode !== 'default') {
      sp.set('dependency_mode', opts.dependencyMode);
    }
    if (opts.reassignToId) {
      sp.set('reassign_to_id', String(opts.reassignToId));
    }
    return api<ResourceDeletionPlan>(`${rcBase(key)}/${id}/delete/?${sp.toString()}`);
  },
  remove: (key: string, id: number, payload: DestructivePayload) =>
    api<{ deleted: boolean; plan?: ResourceDeletionPlan }>(`${rcBase(key)}/${id}/delete/`, postJson(payload)),
  bulkReview: (
    key: string,
    ids: number[],
    examRecordsOrOpts: boolean | {
      examRecords?: boolean;
      removeAssignments?: boolean;
      dependencyMode?: string;
      reassignToId?: number | null;
    } = false,
    removeAssignments = false,
  ) => {
    const opts = typeof examRecordsOrOpts === 'object' && examRecordsOrOpts !== null
      ? examRecordsOrOpts
      : { examRecords: examRecordsOrOpts, removeAssignments };
    return api<{
      resource?: string;
      selected: number;
      found?: number;
      eligible: number[];
      confirmation: string;
      exam_records?: boolean;
      remove_assignments?: boolean;
      dependency_mode?: string;
      review_tokens?: Record<string, string>;
      reviews?: (Pick<ResourceDeletionPlan, 'id' | 'title' | 'dependencies' | 'blockers' | 'effects' | 'impact_summary' | 'impact_digest'> & {
        state?: string;
        eligible?: boolean;
        review_token?: string;
      })[];
      retained: { id: number; title: string; state: string; blockers: { category: string; name: string; count: number; detail: string }[] }[];
    }>(`${rcBase(key)}/bulk-review/`, postJson({
      ids,
      exam_records: Boolean(opts.examRecords),
      remove_assignments: Boolean(opts.removeAssignments),
      ...(opts.dependencyMode ? { dependency_mode: opts.dependencyMode } : {}),
      ...(opts.reassignToId ? { reassign_to_id: opts.reassignToId } : {}),
    }));
  },
  bulkDelete: (key: string, payload: DestructivePayload & { ids: number[]; archived_only: boolean }) =>
    api<{ deleted: number; deleted_ids?: number[]; retained: { id: number; reason: string }[] }>(`${rcBase(key)}/bulk-delete/`, postJson(payload)),
  bulkAction: (key: string, payload: { ids: number[]; action: 'archive' | 'restore' | 'transfer'; owner_id?: number; reason: string }) =>
    api<{ action: string; count: number; succeeded_ids: number[]; skipped: { id: number; reason: string; detail?: string }[] }>(
      `${rcBase(key)}/bulk-action/`,
      postJson(payload),
    ),
  mediaCleanupScan: () => api<{
    dry_run: boolean; scanned: number; eligible: number; eligible_bytes: number; referenced: number;
    protected: number; uncertain: number; deleted: number; truncated: boolean;
    impact_digest?: string; review_token?: string;
    recent_auth_verified?: boolean; reauth_required?: boolean; requires_password?: boolean;
    samples: { eligible: string[]; uncertain: string[]; errors: string[] };
  }>('/api/v1/panel/media-cleanup/'),
  mediaCleanupExecute: (payload: {
    min_age_days?: number; limit?: number; reason: string; confirmation: string; password: string;
    review_token?: string; require_review_token?: boolean; selected_files?: string[];
  }) =>
    api<{ dry_run: boolean; deleted: number; errors: number; samples: { eligible: string[]; uncertain: string[]; errors: string[] } }>(
      '/api/v1/panel/media-cleanup/',
      postJson(payload),
    ),
};

export const Panel = {
  dashboard: () => api<PanelDashboardResponse>('/api/v1/panel/dashboard/'),
  aiMetrics: () => api<PanelAiMetricsResponse>('/api/v1/panel/ai-metrics/'),
  cohorts: () => api<CohortAnalyticsResponse>('/api/v1/panel/analytics/cohorts/'),
  tests: (
    qOrParams: string | { q?: string; status?: string; subject?: string; audience?: string; creator_id?: string; page?: number; page_size?: number } = '',
    status = '',
  ) => {
    let qs = '';
    if (typeof qOrParams === 'object' && qOrParams !== null) {
      const sp = new URLSearchParams();
      if (qOrParams.q) sp.set('q', qOrParams.q);
      if (qOrParams.status) sp.set('status', qOrParams.status);
      if (qOrParams.subject) sp.set('subject', qOrParams.subject);
      if (qOrParams.audience) sp.set('audience', qOrParams.audience);
      if (qOrParams.creator_id) sp.set('creator_id', qOrParams.creator_id);
      if (qOrParams.page) sp.set('page', String(qOrParams.page));
      if (qOrParams.page_size) sp.set('page_size', String(qOrParams.page_size));
      qs = sp.toString() ? `?${sp.toString()}` : '';
    } else {
      const sp = new URLSearchParams();
      if (qOrParams) sp.set('q', qOrParams);
      if (status) sp.set('status', status);
      qs = sp.toString() ? `?${sp.toString()}` : '';
    }
    return api<{
      results: Record<string, unknown>[];
      authors?: { id: number; first_name: string; last_name: string; email: string }[];
      statuses: { value: string; label: string }[];
      stats?: {
        total_count: number;
        published_count: number;
        draft_count: number;
        archived_count: number;
        attempted_count: number;
      };
      total?: number;
      page?: number;
      page_size?: number;
      total_pages?: number;
    }>(`/api/v1/panel/tests/${qs}`);
  },
  duplicateTest: (id: number | string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/duplicate/`, { method: 'POST' }),
  archiveTest: (id: number | string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/archive/`, { method: 'POST' }),
  restoreTest: (id: number | string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/restore/`, { method: 'POST' }),
  unpublishTest: (id: number | string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/unpublish/`, { method: 'POST' }),
  setTestStatus: (id: number | string, status: string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/status/`, { method: 'POST', body: JSON.stringify({ status }) }),
  bulkPreviewTests: (testIds: (number | string)[], action: string) =>
    api<{
      action: string;
      total_selected: number;
      drafts_count: number;
      published_count: number;
      archived_count: number;
      has_assignments_count: number;
      has_attempts_count: number;
      safe_to_delete_count: number;
      blocked_from_delete_count: number;
      retained_count: number;
      blocked_tests: {
        id: number;
        title: string;
        status: string;
        attempts_count: number;
        assignments_count: number;
        reason: string;
      }[];
    }>('/api/v1/panel/tests/bulk-preview/', {
      method: 'POST',
      body: JSON.stringify({ test_ids: testIds, action }),
    }),
  bulkActionTests: (testIds: (number | string)[], action: string) =>
    api<Record<string, unknown>>('/api/v1/panel/tests/bulk/', {
      method: 'POST',
      body: JSON.stringify({ test_ids: testIds, action }),
    }),
  createTest: (payload: Record<string, unknown>) =>
    api<Record<string, unknown>>('/api/v1/panel/tests/', { method: 'POST', body: JSON.stringify(payload) }),
  updateTest: (id: number | string, payload: Record<string, unknown>) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteTest: (id: number | string, force = false) =>
    api<ForceDeleteResponse | unknown>(`/api/v1/panel/tests/${id}/${force ? '?force=true' : ''}`, { method: 'DELETE' }),
  deleteUser: (id: number | string, force = true) =>
    api<ForceDeleteResponse>(`/api/v1/panel/users/${id}/${force ? '?force=true' : ''}`, { method: 'DELETE' }),
  forceDelete: (entityType: string, id: number | string, reason?: string) =>
    api<ForceDeleteResponse>(`/api/v1/panel/force-delete/${encodeURIComponent(entityType)}/${id}/?force=true`, {
      method: 'DELETE',
      body: reason ? JSON.stringify({ force: true, reason }) : JSON.stringify({ force: true }),
    }),
  permanentDeletionPreview: (id: number, force = false) => api<{
    eligible: boolean;
    detail: string;
    review_token?: string;
    impact: { questions_count: number; attempts_count: number; results_count: number; assignments_count: number };
  }>(`/api/v1/panel/tests/${id}/permanent-delete/${force ? '?force=1' : ''}`),
  permanentlyDeleteTest: (id: number, payload: { reason: string; confirmation: string; password: string; review_token?: string; force?: boolean }) =>
    api<void>(`/api/v1/panel/tests/${id}/permanent-delete/`, { method: 'POST', body: JSON.stringify(payload) }),
  testAttempts: (id: number | string, params: { status?: string; q?: string; page?: number } = {}) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') sp.set(k, String(v)); });
    return api<AdminAttemptPage>(`/api/v1/panel/tests/${id}/attempts/?${sp.toString()}`);
  },
  attemptReview: (id: number) => api<AdminAttemptReview>(`/api/v1/panel/attempts/${id}/`),
  attemptAction: (id: number, payload: { action: 'void' | 'regrade'; reason: string; confirmation: string; password: string; notify: boolean }) =>
    api<{ review: AdminAttemptReview }>(`/api/v1/panel/attempts/${id}/`, { method: 'POST', body: JSON.stringify(payload) }),
  correctAnswerKey: (testId: number | string, questionId: number | string, payload: {
    correct_choice_ids?: number[]; correct_text?: string; reason: string; confirmation: string; password: string; notify: boolean;
  }) => api<{ regraded: number; changed: number }>(`/api/v1/panel/tests/${testId}/questions/${questionId}/correct-key/`, {
    method: 'POST', body: JSON.stringify(payload),
  }),
  testManagement: (id: number) => api<TestManagementPlan>(`/api/v1/panel/tests/${id}/management/`),
  transferTestOwner: (id: number, payload: { owner_id: number; reason: string }) =>
    api<TestManagementPlan>(`/api/v1/panel/tests/${id}/transfer-owner/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  removeTestAssignments: (id: number, payload: { reason: string; confirmation: string; password: string }) =>
    api<{ outcome: { removed: number; retained: number; detached_group: boolean }; plan: TestManagementPlan }>(
      `/api/v1/panel/tests/${id}/remove-assignments/`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  accountAnonymization: (id: number) => api<AccountAnonymizationReview>(`/api/v1/panel/users/${id}/anonymize/`),
  anonymizeAccount: (id: number, payload: { reason: string; confirmation: string; password: string }) =>
    api<unknown>(`/api/v1/panel/users/${id}/anonymize/`, { method: 'POST', body: JSON.stringify(payload) }),
  teacherReassignment: (id: number) =>
    api<TeacherReassignmentPreview>(`/api/v1/panel/users/${id}/reassign-resources/`),
  reassignTeacherResources: (id: number, payload: { destination_id: number; reason: string }) =>
    api<unknown>(`/api/v1/panel/users/${id}/reassign-resources/`, { method: 'POST', body: JSON.stringify(payload) }),
  accountDeletionPreview: (id: number, force = false, purgeFinanceAndAudit = false) => api<AccountDeletionPreview & {
    impact_digest?: string;
    review_token?: string;
    force?: boolean;
    purge_finance_and_audit?: boolean;
    recent_auth_verified?: boolean;
    reauth_required?: boolean;
    requires_password?: boolean;
  }>(`/api/v1/panel/users/${id}/permanent-delete/${force || purgeFinanceAndAudit ? `?force=1${purgeFinanceAndAudit ? '&purge_finance_and_audit=1' : ''}` : ''}`),
  accountLifecycle: (payload: { ids: number[]; action: AccountLifecycleAction; reason: string; confirmation: string; password: string }) =>
    api<{ updated: number }>('/api/v1/panel/users/lifecycle/', { method: 'POST', body: JSON.stringify(payload) }),
  permanentlyDeleteAccount: (id: number, payload: { reason: string; confirmation: string; password: string; review_token?: string; force?: boolean; purge_finance_and_audit?: boolean }) =>
    api<void>(`/api/v1/panel/users/${id}/permanent-delete/`, { method: 'POST', body: JSON.stringify(payload) }),
  createUser: (payload: {
    email: string;
    password: string;
    role: string;
    first_name?: string;
    last_name?: string;
    phone?: string;
    reason: string;
    is_staff?: boolean;
    is_superuser?: boolean;
  }) => api<PanelUser>('/api/v1/panel/users/', { method: 'POST', body: JSON.stringify(payload) }),
  retireServiceAccount: (
    id: number,
    payload: { replacement_email?: string; reason: string; confirmation: string; password: string },
  ) =>
    api<{ retired_user_id: number; replacement_user_id?: number | null; deactivated: boolean; revoked_sessions?: number }>(
      `/api/v1/panel/users/${id}/retire-service-account/`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  setStatus: (id: number | string, status: string) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${id}/status/`, {
      method: 'POST',
      body: JSON.stringify({ status }),
    }),
  questions: (testId: number | string) =>
    api<{
      test: Record<string, unknown>;
      results: Record<string, unknown>[];
      content_lock?: { code: string; attempts: { in_progress: number; total: number } } | null;
    }>(
      `/api/v1/panel/tests/${testId}/questions/`,
    ),
  visibilityAudit: () =>
    api<{
      total_public_studio_tests?: number;
      total_public_tests?: number;
      tests: {
        id: number;
        title: string;
        owner_name: string;
        owner_email: string;
        learning_center_id: number | null;
        learning_center_name: string | null;
        active_assignments?: number;
        active_assignments_count?: number;
        existing_attempts?: number;
        existing_attempts_count?: number;
        results_count?: number;
        access_policy?: string;
        current_audience_mode?: string;
        current_access_type?: string;
        proposed_access_policy?: string;
        proposed_audience_mode?: string;
      }[];
    }>('/api/v1/panel/tests/visibility-audit/'),
  applyVisibilityAudit: (testIds: number[], targetMode = 'GROUP_ONLY') =>
    api<{
      updated_count: number;
      target_mode: string;
      updated_test_ids: number[];
    }>('/api/v1/panel/tests/visibility-audit/apply/', {
      method: 'POST',
      body: JSON.stringify({ test_ids: testIds, target_mode: targetMode }),
    }),
  createQuestion: (testId: number | string, payload: Record<string, unknown>) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${testId}/questions/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateQuestion: (testId: number | string, qid: number | string, payload: Record<string, unknown>) =>
    api<Record<string, unknown>>(`/api/v1/panel/tests/${testId}/questions/${qid}/`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteQuestion: (testId: number | string, qid: number | string) =>
    api<unknown>(`/api/v1/panel/tests/${testId}/questions/${qid}/`, { method: 'DELETE' }),
  topics: (q = '', category = '') =>
    api<{ results: Record<string, unknown>[]; categories: { value: string; label: string }[] }>(
      `/api/v1/panel/topics/?q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}`,
    ),
  createTopic: (payload: Record<string, unknown>) =>
    api<Record<string, unknown>>('/api/v1/panel/topics/', { method: 'POST', body: JSON.stringify(payload) }),
  updateTopic: (id: number | string, payload: Record<string, unknown>) =>
    api<Record<string, unknown>>(`/api/v1/panel/topics/${id}/`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteTopic: (id: number | string) =>
    api<unknown>(`/api/v1/panel/topics/${id}/`, { method: 'DELETE' }),
  users: (params: Record<string, string> = {}) =>
    api<{ results: PanelUser[]; roles: { value: string; label: string }[]; centers: { id: number; name: string }[]; page: number; total_pages: number; total: number }>(
      `/api/v1/panel/users/?${new URLSearchParams(params).toString()}`,
    ),
  setRole: (id: number | string, role: string) =>
    api<Record<string, unknown>>(`/api/v1/panel/users/${id}/role/`, {
      method: 'POST',
      body: JSON.stringify({ role }),
    }),
  updateUser: (id: number, changes: { first_name?: string; last_name?: string; role?: string }) =>
    api<PanelUser>(`/api/v1/panel/users/${id}/`, { method: 'PATCH', body: JSON.stringify(changes) }),
  setUserActive: (id: number, active: boolean) =>
    api<PanelUser>(`/api/v1/panel/users/${id}/block/`, { method: 'POST', body: JSON.stringify({ active }) }),
  studentTransferOptions: (id: number) =>
    api<{ memberships: { id: number; name: string }[]; destinations: { id: number; name: string }[] }>(`/api/v1/panel/users/${id}/transfer-classroom/`),
  transferStudent: (id: number, sourceId: number, destinationId: number, reason: string) =>
    api<void>(`/api/v1/panel/users/${id}/transfer-classroom/`, {
      method: 'POST', body: JSON.stringify({ source_id: sourceId, destination_id: destinationId, reason }),
    }),
  disconnectTelegram: (id: number, reason: string) => api<PanelUser>(`/api/v1/panel/users/${id}/disconnect-telegram/`, {
    method: 'POST', body: JSON.stringify({ reason }),
  }),
  allocateTeacherQuota: (id: number, payload: { quota_type: string; amount: number; reason: string; request_id: string }) =>
    api<{ message: string }>(`/api/v1/panel/teachers/${id}/allocate-quota/`, { method: 'POST', body: JSON.stringify(payload) }),
  grantSubscription: (id: number, payload: { plan_type: string; days: number; reason: string; request_id: string }) =>
    api<{ status: string; message: string; user: PanelUser }>(
      `/api/v1/panel/users/${id}/grant-subscription/`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),
  subscriptionHistory: (id: number) => api<{
    history: { action: string; created_at: string; details: { plan?: string; reason?: string } }[];
    verified_payments: { id: number; plan_name: string; amount: string; currency: string; status: 'completed' | 'refunded'; created_at: string }[];
  }>(`/api/v1/panel/users/${id}/subscription/`),
  revokeSubscription: (id: number, reason: string) => api<PanelUser>(`/api/v1/panel/users/${id}/subscription/`, {
    method: 'POST', body: JSON.stringify({ reason }),
  }),
  groups: () => api<{ results: PanelGroupItem[] }>('/api/v1/panel/groups/'),
  createGroup: (payload: { name: string; subject: string; teacher_id: number; monthly_fee?: number }) =>
    api<PanelGroupItem & { message?: string }>('/api/v1/panel/groups/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  teachers: () => api<{ results: PanelTeacherItem[] }>('/api/v1/panel/teachers/'),
  attendance: () => api<{ results: PanelAttendanceItem[] }>('/api/v1/panel/attendance/'),
  exportAttendanceUrl: '/api/v1/panel/attendance/export/',
};

export interface PanelGroupItem {
  id: number;
  name: string;
  subject: 'uzbek' | 'english';
  subject_display: string;
  teacher_id: number;
  teacher_name: string;
  teacher_email: string;
  student_count: number;
  invite_code: string;
  monthly_fee: number;
  created_at: string;
}

export interface PanelTeacherItem {
  id: number;
  full_name: string;
  email: string;
  role: string;
}

export interface PanelAttendanceSessionItem {
  id: number;
  lesson_date: string;
  status: string;
  present: number;
  late: number;
  absent: number;
}

export interface PanelAttendanceItem {
  group_id: number;
  group_name: string;
  subject: string;
  subject_display: string;
  teacher_name: string;
  student_count: number;
  total_sessions: number;
  present_count: number;
  late_count: number;
  absent_count: number;
  attendance_rate: number;
  recent_sessions: PanelAttendanceSessionItem[];
}

/**
 * One commercial quota bucket from GET /api/v1/billing/entitlement/.
 * `unlimited: true` means the plan does not meter this operation, so both
 * `limit` and `remaining` are null. A null `limit` with `unlimited: false`
 * means "not configured by an administrator" — which is NOT the same as zero
 * remaining, so it must never be rendered as 0.
 */
export interface UsageBucket {
  unlimited: boolean;
  limit: number | null;
  used: number;
  remaining: number | null;
}

/**
 * Effective entitlement + remaining allowances for the signed-in student.
 * `source` is the precedence chain that produced the entitlement:
 * override → sponsored → subscription → default.
 */
export interface ForceDeleteResponse {
  deleted: boolean;
  entity: string;
  id: number;
  cascade_deleted: Record<string, number>;
}

export interface EssayPeriodQuota {
  plan_type: string;
  unlimited: boolean;
  locked: boolean;
  limit: number | null;
  used: number;
  remaining: number | null;
  window_start: string | null;
  window_end: string | null;
}

export interface BillingEntitlement {
  source: 'override' | 'sponsored' | 'subscription' | 'default' | string;
  plan_type: string | null;
  plan_name: string;
  /** An administrator set a manual limit for this student (shown next to the plan, not instead of it). */
  custom_limit?: boolean;
  is_sponsored: boolean;
  is_paid: boolean;
  expires_at: string | null;
  period_start: string;
  period_end: string;
  image_essay: UsageBucket;
  text_essay: UsageBucket;
  test: UsageBucket;
  text_cooldown_seconds: number;
  text_cooldown_until: string | null;
  can_submit_image_essay: boolean;
  can_submit_text_essay: boolean;
  can_start_test: boolean;
  essay_quota?: EssayPeriodQuota;
  can_use_ai_explain?: boolean;
}

/** Plan shape returned by /api/v1/billing/plans/ (mirrors SubscriptionPlanSerializer). */
export interface BillingPlan {
  id: number;
  name: string;
  plan_type: string;
  description?: string;
  price_monthly?: number | string;
  price_yearly?: number | string;
  max_tests_per_day?: number;
  max_essays_per_week?: number;
  unlimited_tests?: boolean;
  unlimited_essays?: boolean;
  detailed_analytics?: boolean;
  pdf_certificate?: boolean;
  priority_support?: boolean;
  /** Canonical plan code (aliases plan_type on the backend). */
  code?: string;
  price_uzs?: number;
  display_order?: number;
  duration_days?: number;
  image_essay_weekly_limit?: number | null;
  text_essay_weekly_limit?: number | null;
  text_essay_cooldown_hours?: number | null;
  test_limit?: number | null;
  is_unlimited_image_essays?: boolean;
  is_unlimited_text_essays?: boolean;
  is_unlimited_tests?: boolean;
  is_public?: boolean;
}

export const Billing = {
  plans: () =>
    api<{ results: BillingPlan[]; my_plan_id: number | null }>('/api/v1/billing/plans/'),
  my: () =>
    api<{ subscription: Record<string, unknown> | null; history: Record<string, unknown>[] }>(
      '/api/v1/billing/my/',
    ),
  subscribeInfo: (planId: number | string) =>
    api<Record<string, unknown>>(`/api/v1/billing/subscribe/${planId}/`),
  cancel: () => api<Record<string, unknown>>('/api/v1/billing/cancel/', { method: 'POST' }),
  status: () => sessionApi<Record<string, unknown>>('/subscribe/api/status/'),
  /** Server-calculated plan + remaining usage for the current student. */
  entitlement: () => api<BillingEntitlement>('/api/v1/billing/entitlement/'),
};

export interface PlanInfoItem {
  name: string;
  price: number;
  label: string;
}

export interface CardInfoResponse {
  card_number: string;
  card_holder: string;
  starter_price: number;
  pro_price?: number;
  premium_price: number;
  plans?: {
    starter: PlanInfoItem;
    pro: PlanInfoItem;
    premium: PlanInfoItem;
  };
}

export interface PaymentReceiptItem {
  id: number;
  plan: 'starter' | 'pro' | 'premium';
  amount: number | string;
  expected_amount?: number | string | null;
  reference_code: string;
  receipt_image: string;
  receipt_image_url: string;
  status: 'pending' | 'approved' | 'rejected';
  source: 'web' | 'bot';
  admin_note: string | null;
  user_name: string;
  user_email: string;
  created_at: string;
  updated_at: string;
}

export interface CardDetailsResponse {
  card_number: string;
  card_holder: string;
  starter_price: number;
  pro_price: number;
  premium_price: number;
  tariffs?: {
    id: string;
    code: string;
    name: string;
    price: number;
    label: string;
  }[];
  plans?: Record<string, { name: string; price: number; label: string }>;
}

export const BillingApi = {
  cardDetails: () => api<CardDetailsResponse>('/api/v1/billing/card-details/'),
  uploadReceipt: (tariff: string, file: File, amount?: number) => {
    const fd = new FormData();
    fd.append('tariff', tariff);
    fd.append('plan', tariff.toLowerCase());
    fd.append('receipt_image', file);
    if (amount) fd.append('amount', String(amount));
    return api<PaymentReceiptItem>('/api/v1/billing/upload-receipt/', {
      method: 'POST',
      body: fd,
    });
  },
  reviewReceipt: (receiptId: number, action: 'approve' | 'reject', note?: string) => {
    return api<{ success: boolean; status: string; receipt_id: number; detail: string }>(
      `/api/v1/billing/receipts/${receiptId}/review/`,
      {
        method: 'POST',
        body: JSON.stringify({ action, note }),
      }
    );
  },
  myReceipts: () => api<{ results: PaymentReceiptItem[] }>('/api/v1/billing/my-receipts/'),
  panelReceipts: (params?: { status?: string; q?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set('status', params.status);
    if (params?.q) sp.set('q', params.q);
    if (params?.page) sp.set('page', String(params.page));
    if (params?.page_size) sp.set('page_size', String(params.page_size));
    return api<{ results: PaymentReceiptItem[]; page: number; page_size: number; total: number; total_pages: number }>(
      `/api/v1/panel/billing/receipts/?${sp.toString()}`
    );
  },
  voucherGenerate: (body: { plan: string; count?: number; duration_days?: number; expires_at?: string }) => {
    return api<{ batch_id: string; count: number; codes: string[]; plan: string }>(
      '/api/v1/payments/vouchers/generate/',
      { method: 'POST', body: JSON.stringify(body) }
    );
  },
  voucherList: (params?: { status?: string; batch_id?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set('status', params.status);
    if (params?.batch_id) sp.set('batch_id', params.batch_id);
    return api<{ results: Array<{
      id: number; code_suffix: string; plan_code: string; duration_days: number | null;
      batch_id: string; status: string; expires_at: string | null;
      redeemed_by: number | null; redeemed_by_email: string; redeemed_at: string | null;
      created_at: string;
    }>}>(`/api/v1/payments/vouchers/?${sp.toString()}`);
  },
  voucherRevoke: (code: string) => {
    return api<{ success: boolean; detail: string }>(
      '/api/v1/payments/vouchers/revoke/',
      { method: 'POST', body: JSON.stringify({ code }) }
    );
  },
};

export const PaymentsApi = {
  cardInfo: () => api<CardInfoResponse>('/api/v1/payments/card-info/'),
  uploadReceipt: (plan: 'starter' | 'pro' | 'premium', file: File, amount?: number) => {
    const fd = new FormData();
    fd.append('plan', plan);
    fd.append('receipt_image', file);
    if (amount) fd.append('amount', String(amount));
    return api<PaymentReceiptItem>('/api/v1/payments/receipts/', {
      method: 'POST',
      body: fd,
    });
  },
  redeemVoucher: (code: string) => {
    return api<{ success: boolean; detail: string; plan?: string; expires_at?: string }>(
      '/api/v1/payments/vouchers/redeem/',
      {
        method: 'POST',
        body: JSON.stringify({ code }),
      },
    );
  },
  myReceipts: () => api<{ results: PaymentReceiptItem[] }>('/api/v1/payments/my-receipts/'),
  verifyReceipt: (plan: 'starter' | 'pro' | 'premium', file: File) => {
    const fd = new FormData();
    fd.append('plan_type', plan);
    fd.append('receipt_image', file);
    return api<{
      success: boolean;
      message: string;
      is_banned?: boolean;
      plan_type?: string;
      amount?: number;
      transaction_id?: string;
    }>('/api/v1/subscriptions/verify-receipt/', {
      method: 'POST',
      body: fd,
    });
  },
};

/**
 * Attendance + group essay reporting (apps/attendance, apps/essays/group_reports).
 *
 * Status vocabulary is fixed: `present` / `absent` / `late` / `excused` — the
 * Uzbek labels are Keldi / Kelmadi / Kechikdi / Sababli.
 */
export type AttendanceStatus = 'present' | 'absent' | 'late' | 'excused';

export interface AttendanceRosterRow {
  student_id: number;
  name: string;
  record_id: number | null;
  /** `null` means the teacher has not marked this student yet. */
  status: AttendanceStatus | null;
  status_label: string;
  late_minutes: number;
  note: string;
  marked: boolean;
}

export interface AttendanceSessionSummary {
  session_id: number;
  group_id: number;
  group_name: string;
  lesson_date: string;
  time_label: string;
  status: 'draft' | 'finalized' | 'cancelled' | string;
  status_label: string;
  roster_size: number;
  marked: number;
  unmarked: number;
  present: number;
  late: number;
  absent: number;
  excused: number;
  attended: number;
}

export interface AttendanceSessionDetail extends AttendanceSessionSummary {
  roster: AttendanceRosterRow[];
}

export interface AttendanceReport {
  group_id?: number;
  group_name: string;
  start?: string;
  end?: string;
  roster_size: number;
  sessions_total: number;
  finalized_sessions: number;
  /** Unfinished registers are reported separately and never counted as absent. */
  pending_sessions: number;
  present: number;
  late: number;
  absent: number;
  excused: number;
  unexcused_absent: number;
  attended: number;
  marked_records: number;
  /** `null` when nothing has been marked yet — not the same as 0%. */
  attendance_percentage: number | null;
  daily?: AttendanceDailyRow[];
  groups?: AttendanceGroupRow[];
}

export interface AttendanceDailyRow {
  date: string;
  present: number;
  late: number;
  absent: number;
  excused: number;
  attendance_percentage: number | null;
}

export interface AttendanceGroupRow {
  group_id: number;
  group_name: string;
  roster_size: number;
  finalized_sessions: number;
  pending_sessions: number;
  attendance_percentage: number | null;
  absent: number;
  late: number;
  excused: number;
}

export interface StudentAttendanceRecord {
  date: string;
  time: string;
  group: string;
  status: AttendanceStatus;
  status_label: string;
  late_minutes: number;
  note: string;
}

export interface StudentAttendance {
  student_id: number;
  name: string;
  present: number;
  late: number;
  absent: number;
  excused: number;
  unexcused_absent: number;
  attended: number;
  marked_records: number;
  attendance_percentage: number | null;
  recent: StudentAttendanceRecord[];
}

/** A single row from `GET school/essay-results/`. */
export interface GroupEssayResultRow {
  submission_id: number;
  student_id: number;
  student_name: string;
  topic_title: string;
  submitted_at: string | null;
  source: string;
  source_label: string;
  status: string;
  status_label: string;
  is_graded: boolean;
  is_pending: boolean;
  is_failed: boolean;
  /** Raw AI total. Distinct from `final_score` (teacher-adjusted). */
  ai_total_score: number | null;
  max_score: number;
  final_score: number | null;
  effective_score: number | null;
  /** Practice-scale conversion only — never an official Rasch result. */
  converted_practice_score: number | null;
  is_off_topic: boolean;
  teacher_review_required: boolean;
  result_url: string;
}

export interface GroupEssayResults {
  group_id: number;
  group_name: string;
  total: number;
  shown: number;
  limit: number;
  offset: number;
  graded: number;
  pending: number;
  failed: number;
  average_ai_score: number | null;
  results: GroupEssayResultRow[];
}

export interface GroupEssaySummaryRow {
  group_id: number;
  group_name: string;
  roster_size: number;
  graded: number;
  pending: number;
  failed: number;
  average_ai_score: number | null;
}

export interface GroupEssaySummary {
  days: number;
  groups: GroupEssaySummaryRow[];
}

/**
 * Extract the structured body of a failed request.
 *
 * `api()` throws an `ApiError` whose `detail` is the JSON body stringified
 * when the response has no `detail` key — which is exactly the shape the
 * attendance finalize endpoint uses for its 409 (`{ok: false, reason:
 * "unmarked_students", unmarked: [...]}`). Returns `null` when the body is not
 * parsed JSON, so callers can fall back to the plain message.
 */
export function apiErrorBody(e: unknown): Record<string, unknown> | null {
  const raw = (e as { detail?: unknown })?.detail;
  if (typeof raw !== 'string') return null;
  try {
    const parsed = JSON.parse(raw) as unknown;
    return typeof parsed === 'object' && parsed !== null
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

export interface WeeklyReportRow {
  id: number;
  group_id?: number;
  group_name?: string;
  student_id?: number;
  student_name?: string;
  period_label: string;
  version: number;
  is_current?: boolean;
  is_stale?: boolean;
  stale_reason?: string;
  status?: string;
  generated_at: string;
  text: string;
  summary: Record<string, unknown>;
}

export interface TuitionInvoice {
  id: number;
  student_id: number;
  student_name: string;
  period_label: string;
  course: string | null;
  amount_due_uzs: number;
  paid_amount_uzs: number;
  pending_amount_uzs: number;
  balance_uzs: number;
  due_date: string;
  grace_until?: string | null;
  status: string;
  status_label: string;
  awaiting_confirmation: boolean;
  payment_instructions: string;
}

export interface TuitionOverview {
  student_id: number;
  student_name: string;
  outstanding_uzs: number;
  confirmed_paid_uzs: number;
  invoices: TuitionInvoice[];
  payments: Array<Record<string, unknown>>;
  accepted_methods: Array<{ value: string; label: string }>;
}

export interface GroupStudentAnalytics {
  student_id: number;
  student_name: string;
  email: string;
  tests_count: number;
  avg_test_percentage: number;
  latest_test_grade: string;
  essays_count: number;
  avg_essay_score: number;
  tuition_status?: string;
  tuition_label?: string;
  last_active: string | null;
}

export interface GroupFullAnalyticsResponse {
  group: {
    id: number;
    name: string;
    invite_code: string;
    teacher_name: string;
    total_students: number;
  };
  summary: {
    total_tests_taken: number;
    total_essays_submitted: number;
    average_test_score: number;
    average_test_percentage: number;
    average_essay_score: number;
    bmb_distribution: Record<string, number>;
  };
  assignments_summary?: {
    active_assignments: number;
    completed_submissions: number;
    expected_submissions: number;
    completion_rate: number | null;
    overdue_count: number;
  };
  weak_tests?: Array<{
    test_id: number;
    test_title: string;
    attempts: number;
    passed: number;
    avg_percentage: number;
  }>;
  essay_insights?: {
    pending_reviews_count: number;
    pending_appeals_count: number;
    pending_join_requests_count: number;
    criterion_averages: Array<{
      criterion_id: number;
      name: string;
      avg_score: number;
      samples: number;
    }>;
  };
  students: GroupStudentAnalytics[];
}

export const School = {
  notificationPreferences: (payload?: Record<string, boolean>) =>
    api<Record<string, boolean>>('/api/v1/school/notification-preferences/', {
      method: payload ? 'PATCH' : 'GET',
      ...(payload ? { body: JSON.stringify(payload) } : {}),
    }),
  weeklyReports: () =>
    api<{ count: number; results: WeeklyReportRow[] }>('/api/v1/school/weekly-reports/'),
  weeklyReportDetail: (reportId: number | string, autoRebuild = true) =>
    api<WeeklyReportRow & { deliveries?: Array<Record<string, unknown>>; history?: Array<Record<string, unknown>> }>(
      `/api/v1/school/weekly-reports/${reportId}/${autoRebuild ? '?auto_rebuild=1' : ''}`,
    ),
  regenerateWeeklyReport: (reportId: number | string, reason: string) =>
    api<{ report: WeeklyReportRow; superseded_id: number }>(`/api/v1/school/weekly-reports/${reportId}/regenerate/`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  rebuildStaleWeeklyReports: (limit = 50, reason = 'Rebuilt stale weekly reports from dashboard') =>
    api<{ rebuilt: number; scanned: number }>('/api/v1/school/weekly-reports/rebuild-stale/', {
      method: 'POST',
      body: JSON.stringify({ limit, reason }),
    }),
  myWeeklyReports: () =>
    api<{ count: number; results: WeeklyReportRow[] }>('/api/v1/billing/weekly-reports/'),
  groups: () => api<Record<string, unknown>[]>('/api/v1/school/groups/'),
  createGroup: (payload: { name: string; description?: string }, idempotencyKey?: string) =>
    api<Record<string, unknown>>('/api/v1/school/groups/', {
      method: 'POST',
      headers: idempotencyKey ? { 'X-Idempotency-Key': idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  updateGroup: (id: number | string, payload: Record<string, unknown>) =>
    api<Record<string, unknown>>(`/api/v1/school/groups/${id}/`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteGroup: (id: number | string) =>
    api<unknown>(`/api/v1/school/groups/${id}/`, { method: 'DELETE' }),
  members: (id: number | string, payload: { add?: number[]; remove?: number[] }) =>
    api<Record<string, unknown>>(`/api/v1/school/groups/${id}/members/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  studentSearch: (q: string, groupId?: number | string) => {
    const params = new URLSearchParams({ q });
    if (groupId !== undefined && groupId !== null) params.append('group_id', String(groupId));
    return api<Record<string, unknown>[]>(`/api/v1/school/students/?${params.toString()}`);
  },
  groupAnalytics: (groupId: number | string) =>
    api<GroupFullAnalyticsResponse>(`/api/v1/school/groups/${groupId}/analytics/`),
  joinGroup: (invite_code: string) =>
    api<{ ok: boolean; message: string; group: { id: number; name: string; teacher_name: string } }>(
      '/api/v1/school/groups/join/',
      { method: 'POST', body: JSON.stringify({ invite_code }) },
    ),
  exportExcelUrl: (groupId: number | string) =>
    `${API_BASE}/api/v1/school/groups/${groupId}/export/excel/`,
  exportPdfUrl: (groupId: number | string) =>
    `${API_BASE}/api/v1/school/groups/${groupId}/export/pdf/`,

  // -- Attendance ----------------------------------------------------------
  attendanceQuickMark: (payload: {
    group_id: number | string;
    student_id: number | string;
    status: 'present' | 'late' | 'absent' | 'excused';
    lesson_date?: string;
    late_minutes?: number;
    note?: string;
  }) =>
    api<{
      ok: boolean;
      session_id: number;
      lesson_date: string;
      applied: number;
      parent_alert_scheduled: boolean;
      parent_alert_scheduled_in_minutes: number;
      summary: AttendanceSessionSummary;
      roster: AttendanceRosterRow[];
    }>('/api/v1/school/attendance/quick-mark/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  attendanceSessions: (params: {
    group_id: number | string;
    start?: string;
    end?: string;
  }) => {
    const qs = new URLSearchParams({ group_id: String(params.group_id) });
    if (params.start) qs.set('start', params.start);
    if (params.end) qs.set('end', params.end);
    return api<AttendanceSessionSummary[]>(
      `/api/v1/school/attendance/sessions/?${qs.toString()}`,
    );
  },
  attendanceSession: (sessionId: number | string) =>
    api<AttendanceSessionDetail>(`/api/v1/school/attendance/sessions/${sessionId}/`),
  /**
   * Create or resolve the register for a group/date/period. The backend is
   * idempotent per (group, lesson_date, start_time), so posting twice returns
   * the existing session instead of creating a second register.
   */
  attendanceOpenSession: (payload: {
    group_id: number | string;
    lesson_date?: string;
    start_time?: string;
    end_time?: string;
    title?: string;
  }) =>
    api<AttendanceSessionDetail>('/api/v1/school/attendance/sessions/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  attendanceMark: (
    sessionId: number | string,
    marks: Array<{
      student_id: number;
      status: AttendanceStatus;
      late_minutes?: number;
      note?: string;
    }>,
    reason = '',
  ) =>
    api<AttendanceSessionDetail>(`/api/v1/school/attendance/sessions/${sessionId}/mark/`, {
      method: 'POST',
      body: JSON.stringify({ marks, reason }),
    }),
  attendanceMarkAllPresent: (sessionId: number | string) =>
    api<AttendanceSessionDetail>(
      `/api/v1/school/attendance/sessions/${sessionId}/mark-all-present/`,
      { method: 'POST' },
    ),
  /**
   * Finalize a register. Throws with status 409 while students are unmarked;
   * the caller must confirm explicitly, then retry with
   * `mark_unmarked_as_absent: true`. Unmarked students are NEVER marked absent
   * implicitly.
   */
  attendanceFinalize: (
    sessionId: number | string,
    markUnmarkedAsAbsent = false,
  ) =>
    api<AttendanceSessionSummary>(
      `/api/v1/school/attendance/sessions/${sessionId}/finalize/`,
      {
        method: 'POST',
        body: JSON.stringify({ mark_unmarked_as_absent: markUnmarkedAsAbsent }),
      },
    ),
  attendanceReport: (params: {
    group_id: number | string;
    start?: string;
    end?: string;
    daily?: boolean;
  }) => {
    const qs = new URLSearchParams({ group_id: String(params.group_id) });
    if (params.start) qs.set('start', params.start);
    if (params.end) qs.set('end', params.end);
    if (params.daily) qs.set('daily', 'true');
    return api<AttendanceReport>(`/api/v1/school/attendance/report/?${qs.toString()}`);
  },
  attendanceOverview: () =>
    api<AttendanceReport>('/api/v1/school/attendance/report/?overview=true'),
  /**
   * One student's attendance history — teacher/admin only.
   * A parent must use parentAttendance() below: this endpoint refuses them.
   */
  studentAttendance: (studentId: number | string) =>
    api<StudentAttendance>(`/api/v1/school/attendance/students/${studentId}/`),
  /** Attendance for every child this parent is approved for, in one call. */
  parentAttendance: () =>
    api<{ children: (StudentAttendance & { relationship?: string })[] }>(
      '/api/v1/school/parent/attendance/',
    ),

  // -- Group essay results -------------------------------------------------
  groupEssayResults: (params: {
    group_id: number | string;
    student_id?: number | string;
    start?: string;
    end?: string;
    state?: 'graded' | 'pending' | 'failed';
    source?: string;
    review_required?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams({ group_id: String(params.group_id) });
    if (params.student_id) qs.set('student_id', String(params.student_id));
    if (params.start) qs.set('start', params.start);
    if (params.end) qs.set('end', params.end);
    if (params.state) qs.set('state', params.state);
    if (params.source) qs.set('source', params.source);
    if (params.review_required) qs.set('review_required', 'true');
    if (params.limit !== undefined) qs.set('limit', String(params.limit));
    if (params.offset !== undefined) qs.set('offset', String(params.offset));
    return api<GroupEssayResults>(`/api/v1/school/essay-results/?${qs.toString()}`);
  },
  groupEssaySummary: (days = 30) =>
    api<GroupEssaySummary>(`/api/v1/school/essay-summary/?overview=true&days=${days}`),
  parent: () => api<{ children: Record<string, unknown>[] }>('/api/v1/school/parent/'),
  teacher: () => api<Record<string, unknown>>('/api/v1/school/teacher/'),
  teacherHomeworks: (params?: { group_id?: number | string; active_only?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.group_id) qs.set('group_id', String(params.group_id));
    if (params?.active_only) qs.set('active_only', '1');
    const query = qs.toString();
    return api<{ results: HomeworkAssignmentItem[] }>(`/api/v1/school/teacher/homeworks/${query ? `?${query}` : ''}`);
  },
  createHomework: (payload: {
    group_id?: number;
    student_id?: number;
    title: string;
    due_date: string;
    description?: string;
    content_type?: string;
    test_id?: number;
    essay_topic_id?: number;
    vocabulary_pack_id?: number;
    lesson_id?: number;
    start_date?: string;
    time_limit?: number;
    max_attempts?: number;
    idempotency_key?: string;
  }) =>
    api<HomeworkAssignmentItem>('/api/v1/school/teacher/homeworks/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteHomework: (homeworkId: number | string) =>
    api<{ status: string; id: number }>(`/api/v1/school/teacher/homeworks/${homeworkId}/`, {
      method: 'DELETE',
    }),
  analytics: (days = 14) =>
    api<{ labels: string[]; attempts: number[]; avg_percentage: number[]; totals: Record<string, number> }>(
      `/api/v1/school/analytics/?days=${days}`,
    ),
  essayLeaderboard: () =>
    api<{ podium: Record<string, unknown>[]; rest: Record<string, unknown>[]; total_essays: number; total_students: number }>(
      '/api/v1/school/essay-leaderboard/',
    ),
  publicStats: () =>
    api<{
      totals: { tests: number; students: number; essays_graded: number };
      daily: { labels: string[]; attempts: number[]; avg: number[] };
    }>('/api/v1/school/public-stats/'),
  importStudents: (file: File) => {
    const fd = new FormData();
    fd.append('csv_file', file);
    return api<{ created: number; skipped: number; errors: unknown[] }>('/api/v1/school/import-students/', {
      method: 'POST',
      body: fd,
    });
  },
  importTestCourses: () =>
    api<{ courses: { id: number; title: string }[] }>('/api/v1/school/import-test/'),
  /** The same canonical admin course list, named for the tuition policy scope. */
  courses: () =>
    api<{ courses: { id: number; title: string }[] }>('/api/v1/school/import-test/'),
  importTest: (fd: FormData) =>
    api<Record<string, unknown>>('/api/v1/school/import-test/', { method: 'POST', body: fd }),
};

/**
 * The per-policy reminder ladder of the tuition reminder job
 * (`CourseBillingPolicy.reminder_policy`). Day offsets are relative to the due
 * date; quiet hours are whole hours in the reporting timezone. An absent or
 * empty ladder means "never remind automatically".
 */
export interface TuitionReminderPolicy {
  before?: number[];
  due?: number[];
  overdue?: number[];
  quiet_start?: number;
  quiet_end?: number;
}

/** Mirrors CourseBillingPolicySerializer (apps/webapi/serializers.py). */
export interface TuitionPolicy {
  id: number;
  name: string;
  course: number | null;
  group: number | null;
  amount_uzs: number;
  billing_frequency: string;
  due_day: number;
  grace_days: number;
  mid_month_policy: string;
  installment_allowed: boolean;
  installments: number;
  effective_from: string;
  effective_until: string | null;
  payment_instructions: string;
  accepted_methods: string[];
  reminder_policy: TuitionReminderPolicy;
  is_active: boolean;
}

/** One row of GET /api/v1/school/tuition/payments/ (the confirmation queue). */
export interface TuitionPaymentRow {
  id: number;
  invoice_id: number | null;
  student_id: number;
  student_name: string;
  invoice_period: string | null;
  amount_uzs: number;
  method: string;
  method_label: string;
  reference: string;
  status: string;
  status_label: string;
  verified_at: string | null;
  created_at: string;
}

/** One append-only correction record from GET /school/tuition/audit/. */
export interface TuitionAuditRow {
  id: number;
  action: string;
  action_label: string;
  actor_id: number | null;
  actor_name: string | null;
  field: string;
  old_value: string;
  new_value: string;
  reason: string;
  created_at: string;
}

export const Tuition = {
  mine: () => api<TuitionOverview>('/api/v1/billing/tuition/'),
  children: () =>
    api<{ children: Array<TuitionOverview & { invoice_rows?: TuitionInvoice[] }> }>(
      '/api/v1/billing/tuition/children/',
    ),
  submitPayment: (payload: {
    invoice_id: number;
    amount: number;
    method: string;
    reference?: string;
  }) =>
    api<{ payment: Record<string, unknown>; invoice: TuitionInvoice }>(
      '/api/v1/billing/tuition/payments/',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
};

/**
 * Staff-side course tuition (`/api/v1/school/tuition/...`).
 *
 * Every call here is gated on the backend by `tuition.view_courseinvoice` /
 * `tuition.change_courseinvoice` (a platform admin holds both). The panel page
 * that uses this client is mounted behind AdminRoute, so the client never has
 * to guess whether the caller may see money — the server answers 403 instead.
 */
export const TuitionAdmin = {
  policies: (params: { active?: boolean } = {}) =>
    api<{ count: number; results: TuitionPolicy[] }>(
      `/api/v1/school/tuition/policies/${params.active ? '?active=1' : ''}`,
    ),
  createPolicy: (payload: Partial<TuitionPolicy>) =>
    api<TuitionPolicy>('/api/v1/school/tuition/policies/create/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updatePolicy: (id: number | string, payload: Partial<TuitionPolicy>) =>
    api<TuitionPolicy>(`/api/v1/school/tuition/policies/${id}/`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  invoices: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params).toString();
    return api<{ count: number; results: TuitionInvoice[] }>(
      `/api/v1/school/tuition/invoices/${qs ? `?${qs}` : ''}`,
    );
  },
  studentTuition: (studentId: number | string) =>
    api<TuitionOverview>(`/api/v1/school/tuition/students/${studentId}/`),
  setInvoiceDueDate: (
    id: number | string,
    payload: { due_date: string; grace_until?: string | null },
  ) =>
    api<{ invoice: TuitionInvoice }>(`/api/v1/school/tuition/invoices/${id}/due-date/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  /** Record an offline payment the operator has already seen the evidence for. */
  recordInvoicePayment: (
    id: number | string,
    payload: { amount: number; method?: string; reference?: string; reason: string },
  ) =>
    api<{ payment: Record<string, unknown>; invoice: TuitionInvoice }>(
      `/api/v1/school/tuition/invoices/${id}/payments/record/`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  adjustInvoice: (id: number | string, payload: { amount: number; reason: string }) =>
    api<{ invoice: TuitionInvoice }>(`/api/v1/school/tuition/invoices/${id}/adjust/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  waiveInvoice: (id: number | string, reason: string) =>
    api<{ invoice: TuitionInvoice }>(`/api/v1/school/tuition/invoices/${id}/waive/`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  paymentQueue: (status = '') => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    return api<{ count: number; results: TuitionPaymentRow[] }>(
      `/api/v1/school/tuition/payments/${qs}`,
    );
  },
  verifyPayment: (id: number | string, reason: string) =>
    api<{ payment: TuitionPaymentRow; invoice: TuitionInvoice | null }>(
      `/api/v1/school/tuition/payments/${id}/verify/`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    ),
  rejectPayment: (id: number | string, reason: string) =>
    api<{ payment: TuitionPaymentRow; invoice: TuitionInvoice | null }>(
      `/api/v1/school/tuition/payments/${id}/reject/`,
      { method: 'POST', body: JSON.stringify({ reason }) },
    ),
  audit: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params).toString();
    return api<{ count: number; results: TuitionAuditRow[] }>(
      `/api/v1/school/tuition/audit/${qs ? `?${qs}` : ''}`,
    );
  },
};

// ---------------------------------------------------------------------------
// Essays + arena lobby via the TMA JSON API (JWT, generic — not Telegram-only)
// ---------------------------------------------------------------------------

/**
 * Grading provenance the backend reports for the student's OWN essay.
 * `cached: true` means the grade is a shared, previously validated AI
 * evaluation that was reused. It never identifies another account, and
 * `grading_source: 'mock'` means the AI was not actually called (test mode),
 * so the score must be presented as unverified.
 */
export interface EssayGradingProvenance {
  grading_source?: 'ai' | 'cache' | 'mock' | string;
  cached?: boolean;
}

export interface IeltsCriterionScore {
  id?: number;
  name: string;
  score: number;
  max_score?: number;
  reason?: string;
  errors?: string[];
  quote?: string;
  start_offset?: number;
  end_offset?: number;
  quote_verified?: boolean;
}

export interface IeltsCorrectionItem {
  quote: string;
  correction: string;
  explanation?: string;
  category?: string;
  start_offset: number;
  end_offset: number;
  quote_verified: boolean;
}

export interface IeltsGradePayload {
  task_type:
    | 'ielts_task1'
    | 'ielts_task2'
    | 'ielts_ac_task1'
    | 'ielts_ac_task2'
    | 'ielts_gt_letter'
    | 'ielts_gt_task2'
    | 'multilevel_1_1'
    | 'multilevel_1_2'
    | 'multilevel_2';
  topic_title: string;
  topic_id?: number;
  essay_text: string;
}

export interface IeltsGradeResponse {
  ok: boolean;
  submission_id?: number | null;
  task_type?: string;
  rubric_version?: string;
  evaluation_version?: string;
  is_estimate?: boolean;
  word_count: number;
  min_words: number;
  overall_band: number;
  cefr_level: string;
  criteria: IeltsCriterionScore[];
  summary: string;
  strengths?: string[];
  weaknesses?: string[];
  spelling_errors?: { word: string; correction: string; explanation: string }[];
  corrections?: IeltsCorrectionItem[];
  vocabulary_upgrades?: { original: string; upgrade: string; note?: string }[];
  next_level_example?: string;
  teacher_recommendation?: string;
  improved_text?: string;
  essay_text?: string;
}

export interface WritingDraftData {
  id: number;
  task_type: string;
  topic_id: number | null;
  topic_title: string;
  essay_text: string;
  word_count: number;
  updated_at: string;
}

export const Essays = {
  topics: (params?: { subject?: string; category?: string }) => {
    const qs = new URLSearchParams();
    if (params?.subject) qs.set('subject', params.subject);
    if (params?.category) qs.set('category', params.category);
    const query = qs.toString() ? `?${qs.toString()}` : '';
    return api<{ topics?: unknown[] } & Record<string, unknown>>(`/tma/api/essays/topics/${query}`);
  },
  submissions: (params?: { subject?: string }) => {
    const qs = new URLSearchParams();
    if (params?.subject) qs.set('subject', params.subject);
    const query = qs.toString() ? `?${qs.toString()}` : '';
    return api<Record<string, unknown>>(`/tma/api/essays/${query}`);
  },
  start: (topicId: number | string, password = '') =>
    api<Record<string, unknown>>(`/tma/api/essays/${topicId}/start/`, {
      method: 'POST',
      body: JSON.stringify(password ? { password } : {}),
    }),
  submit: (submissionId: number | string, essay_text: string, autoSubmit = false) =>
    api<Record<string, unknown>>(`/tma/api/essays/${submissionId}/submit/`, {
      method: 'POST',
      body: JSON.stringify({ essay_text, ...(autoSubmit ? { auto_submit: true } : {}) }),
    }),
  result: (submissionId: number | string) =>
    api<EssayGradingProvenance & Record<string, unknown>>(
      `/tma/api/essays/${submissionId}/result/`,
    ),
  status: (submissionId: number | string) =>
    api<EssayGradingProvenance & Record<string, unknown>>(
      `/essays/api/${submissionId}/status/`,
    ),
  improve: (submissionId: number | string) =>
    api<{ ok: boolean; content?: string; error?: string; word_count?: number }>(
      `/api/v1/essays/${submissionId}/improve/`,
      { method: 'POST' },
    ),
  requestReview: (submissionId: number | string, reason?: string) =>
    api<{ ok: boolean; error?: string; submission_id?: number; status?: string }>(
      `/api/v1/essays/${submissionId}/request-review/`,
      {
        method: 'POST',
        body: JSON.stringify({ reason: reason || '' }),
      },
    ),
  /** Own-topic Ona tili essay (TEXT quota). 202 → grading started. */
  custom: (title: string, text: string) =>
    api<{ status: string; submission_id: number }>('/api/v1/essays/custom/', {
      method: 'POST',
      body: JSON.stringify({ title, text }),
    }),
  /** Handwritten pages → text for the student to check. Free; never grades. */
  ocr: (pages: File[]) => {
    const fd = new FormData();
    pages.forEach((p) => fd.append('pages', p));
    return api<{ text: string; incomplete: boolean; warnings: string[] }>('/api/v1/essays/ocr/', { method: 'POST', body: fd });
  },
  /** The checked OCR text, graded as a photo essay (IMAGE quota). */
  imageSubmit: (text: string, topicId: number | null, subject: string) =>
    api<{ status: string; submission_id: number }>('/api/v1/essays/image-submit/', {
      method: 'POST',
      body: JSON.stringify({ text, topic_id: topicId, subject }),
    }),
  ieltsGrade: (payload: IeltsGradePayload) =>
    api<IeltsGradeResponse>('/api/v1/essays/ielts/grade/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  ieltsDraftGet: (params?: { task_type?: string; topic_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.task_type) qs.set('task_type', params.task_type);
    if (params?.topic_id) qs.set('topic_id', String(params.topic_id));
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return api<{ draft: WritingDraftData | null }>(`/api/v1/essays/ielts/draft/${q}`);
  },
  ieltsDraftSave: (payload: { task_type: string; topic_title: string; topic_id?: number; essay_text: string }) =>
    api<{ ok: boolean; draft: WritingDraftData }>('/api/v1/essays/ielts/draft/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export interface TeacherEssayCard {
  id: number;
  student: string;
  student_email: string;
  topic: string | null;
  test_title?: string | null;
  topic_id: number | null;
  total_score: number | null;
  ai_graded?: boolean;
  ai_status?: 'graded' | 'not_graded' | string;
  max_score: number;
  word_count: number;
  status: string;
  teacher_review_requested: boolean;
  teacher_review_reason: string;
  submitted_at: string | null;
}

export interface EssayInlineAnnotation {
  quote: string;
  comment: string;
  criterion_id?: number | null;
  kind?: 'note' | 'grammar' | 'style' | 'structure' | 'praise';
}

export interface TeacherEssayDetail {
  submission: TeacherEssayCard & { essay_text: string; summary: string; subject?: string; rubric_type?: string };
  rubric_scale?: 'ielts' | 'multilevel' | 'bmb' | 'rash';
  review_revision?: number;
  display_max?: number;
  rubric_policy_status?: string;
  ai_criteria: { criterion_id: number; name: string; score: number; reason: string }[];
  criterion_names: Record<string, string>;
  /** Max score per criterion id (BMB 12-criterion or English rubric). */
  criterion_max?: Record<string, number>;
  existing_review: {
    criteria_scores: Record<string, number>;
    criterion_feedback?: Record<string, string>;
    annotations?: EssayInlineAnnotation[];
    exceptional_decision?: string;
    exceptional_reason?: string;
    final_score: number;
    teacher_comments: string;
    reviewed_at: string;
  } | null;
  reviewer_assessments?: {
    id: number;
    reviewer_id: number | null;
    reviewer_name: string;
    rubric_version: string;
    criteria_scores: Record<string, number>;
    criterion_feedback: Record<string, string>;
    annotations: EssayInlineAnnotation[];
    final_score: number;
    teacher_comments: string;
    exceptional_decision: string;
    exceptional_reason: string;
    revision: number;
    updated_at: string;
  }[];
  grade_history?: {
    id: number;
    actor_id: number | null;
    action: string;
    reason: string;
    details: Record<string, unknown>;
    created_at: string;
  }[];
}

// Teacher essay review (/api/v1/essays/teacher/* — apps/webapi/views_essays.py, JWT).
export const TeacherEssays = {
  queue: () =>
    api<{
      student_requested: TeacherEssayCard[];
      pending: TeacherEssayCard[];
      reviewed: {
        submission_id: number;
        student: string;
        topic: string | null;
        final_score: number;
        display_max?: number;
        reviewed_at: string;
      }[];
    }>('/api/v1/essays/teacher/queue/'),
  detail: (id: number | string) =>
    api<TeacherEssayDetail>(`/api/v1/essays/teacher/${id}/`),
  submitReview: (
    id: number | string,
    payload: {
      criteria_scores: Record<number, number>;
      teacher_comments: string;
      expected_revision?: number;
      criterion_feedback?: Record<string, string>;
      annotations?: EssayInlineAnnotation[];
      exceptional_decision?: string;
      exceptional_reason?: string;
    },
  ) =>
    api<{
      ok: boolean;
      final_score: number;
      reviewed_at: string;
      review_revision?: number;
      reviewer_count?: number;
    }>(
      `/api/v1/essays/teacher/${id}/review/`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  // Platform-admin only: edit the whole essay text (word_count recomputed).
  updateText: (id: number | string, essay_text: string) =>
    api<TeacherEssayCard & { essay_text: string }>(`/api/v1/essays/teacher/${id}/edit/`, {
      method: 'PATCH',
      body: JSON.stringify({ essay_text }),
    }),
};

export const ArenaLobby = {
  // JWT summary (stats + leaderboard + invites) — works without session.
  summary: () => api<Record<string, unknown>>('/tma/api/arena/'),
  // Arena endpoints with DRF JWT Bearer authentication.
  leaderboard: () => api<Record<string, unknown>>('/arena/api/leaderboard/'),
  stats: () => api<Record<string, unknown>>('/arena/api/stats/'),
  invites: () => api<Record<string, unknown>>('/arena/api/invites/'),
  createRoom: () => api<{ room_code: string; url?: string }>('/arena/api/rooms/create/', { method: 'POST' }),
  joinRoom: (code: string) =>
    api<{ room_code: string; url?: string }>('/arena/api/rooms/join/', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
  queue: () => api<Record<string, unknown>>('/arena/api/queue/', { method: 'POST' }),
};

// -- OMR Answer Sheet Scanner -----------------------------------------------
export type OmrMarkStatus = 'clear' | 'multiple' | 'blank' | 'unread';

/** One objective question as read from the sheet, before grading. */
export interface OmrReviewItem {
  question_id: number;
  key: string; // "L1" … "R35" for CEFR, "1" … "N" otherwise
  number: number;
  section_code: string;
  kind: 'choice' | 'text' | 'dual';
  options: string[];
  status: OmrMarkStatus;
  value: string;
}

export interface OmrAvailableTest {
  id: number;
  title: string;
  mock_code: string;
  access_code: string;
  exam_type: string;
  subject: string;
  total_questions: number;
  time_limit_minutes: number;
}

export interface OmrScanReview {
  ok: true;
  test_id: number;
  test_title: string;
  exam_type: string;
  subject: string;
  detected_code: string;
  total_questions: number;
  counts: Record<OmrMarkStatus, number>;
  items: OmrReviewItem[];
}

export interface OmrConfirmResponse {
  ok: true;
  attempt_id: number;
  result_id: number | null;
  is_preview: boolean;
  exam_type: string;
  xp_earned: number;
}

export interface TitulBatchStudentResult {
  index: number;
  rank: number;
  student_id: number | null;
  student_name: string;
  variant: string;
  raw_correct: number;
  raw_wrong: number;
  blank_count: number;
  total_items: number;
  percentage: number;
  rasch_score: number;
  theta: number | null;
  grade: string;
  progress_delta?: number | null;
  wrong_items: string[];
  answers: Record<string, string>;
  why_grade?: {
    title: string;
    summary: string;
    next_grade_hint: string;
    formula: string;
    thresholds: string;
  };
}

export interface TitulBatchScoredPayload {
  mode: string;
  subject: string;
  cohort_size: number;
  total_items: number;
  small_group_stabilized: boolean;
  results: TitulBatchStudentResult[];
  item_stats: Array<{
    key: string;
    correct: number;
    wrong: number;
    total: number;
    accuracy_pct: number;
    band: string;
  }>;
  summary: {
    total_students: number;
    average: number;
    highest: number;
    median: number;
    grade_distribution: Record<string, number>;
  };
}

export interface TitulBatchScanResponse {
  ok: boolean;
  batch_id: string;
  mode: string;
  subject: string;
  progress: { done: number; total: number; label: string };
  scored: TitulBatchScoredPayload;
  errors: Array<{ page: number; source_name: string; error: string }>;
}

export const OmrApi = {
  getAvailableTests: () =>
    api<{ ok: boolean; count: number; tests: OmrAvailableTest[] }>('/api/v1/tests/scan-omr/'),
  scan: (formData: FormData) =>
    api<OmrScanReview>('/api/v1/tests/scan-omr/', {
      method: 'POST',
      body: formData,
    }),
  confirm: (testId: number, answers: Record<number, string>) =>
    api<OmrConfirmResponse>('/api/v1/tests/scan-omr/confirm/', {
      method: 'POST',
      body: JSON.stringify({ test_id: testId, answers }),
    }),
  scanBatch: (formData: FormData) =>
    api<TitulBatchScanResponse>('/api/v1/tests/scan-omr/batch/', {
      method: 'POST',
      body: formData,
    }),
  updateBatchItem: (
    batchId: string,
    itemIndex: number,
    payload: { student_name?: string; variant?: string; answers?: Record<string, string> },
  ) =>
    api<{ ok: boolean; batch_id: string; scored: TitulBatchScoredPayload }>(
      `/api/v1/tests/scan-omr/batch/${encodeURIComponent(batchId)}/item/${itemIndex}/`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    ),
  downloadBatchReport: async (batchId: string, fmt: 'pdf' | 'xlsx'): Promise<Blob> => {
    const { access } = getTokens();
    const headers: Record<string, string> = {};
    if (access) headers.Authorization = `Bearer ${access}`;
    const res = await fetch(
      `${API_BASE}/api/v1/tests/scan-omr/batch/${encodeURIComponent(batchId)}/report/${fmt}/`,
      { method: 'GET', credentials: 'same-origin', headers },
    );
    if (!res.ok) {
      throw new Error(`Hisobotni yuklab bo'lmadi (${res.status}).`);
    }
    return res.blob();
  },
};

// -- AI Speaking Simulator --------------------------------------------------
export interface SpeakingTopicItem {
  id: number;
  title: string;
  subject: string;
  part: 'part1' | 'part2' | 'part3' | 'multilevel';
  part_label: string;
  prompt: string;
  bullet_points: string[];
  follow_up_questions?: string[];
  prep_time_seconds: number;
  speak_time_seconds: number;
  difficulty: string;
  difficulty_label: string;
}

export interface SpeakingSubmissionDetail {
  id: number;
  topic_id: number;
  topic_title: string;
  part: string;
  part_label: string;
  track?: 'ielts' | 'cefr_multilevel' | string;
  rubric_version?: string;
  audio_url?: string | null;
  duration_seconds: number;
  decoded_duration_ms?: number | null;
  audio_hash?: string;
  is_verified_audio?: boolean;
  transcript: string;
  fluency_score: number | null;
  lexical_score: number | null;
  grammar_score: number | null;
  pronunciation_score: number | null;
  overall_band: number | null;
  final_score?: number | null;
  is_partial_estimate?: boolean;
  partial_band_estimate?: number | null;
  assessment_scope?: string;
  task_scores?: Record<string, number>;
  feedback: {
    summary?: string;
    fluency_feedback?: string;
    lexical_feedback?: string;
    grammar_feedback?: string;
    pronunciation_feedback?: string;
    pronunciation_status?: string;
    vocabulary_suggestions?: { original: string; improved: string; explanation: string }[];
    grammar_corrections?: { incorrect: string; corrected: string; rule: string }[];
  };
  teacher_review_requested?: boolean;
  teacher_score?: number | null;
  teacher_comments?: string;
  teacher_reviewed_at?: string | null;
  student_name?: string;
  student_email?: string;
  status: string;
  created_at: string;
}

export const SpeakingApi = {
  topics: (params?: { part?: string }) => {
    const qs = new URLSearchParams();
    if (params?.part) qs.set('part', params.part);
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return api<{ count: number; results: SpeakingTopicItem[] }>(`/api/v1/speaking/topics/${q}`);
  },
  topic: (id: number | string) => api<SpeakingTopicItem>(`/api/v1/speaking/topics/${id}/`),
  submit: (formData: FormData) =>
    api<{ ok: boolean; async?: boolean; submission: SpeakingSubmissionDetail }>('/api/v1/speaking/submit/', {
      method: 'POST',
      body: formData,
    }),
  submission: (id: number | string) => api<SpeakingSubmissionDetail>(`/api/v1/speaking/submissions/${id}/`),
  mySubmissions: () => api<{ count: number; results: SpeakingSubmissionDetail[] }>('/api/v1/speaking/my-submissions/'),
  requestReview: (id: number | string) =>
    api<{ ok: boolean; submission: SpeakingSubmissionDetail }>(`/api/v1/speaking/submissions/${id}/request-review/`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  teacherQueue: () =>
    api<{ pending: SpeakingSubmissionDetail[]; reviewed: SpeakingSubmissionDetail[] }>('/api/v1/speaking/teacher/queue/'),
  teacherReview: (id: number | string, payload: { score: number; comments?: string }) =>
    api<{ ok: boolean; submission: SpeakingSubmissionDetail }>(`/api/v1/speaking/teacher/${id}/review/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

// -- Gamification & Streak --------------------------------------------------
export interface StreakDayItem {
  day: string;
  date: string;
  is_today: boolean;
  is_past: boolean;
  is_active: boolean;
}

export interface StreakMilestone {
  target: number;
  title: string;
  reward: string;
  reached: boolean;
  progress_percent: number;
}

export interface StreakInfoResponse {
  current_streak: number;
  longest_streak: number;
  is_active_today: boolean;
  streak_freeze_count: number;
  xp_points: number;
  weekly_xp: number;
  weekly_league: 'bronze' | 'silver' | 'gold' | 'diamond';
  daily_goal_completed: boolean;
  week_days?: StreakDayItem[];
  milestones?: StreakMilestone[];
}

export interface LeagueParticipant {
  rank: number;
  user_id: number;
  name: string;
  avatar_url?: string | null;
  weekly_xp: number;
  is_current_user: boolean;
  tier_badge: string;
}

export interface LeagueLeaderboardResponse {
  league: string;
  league_title: string;
  user_rank?: number | null;
  participants: LeagueParticipant[];
  resets_in_hours: number;
}

// Layout and Dashboard both ask for the streak on first paint: share one request.
let streakInFlight: Promise<StreakInfoResponse> | null = null;

export const GamificationApi = {
  streak: () => {
    streakInFlight ??= api<StreakInfoResponse>('/api/v1/gamification/streak/').finally(() => {
      streakInFlight = null;
    });
    return streakInFlight;
  },
  league: () => api<LeagueLeaderboardResponse>('/api/v1/gamification/league/'),
};

// -- White-Label B2B Branding -----------------------------------------------
export interface BrandingInfoResponse {
  success: boolean;
  center_name: string;
  header_title: string;
  brand_color: string;
  center_logo_url?: string | null;
  stamp_signature_url?: string | null;
}

export const WhiteLabelApi = {
  get: () => api<BrandingInfoResponse>('/api/v1/organizations/branding/'),
  update: (formData: FormData) =>
    api<BrandingInfoResponse>('/api/v1/organizations/branding/', {
      method: 'POST',
      body: formData,
    }),
  monthlyReportPdfUrl: (groupId: number | string) =>
    `${API_BASE}/api/v1/school/groups/${groupId}/export/monthly-report-pdf/`,
};

// -- Group Invite & 1-Click Join -------------------------------------------
export interface GroupJoinPreview {
  id: number;
  name: string;
  description: string;
  teacher_name: string;
  subject: string;
  subject_display: string;
  student_count: number;
  is_member?: boolean;
}

export interface GroupJoinResult {
  status: 'SUCCESS' | 'ALREADY_MEMBER';
  group_id: number;
  name: string;
  message: string;
  group?: Record<string, unknown>;
}

export const GroupInviteApi = {
  preview: (token: string) =>
    api<GroupJoinPreview | { requires_login: true }>(`/api/v1/groups/join/${encodeURIComponent(token)}/`),
  join: (token: string) =>
    api<GroupJoinResult>(`/api/v1/groups/join/${encodeURIComponent(token)}/`, {
      method: 'POST',
    }),
};

// -- Classroom 6.0 API (Teacher Approval & Student Enrollment) -------------
export interface TeacherPendingJoinRequest {
  id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  group_id: number;
  group_name: string;
  created_at: string;
  token?: string;
}

export interface TeacherClassroomOverview {
  groups: {
    id: number;
    name: string;
    subject: string;
    teacher_name: string;
    students_count: number;
    max_students: number;
    invite_code: string;
    active_homework_count: number;
  }[];
  total_groups: number;
  pending_join_requests_count: number;
  pending_join_requests: TeacherPendingJoinRequest[];
}

export interface StudentJoinResponse {
  status: 'JOINED' | 'REQUESTED' | 'ALREADY_MEMBER' | 'joined' | 'pending_approval' | 'already_member';
  group_id?: number;
  group_name?: string;
  request_id?: number;
  message: string;
}

export interface TestAccessResponse {
  test_id: number;
  can_take: boolean;
  audience_mode: string;
  is_classroom_entitlement: boolean;
  requires_subscription: boolean;
  reason: string;
}

export const ClassroomApi = {
  teacherOverview: () =>
    api<TeacherClassroomOverview>('/api/classroom/teacher/overview/'),
  listJoinRequests: () =>
    api<{ pending_requests: TeacherPendingJoinRequest[]; total: number }>('/api/classroom/teacher/join-requests/'),
  reviewJoinRequest: (requestId: number, approved: boolean) =>
    api<{ status: string; message: string; group_id: number; student_id: number }>(
      `/api/classroom/teacher/join-requests/${requestId}/review/`,
      {
        method: 'POST',
        body: JSON.stringify({ approved }),
      },
    ),
  createInvitation: (payload: { group_id: number; expires_in_hours?: number; max_uses?: number; requires_approval?: boolean }) =>
    api<{
      status: string;
      invitation_id: number;
      token: string;
      code: string;
      deep_link: string;
      web_link: string;
      expires_at: string;
      max_uses: number;
      requires_approval: boolean;
    }>('/api/classroom/teacher/invitations/create/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  studentJoin: (payload: { code?: string; token?: string; reference?: string }) =>
    api<StudentJoinResponse>('/api/classroom/student/join/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  studentMyGroups: () =>
    api<{ groups: Array<Record<string, unknown>>; total_groups: number }>('/api/classroom/student/my-groups/'),
  checkTestAccess: (testId: number) =>
    api<TestAccessResponse>(`/api/classroom/tests/${testId}/access/`),
  groupDependencies: (groupId: number | string) =>
    api<{
      can_delete: boolean;
      reasons: string[];
      dependencies: {
        students_count: number;
        homeworks_count: number;
        homework_submissions_count: number;
        attendance_sessions_count: number;
        essay_assignments_count: number;
        academic_records_count: number;
      };
    }>(`/api/classroom/teacher/groups/${groupId}/dependencies/`),
  archiveGroup: (groupId: number | string) =>
    api<{ status: string; group_id: number; group_status: string; message: string }>(
      `/api/classroom/teacher/groups/${groupId}/archive/`,
      { method: 'POST' },
    ),
  restoreGroup: (groupId: number | string) =>
    api<{ status: string; group_id: number; group_status: string; message: string }>(
      `/api/classroom/teacher/groups/${groupId}/restore/`,
      { method: 'POST' },
    ),
  deleteGroup: (groupId: number | string) =>
    api<{ status: string; message: string }>(
      `/api/classroom/teacher/groups/${groupId}/delete/`,
      { method: 'POST' },
    ),
  removeStudent: (groupId: number | string, studentId: number, reason = 'teacher_removal') =>
    api<{ status: string; removed: boolean; message: string }>(
      `/api/classroom/teacher/groups/${groupId}/remove-student/`,
      { method: 'POST', body: JSON.stringify({ student_id: studentId, reason }) },
    ),
  manageStudentSubscription: (
    groupId: number | string,
    studentId: number,
    payload: { action?: 'grant' | 'revoke'; plan_type?: 'start' | 'pro' | 'premium'; days?: number; note?: string },
  ) =>
    api<{
      status: string;
      message: string;
      student_id: number;
      plan_type: string;
      plan_name: string;
      is_active: boolean;
      expires_at: string | null;
    }>(`/api/classroom/teacher/groups/${groupId}/students/${studentId}/subscription/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  exportGroupReportUrl: (groupId: number | string) =>
    `${API_BASE}/api/classroom/groups/${groupId}/report/export/`,
};

// -- Referral & Viral Bonus Engine -----------------------------------------
export interface ReferralStats {
  referral_code: string;
  referral_link: string;
  telegram_bot_link: string;
  total_invited: number;
  bonus_tests: number;
  bonus_essays: number;
}

export const ReferralApi = {
  getMyCode: () => api<ReferralStats>('/api/v1/referrals/my-code/'),
  apply: (code: string) =>
    api<{ status: string; message: string; bonus_tests: number; bonus_essays: number }>(
      '/api/v1/referrals/apply/',
      {
        method: 'POST',
        body: JSON.stringify({ code }),
      },
    ),
};

export const apiFetch = api;

// -- Student dashboard (GET /api/v1/dashboard/) ------------------------------
export interface DashboardSection {
  code: string;
  name: string;
  score: number;
  max: number;
  level: string | null;
}

export interface DashboardRecent {
  result_id: number;
  test_id: number;
  title: string;
  kind: 'cefr' | 'ielts' | 'attestation' | 'bmb' | 'general';
  trial: boolean;
  finished_at: string | null;
  percentage: number;
  correct: number;
  total: number;
  grade: string;
  sections: DashboardSection[];
}

export interface DashboardWeakPart {
  section_code: string;
  section_name: string;
  part: string | number;
  question_type: string;
  correct?: number;
  total?: number;
  label?: string;
  is_recommended?: boolean;
}

export interface DashboardDailyGoal {
  goal_minutes: number;
  completed_minutes: number;
  progress_pct: number;
  reminder_slot?: string;
  level?: string;
  target_exam?: string;
  target_grade?: string;
  goal_questions?: number;
  completed_questions?: number;
  daily_plan_summary?: string;
}

export interface DashboardData {
  subject: 'uzbek' | 'english';
  tier: string;
  resume: { attempt_id: number; test_id: number; title: string; route: string; started_at: string } | null;
  indicators: {
    tests_taken: number;
    average_percentage: number | null;
    best_percentage: number | null;
    best_grade: string | null;
    best_sections: Record<string, number>;
    best_overall: { score: number; level: string } | null;
    essays: {
      count: number;
      last_score: number | null;
      last_max: number | null;
      recent: {
        id: number;
        topic_id: number | null;
        title: string;
        category: string;
        rubric_type: string;
        status: string;
        total_score: number | null;
        max_score: number | null;
        overall_band: number | null;
        updated_at: string | null;
      }[];
    };
    streak: number;
  };
  daily_goal?: DashboardDailyGoal;
  recent: DashboardRecent[];
  weak_parts: DashboardWeakPart[];
  recommended_practice?: DashboardWeakPart[];
  goal: { exam_target: string; target: string; months: number; current: string | null; reached: boolean | null } | null;
  /** Latest calibrated 1PL RASH result (T-score + A+..C level) for RASH subjects. */
  rash_best?: { result_id: number; score: number; level: string; state: string; calculated_at: string | null } | null;
  /** Leitner mistake notebook counters for the active subject. */
  mistakes?: { due: number; total: number; resolved: number };
}

export const DashboardApi = {
  get: (subject: string) => api<DashboardData>(`/api/v1/dashboard/?subject=${encodeURIComponent(subject)}`),
};

export interface EnglishTrackInfo {
  code: 'ielts_academic' | 'ielts_general' | 'cefr_multilevel' | 'general_english';
  label: string;
  short_label: string;
  scale: string;
  description: string;
  exam_types: string[];
}

export interface EnglishCenterTestCard {
  id: number;
  title: string;
  exam_type: string;
  assessment_category: string;
  time_limit_minutes: number;
  question_count: number;
  difficulty: string;
  has_audio: boolean;
  sections: string[];
  mock_code: string;
}

export interface EnglishCenterData {
  track: 'ielts_academic' | 'ielts_general' | 'cefr_multilevel' | 'general_english';
  /** Mirrors `track`: "ielts" for IELTS tracks, "multilevel" for CEFR / General English. */
  exam_target?: 'ielts' | 'multilevel' | string;
  target_band: number | null;
  target_cefr_level: string;
  tracks: EnglishTrackInfo[];
  study_modes: { code: string; label: string; timed: boolean }[];
  resume: {
    kind: 'test' | 'essay';
    id: number;
    test_id?: number;
    topic_id?: number | null;
    title: string;
    started_at?: string | null;
    updated_at?: string | null;
    route: string;
  } | null;
  counts: {
    listening_tests: number;
    reading_tests: number;
    full_mocks: number;
    writing_topics: number;
    speaking_topics: number;
    vocabulary_packs: number;
    grammar_topics: number;
    pending_homework: number;
    unresolved_mistakes: number;
  };
  listening_tests: EnglishCenterTestCard[];
  reading_tests: EnglishCenterTestCard[];
  full_mocks: EnglishCenterTestCard[];
  writing_topics: {
    id: number;
    title: string;
    category: string;
    rubric_type: string;
    word_limit_min: number;
    time_limit_minutes: number;
  }[];
  speaking_topics: {
    id: number;
    title: string;
    part: string;
    difficulty: string;
    prep_time_seconds: number;
    speak_time_seconds: number;
  }[];
  vocabulary_packs: {
    id: number;
    title: string;
    word_count: number;
    created_at: string | null;
  }[];
  grammar_topics: { id: number; title: string; slug: string }[];
  homework: {
    id: number;
    title: string;
    content_type: string;
    deadline: string | null;
    status: string;
    is_completed: boolean;
  }[];
  mistakes: {
    test_mistakes_count: number;
    vocabulary_mistakes_count: number;
    total: number;
  };
  skill_progress: {
    listening: { attempts: number; best_pct: number | null; latest_pct: number | null };
    reading: { attempts: number; best_pct: number | null; latest_pct: number | null };
    writing: { submissions: number; latest_score: number | null; latest_max: number | null };
    speaking: { submissions: number; latest_band: number | null };
    vocabulary: { reviewed: number; mastered: number };
  };
  recent_results: {
    result_id: number;
    test_id: number;
    title: string;
    exam_type: string;
    percentage: number;
    correct: number;
    total: number;
    finished_at: string | null;
  }[];
}

export const EnglishCenterApi = {
  get: (track?: string, q?: string) => {
    const params = new URLSearchParams();
    if (track) params.set('track', track);
    if (q) params.set('q', q);
    const qs = params.toString();
    return api<EnglishCenterData>(`/api/v1/english/center/${qs ? `?${qs}` : ''}`);
  },
  updateSettings: (payload: {
    english_track?: string;
    target_band?: number | null;
    target_cefr_level?: string;
    set_active_subject?: boolean;
  }) =>
    api<{
      active_subject: string;
      english_track: string;
      exam_target?: string;
      target_band: number | null;
      target_cefr_level: string;
    }>('/api/v1/english/center/', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
};


// -- Educational Center Branches & Teacher Management ------------------------
export interface BranchItem {
  id: number;
  center_id?: number | null;
  center_name?: string | null;
  name: string;
  slug: string;
  branch_code: string;
  region: string;
  address: string;
  phone: string;
  telegram_channel: string;
  director?: { id: number; name: string; email: string; phone?: string } | null;
  subjects_offered: string[];
  max_teachers_limit: number;
  max_students_limit: number;
  is_active: boolean;
  teachers_count: number;
  students_count: number;
  groups_count: number;
  avg_performance: number;
  created_at?: string;
  teachers?: { id: number; name: string; email: string; phone?: string; subject: string; groups_count: number }[];
  groups?: { id: number; name: string; subject: string; invite_code: string; teacher_name: string; student_count: number }[];
}

export interface TeacherManagementItem {
  is_system_account?: boolean;
  id: number;
  name: string;
  email: string;
  phone: string;
  role: string;
  branch?: { id: number; name: string; branch_code: string; region: string } | null;
  center_id?: number | null;
  center_name?: string;
  subject: string;
  can_create_test: boolean;
  can_create_essay_topic: boolean;
  is_active: boolean;
  groups_count: number;
  students_count: number;
  groups: { id: number; name: string; subject: string; invite_code: string; student_count: number }[];
  date_joined?: string;
}

export interface CatalogBranchGroup {
  id: number;
  name: string;
  subject: string;
  subject_display: string;
  teacher_name: string;
  teacher_phone?: string;
  student_count: number;
  invite_code: string;
  /** Never sent by the public catalog (secret link token); kept optional for type reuse. */
  invite_token?: string;
}

export interface CatalogBranchItem {
  id: number;
  name: string;
  branch_code: string;
  region: string;
  address: string;
  phone: string;
  telegram_channel: string;
  subjects_offered: string[];
  groups: CatalogBranchGroup[];
}

export interface StudentGroupViewData {
  group: {
    id: number;
    name: string;
    subject: string;
    subject_display: string;
    description: string;
    invite_code: string;
    /** Only returned to the group's teacher / admins. */
    invite_token?: string | null;
    student_count: number;
    created_at?: string;
  };
  branch?: {
    id: number;
    name: string;
    branch_code: string;
    region: string;
    address: string;
    phone: string;
    telegram_channel: string;
  } | null;
  teacher: {
    id: number;
    name: string;
    email: string;
    phone: string;
    subject: string;
    subject_label: string;
    qualification: string;
  };
  assigned_tests: {
    id: number;
    title: string;
    subject: string;
    total_questions: number;
    duration_minutes: number;
    passing_score: number;
    status: 'completed' | 'in_progress' | 'not_started';
    result?: {
      score: number;
      max_score: number;
      percentage: number;
      grade: string;
      date: string;
    } | null;
    attempt_id?: number | null;
    due_at?: string | null;
  }[];
  leaderboard: {
    rank: number;
    medal?: '🥇' | '🥈' | '🥉' | null;
    student_id: number;
    student_name: string;
    email: string;
    avg_test_pct: number;
    tests_taken: number;
    bmb_grade: string;
    streak?: number;
    streak_days?: number;
    essays_written: number;
    last_active: string;
    is_me: boolean;
  }[];
  my_rank?: number | null;
  is_teacher: boolean;
  is_admin: boolean;
}

export interface RetentionStudentItem {
  id: number;
  name: string;
  phone: string;
  email: string;
  group_id: number | null;
  group_name: string;
  teacher_name: string;
  last_active: string;
  days_inactive: number;
  tier: 'green' | 'yellow' | 'red';
  risk_reason: string;
  streak_days: number;
  avg_score: number;
  has_parent_telegram: boolean;
  parent_name: string;
  parent_phone: string;
  parent_telegram_id: number | null;
}

export interface RetentionRiskResponse {
  branch: {
    id: number;
    name: string;
    branch_code: string;
  };
  summary: {
    active_count: number;
    attention_count: number;
    risk_count: number;
    total_students: number;
  };
  students: RetentionStudentItem[];
}

export const BranchApi = {
  list: () => api<BranchItem[]>('/api/v1/panel/branches/'),
  create: (data: Partial<BranchItem> & { director_id?: number }) =>
    api<{ success: boolean; message: string; branch: BranchItem }>('/api/v1/panel/branches/', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  get: (id: number) => api<BranchItem>(`/api/v1/panel/branches/${id}/`),
  update: (id: number, data: Partial<BranchItem> & { director_id?: number }) =>
    api<{ success: boolean; message: string; branch: BranchItem }>(`/api/v1/panel/branches/${id}/`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),
  delete: (id: number, options?: { hard?: boolean }) =>
    api<{ success: boolean; message: string }>(`/api/v1/panel/branches/${id}/${options?.hard ? '?hard=1' : ''}`, {
      method: 'DELETE',
    }),
  getRetentionRisk: (branchId: number) =>
    api<RetentionRiskResponse>(`/api/v1/panel/branches/${branchId}/retention-risk/`),
  sendReminder: (
    branchId: number,
    data: { student_id: number; reminder_type?: 'student' | 'parent' | 'both'; message?: string }
  ) =>
    api<{ success: boolean; sent_to_student: boolean; sent_to_parent: boolean; message: string }>(
      `/api/v1/panel/branches/${branchId}/send-reminder/`,
      {
        method: 'POST',
        body: JSON.stringify(data),
      }
    ),
};

export const TeacherManagementApi = {
  list: () =>
    api<{
      results: TeacherManagementItem[];
      branches: { id: number; name: string; branch_code: string; region: string; center_id?: number | null }[];
      centers?: { id: number; name: string; slug: string }[];
      total: number;
    }>('/api/v1/panel/teachers/'),
  assign: (data: {
    teacher_id?: number;
    email?: string;
    name?: string;
    password?: string;
    branch_id: number | null | '';
    center_id?: number | null | '';
    subject: string;
    phone?: string;
    can_create_test?: boolean;
    can_create_essay_topic?: boolean;
    is_active?: boolean;
  }) =>
    api<{ success: boolean; message: string; teacher: TeacherManagementItem; temporary_password?: string }>('/api/v1/panel/teachers/assign/', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
};

export const SchoolBranchesCatalogApi = {
  catalog: () => api<CatalogBranchItem[]>('/api/v1/school/branches/catalog/'),
};

export const StudentGroupDetailApi = {
  getStudentView: (id: number) => api<StudentGroupViewData>(`/api/v1/school/groups/${id}/student-view/`),
  joinByCode: (code: string) =>
    api<{ success: boolean; message: string; group: Record<string, unknown> }>('/api/v1/school/groups/join/', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
};

export interface DailyBlitzQuestion {
  id: number;
  text: string;
  choices: { id: number; text: string }[];
  subject: string;
}

export interface DailyBlitzResponse {
  subject: string;
  duration_seconds: number;
  total_questions: number;
  xp_reward: number;
  current_streak: number;
  questions: DailyBlitzQuestion[];
}

export interface DailyBlitzResultResponse {
  ok: boolean;
  score: number;
  total: number;
  percentage: number;
  xp_earned: number;
  current_streak: number;
  streak_days: number;
  streak_incremented: boolean;
  details: {
    question_id: number;
    question_text: string;
    is_correct: boolean;
    user_choice_id: number | null;
    correct_choice_id: number | null;
    explanation: string;
  }[];
}

export const DailyBlitzApi = {
  getQuestions: (subject: string = 'uzbek') =>
    api<DailyBlitzResponse>(`/api/v1/tests/daily-blitz/?subject=${encodeURIComponent(subject)}`),
  submitAnswers: (subject: string, answers: Record<string, number>) =>
    api<DailyBlitzResultResponse>('/api/v1/tests/daily-blitz/', {
      method: 'POST',
      body: JSON.stringify({ subject, answers }),
    }),
};

// ---------------------------------------------------------------------------
// Wave A: Offline CBT Sync, Teacher Psychometric Item Analysis & Error Notebook
// ---------------------------------------------------------------------------
export interface SyncAttemptAnswersResponse {
  success: boolean;
  confirmed: boolean;
  saved_count: number;
  confirmed_question_ids: number[];
  synced_question_ids: number[];
  skipped_question_ids: number[];
  attempt_last_revision: number;
  remaining_seconds: number | null;
  deadline: string | null;
  attempt_status: string;
  acknowledged_at: string;
  server_time: string;
}

export const AttemptSyncApi = {
  syncAnswers: (
    attemptId: number | string,
    payload: {
      session_token?: string;
      answers: Array<{
        question_id: number;
        answer_payload: {
          choice_ids: number[];
          text_answer: string;
          gap_answers: Record<string, string>;
          matching: Record<string, number | null>;
          written_text?: string;
        };
        time_spent_ms: number;
        answer_changes: number;
        client_updated_at: string;
      }>;
    },
  ) =>
    api<SyncAttemptAnswersResponse>(`/api/v1/attempts/${attemptId}/sync-answers/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export interface AttemptIntegrityEventResponse {
  recorded: boolean;
  event_type: string;
  integrity_score: number;
  trust_level: 'high' | 'medium' | 'low';
  tab_switch_count: number;
  copy_attempt_count: number;
  max_tab_switches: number | null;
  events_count: number;
  auto_submitted: boolean;
  status: string;
  result_id?: number | null;
}

export const AttemptIntegrityApi = {
  recordEvent: (
    attemptId: number | string,
    eventType: 'tab_hidden' | 'window_blur' | 'copy_attempt' | 'paste_attempt' | 'fullscreen_exit',
  ) =>
    api<AttemptIntegrityEventResponse>(`/api/v1/attempts/${attemptId}/integrity-event/`, {
      method: 'POST',
      body: JSON.stringify({ event_type: eventType }),
    }),
};

export interface TeacherItemAnalysisDistractor {
  choice_id: number;
  label: string;
  text: string;
  is_correct: boolean;
  count: number;
  percentage: number;
}

export interface TeacherItemAnalysisQuestion {
  question_id: number;
  question_number: number;
  text: string;
  question_type: string;
  attempt_count: number;
  correct_count: number;
  accuracy_rate: number;
  p_value: number;
  avg_time_ms: number;
  avg_time_seconds: number;
  avg_changes: number;
  distractor_distribution: TeacherItemAnalysisDistractor[];
  flagged_low_accuracy: boolean;
  potentially_miskeyed: boolean;
}

export interface TeacherItemAnalysisResponse {
  test_id: number;
  test_title: string;
  total_attempts: number;
  total_questions: number;
  flagged_count: number;
  items: TeacherItemAnalysisQuestion[];
}

export const TeacherItemAnalysisApi = {
  get: (testId: number | string) =>
    api<TeacherItemAnalysisResponse>(`/api/v1/teacher/tests/${testId}/item-analysis/`),
};

export interface ErrorNotebookEntryItem {
  id: number;
  question_id: number;
  question_text: string;
  question_type: string;
  choices: { id: number; text: string; position: number }[];
  matching_prompts: { id: number; text: string; position: number }[];
  matching_options: { id: number; text: string; position: number }[];
  source_test_id: number | null;
  source_test_title: string;
  subject: string;
  wrong_count: number;
  mastery_stage: number;
  is_mastered: boolean;
  is_due: boolean;
  next_review_at: string | null;
  updated_at: string | null;
}

export interface ErrorNotebookListResponse {
  due_count: number;
  total_active: number;
  mastered_count: number;
  counts_by_subject: Record<string, number>;
  counts_by_stage: Record<string, number>;
  items: ErrorNotebookEntryItem[];
}

export interface ErrorNotebookPracticeResponse {
  id: number;
  question_id: number;
  is_correct: boolean;
  mastery_stage: number;
  is_mastered: boolean;
  wrong_count: number;
  next_review_at: string;
  explanation: string;
  correct_choice_ids: number[];
  correct_text: string;
}

export const ErrorNotebookApi = {
  list: (params?: { subject?: string; include_upcoming?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.subject && params.subject !== 'all') sp.set('subject', params.subject);
    if (params?.include_upcoming) sp.set('include_upcoming', '1');
    const qs = sp.toString();
    return api<ErrorNotebookListResponse>(`/api/v1/error-notebook/${qs ? `?${qs}` : ''}`);
  },
  practice: (
    entryId: number,
    payload: {
      choice_ids?: number[];
      text_answer?: string;
      matching?: Record<string, number | null>;
      gap_answers?: Record<string, string>;
    },
  ) =>
    api<ErrorNotebookPracticeResponse>(`/api/v1/error-notebook/${entryId}/practice/`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export interface NationalMockRegionOption {
  code: string;
  label: string;
}

export interface NationalMockMyRegistration {
  registered: boolean;
  region: string;
  attempt_id: number | null;
  attempt_status: string | null;
  result_id: number | null;
  rasch_score: number | null;
  rasch_grade: string;
  percentile: number | null;
  republic_rank: number | null;
  region_rank: number | null;
  verification_code: string | null;
}

export interface NationalMockEventItem {
  id: number;
  title: string;
  test_id: number;
  test_title: string;
  subject: string;
  starts_at: string;
  ends_at: string;
  starts_date_dmy: string;
  ends_date_dmy: string;
  status: 'scheduled' | 'live' | 'grading' | 'published';
  persisted_status: string;
  is_free: boolean;
  participant_count: number;
  finalized_at: string | null;
  time_limit_minutes: number;
  server_time: string;
  my_registration: NationalMockMyRegistration | null;
}

export interface NationalMockListResponse {
  count: number;
  server_time: string;
  regions: NationalMockRegionOption[];
  results: NationalMockEventItem[];
}

export interface NationalMockLeaderboardRow {
  republic_rank: number | null;
  region_rank: number | null;
  display_name: string;
  region: string;
  region_label: string;
  rasch_score: number | null;
  rasch_grade: string;
  percentile: number | null;
  is_me?: boolean;
}

export interface NationalMockLeaderboardResponse {
  event_id: number;
  title: string;
  subject: string;
  status: string;
  participant_count: number;
  finalized_at: string | null;
  region: string;
  count: number;
  page: number;
  page_size: number;
  has_next: boolean;
  has_previous: boolean;
  my_entry: (NationalMockLeaderboardRow & { verification_code?: string | null }) | null;
  results: NationalMockLeaderboardRow[];
}

export const NationalMocks = {
  list: (subject?: string) => {
    const qs = subject && subject !== 'all' ? `?subject=${encodeURIComponent(subject)}` : '';
    return api<NationalMockListResponse>(`/api/v1/national-mocks/${qs}`);
  },
  register: (eventId: number, region = '') =>
    api<{
      registered: boolean;
      created: boolean;
      event_id: number;
      region: string;
      participant_count: number;
      status: string;
    }>(`/api/v1/national-mocks/${eventId}/register/`, {
      method: 'POST',
      body: JSON.stringify({ region }),
    }),
  start: (eventId: number, region = '') =>
    api<{
      attempt_id: number;
      test_id: number;
      event_id: number;
      resumed: boolean;
      deadline_at: string;
    }>(`/api/v1/national-mocks/${eventId}/start/`, {
      method: 'POST',
      body: JSON.stringify({ region }),
    }),
  leaderboard: (eventId: number, params?: { region?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.region) sp.set('region', params.region);
    if (params?.page) sp.set('page', String(params.page));
    if (params?.page_size) sp.set('page_size', String(params.page_size));
    const qs = sp.toString();
    return api<NationalMockLeaderboardResponse>(
      `/api/v1/national-mocks/${eventId}/leaderboard/${qs ? `?${qs}` : ''}`,
    );
  },
  finalize: (eventId: number, force = false) =>
    api<{
      event_id: number;
      status: string;
      already_finalized: boolean;
      scored_count: number;
      certificates_issued?: number;
    }>(`/api/v1/admin/national-mocks/${eventId}/finalize/`, {
      method: 'POST',
      body: JSON.stringify({ force }),
    }),
};

export interface CachedAiExplainResponse {
  explanation: string;
  cached: boolean;
  lang: 'uz' | 'ru' | 'en';
  model_used?: string;
  prompt_version?: string;
  hit_count?: number;
}

export const CachedAiExplain = {
  explain: (attemptId: number, questionId: number, lang: string) =>
    api<CachedAiExplainResponse>(`/api/v1/attempts/${attemptId}/questions/${questionId}/explain/`, {
      method: 'POST',
      body: JSON.stringify({ lang }),
    }),
};
