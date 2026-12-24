import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Alert } from '../ui';
import { api } from '../../lib/api';

interface RubricItem {
  id: number;
  name: string;
  subject: string;
  is_active: boolean;
  max_score?: number;
  criteria_count?: number;
}

/**
 * Admin Dynamic Essay Rubric CRUD panel wired to /api/v1/panel/essay-rubrics/.
 */
export default function PanelEssayRubricsCard() {
  const [items, setItems] = useState<RubricItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState('');
  const [subject, setSubject] = useState('uzbek');

  const load = useCallback(() => {
    return api<{ results?: RubricItem[] } | RubricItem[]>('/api/v1/panel/essay-rubrics/')
      .then((res) => {
        setItems(Array.isArray(res) ? res : (res.results ?? []));
        setError('');
      })
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : "Rubrikalarni yuklab bo'lmadi.");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    setError('');
    try {
      await api('/api/v1/panel/essay-rubrics/', {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), subject, is_active: true }),
      });
      setName('');
      load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Rubrika yaratib bo'lmadi.");
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(item: RubricItem) {
    setError('');
    try {
      await api(`/api/v1/panel/essay-rubrics/${item.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !item.is_active }),
      });
      load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Rubrika holatini yangilab bo'lmadi.");
    }
  }

  async function removeItem(item: RubricItem) {
    setError('');
    try {
      await api(`/api/v1/panel/essay-rubrics/${item.id}/`, { method: 'DELETE' });
      load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Rubrikani o'chirib bo'lmadi.");
    }
  }

  return (
    <section className="card" style={{ padding: 18, marginTop: 20 }} aria-label="AI Esse Rubrikalari">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.08rem' }}>AI Esse Rubrikalari (Dinamik)</h2>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            OpenRouter orqali esse tekshirish mezonlarini shu yerdan boshqaring.
          </p>
        </div>
      </div>

      <form onSubmit={handleCreate} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
        <input
          className="input"
          style={{ flex: '1 1 220px', minHeight: 40 }}
          placeholder="Yangi rubrika nomi..."
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          className="input"
          style={{ minHeight: 40 }}
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
        >
          <option value="uzbek">Ona tili</option>
          <option value="english">Ingliz tili</option>
          <option value="chemistry">Kimyo</option>
          <option value="biology">Biologiya</option>
          <option value="law">Huquq</option>
        </select>
        <button type="submit" className="btn primary sm" disabled={saving || !name.trim()}>
          {saving ? 'Saqlanmoqda...' : '+ Rubrika qo\'shish'}
        </button>
      </form>

      {error && (
        <div style={{ marginTop: 12 }}>
          <Alert tone="danger">{error}</Alert>
        </div>
      )}

      {loading ? (
        <p className="muted small" style={{ marginTop: 12 }}>Yuklanmoqda...</p>
      ) : items.length === 0 ? (
        <p className="muted small" style={{ marginTop: 12 }}>Hozircha dinamik rubrika yaratilmagan.</p>
      ) : (
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="data">
            <thead>
              <tr>
                <th>Nomi</th>
                <th>Fan</th>
                <th>Holat</th>
                <th>Amallar</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td><strong>{item.name}</strong></td>
                  <td><span className="badge">{item.subject}</span></td>
                  <td>
                    <span className={`badge ${item.is_active ? 'green' : 'amber'}`}>
                      {item.is_active ? 'Faol' : 'Nofaol'}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" className="btn sm secondary" onClick={() => void toggleActive(item)}>
                        {item.is_active ? "O'chirish" : 'Yoqish'}
                      </button>
                      <button type="button" className="btn sm danger" onClick={() => void removeItem(item)}>
                        O'chirish (butunlay)
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
