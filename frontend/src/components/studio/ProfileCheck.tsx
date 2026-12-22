import { useEffect, useState } from 'react';
import { useLang } from '../../i18n/LangContext';
import { StudioApi, type ProfileCheckResult } from '../../lib/studio';

/** Compares a saved test with its National Certificate / Attestation profile (structure only). */
export default function ProfileCheck({ testId, category, revision }: { testId: number; category: string; revision: string }) {
  const { t } = useLang();
  const [check, setCheck] = useState<ProfileCheckResult | null>(null);
  const relevant = ['national_cert', 'attestation', 'full_mock'].includes(category);

  useEffect(() => {
    if (!relevant) return undefined;
    let current = true;
    StudioApi.profileCheck(testId).then((r) => { if (current) setCheck(r); }).catch(() => { if (current) setCheck(null); });
    return () => { current = false; };
  }, [testId, relevant, revision]);

  if (!relevant || !check?.profile) return null;
  const official = check.status === 'official';
  return (
    <section className={`studio-profile card ${check.matches ? 'is-ok' : 'is-warn'}`} aria-live="polite">
      <header>
        <strong>{t('studio_profile_title', 'Exam profile')}</strong>
        <span className={`pt-status ${official ? 'is-published' : 'is-draft'}`}>
          {official ? t('studio_profile_official', 'Official structure') : t('studio_profile_practice', 'Practice approximation')}
        </span>
        <span className="muted small">{check.version}</span>
      </header>
      <p className="small">
        {check.matches
          ? t('studio_profile_matches', 'The layout matches the profile ({n} tasks).').replace('{n}', String(check.total_tasks))
          : t('studio_profile_differs', 'The layout differs from the profile. Publishing is still allowed.')}
      </p>
      {check.issues.length > 0 && (
        <ul className="small">
          {check.issues.map((issue, i) => (
            <li key={i}>
              {t(`studio_profile_${issue.code}`, issue.code)
                .replace('{block}', String(issue.block ?? ''))
                .replace('{expected}', String(issue.expected ?? ''))
                .replace('{present}', String(issue.present ?? issue.count ?? ''))}
            </li>
          ))}
        </ul>
      )}
      <p className="muted small">{t('studio_profile_note', 'Scores on GRANDEC are practice estimates, not official UZBMB results.')}</p>
    </section>
  );
}
