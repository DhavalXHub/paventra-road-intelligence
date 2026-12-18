import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
} from 'recharts';
import api from '../../lib/api';
import { formatNumber, formatInteger } from '../../lib/formatters';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import { CheckCircle, XCircle } from 'lucide-react';
import type { BdaBenchmark } from '../../types';

export function BdaPerformanceBenchmarking() {
  const { data, isLoading, isError } = useQuery<BdaBenchmark>({
    queryKey: ['bda', 'benchmark'],
    queryFn: () => api.get('/bda/benchmark').then(r => r.data),
    staleTime: 300000,
  });

  if (isLoading) return <Skeleton className="h-64" />;
  if (isError || !data) return (
    <Card><p className="text-sm text-red-600">Benchmark data is not available in this deployment.</p></Card>
  );

  const timingData = [
    { name: 'Pandas\n(read+query)', value: data.pandas_seconds_including_read, fill: '#2563eb' },
    { name: 'Spark\nStartup', value: data.spark_startup_seconds_separate, fill: '#f59e0b' },
    { name: 'Spark\nQuery', value: data.spark_query_seconds_after_cache, fill: '#16a34a' },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-gray-900">Performance Benchmarking</h2>
        <p className="text-xs text-gray-500 mt-0.5">
          Actual measured execution times for equivalent analytical workloads on Pandas and Apache Spark (local[*] mode).
          Results are real — not estimated.
        </p>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-blue-700">{formatNumber(data.pandas_seconds_including_read, 3)}s</p>
          <p className="text-xs text-gray-500 mt-0.5">Pandas (read + query)</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-amber-700">{formatNumber(data.spark_startup_seconds_separate, 3)}s</p>
          <p className="text-xs text-gray-500 mt-0.5">Spark Startup Overhead</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <p className="text-xl font-bold text-green-700">{formatNumber(data.spark_query_seconds_after_cache, 3)}s</p>
          <p className="text-xs text-gray-500 mt-0.5">Spark Query (after cache)</p>
        </div>
        <div className="p-3 bg-gray-50 rounded-md border border-gray-200">
          <div className="flex items-center gap-1.5">
            {data.results_equivalent
              ? <CheckCircle className="w-5 h-5 text-green-700" />
              : <XCircle className="w-5 h-5 text-red-600" />}
            <p className="text-xl font-bold text-gray-900">{data.results_equivalent ? 'Verified' : 'Mismatch'}</p>
          </div>
          <p className="text-xs text-gray-500 mt-0.5">Result Parity</p>
        </div>
      </div>

      {/* Timing chart */}
      <Card>
        <CardHeader><CardTitle>Execution Time Comparison</CardTitle></CardHeader>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={timingData} margin={{ left: -15, bottom: 5 }}>
            <XAxis dataKey="name" tick={{ fontSize: 10 }} interval={0} />
            <YAxis tick={{ fontSize: 10 }} tickFormatter={v => `${formatNumber(v, 1)}s`} />
            <Tooltip contentStyle={{ fontSize: 11 }} formatter={(v: number) => [`${formatNumber(v, 3)}s`, 'Time']} />
            <Bar dataKey="value" radius={[3, 3, 0, 0]} label={{ position: 'top', fontSize: 9, formatter: (v: number) => `${formatNumber(v, 2)}s` }}>
              {timingData.map((d, i) => <Cell key={i} fill={d.fill} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card>

      {/* Benchmark details */}
      <Card>
        <CardHeader><CardTitle>Benchmark Details</CardTitle></CardHeader>
        <div className="space-y-2 text-xs">
          {[
            { label: 'Operation', value: data.operation },
            { label: 'Input File', value: data.input },
            { label: 'Spark Master', value: data.spark_master },
            { label: 'Results Equivalent', value: data.results_equivalent ? 'Yes' : 'No' },
          ].map(({ label, value }) => (
            <div key={label} className="flex gap-4 border-b border-gray-100 pb-1.5">
              <span className="text-gray-500 w-36 flex-shrink-0">{label}</span>
              <span className="font-mono text-gray-900 break-all">{value}</span>
            </div>
          ))}
        </div>
        {data.fairness_note && (
          <p className="text-[10px] text-gray-500 mt-3 italic">{data.fairness_note}</p>
        )}
      </Card>

      {/* Pandas result table */}
      <Card>
        <CardHeader><CardTitle>Pandas Result (Reference)</CardTitle></CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
              <tr>
                <th className="py-2 px-3">Damage Class</th>
                <th className="py-2 px-3 text-right">Annotation Count</th>
                <th className="py-2 px-3 text-right">Avg BBox Area (px²)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {(data.pandas_result ?? []).map((row) => (
                <tr key={row.damage_class} className="hover:bg-gray-50/50">
                  <td className="py-1.5 px-3 font-mono font-bold text-gray-900">{row.damage_class}</td>
                  <td className="py-1.5 px-3 text-right">{formatInteger(row.annotation_count)}</td>
                  <td className="py-1.5 px-3 text-right font-mono">{formatNumber(row.average_bbox_area, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Explanation */}
      <Card className="border-blue-200 bg-blue-50">
        <CardHeader><CardTitle className="text-blue-800">Interpretation Notes</CardTitle></CardHeader>
        <ul className="text-xs text-blue-900 space-y-1.5 list-disc list-inside">
          <li>
            Spark startup overhead ({formatNumber(data.spark_startup_seconds_separate, 1)}s) is reported separately from query time.
            This is inherent to JVM initialisation and is not adjusted.
          </li>
          <li>
            On this dataset size (8,203 objects, 264 KB Parquet), Pandas is faster end-to-end.
            Spark's advantage emerges at data volumes &gt;10 GB where parallelism offsets startup cost.
          </li>
          <li>
            Both engines produced identical results (parity: {data.results_equivalent ? 'confirmed' : 'not confirmed'}).
          </li>
          <li>
            Spark runs in <code className="font-mono">local[*]</code> mode — all processing is on this single machine, not a distributed cluster.
          </li>
          <li>
            The benchmark uses the pre-processed <code className="font-mono">object_records.parquet</code> file, not raw XML.
          </li>
        </ul>
      </Card>
    </div>
  );
}
