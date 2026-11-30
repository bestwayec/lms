import { useEffect, useState } from 'react';
import { useLang } from '../../i18n/LangContext';
import { TmaApi, tmaErrorMessage } from './api';

type Scope = 'platform' | 'group';

export default function LeaderboardTab() {
  const { t } = useLang();
  const [scope, setScope] = useState<Scope>('platform');
  const [period, setPeriod] = useState<'weekly' | 'all_time'>('weekly');
  const [groups, setGroups] = useState<any[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);

  const [platformData, setPlatformData] = useState<any | null>(null);
  const [groupData, setGroupData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    TmaApi.myGroups()
      .then((res) => {
        const grps = res.groups || [];
        setGroups(grps);
        if (grps.length > 0 && selectedGroupId === null) {
          setSelectedGroupId(grps[0].id);
        }
      })
      .catch(() => undefined);
  }, [selectedGroupId]);

  useEffect(() => {
    let alive = true;

    if (scope === 'platform') {
      TmaApi.platformLeaderboard(period)
        .then((data) => {
          if (alive) setPlatformData(data);
        })
        .catch((e) => {
          if (alive) setError(tmaErrorMessage(e, t('tma_loading_error')));
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    } else if (selectedGroupId) {
      TmaApi.groupLeaderboard(selectedGroupId)
        .then((data) => {
          if (alive) setGroupData(data);
        })
        .catch((e) => {
          if (alive) setError(tmaErrorMessage(e, t('tma_loading_error')));
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    }

    return () => {
      alive = false;
    };
  }, [scope, period, selectedGroupId, t]);

  const showLoading = loading && (scope === 'platform' || Boolean(selectedGroupId));

  return (
    <div className="tma-slide">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
        <h2 style={{ fontSize: 18, fontWeight: 800, margin: 0 }}>🏆 {t('leaderboard') || 'Peshqadamlar reytingi'}</h2>
      </div>

      {/* Scope toggle: Platform vs Group */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 16 }}>
        <button
          type="button"
          className={`tma-btn ${scope === 'platform' ? 'tma-btn-hl' : 'tma-btn-card'}`}
          style={{ padding: '10px 14px', fontSize: 13 }}
          onClick={() => setScope('platform')}
        >
          🌐 {t('platform_rating') || 'Umumiy reyting'}
        </button>
        <button
          type="button"
          className={`tma-btn ${scope === 'group' ? 'tma-btn-hl' : 'tma-btn-card'}`}
          style={{ padding: '10px 14px', fontSize: 13 }}
          onClick={() => setScope('group')}
        >
          🏫 {t('group_rating') || 'Sinfxona'}
        </button>
      </div>

      {scope === 'platform' && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
          <button
            type="button"
            className={`tma-badge ${period === 'weekly' ? 'tma-diff-medium' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: 12,
              cursor: 'pointer',
              border: period === 'weekly' ? 'none' : '1px solid var(--tma-border-strong)',
              background: period === 'weekly' ? 'var(--tma-accent)' : 'var(--tma-card)',
              color: period === 'weekly' ? '#fff' : 'var(--tma-muted)',
            }}
            onClick={() => setPeriod('weekly')}
          >
            {t('tma_lb_weekly_xp')}
          </button>
          <button
            type="button"
            className={`tma-badge ${period === 'all_time' ? 'tma-diff-medium' : ''}`}
            style={{
              padding: '6px 14px',
              fontSize: 12,
              cursor: 'pointer',
              border: period === 'all_time' ? 'none' : '1px solid var(--tma-border-strong)',
              background: period === 'all_time' ? 'var(--tma-accent)' : 'var(--tma-card)',
              color: period === 'all_time' ? '#fff' : 'var(--tma-muted)',
            }}
            onClick={() => setPeriod('all_time')}
          >
            {t('tma_lb_all_time')}
          </button>
        </div>
      )}

      {scope === 'group' && groups.length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <select
            className="tma-input"
            value={selectedGroupId || ''}
            onChange={(e) => setSelectedGroupId(Number(e.target.value))}
            style={{ fontWeight: 600 }}
          >
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name} ({g.teacher_name})
              </option>
            ))}
          </select>
        </div>
      )}

      {showLoading && (
        <div className="tma-list">
          <div className="tma-skel" />
          <div className="tma-skel" />
          <div className="tma-skel" />
        </div>
      )}

      {error && <div className="tma-err">{error}</div>}

      {/* Platform Leaderboard Render */}
      {!showLoading && scope === 'platform' && platformData && (
        <div>
          {platformData.opted_in === false && (
            <div className="tma-card" style={{ background: 'var(--tma-elevated)', borderColor: 'var(--tma-border-strong)', marginBottom: 16 }}>
              <p style={{ margin: '0 0 8px', fontWeight: 700, fontSize: 13, color: 'var(--tma-ink)' }}>
                🔒 {t('tma_lb_opt_in_title')}
              </p>
              <p className="tma-muted" style={{ margin: '0 0 10px', fontSize: 12 }}>
                {t('tma_lb_opt_in_desc')}
              </p>
              <button
                type="button"
                className="tma-btn tma-btn-hl"
                style={{ padding: '8px 14px', fontSize: 12 }}
                onClick={async () => {
                  try {
                    await TmaApi.updateGamificationSettings({ leaderboard_opt_in: true });
                    const refreshed = await TmaApi.platformLeaderboard(period);
                    setPlatformData(refreshed);
                  } catch {
                    /* ignore */
                  }
                }}
              >
                {t('tma_lb_join_btn')}
              </button>
            </div>
          )}
          {platformData.user_rank && (
            <div className="tma-card" style={{ background: 'var(--tma-accent-light)', borderColor: 'var(--tma-streak-border)', marginBottom: 16 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <span style={{ fontWeight: 700, color: 'var(--tma-accent-text)', fontSize: 13 }}>
                  ⚡ {t('tma_lb_your_rank')}:
                </span>
                <span style={{ fontWeight: 800, fontSize: 16, color: 'var(--tma-accent)' }}>
                  #{platformData.user_rank}
                </span>
              </div>
            </div>
          )}

          <div className="tma-list">
            {(platformData.items || []).map((item: any) => (
              <div
                key={item.rank}
                className="tma-card"
                style={{
                  padding: '12px 16px',
                  background: item.is_current_user ? 'var(--tma-accent-light)' : 'var(--tma-card)',
                  border: item.is_current_user ? '1.5px solid var(--tma-accent)' : '1px solid var(--tma-border)',
                }}
              >
                <div className="tma-row">
                  <div
                    style={{
                      width: 32,
                      fontSize: 16,
                      fontWeight: 800,
                      textAlign: 'center',
                    }}
                  >
                    {item.badge}
                  </div>
                  <div className="tma-grow">
                    <p className="tma-title" style={{ fontSize: 14 }}>
                      {item.display_name}
                      {item.is_current_user && (
                        <span className="tma-badge" style={{ marginLeft: 6, background: '#fef3c7', color: 'var(--warning-text)' }}>
                          Siz
                        </span>
                      )}
                    </p>
                    {typeof item.streak === 'number' && item.streak > 0 && (
                      <p className="tma-sub" style={{ marginTop: 2 }}>
                        🔥 {item.streak} kun streak
                      </p>
                    )}
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <span style={{ fontWeight: 800, fontSize: 15, color: 'var(--warning-text)' }}>
                      {item.xp} XP
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Group Leaderboard Render */}
      {!showLoading && scope === 'group' && groups.length === 0 && (
        <div className="tma-card tma-center" style={{ padding: 28 }}>
          <div style={{ fontSize: 36, marginBottom: 10 }}>🏫</div>
          <p style={{ margin: '0 0 6px', fontWeight: 700, fontSize: 15 }}>Sinfxona guruhlari topilmadi</p>
          <p className="tma-muted" style={{ margin: 0, fontSize: 12 }}>
            Guruh reytingini ko'rish uchun avval Sinfxona bo'limidan guruhga qo'shiling.
          </p>
        </div>
      )}
      {!showLoading && scope === 'group' && groupData && (
        <div>
          <div className="tma-list">
            {(groupData.leaderboard || []).map((item: any) => (
              <div
                key={item.student_id}
                className="tma-card"
                style={{
                  padding: '12px 16px',
                  background: item.is_me ? 'var(--tma-accent-light)' : 'var(--tma-card)',
                  border: item.is_me ? '1.5px solid var(--tma-accent)' : '1px solid var(--tma-border)',
                }}
              >
                <div className="tma-row">
                  <div
                    style={{
                      width: 32,
                      fontSize: 16,
                      fontWeight: 800,
                      textAlign: 'center',
                    }}
                  >
                    {item.badge}
                  </div>
                  <div className="tma-grow">
                    <p className="tma-title" style={{ fontSize: 14 }}>
                      {item.full_name}
                      {item.is_me && (
                        <span className="tma-badge" style={{ marginLeft: 6, background: '#fef3c7', color: 'var(--warning-text)' }}>
                          Siz
                        </span>
                      )}
                    </p>
                    <p className="tma-sub" style={{ marginTop: 2 }}>
                      📝 {item.tests_count} test ({item.avg_percentage}%) · ✍️ {item.essays_count} esse
                    </p>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <span style={{ fontWeight: 800, fontSize: 14, color: 'var(--success-text)' }}>
                      {item.score_metric} ball
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
