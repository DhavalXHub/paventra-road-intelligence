import { useQuery } from '@tanstack/react-query';
import api from './api';
import type { PrivacyPolicy } from '../types';

export function usePrivacyPolicy() {
  return useQuery<PrivacyPolicy>({
    queryKey: ['privacy-policy'],
    queryFn: () => api.get('/privacy/policy').then((r) => r.data),
    staleTime: 60000,
  });
}
