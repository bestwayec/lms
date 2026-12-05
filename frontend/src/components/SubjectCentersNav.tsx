import { NavLink } from 'react-router-dom';
import { useLang } from '../i18n/LangContext';
import { VALID_SUBJECTS } from '../lib/useSubject';

export default function SubjectCentersNav() {
  const { t } = useLang();
  return <nav className="uzc-tools uzc-subjects" aria-label={t('rash2_subject_centers')}>
    {VALID_SUBJECTS.map((subject) => (
      <NavLink key={subject} to={`/${subject}`} end className="btn secondary sm">
        {t(`studio_subject_${subject}`)}
      </NavLink>
    ))}
  </nav>;
}
