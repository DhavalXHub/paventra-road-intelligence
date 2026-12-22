import { useQuery } from '@tanstack/react-query';
import { Info } from 'lucide-react';
import api from '../../lib/api';
import { Card } from '../Card';

/**
 * The record-level dataset behind the Data Explorer and Advanced Insights tabs (image and object records derived from
 * RDD2022) is not shipped with every edition, for example the free public demo. This asks the server which files exist,
 * using the same cached request as the Processing tab, so those tabs can say so plainly instead of failing.
 */
export function useDatasetAvailable(): { ready: boolean; available: boolean } {
  const { data, isLoading, isError } = useQuery<Record<string, any>>({
    queryKey: ['bda', 'processing-status'],
    queryFn: () => api.get('/bda/processing-status').then(r => r.data),
    staleTime: 60000,
  });
  if (isLoading) return { ready: false, available: false };
  // when the status itself cannot be read, try the real request and let its own error handling speak
  if (isError || !data?.output_files) return { ready: true, available: true };
  const f = data.output_files;
  return { ready: true, available: Boolean(f.image_records_parquet?.exists && f.object_records_parquet?.exists) };
}

export function DatasetNotIncluded({ what }: { what: string }) {
  return (
    <Card>
      <div className="flex items-start gap-3" role="note">
        <Info className="w-5 h-5 text-blue-700 flex-shrink-0 mt-0.5" aria-hidden="true" />
        <div className="text-sm text-gray-700 space-y-1">
          <p className="font-semibold text-gray-900">{what} is not part of this edition</p>
          <p>
            It reads the record-level road-damage dataset (RDD2022 image and object records), which is left out of the
            public demo. The Overview, Dataset, Damage and Benchmark tabs use the stored summary results and still work.
            Run the project locally with the dataset processed to use this tab.
          </p>
        </div>
      </div>
    </Card>
  );
}
