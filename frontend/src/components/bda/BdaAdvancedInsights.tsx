import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
} from 'recharts';
import api from '../../lib/api';
import { formatNumber, formatInteger } from '../../lib/formatters';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import { useDatasetAvailable, DatasetNotIncluded } from './useDatasetAvailable';
import { AlertTriangle } from 'lucide-react';

const CLASS_COLORS = ['#16a34a','#2563eb','#f59e0b','#f97316','#8b5cf6','#64748b','#ec4899','#0891b2','#7c3aed','#92400e'];

export function BdaAdvancedInsights() {
  const dataset = useDatasetAvailable();
  const { data, isLoading, isError } = useQuery<Record<string, any>>({
    queryKey: ['bda', 'advanced-analytics'],
    queryFn: () => api.get('/bda/advanced-analytics').then(r => r.data),
    staleTime: 300000,
    enabled: dataset.ready && dataset.available,
  });

  if (!dataset.ready) return <Skeleton className="h-96" />;
  if (!dataset.available) return <DatasetNotIncluded what="Advanced Insights" />;
  if (isLoading) return <Skeleton className="h-96" />;
  if (isError || !data) return (
    <Card><p className="text-sm text-red-700">Advanced analytics unavailable.</p></Card>
  );

  const classStats = data.class_statistics as Record<string, any>;
  const objCountDist = data.object_count_distribution as Record<string, number>;
  const densityPercentiles = data.annotation_density_percentiles as Record<string, number>;
  const outlierCount = data.outliers_by_object_count?.length ?? 0;
  const bboxOutlierCount = data.outliers_by_bbox_area?.length ?? 0;

  const classBarData = Object.entries(classStats)
    .sort(([, a], [, b]) => (b as any).count - (a as any).count)
    .map(([cls, stats], i) => ({
      name: cls,
      count: (stats as any).count,
      mean_area: (stats as any).mean_area,
      fill: CLASS_COLORS[i % CLASS_COLORS.length],
    }));

  const distData = Object.entries(objCountDist)
    .slice(0, 12)
    .map(([k, v]) => ({ objects: k, images: v }));

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-gray-900">Advanced Analytics & Insights</h2>
        <p className="text-xs text-gray-500 mt-0.5">
          Statistical analysis: class imbalance, outlier detection, annotation density percentiles, and multi-damage findings.
          All metrics computed from actual RDD2022 Parquet records.
        </p>
      </div>

      {/* Key findings */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-red-600">{data.class_imbalance_ratio.toLocaleString()}×</p>
          <p className="text-xs text-gray-500 mt-0.5">Class Imbalance Ratio</p>
          <p className="text-[10px] text-gray-500 mt-0.5">{data.dominant_class} vs {data.rarest_class}</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-amber-700">{outlierCount}</p>
          <p className="text-xs text-gray-500 mt-0.5">Object Count Outliers</p>
          <p className="text-[10px] text-gray-500 mt-0.5">IQR threshold: &gt;{data.iqr_outlier_threshold}</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-purple-600">{bboxOutlierCount}</p>
          <p className="text-xs text-gray-500 mt-0.5">BBox Area Outliers</p>
          <p className="text-[10px] text-gray-500 mt-0.5">|Z-score| &gt; 3σ</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-blue-600">{data.images_with_multiple_classes}</p>
          <p className="text-xs text-gray-500 mt-0.5">Multi-Class Images</p>
          <p className="text-[10px] text-gray-500 mt-0.5">2+ damage types</p>
        </div>
      </div>

      {/* Class imbalance analysis */}
      <Card className="border-amber-200">
        <CardHeader>
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-700" />
            <CardTitle>Class Imbalance Analysis</CardTitle>
          </div>
        </CardHeader>
        <div className="space-y-3">
          <div className="flex gap-3 flex-wrap text-xs">
            <div className="flex items-center gap-1.5">
              <span className="font-semibold text-gray-700">Dominant class:</span>
              <span className="font-mono bg-red-50 text-red-700 border border-red-200 rounded px-2 py-0.5">{data.dominant_class}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="font-semibold text-gray-700">Rarest class:</span>
              <span className="font-mono bg-blue-50 text-blue-700 border border-blue-200 rounded px-2 py-0.5">{data.rarest_class}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="font-semibold text-gray-700">Ratio:</span>
              <span className="font-mono">{data.class_imbalance_ratio.toLocaleString()}×</span>
            </div>
          </div>
          <p className="text-xs text-gray-600">
            The dominant class <strong>{data.dominant_class}</strong> has {data.class_imbalance_ratio.toLocaleString()}× more annotations than
            the rarest class <strong>{data.rarest_class}</strong>. This severe imbalance should be addressed with oversampling,
            class weighting, or augmentation when training detection models on this dataset.
          </p>
          <ResponsiveContainer width="100%" height={190}>
            <BarChart data={classBarData} margin={{ left: -15, bottom: 5 }}>
              <XAxis dataKey="name" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip contentStyle={{ fontSize: 11 }} formatter={(v: number) => [v.toLocaleString(), 'Annotations']} />
              <Bar dataKey="count" radius={[3, 3, 0, 0]}>
                {classBarData.map((d, i) => <Cell key={i} fill={d.fill} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {/* Annotation density percentiles */}
      <Card>
        <CardHeader><CardTitle>Annotation Density Percentiles</CardTitle></CardHeader>
        <div className="grid grid-cols-4 sm:grid-cols-7 gap-2">
          {Object.entries(densityPercentiles).map(([pct, val]) => (
            <div key={pct} className="text-center p-2 bg-gray-50 rounded border border-gray-200">
              <p className="text-sm font-bold text-gray-900">{formatNumber(val, 0)}</p>
              <p className="text-[10px] text-gray-500">{pct.toUpperCase()}</p>
            </div>
          ))}
        </div>
        <p className="text-[10px] text-gray-500 mt-2">
          Annotations per image across training set. P50=median image has fewer than 2 damage objects. P99 has the densest annotation.
        </p>
      </Card>

      {/* Object count distribution */}
      {distData.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Image Distribution by Object Count</CardTitle></CardHeader>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={distData} margin={{ left: -15 }}>
              <XAxis dataKey="objects" tick={{ fontSize: 10 }} label={{ value: 'Objects per Image', position: 'insideBottom', offset: -2, fontSize: 9 }} />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip contentStyle={{ fontSize: 11 }} formatter={(v: number) => [v.toLocaleString(), 'Images']} />
              <Bar dataKey="images" fill="#2563eb" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      )}

      {/* Outlier tables */}
      {data.outliers_by_object_count?.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Object-Count Outlier Images (IQR method, threshold &gt; {data.iqr_outlier_threshold})</CardTitle>
          </CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
                <tr>
                  <th className="py-2 px-3">Image ID</th>
                  <th className="py-2 px-3">Filename</th>
                  <th className="py-2 px-3 text-right">Object Count</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.outliers_by_object_count.slice(0, 10).map((o: any, i: number) => (
                  <tr key={i} className="hover:bg-gray-50/50">
                    <td className="py-1.5 px-3 font-mono text-gray-700">{o.image_id}</td>
                    <td className="py-1.5 px-3 text-gray-600">{o.filename}</td>
                    <td className="py-1.5 px-3 text-right font-bold text-amber-700">{o.object_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* BBox area outliers */}
      {data.outliers_by_bbox_area?.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>BBox Area Outliers (|Z-score| &gt; 3σ — top 10)</CardTitle>
          </CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
                <tr>
                  <th className="py-2 px-3">Image ID</th>
                  <th className="py-2 px-3">Class</th>
                  <th className="py-2 px-3 text-right">BBox Area (px²)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.outliers_by_bbox_area.slice(0, 10).map((o: any, i: number) => (
                  <tr key={i} className="hover:bg-gray-50/50">
                    <td className="py-1.5 px-3 font-mono text-gray-700">{o.image_id}</td>
                    <td className="py-1.5 px-3 font-mono font-bold text-purple-700">{o.damage_class}</td>
                    <td className="py-1.5 px-3 text-right font-mono text-gray-900">{(o.bbox_area as number).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Findings summary */}
      <Card className="border-green-200 bg-green-50">
        <CardHeader><CardTitle className="text-green-800">Key Analytical Findings</CardTitle></CardHeader>
        <ul className="text-xs text-green-900 space-y-2 list-disc list-inside">
          <li>
            <strong>Dominant Damage Type:</strong> {data.dominant_class} (Pothole) accounts for the highest annotation count
            ({formatInteger(classStats[data.dominant_class]?.count)} annotations, {formatNumber((((classStats[data.dominant_class]?.count ?? 0) / (data.total_annotations || 1)) * 100), 1)}% of total).
          </li>
          <li>
            <strong>Class Imbalance:</strong> The {formatNumber(data.class_imbalance_ratio, 1)}× ratio between dominant and rarest class
            indicates severe dataset skew — models trained directly risk biased predictions toward potholes.
          </li>
          <li>
            <strong>Outlier Images:</strong> {outlierCount} images exceed the IQR-based threshold for object count (&gt;{data.iqr_outlier_threshold} objects).
            These may represent unusual high-damage road segments or complex scenes.
          </li>
          <li>
            <strong>Multi-damage Co-occurrence:</strong> {data.images_with_multiple_classes.toLocaleString()} images contain
            multiple damage class types simultaneously, suggesting compound road degradation patterns.
          </li>
          <li>
            <strong>Annotation Sparsity:</strong> {data.images_without_damage.toLocaleString()} images have no annotations.
            Training on these as negatives is important for reducing false positive rates.
          </li>
        </ul>
      </Card>
    </div>
  );
}
