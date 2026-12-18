import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
  PieChart, Pie, Legend,
} from 'recharts';
import api from '../../lib/api';
import { formatNumber, formatInteger } from '../../lib/formatters';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import type { BdaDatasetSummary, BdaClassDistribution } from '../../types';

const CLASS_COLORS = ['#16a34a','#2563eb','#f59e0b','#f97316','#8b5cf6','#64748b','#ec4899','#0891b2','#7c3aed','#92400e'];

const CLASS_DESCRIPTIONS: Record<string, string> = {
  D00: 'Longitudinal Crack',
  D01: 'Longitudinal Construction Joint',
  D10: 'Transverse Crack',
  D11: 'Transverse Construction Joint',
  D20: 'Alligator / Map Crack',
  D40: 'Pothole',
  D43: 'White Line Blur (Crosswalk)',
  D44: 'White Line Blur (Other)',
  D50: 'Manhole Cover',
  D0w0: 'Rutting / Bump / Pothole',
};

export function BdaDatasetIntelligence() {
  const [view, setView] = useState<'bar' | 'pie'>('bar');

  const { data: ds, isLoading: dsLoading } = useQuery<BdaDatasetSummary>({
    queryKey: ['bda', 'dataset-summary'],
    queryFn: () => api.get('/bda/dataset-summary').then(r => r.data),
    staleTime: 300000,
  });

  const { data: classes, isLoading: clsLoading } = useQuery<BdaClassDistribution[]>({
    queryKey: ['bda', 'class-distribution'],
    queryFn: () => api.get('/bda/class-distribution').then(r => r.data),
    staleTime: 300000,
  });

  const { data: inspection } = useQuery<Record<string, any>>({
    queryKey: ['bda', 'inspection'],
    queryFn: () => api.get('/bda/inspection').then(r => r.data),
    staleTime: 300000,
  });

  if (dsLoading || clsLoading) return <Skeleton className="h-96" />;
  if (!ds || !classes) return <Card><p className="text-sm text-red-600">Dataset data unavailable.</p></Card>;

  const total = ds.total_annotations;
  const classData = classes.map((c, i) => ({
    name: c.damage_class,
    value: c.annotation_count,
    pct: total > 0 ? formatNumber((c.annotation_count / total) * 100, 1) : '0.0',
    fill: CLASS_COLORS[i % CLASS_COLORS.length],
    description: CLASS_DESCRIPTIONS[c.damage_class] ?? c.damage_class,
    avg_bbox_area: c.average_bbox_area,
  }));

  const objectCountDist = inspection?.object_count_distribution
    ? Object.entries(inspection.object_count_distribution)
        .map(([k, v]) => ({ objects: `${k} obj`, count: v as number }))
        .slice(0, 12)
    : [];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-gray-900">Dataset Intelligence</h2>
        <p className="text-xs text-gray-500 mt-0.5">Structure, annotation density, and class distribution of the RDD2022 India training split.</p>
      </div>

      {/* Dataset structure summary */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { label: 'Training Images', value: formatInteger(ds.total_images) },
          { label: 'Total Annotations', value: formatInteger(ds.total_annotations) },
          { label: 'Damage Classes', value: classes.length.toString() },
          { label: 'Max Annotations / Image', value: ds.maximum_annotations_on_one_image.toString() },
          { label: 'Annotated Images', value: `${formatInteger(ds.images_with_damage)} (${ds.total_images > 0 ? formatNumber((ds.images_with_damage/ds.total_images)*100, 1) : '0.0'}%)` },
          { label: 'Unannotated Images', value: `${formatInteger(ds.images_without_damage)} (${ds.total_images > 0 ? formatNumber((ds.images_without_damage/ds.total_images)*100, 1) : '0.0'}%)` },
          { label: 'Avg Annotations / Image', value: formatNumber(ds.average_annotations_per_image, 3) },
          { label: 'Annotation Source', value: 'Pascal VOC XML' },
        ].map(m => (
          <div key={m.label} className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className="text-base font-bold text-gray-900 leading-tight">{m.value}</p>
            <p className="text-xs text-gray-500 mt-0.5">{m.label}</p>
          </div>
        ))}
      </div>

      {/* Class distribution chart */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Damage Class Distribution</CardTitle>
            <div className="flex gap-1">
              {(['bar', 'pie'] as const).map(v => (
                <button key={v} onClick={() => setView(v)}
                  className={`px-2 py-1 text-[11px] rounded border ${view === v ? 'bg-gray-800 text-white border-gray-800' : 'text-gray-600 border-gray-200 hover:border-gray-400'}`}>
                  {v === 'bar' ? 'Bar' : 'Pie'}
                </button>
              ))}
            </div>
          </div>
        </CardHeader>

        {view === 'bar' ? (
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={classData} margin={{ left: -15, bottom: 5 }}>
              <XAxis dataKey="name" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip
                contentStyle={{ fontSize: 11 }}
                formatter={(v: number, _: string, props: any) => [
                  `${v.toLocaleString()} (${props.payload?.pct}%)`,
                  props.payload?.description ?? 'Annotations',
                ]}
              />
              <Bar dataKey="value" radius={[3, 3, 0, 0]} label={{ position: 'top', fontSize: 9 }}>
                {classData.map((d, i) => <Cell key={i} fill={d.fill} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <PieChart>
              <Pie data={classData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80}
                label={(entry: any) => `${entry.name}: ${entry.pct ?? ''}%`} labelLine>
                {classData.map((d, i) => <Cell key={i} fill={d.fill} />)}
              </Pie>
              <Tooltip contentStyle={{ fontSize: 11 }} formatter={(v: number) => [v.toLocaleString(), 'Annotations']} />
              <Legend iconSize={10} wrapperStyle={{ fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        )}
      </Card>

      {/* Class detail table */}
      <Card>
        <CardHeader><CardTitle>Class Detail Table</CardTitle></CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
              <tr>
                <th className="py-2 px-3">Code</th>
                <th className="py-2 px-3">Description</th>
                <th className="py-2 px-3 text-right">Annotations</th>
                <th className="py-2 px-3 text-right">% of Total</th>
                <th className="py-2 px-3 text-right">Avg BBox Area (px²)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {classData.map((c) => (
                <tr key={c.name} className="hover:bg-gray-50/50">
                  <td className="py-2 px-3 font-mono font-bold text-gray-900">
                    <span aria-hidden="true" className="inline-block w-2.5 h-2.5 rounded-sm mr-2 align-middle" style={{ backgroundColor: c.fill }} />
                    {c.name}
                  </td>
                  <td className="py-2 px-3 text-gray-700">{c.description}</td>
                  <td className="py-2 px-3 text-right font-semibold text-gray-800">{formatInteger(c.value)}</td>
                  <td className="py-2 px-3 text-right text-gray-600">{c.pct}%</td>
                  <td className="py-2 px-3 text-right font-mono text-gray-600">{formatNumber(c.avg_bbox_area, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-[10px] text-gray-500 mt-2">
          Note: Bounding-box area is pixel area in 720×720 images. It does not represent verified physical damage dimensions.
        </p>
      </Card>

      {/* Annotation density */}
      {objectCountDist.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Annotation Count Distribution (per Image)</CardTitle></CardHeader>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={objectCountDist} margin={{ left: -15 }}>
              <XAxis dataKey="objects" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip contentStyle={{ fontSize: 11 }} formatter={(v: number) => [v.toLocaleString(), 'Images']} />
              <Bar dataKey="count" fill="#2563eb" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
          <p className="text-[10px] text-gray-500 mt-1">
            Images with 0 annotations are unannotated training images (empty Pascal VOC XML).
          </p>
        </Card>
      )}

      {/* Data quality note */}
      <Card className="border-amber-200 bg-amber-50">
        <CardHeader><CardTitle className="text-amber-800">Dataset Limitations</CardTitle></CardHeader>
        <ul className="text-xs text-amber-700 space-y-1 list-disc list-inside">
          <li>RDD2022 India images do not include individual GPS coordinates.</li>
          <li>Test images ({inspection?.test_image_count ?? 'N/A'}) contain no XML annotations and are excluded from analytics.</li>
          <li>Damage class D0w0 appears only once — treat with caution in imbalance analysis.</li>
          <li>Bounding-box dimensions are pixel-level estimates, not real-world measurements.</li>
        </ul>
      </Card>
    </div>
  );
}
