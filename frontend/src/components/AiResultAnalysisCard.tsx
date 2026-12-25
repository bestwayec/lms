import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Alert } from './ui';
import { api } from '../lib/api';
import { useLang } from '../i18n/LangContext';

interface ExamAnalysisData {
  strengths: string[];
  weak_topics: string[];
  level_explanation: string;
  study_plan_3_days: string[];
  practice_cta?: string;
}

interface AiAnalysisResponse {
  ok: boolean;
  cached?: boolean;
  error_message?: string;
  analysis: ExamAnalysisData | null;
}

export default function AiResultAnalysisCard({ resultId }: { resultId: number }) {
  const { t } = useLang();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [upgradeUrl, setUpgradeUrl] = useState('');
  const [data, setData] = useState<ExamAnalysisData | null>(null);

  async function runAnalysis(refresh = false) {
    setLoading(true);
    setError('');
    setUpgradeUrl('');
    try {
      const res = await api<AiAnalysisResponse>(`/api/v1/results/${resultId}/ai-analysis/`, {
        method: 'POST',
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok || !res.analysis) {
        setError(res.error_message || t('ai_res_unavailable', "AI tahlil vaqtincha mavjud emas. Keyinroq qayta urinib ko'ring."));
      } else {
        setData(res.analysis);
      }
    } catch (e: unknown) {
      const maybe = e as { data?: { code?: string; message?: string; message_uz?: string; upgrade_url?: string } };
      if (maybe?.data?.code === 'PRO_REQUIRED') {
        setError(maybe.data.message || maybe.data.message_uz || t('ai_res_pro_required', 'Bu funksiya faqat PRO yoki Premium obuna egalari uchun.'));
        setUpgradeUrl(maybe.data.upgrade_url || '/profile?tab=billing');
      } else {
        setError(e instanceof Error ? e.message : t('ai_res_load_err', "AI tahlilni yuklab bo'lmadi."));
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="card" style={{ padding: 16, marginTop: 16 }} aria-label={t('ai_res_title', 'AI natija tahlili')}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: '1rem' }}>{t('ai_res_title', 'AI natija tahlili')}</h3>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            {t('ai_res_subtitle', "Shaxsiy ma'lumotlarsiz (anonim) kuchli/zaif tomonlar va 3 kunlik tayyorgarlik rejasi.")}
          </p>
        </div>
        <button
          type="button"
          className="btn secondary sm"
          disabled={loading}
          onClick={() => void runAnalysis(Boolean(data))}
        >
          {loading ? t('ai_res_analyzing', 'Tahlil qilinmoqda...') : data ? t('refresh', 'Yangilash') : t('ai_res_btn', 'AI tahlil olish')}
        </button>
      </div>

      {error && (
        <div style={{ marginTop: 12 }}>
          <Alert tone="warning">{error}</Alert>
          {upgradeUrl && (
            <div style={{ marginTop: 8 }}>
              <Link to={upgradeUrl} className="btn primary sm">{t('ai_res_upgrade', "PRO tarifga o'tish")}</Link>
            </div>
          )}
        </div>
      )}

      {data && (
        <div style={{ marginTop: 14, display: 'grid', gap: 12 }}>
          <div>
            <strong>{t('ai_res_why_level', 'Nima uchun shu daraja?')}</strong>
            <p className="muted small" style={{ margin: '4px 0 0' }}>{data.level_explanation}</p>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
            <div>
              <strong>{t('ai_res_strengths', 'Kuchli tomonlar')}</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {data.strengths.map((item, idx) => <li key={idx} className="small">{item}</li>)}
              </ul>
            </div>
            <div>
              <strong>{t('ai_res_weak_topics', 'Zaif mavzular')}</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {data.weak_topics.map((item, idx) => <li key={idx} className="small">{item}</li>)}
              </ul>
            </div>
          </div>
          <div>
            <strong>{t('ai_res_plan_3d', "3 kunlik o'qish rejasi")}</strong>
            <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
              {data.study_plan_3_days.map((step, idx) => <li key={idx} className="small">{step}</li>)}
            </ul>
          </div>
          <div>
            <Link to="/tests" className="btn primary sm">
              {data.practice_cta || t('ai_res_practice_cta', 'Tavsiya etilgan mashq testini boshlash')}
            </Link>
          </div>
        </div>
      )}
    </section>
  );
}
