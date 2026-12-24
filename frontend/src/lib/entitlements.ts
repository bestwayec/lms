import { useEffect, useState } from 'react';
import { api } from './api';

export interface UserCapabilities {
  tier: 'free' | 'pro' | 'premium' | 'staff' | 'admin';
  can_access_bmb_mocks: boolean;
  can_access_rasch_details: boolean;
  can_access_ai_analysis: boolean;
  can_access_ai_essays: boolean;
  can_access_error_practice: boolean;
  can_use_titul_omr: boolean;
  can_scan_titul_now: boolean;
  titul_monthly_scan_limit: number | null;
  titul_scans_used: number;
  titul_expires_at: string | null;
  allowed_subjects: string[];
}

export function fetchCapabilities(): Promise<UserCapabilities> {
  return api<UserCapabilities>('/api/v1/auth/capabilities/');
}

export function useCapabilities() {
  const [caps, setCaps] = useState<UserCapabilities | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetchCapabilities()
      .then((res) => {
        if (active) setCaps(res);
      })
      .catch(() => {
        if (active) setCaps(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return { caps, loading };
}
