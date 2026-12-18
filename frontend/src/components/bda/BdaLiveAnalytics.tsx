import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
  AreaChart, Area, PieChart, Pie, Legend,
} from 'recharts';
import api from '../../lib/api';
import { formatNumber, formatInteger } from '../../lib/formatters';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import { STATUS_LABELS } from '../../lib/constants';
import type { AnalyticsSummary, TrendPoint } from '../../types';

const SEV_COLORS: Record<string, string> = {
  low: '#22c55e', moderate: '#f59e0b', high: '#f97316', critical: '#ef4444', None: '#9ca3af',
};
const STATUS_COLORS: Record<string, string> = {
  submitted: '#9ca3af', under_review: '#f59e0b', verified: '#3b82f6',
  assigned: '#8b5cf6', in_progress: '#06b6d4', pending_verification: '#f97316',
  resolved: '#22c55e', rejected: '#ef4444',
};

export function BdaLiveAnalytics() {
  const { data: summary, isLoading } = useQuery<AnalyticsSummary>({
    queryKey: ['analytics-summary'],
    queryFn: () => api.get('/analytics/summary').then(r => r.data),
    staleTime: 30000,
  });

  const { data: trends } = useQuery<TrendPoint[]>({
    queryKey: ['analytics-trends-90'],
    queryFn: () => api.get('/analytics/trends?days=90').then(r => r.data),
    staleTime: 30000,
  });

  const { data: batch } = useQuery<Record<string, any>>({
    queryKey: ['analytics-batch'],
    queryFn: () => api.get('/analytics/batch').then(r => r.data),
    staleTime: 60000,
    retry: false,
  });

  if (isLoading) return <Skeleton className="h-64" />;
  if (!summary) return <Card><p className="text-sm text-red-600">Live analytics unavailable.</p></Card>;

  const statusData = Object.entries(summary.by_status).map(([k, v]) => ({
    name: STATUS_LABELS[k] ?? k, value: v, color: STATUS_COLORS[k] ?? '#9ca3af',
  }));

  const severityData = Object.entries(summary.by_severity).map(([k, v]) => ({
    name: k === 'None' ? 'Unknown' : k.charAt(0).toUpperCase() + k.slice(1),
    value: v,
    fill: SEV_COLORS[k] ?? '#9ca3af',
  }));

  const sourceData = Object.entries(summary.by_source).map(([k, v]) => ({
    name: k.charAt(0).toUpperCase() + k.slice(1), value: v,
  }));

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-gray-900">Live Paventra Analytics</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Real-time operational data from the Paventra SQLite database. Entirely separate from RDD2022 dataset metrics.
          </p>
        </div>
        <span className="text-[10px] bg-green-50 text-green-700 border border-green-200 rounded px-2 py-0.5 font-medium flex-shrink-0">
          Live Database
        </span>
      </div>

      {/* Top KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { label: 'Total Reports', value: summary.total_reports.toLocaleString(), color: 'text-gray-900' },
          { label: 'Last 7 Days', value: summary.recent_7_days.toString(), color: 'text-blue-700' },
          { label: 'Overdue Cases', value: summary.overdue_count.toString(), color: summary.overdue_count > 0 ? 'text-amber-700' : 'text-gray-900' },
          { label: 'High Severity Unverified', value: summary.high_severity_unverified.toString(), color: summary.high_severity_unverified > 0 ? 'text-red-600' : 'text-gray-900' },
        ].map(m => (
          <div key={m.label} className="p-3 bg-gray-50 rounded-md border border-gray-200">
            <p className={`text-xl font-bold ${m.color}`}>{m.value}</p>
            <p className="text-xs text-gray-500 mt-0.5">{m.label}</p>
          </div>
        ))}
      </div>

      {/* Charts row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader><CardTitle>Reports by Status</CardTitle></CardHeader>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={statusData} margin={{ left: -20, bottom: 20 }}>
              <XAxis dataKey="name" tick={{ fontSize: 9 }} angle={-30} textAnchor="end" />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip contentStyle={{ fontSize: 11 }} />
              <Bar dataKey="value" radius={[3, 3, 0, 0]}>
                {statusData.map((e, i) => <Cell key={i} fill={e.color} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>

        <Card>
          <CardHeader><CardTitle>Reports by Severity</CardTitle></CardHeader>
          <ResponsiveContainer width="100%" height={200}>
            <PieChart>
              <Pie data={severityData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={70} label>
                {severityData.map((e, i) => <Cell key={i} fill={e.fill} />)}
              </Pie>
              <Tooltip contentStyle={{ fontSize: 11 }} />
              <Legend iconSize={10} wrapperStyle={{ fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        </Card>
      </div>

      {/* Trends */}
      {trends && trends.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Report Submissions — Last 90 Days</CardTitle></CardHeader>
          <ResponsiveContainer width="100%" height={160}>
            <AreaChart data={trends} margin={{ left: -20 }}>
              <XAxis dataKey="date" tick={{ fontSize: 9 }} />
              <YAxis tick={{ fontSize: 10 }} allowDecimals={false} />
              <Tooltip contentStyle={{ fontSize: 11 }} />
              <Area type="monotone" dataKey="count" stroke="#16a34a" fill="#dcfce7" strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer>
        </Card>
      )}

      {/* Source breakdown */}
      <Card>
        <CardHeader><CardTitle>Report Source Breakdown</CardTitle></CardHeader>
        <div className="flex gap-6">
          {sourceData.map(s => (
            <div key={s.name} className="text-center">
              <p className="text-2xl font-bold text-gray-900">{s.value}</p>
              <p className="text-xs text-gray-500 mt-0.5">{s.name}</p>
            </div>
          ))}
        </div>
      </Card>

      {/* Batch analytics */}
      {batch && (
        <Card>
          <CardHeader>
            <CardTitle>Batch Hotspot Clustering & Parity Analytics</CardTitle>
            <p className="text-xs text-gray-500 mt-0.5">
              Database-export snapshot ({batch.input_records_count ?? 0} records).
              {batch.data_provenance && (
                <> Exported {new Date(batch.data_provenance.exported_at).toLocaleString()}.
                  Priority scores: {batch.data_provenance.valid_priority_count ?? 0} valid,{' '}
                  {batch.data_provenance.missing_priority_count ?? 0} missing; missing values excluded from averages.</>
              )}
            </p>
          </CardHeader>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 mb-4">
            <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
              <p className="text-lg font-bold text-gray-900">{batch.spark_or_fallback_results?.average_repair_duration_days ?? 0} days</p>
              <p className="text-xs text-gray-500">Avg Resolution Turnaround</p>
            </div>
            <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
              <p className="text-lg font-bold text-amber-700">{batch.spark_or_fallback_results?.overdue_count_gt_30d ?? 0}</p>
              <p className="text-xs text-gray-500">Overdue Reports (&gt; 30d)</p>
            </div>
            <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
              <p className="text-lg font-bold text-gray-900">{batch.spark_or_fallback_results?.total_reports ?? 0}</p>
              <p className="text-xs text-gray-500">Analyzed Batch Records</p>
            </div>
          </div>

          {batch.spark_or_fallback_results?.top_spatial_clusters?.length > 0 && (
            <>
              <p className="text-xs font-semibold text-gray-700 mb-2">Submitted Report Coordinate Clusters (~1.1 km Grid Resolution)</p>
              <div className="overflow-x-auto border border-gray-200 rounded-md">
                <table className="w-full text-xs text-left">
                  <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
                    <tr>
                      <th className="py-2 px-3">Grid Centroid (Lat, Lon)</th>
                      <th className="py-2 px-3 text-right">Defect Count</th>
                      <th className="py-2 px-3 text-right">Avg Priority Score</th>
                      <th className="py-2 px-3 text-center">Density</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {batch.spark_or_fallback_results.top_spatial_clusters.map((c: any, idx: number) => (
                      <tr key={idx} className="hover:bg-gray-50/50">
                        <td className="py-2 px-3 font-mono font-medium text-gray-900">
                          {c.grid_lat != null && c.grid_lon != null ? `${formatNumber(c.grid_lat, 2)}°, ${formatNumber(c.grid_lon, 2)}°` : '—'}
                        </td>
                        <td className="py-2 px-3 text-right font-semibold">{formatInteger(c.damage_count)}</td>
                        <td className="py-2 px-3 text-right font-mono">{c.avg_priority != null ? `${formatNumber(c.avg_priority, 1)}/100` : '—'}</td>
                        <td className="py-2 px-3 text-center">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                            c.damage_count >= 15 ? 'bg-red-50 text-red-700 border border-red-200' :
                            c.damage_count >= 6 ? 'bg-amber-50 text-amber-700 border border-amber-200' :
                            'bg-gray-100 text-gray-700'
                          }`}>
                            {c.damage_count >= 15 ? 'Critical Hotspot' : c.damage_count >= 6 ? 'Elevated' : 'Moderate'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[10px] text-gray-500 mt-2">
                Clusters represent coordinates of submitted Paventra reports, not verified physical pothole locations.
              </p>
            </>
          )}
        </Card>
      )}
    </div>
  );
}
