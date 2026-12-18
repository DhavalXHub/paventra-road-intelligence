import { useQuery } from '@tanstack/react-query';
import api from './api';

export interface Hotspot {
  rank: number;
  count: number;
  open_count: number;
  centre_lat: number;
  centre_lon: number;
  radius_m: number;
  total_open_priority: number;
  mean_priority: number | null;
  max_priority: number | null;
  oldest_open_days: number | null;
  severity_counts: Record<string, number>;
  damage_type_counts: Record<string, number>;
  reports: { id: string; public_ref: string; status: string; priority_score: number | null }[];
}

export interface HotspotResponse {
  enabled: boolean;
  params?: { eps_m: number; min_reports: number; include_closed: boolean };
  reports_considered?: number;
  unclustered_reports?: number;
  hotspots: Hotspot[];
  method?: string;
}

export function useHotspots(epsM: number | null, minReports: number | null, includeClosed: boolean) {
  return useQuery<HotspotResponse>({
    queryKey: ['hotspots', epsM, minReports, includeClosed],
    queryFn: () =>
      api
        .get('/analytics/hotspots', {
          params: { ...(epsM ? { eps_m: epsM } : {}), ...(minReports ? { min_reports: minReports } : {}), include_closed: includeClosed },
        })
        .then((r) => r.data),
    staleTime: 60_000,
    retry: false,
  });
}
