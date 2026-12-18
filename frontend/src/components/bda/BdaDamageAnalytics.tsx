import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
} from 'recharts';
import api from '../../lib/api';
import { formatNumber, formatInteger } from '../../lib/formatters';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import type { BdaClassDistribution, BdaBoundingBoxSummary, BdaTopImage } from '../../types';

const CLASS_COLORS = ['#16a34a','#2563eb','#f59e0b','#f97316','#8b5cf6','#64748b','#ec4899','#0891b2','#7c3aed','#92400e'];

export function BdaDamageAnalytics() {
  const { data: classes, isLoading: clsLoading } = useQuery<BdaClassDistribution[]>({
    queryKey: ['bda', 'class-distribution'],
    queryFn: () => api.get('/bda/class-distribution').then(r => r.data),
    staleTime: 300000,
  });

  const { data: bbox } = useQuery<BdaBoundingBoxSummary>({
    queryKey: ['bda', 'bbox-summary'],
    queryFn: () => api.get('/bda/bbox-summary').then(r => r.data),
    staleTime: 300000,
  });

  const { data: topImages } = useQuery<BdaTopImage[]>({
    queryKey: ['bda', 'top-images'],
    queryFn: () => api.get('/bda/top-images').then(r => r.data),
    staleTime: 300000,
  });

  const { data: advanced } = useQuery<Record<string, any>>({
    queryKey: ['bda', 'advanced-analytics'],
    queryFn: () => api.get('/bda/advanced-analytics').then(r => r.data),
    staleTime: 300000,
  });

  if (clsLoading) return <Skeleton className="h-96" />;
  if (!classes) return <Card><p className="text-sm text-red-600">Damage analytics unavailable.</p></Card>;

  const classAreaData = classes.map((c, i) => ({
    name: c.damage_class,
    count: c.annotation_count,
    avg_area: Math.round(c.average_bbox_area),
    min_area: c.minimum_bbox_area,
    max_area: c.maximum_bbox_area,
    fill: CLASS_COLORS[i % CLASS_COLORS.length],
  }));

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-gray-900">Damage Analytics</h2>
        <p className="text-xs text-gray-500 mt-0.5">
          Annotation frequency, bounding-box dimensions and top-annotated images from the RDD2022 India training set.
        </p>
      </div>

      {/* BBox summary KPIs */}
      {bbox && (
        <div className="grid grid-cols-3 gap-3">
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xl font-bold text-gray-900">{formatNumber(bbox.average_bbox_width, 1)} px</p>
            <p className="text-xs text-gray-500 mt-0.5">Avg BBox Width</p>
          </div>
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xl font-bold text-gray-900">{formatNumber(bbox.average_bbox_height, 1)} px</p>
            <p className="text-xs text-gray-500 mt-0.5">Avg BBox Height</p>
          </div>
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xl font-bold text-gray-900">{formatInteger(bbox.average_bbox_area)} px²</p>
            <p className="text-xs text-gray-500 mt-0.5">Avg BBox Area</p>
          </div>
        </div>
      )}

      {/* Per-class avg bbox area */}
      <Card>
        <CardHeader><CardTitle>Avg Bounding-Box Area per Damage Class</CardTitle></CardHeader>
        <ResponsiveContainer width="100%" height={210}>
          <BarChart data={classAreaData} margin={{ left: -10, bottom: 5 }}>
            <XAxis dataKey="name" tick={{ fontSize: 10 }} />
            <YAxis tick={{ fontSize: 10 }} tickFormatter={v => `${(v/1000).toFixed(0)}k`} />
            <Tooltip
              contentStyle={{ fontSize: 11 }}
              formatter={(v: number) => [`${v.toLocaleString()} px²`, 'Avg Area']}
            />
            <Bar dataKey="avg_area" radius={[3, 3, 0, 0]}>
              {classAreaData.map((d, i) => <Cell key={i} fill={d.fill} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <p className="text-[10px] text-gray-500 mt-1">
          D20 (Alligator Crack) has the largest average bounding box, suggesting broader road surface coverage.
          Pixel area in 720×720 images — not a real-world measurement.
        </p>
      </Card>

      {/* Per-class statistics table */}
      {advanced?.class_statistics && (
        <Card>
          <CardHeader><CardTitle>Per-Class BBox Area Statistics</CardTitle></CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
                <tr>
                  <th className="py-2 px-3">Class</th>
                  <th className="py-2 px-3 text-right">Count</th>
                  <th className="py-2 px-3 text-right">Mean Area</th>
                  <th className="py-2 px-3 text-right">Median Area</th>
                  <th className="py-2 px-3 text-right">Std Dev</th>
                  <th className="py-2 px-3 text-right">Min</th>
                  <th className="py-2 px-3 text-right">Max</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {Object.entries(advanced.class_statistics as Record<string, any>).map(([cls, stats]) => (
                  <tr key={cls} className="hover:bg-gray-50/50">
                    <td className="py-2 px-3 font-mono font-bold text-gray-900">{cls}</td>
                    <td className="py-2 px-3 text-right">{formatInteger(stats.count)}</td>
                    <td className="py-2 px-3 text-right font-mono">{formatNumber(stats.mean_area, 0)}</td>
                    <td className="py-2 px-3 text-right font-mono">{formatNumber(stats.median_area, 0)}</td>
                    <td className="py-2 px-3 text-right font-mono text-gray-500">{formatNumber(stats.std_area, 0)}</td>
                    <td className="py-2 px-3 text-right text-gray-500">{formatInteger(stats.min_area)}</td>
                    <td className="py-2 px-3 text-right text-gray-500">{formatInteger(stats.max_area)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Multi-class images */}
      {advanced && (
        <div className="grid grid-cols-2 gap-3">
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xl font-bold text-gray-900">{(advanced.images_with_multiple_classes as number).toLocaleString()}</p>
            <p className="text-xs text-gray-500 mt-0.5">Images with 2+ Damage Classes</p>
          </div>
          <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-xl font-bold text-gray-900">{(advanced.images_with_3_plus_classes as number).toLocaleString()}</p>
            <p className="text-xs text-gray-500 mt-0.5">Images with 3+ Damage Classes</p>
          </div>
        </div>
      )}

      {/* Top annotated images */}
      {topImages && topImages.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Top 20 Images by Annotation Count</CardTitle></CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
                <tr>
                  <th className="py-2 px-3">Rank</th>
                  <th className="py-2 px-3">Image File</th>
                  <th className="py-2 px-3 text-right">Objects</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {topImages.slice(0, 20).map((img, idx) => (
                  <tr key={img.image_id} className="hover:bg-gray-50/50">
                    <td className="py-1.5 px-3 text-gray-500">#{idx + 1}</td>
                    <td className="py-1.5 px-3 font-mono text-gray-700">{img.filename}</td>
                    <td className="py-1.5 px-3 text-right font-semibold text-gray-900">{img.object_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Aspect ratio note */}
      {advanced?.aspect_ratio_stats && (
        <Card>
          <CardHeader><CardTitle>Bounding-Box Dimension Summary</CardTitle></CardHeader>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            {[
              { label: 'Avg Width', value: `${formatNumber(advanced.bbox_width_stats?.mean, 1)} px` },
              { label: 'Avg Height', value: `${formatNumber(advanced.bbox_height_stats?.mean, 1)} px` },
              { label: 'Avg Aspect Ratio', value: formatNumber(advanced.aspect_ratio_stats?.mean, 2) },
              { label: 'Max Aspect Ratio', value: formatNumber(advanced.aspect_ratio_stats?.max, 2) },
              { label: 'Width Std Dev', value: `${formatNumber(advanced.bbox_width_stats?.std, 1)} px` },
              { label: 'Height Std Dev', value: `${formatNumber(advanced.bbox_height_stats?.std, 1)} px` },
              { label: 'Width Q75', value: `${formatNumber(advanced.bbox_width_stats?.['75%'], 0)} px` },
              { label: 'Height Q75', value: `${formatNumber(advanced.bbox_height_stats?.['75%'], 0)} px` },
            ].map(m => (
              <div key={m.label} className="p-2 bg-gray-50 rounded border border-gray-200">
                <p className="font-bold text-gray-900">{m.value}</p>
                <p className="text-gray-500">{m.label}</p>
              </div>
            ))}
          </div>
          <p className="text-[10px] text-gray-500 mt-2">
            Aspect ratio &gt; 1 indicates wider-than-tall bounding boxes, consistent with road crack patterns.
          </p>
        </Card>
      )}
    </div>
  );
}
