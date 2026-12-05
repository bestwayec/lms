import { useEffect, useState } from 'react';
import { useLang } from '../../i18n/LangContext';
import { api } from '../../lib/api';
import { VALID_SUBJECTS, type Subject } from '../../lib/useSubject';
import { tmaErrorMessage } from './api';
import TmaSiteLink from './TmaSiteLink';

type TestCard = { id: number; title: string; questions: number; time_limit_minutes: number; attempted: boolean };
type Center = {
  tracks: { key: string; count: number; tests: TestCard[] }[];
  areas: { area: string; correct: number; answered: number; accuracy: number }[];
  learning: { review_due: number; weak_topics: { topic: string; accuracy: number }[] };
  essays: { assignments: { id: number; topic_id: number; title: string; due_at: string | null }[]; graded_count: number };
  profiles: Record<string, { tasks: number; minutes: number; status: string }>;
};

/** Subject center within the Telegram Mini App. */
export default function UzbekPanel({ subject, onPickSubject, onOpenTest, onOpenClassroom, onOpenResults, setBackHandler, onBack }: {
  subject: Exclude<Subject, 'english'>;
  onPickSubject: (subject: Exclude<Subject, 'english'>) => void;
  onOpenTest: (id: number) => void;
  onOpenClassroom: () => void;
  onOpenResults: () => void;
  setBackHandler: (fn: (() => void) | null) => void;
  onBack: () => void;
}) {
  const { t } = useLang();
  const [data, setData] = useState<Center>();
  const [error, setError] = useState('');

  useEffect(() => {
    setBackHandler(onBack);
    return () => setBackHandler(null);
  }, [setBackHandler, onBack]);

  useEffect(() => {
    let alive = true;
    api<Center>(`/api/v1/subjects/${subject}/center/`)
      .then((r) => { if (alive) setData(r); })
      .catch((e: unknown) => { if (alive) setError(tmaErrorMessage(e, t('tma_loading_error'))); });
    return () => { alive = false; };
  }, [subject, t]);

  const web = (path: string) => () => window.location.assign(path);
  return (
    <div className="tma-slide tma-uzbek">
      <nav className="uzc-tools uzc-subjects" aria-label={t('rash2_subject_centers')}>
        {VALID_SUBJECTS.map((value) => value === 'english'
          ? <TmaSiteLink key={value} className="btn secondary sm" to="/english">{t('studio_subject_english')}</TmaSiteLink>
          : <button key={value} type="button" className="btn secondary sm" aria-current={value === subject ? 'page' : undefined}
            onClick={() => onPickSubject(value)}>{t(`studio_subject_${value}`)}</button>)}
      </nav>
      <h2 className="tma-uzbek__title">{t(`studio_subject_${subject}`)}</h2>
      {error && <div className="tma-err" role="alert">{error}</div>}
      {!data && !error && <div className="tma-list"><div className="tma-skel" /><div className="tma-skel" /></div>}
      {data && <>
      <div className="tma-uzbek__quick">
        <button type="button" className="tma-card tma-press" onClick={onOpenClassroom}>📚 {t('tma_uz_assigned', 'Assigned classroom tests')}</button>
        {subject === 'uzbek' && <TmaSiteLink className="tma-card tma-press" to="/essays/studio">✍️ {t('uzc_tool_essay', 'Essay studio')}</TmaSiteLink>}
        <button type="button" className="tma-card tma-press" onClick={onOpenResults}>📊 {t('uzc_tool_results', 'Results')}</button>
        <TmaSiteLink className="tma-card tma-press" to={`/${subject}#uzc-mistakes`}>🔍 {t('tma_uz_mistakes', 'Mistake analysis')}</TmaSiteLink>
        <TmaSiteLink className="tma-card tma-press" to={`/learning?subject=${subject}`}>🔁 {t('uzc_tool_revision', 'Smart Revision')}{data.learning.review_due ? ` · ${data.learning.review_due}` : ''}</TmaSiteLink>
        <TmaSiteLink className="tma-card tma-press" to={`/learning?subject=${subject}`}>🧭 {t('uzc_tool_path', 'Learning Path')}</TmaSiteLink>
      </div>

      {data.essays.assignments.length > 0 && (
        <section className="tma-uzbek__section">
          <h3>{t('tma_uz_assigned_essays', 'Assigned essays')}</h3>
          {data.essays.assignments.map((a) => (
            <button key={a.id} type="button" className="tma-card tma-press" onClick={web(`/essays/studio/${a.topic_id}`)}>
              {a.title}{a.due_at ? <span className="tma-muted"> · {new Date(a.due_at).toLocaleDateString()}</span> : null}
            </button>
          ))}
        </section>
      )}

      {data.tracks.map((track) => (
        <section key={track.key} className="tma-uzbek__section">
          <h3>{subject === 'law' && track.key === 'national_certificate'
            ? t('rash2_law_practice') : t(`uzc_track_${track.key}`, track.key)} <span className="tma-muted">· {track.count}</span></h3>
          {subject === 'uzbek' && track.key === 'national_certificate' && data.profiles.ms_uzbek && (
            <p className="tma-muted">{t('uzc_profile_ms', 'Official layout: {n} tasks, {m} minutes').replace('{n}', String(data.profiles.ms_uzbek.tasks)).replace('{m}', String(data.profiles.ms_uzbek.minutes))}</p>
          )}
          {track.key === 'attestation' && data.profiles.attestation_general && (
            <p className="tma-muted">{t('uzc_profile_att', 'Practice approximation: {n} tasks, {m} minutes').replace('{n}', String(data.profiles.attestation_general.tasks)).replace('{m}', String(data.profiles.attestation_general.minutes))}</p>
          )}
          {track.tests.length === 0
            ? <p className="tma-muted">{t('uzc_track_empty', 'No published tests in this track yet.')}</p>
            : track.tests.map((test) => (
              <button key={test.id} type="button" className="tma-card tma-press" onClick={() => onOpenTest(test.id)}>
                <span>{test.title}</span>
                <span className="tma-muted"> · {t('uzc_test_meta', '{q} questions').replace('{q}', String(test.questions))}{test.attempted ? ` · ${t('uzc_attempted', 'taken')}` : ''}</span>
              </button>
            ))}
        </section>
      ))}

      {data.areas.length > 0 && (
        <section className="tma-uzbek__section">
          <h3>{t('uzc_areas', 'Progress by area')}</h3>
          {data.areas.map((a) => (
            <div key={a.area} className="tma-uzbek__area">
              <span>{t(`uzc_area_${a.area}`, a.area)}</span>
              <span className="lp-bar" aria-hidden="true"><span className={a.accuracy < 60 ? 'is-weak' : ''} style={{ width: `${a.accuracy}%` }} /></span>
              <b>{a.accuracy}%</b>
            </div>
          ))}
        </section>
      )}
      <p className="tma-muted">{t('studio_profile_note', 'Scores on GRANDEC are practice estimates, not official UZBMB results.')}</p>
      </>}
    </div>
  );
}
