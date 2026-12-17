import { NavLink } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { useLang } from '../i18n/LangContext';
import { resolveStudentAllowedSubjects, useSubject, VALID_SUBJECTS } from '../lib/useSubject';

export default function SubjectCentersNav() {
  const { t } = useLang();
  const { user } = useAuth();
  const activeSubject = useSubject();
  const { locked, allowedSubjects } = resolveStudentAllowedSubjects(user, activeSubject);

  if (locked && allowedSubjects.length <= 1) {
    return null;
  }

  const subjects = locked ? allowedSubjects : VALID_SUBJECTS;
  return <nav className="uzc-tools uzc-subjects" aria-label={t('rash2_subject_centers')}>
    {subjects.map((subject) => (
      <NavLink key={subject} to={`/${subject}`} end className="btn secondary sm">
        {t(`studio_subject_${subject}`)}
      </NavLink>
    ))}
  </nav>;
}
