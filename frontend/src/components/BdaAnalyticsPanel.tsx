import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { BarChart3, Database, Gauge, Image as ImageIcon } from 'lucide-react';
import api from '../lib/api';
import { formatNumber } from '../lib/formatters';
import { Card, CardHeader, CardTitle } from './Card';
import { Skeleton } from './Feedback';
import type {
  BdaBenchmark,
  BdaBoundingBoxSummary,
  BdaClassDistribution,
  BdaDatasetSummary,
  BdaTopImage,
} from '../types';

const CLASS_COLORS = ['#16a34a', '#2563eb', '#f59e0b', '#f97316', '#8b5cf6', '#64748b'];

function useBdaQuery<T>(key: string, path: string) {
  return useQuery<T>({
    queryKey: ['bda', key],
    queryFn: () => api.get(path).then((response) => response.data),
    staleTime: 300000,
    retry: 1,
  });
}

export function BdaAnalyticsPanel() {
  const summary = useBdaQuery<BdaDatasetSummary>('summary', '/bda/dataset-summary');
  const classes = useBdaQuery<BdaClassDistribution[]>('classes', '/bda/class-distribution');
  const topImages = useBdaQuery<BdaTopImage[]>('top-images', '/bda/top-images');
  const bbox = useBdaQuery<BdaBoundingBoxSummary>('bbox', '/bda/bbox-summary');
  const benchmark = useBdaQuery<BdaBenchmark>('benchmark', '/bda/benchmark');

  const hasError = [summary, classes, topImages, bbox, benchmark].some((query) => query.isError);
  if (summary.isLoading) return <Skeleton className="h-96" />;
  if (summary.isError || !summary.data) {
    return (
      <Card>
        <CardHeader><CardTitle>RDD2022 Dataset Analytics</CardTitle></CardHeader>
        <p className="text-sm text-red-600">Offline BDA results are currently unavailable.</p>
        <p className="text-xs text-gray-500 mt-1">Run the offline Spark materialization before refreshing this page.</p>
      </Card>
    );
  }

  const data = summary.data;
  const classRows = classes.data ?? [];
  const topRows = topImages.data ?? [];

  return (
    <Card className="border-blue-200 shadow-sm">
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <div>
            <CardTitle>RDD2022 Dataset Analytics</CardTitle>
            <p className="text-xs text-gray-500 mt-0.5">
              Offline Spark results from the local RDD2022 India training snapshot. Separate from live Paventra reports.
            </p>
          </div>
          <span className="text-[11px] font-medium text-blue-700 bg-blue-50 border border-blue-200 rounded px-2 py-1">
            {data.spark_master}
          </span>
        </div>
      </CardHeader>

      <div className="space-y-5">
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          {[
            { label: 'Training images', value: data.total_images.toLocaleString(), icon: ImageIcon },
            { label: 'Annotations', value: data.total_annotations.toLocaleString(), icon: Database },
            { label: 'With damage', value: data.images_with_damage.toLocaleString(), icon: BarChart3 },
            { label: 'Without damage', value: data.images_without_damage.toLocaleString(), icon: ImageIcon },
            { label: 'Avg/image', value: formatNumber(data.average_annotations_per_image, 2), icon: Gauge },
          ].map(({ label, value, icon: Icon }) => (
            <div key={label} className="p-3 bg-gray-50 rounded-md border border-gray-200">
              <Icon className="w-4 h-4 text-gray-500 mb-2" />
              <p className="text-lg font-bold text-gray-900">{value}</p>
              <p className="text-xs text-gray-500">{label}</p>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="border border-gray-200 rounded-md p-3">
            <p className="text-xs font-semibold text-gray-700 mb-2">Damage category distribution</p>
            {classes.isLoading ? <Skeleton className="h-48" /> : (
              <ResponsiveContainer width="100%" height={190}>
                <BarChart data={classRows} margin={{ left: -20, right: 8, bottom: 8 }}>
                  <XAxis dataKey="damage_class" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
                  <Tooltip contentStyle={{ fontSize: 12 }} />
                  <Bar dataKey="annotation_count" radius={[3, 3, 0, 0]}>
                    {classRows.map((row, index) => <Cell key={row.damage_class} fill={CLASS_COLORS[index % CLASS_COLORS.length]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>

          <div className="border border-gray-200 rounded-md p-3">
            <p className="text-xs font-semibold text-gray-700 mb-2">Images with the most annotations</p>
            {topImages.isLoading ? <Skeleton className="h-48" /> : (
              <div className="overflow-auto max-h-48">
                <table className="w-full text-xs text-left">
                  <thead className="text-gray-500 border-b border-gray-200">
                    <tr><th className="py-2">Image</th><th className="py-2 text-right">Objects</th></tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {topRows.slice(0, 8).map((row) => (
                      <tr key={row.image_id}>
                        <td className="py-1.5 font-mono text-gray-700">{row.filename}</td>
                        <td className="py-1.5 text-right font-semibold">{row.object_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xs text-gray-500">Largest image annotation count</p>
            <p className="text-lg font-bold text-gray-900">{data.maximum_annotations_on_one_image}</p>
          </div>
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xs text-gray-500">Average bounding-box area</p>
            <p className="text-lg font-bold text-gray-900">{formatNumber(bbox.data?.average_bbox_area, 0)}</p>
          </div>
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xs text-gray-500">Pandas/Spark parity</p>
            <p className={`text-lg font-bold ${benchmark.data?.results_equivalent ? 'text-green-700' : 'text-red-700'}`}>
              {benchmark.data ? (benchmark.data.results_equivalent ? 'Verified' : 'Mismatch') : '—'}
            </p>
          </div>
        </div>

        {benchmark.data && (
          <p className="text-xs text-gray-500">
            Spark query: {formatNumber(benchmark.data.spark_query_seconds_after_cache, 2)}s after cache; 
            Pandas read and query: {formatNumber(benchmark.data.pandas_seconds_including_read, 2)}s.
            {hasError ? ' Some optional BDA details could not be loaded.' : ''}
          </p>
        )}
      </div>
    </Card>
  );
}
