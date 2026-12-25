/**
 * Pure subject-capability helpers shared by navigation, guards, and switch flows.
 * Zero React or DOM dependencies so unit tests can import directly under Node.
 */

export const ESSAY_ENABLED_SUBJECTS = new Set(['ona_tili', 'ingliz_tili', 'uzbek', 'english']);

const LEGACY_TO_CANONICAL: Record<string, string> = {
  uzbek: 'ona_tili',
  english: 'ingliz_tili',
  chemistry: 'kimyo',
  biology: 'biologiya',
  law: 'huquq',
  math: 'matematika',
  physics: 'fizika',
  history: 'tarix',
  geography: 'geografiya',
};

const CANONICAL_TO_LEGACY: Record<string, string> = {
  ona_tili: 'uzbek',
  ingliz_tili: 'english',
  kimyo: 'chemistry',
  biologiya: 'biology',
  huquq: 'law',
  matematika: 'uzbek',
  fizika: 'uzbek',
  tarix: 'uzbek',
  geografiya: 'uzbek',
};

const SUBJECT_NAMES: Record<string, Record<'uz' | 'ru' | 'en', string>> = {
  ona_tili: { uz: 'Ona tili', ru: 'Родной язык', en: 'Uzbek' },
  ingliz_tili: { uz: 'Ingliz tili', ru: 'Английский', en: 'English' },
  kimyo: { uz: 'Kimyo', ru: 'Химия', en: 'Chemistry' },
  biologiya: { uz: 'Biologiya', ru: 'Биология', en: 'Biology' },
  huquq: { uz: 'Huquq', ru: 'Право', en: 'Law' },
  matematika: { uz: 'Matematika', ru: 'Математика', en: 'Mathematics' },
  fizika: { uz: 'Fizika', ru: 'Физика', en: 'Physics' },
  tarix: { uz: 'Tarix', ru: 'История', en: 'History' },
  geografiya: { uz: 'Geografiya', ru: 'География', en: 'Geography' },
};

const EXAM_TYPE_NAMES: Record<string, Record<'uz' | 'ru' | 'en', string>> = {
  milliy_sertifikat: { uz: 'Milliy sertifikat', ru: 'Национальный сертификат', en: 'National Certificate' },
  national_certificate: { uz: 'Milliy sertifikat', ru: 'Национальный сертификат', en: 'National Certificate' },
  attestatsiya: { uz: 'Attestatsiya', ru: 'Аттестация', en: 'Attestation' },
  attestation: { uz: 'Attestatsiya', ru: 'Аттестация', en: 'Attestation' },
  bmb: { uz: 'BMB Rasch', ru: 'BMB Rasch', en: 'BMB Rasch' },
  dtm: { uz: 'DTM', ru: 'ДТМ', en: 'DTM' },
  ielts: { uz: 'IELTS', ru: 'IELTS', en: 'IELTS' },
  multilevel: { uz: 'CEFR Multi-level', ru: 'CEFR Multi-level', en: 'CEFR Multi-level' },
};

export interface SubjectUserLike {
  active_subject?: string | null;
  active_subject_code?: string | null;
  exam_target?: string | null;
  target_exam?: string | null;
  subject_capabilities?: {
    subject_code?: string;
    has_essay_module?: boolean;
    title?: string;
  } | null;
}

export function normalizeCanonicalSubject(raw: string | null | undefined): string {
  const clean = String(raw ?? '').trim().toLowerCase();
  if (!clean) return 'ona_tili';
  if (SUBJECT_NAMES[clean]) return clean;
  if (LEGACY_TO_CANONICAL[clean]) return LEGACY_TO_CANONICAL[clean];
  return 'ona_tili';
}

export function legacySubjectFromCanonical(code: string): string {
  return CANONICAL_TO_LEGACY[normalizeCanonicalSubject(code)] ?? 'uzbek';
}

export function getActiveSubjectCode(user: SubjectUserLike | null | undefined): string {
  if (!user) return 'ona_tili';
  if (user.subject_capabilities?.subject_code) {
    return normalizeCanonicalSubject(user.subject_capabilities.subject_code);
  }
  if (user.active_subject_code) {
    return normalizeCanonicalSubject(user.active_subject_code);
  }
  return normalizeCanonicalSubject(user.active_subject);
}

export function hasEssayModuleForUser(user: SubjectUserLike | null | undefined): boolean {
  if (!user) return true;
  if (typeof user.subject_capabilities?.has_essay_module === 'boolean') {
    return user.subject_capabilities.has_essay_module;
  }
  return ESSAY_ENABLED_SUBJECTS.has(getActiveSubjectCode(user));
}

export function localizedSubjectLabel(code: string, lang: 'uz' | 'ru' | 'en' = 'uz'): string {
  const norm = normalizeCanonicalSubject(code);
  const entry = SUBJECT_NAMES[norm] ?? SUBJECT_NAMES.ona_tili;
  return entry[lang] ?? entry.uz;
}

export function formatContextPillLabel(
  user: SubjectUserLike | null | undefined,
  lang: 'uz' | 'ru' | 'en' = 'uz',
): string {
  const code = getActiveSubjectCode(user);
  const subj = localizedSubjectLabel(code, lang);
  const rawExam = String(user?.target_exam || user?.exam_target || '').trim().toLowerCase();
  const examLabel = EXAM_TYPE_NAMES[rawExam]?.[lang] ?? '';
  return examLabel ? `${subj} · ${examLabel}` : subj;
}

/**
 * Helper used after a successful PATCH /api/v1/profile/active-subject/.
 * Always executes a full `cache.clear()` before broadcasting the change.
 */
export function applySubjectSwitchSideEffects(
  cache: { clear: () => void },
  nextLegacySubject: string,
  emitEvent?: (legacySubject: string) => void,
  storage?: Pick<Storage, 'length' | 'key' | 'removeItem'> | null,
): void {
  cache.clear();
  try {
    const store = storage !== undefined ? storage : typeof sessionStorage !== 'undefined' ? sessionStorage : null;
    if (store) {
      const toRemove: string[] = [];
      for (let i = 0; i < store.length; i += 1) {
        const k = store.key(i);
        if (k && (k.startsWith('eco_') || k.startsWith('grandec_subj_') || k.startsWith('lms_subj_'))) {
          toRemove.push(k);
        }
      }
      for (const k of toRemove) store.removeItem(k);
    }
  } catch {
    /* ignore storage errors in restricted environments */
  }
  if (emitEvent) {
    emitEvent(nextLegacySubject);
  }
}
