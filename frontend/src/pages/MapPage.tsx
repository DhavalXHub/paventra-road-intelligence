import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import api from '../lib/api';
import type { MapMarker } from '../types';
import { ReportMap } from '../components/Map';
import { Skeleton } from '../components/Feedback';
import { useHotspots } from '../lib/hotspots';

const SEVERITY_ORDER = ['critical', 'high', 'moderate', 'low'];

export default function MapPage() {
  const { data: markers, isLoading } = useQuery<MapMarker[]>({
    queryKey: ['map-markers'],
    queryFn: () => api.get('/reports/map/markers').then((r) => r.data),
    refetchInterval: 60000,
  });

  // Hotspot analysis is optional: the server answers enabled=false unless it is switched on, and the layer is hidden then.
  const [show, setShow] = useState(true);
  const [eps, setEps] = useState(150);
  const [minReports, setMinReports] = useState(3);
  const { data: analysis } = useHotspots(eps, minReports, false);
  const hotspots = analysis?.enabled ? analysis.hotspots : [];

  return (
    <div className="p-6 space-y-4 max-w-7xl">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-base font-semibold text-gray-900">Map view</h1>
          <p className="text-xs text-gray-500">
            {markers?.length ?? 0} reports with location data
          </p>
        </div>
        {analysis?.enabled && (
          <fieldset className="flex flex-wrap items-center gap-3 text-xs text-gray-700">
            <legend className="sr-only">Hotspot analysis</legend>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
              Show hotspots
            </label>
            <label className="flex items-center gap-1.5">
              Radius (m)
              <input type="number" min={25} max={2000} step={25} value={eps}
                onChange={(e) => setEps(Math.min(2000, Math.max(25, Number(e.target.value) || 150)))}
                className="w-20 rounded border border-gray-300 px-1.5 py-1" />
            </label>
            <label className="flex items-center gap-1.5">
              Min. reports
              <input type="number" min={2} max={50} value={minReports}
                onChange={(e) => setMinReports(Math.min(50, Math.max(2, Number(e.target.value) || 3)))}
                className="w-16 rounded border border-gray-300 px-1.5 py-1" />
            </label>
          </fieldset>
        )}
      </div>

      <div className="bg-white border border-gray-200 rounded-lg overflow-hidden shadow-sm">
        {isLoading ? (
          <Skeleton className="h-[560px]" />
        ) : (
          <ReportMap markers={markers ?? []} height="560px" hotspots={show ? hotspots : []} />
        )}
      </div>

      <div className="flex flex-wrap gap-3 text-xs text-gray-600">
        {[
          ['submitted', '#6b7280'],
          ['under_review', '#d97706'],
          ['verified', '#2563eb'],
          ['assigned', '#7c3aed'],
          ['in_progress', '#0891b2'],
          ['pending_verification', '#ea580c'],
          ['resolved', '#16a34a'],
          ['rejected', '#dc2626'],
        ].map(([label, color]) => (
          <div key={label} className="flex items-center gap-1.5">
            <div className="w-2.5 h-2.5 rounded-full" style={{ background: color }} />
            <span className="capitalize">{String(label).replace(/_/g, ' ')}</span>
          </div>
        ))}
      </div>

      {analysis?.enabled && (
        <section aria-labelledby="hotspot-heading" className="bg-white border border-gray-200 rounded-lg shadow-sm p-5 space-y-3">
          <div>
            <h2 id="hotspot-heading" className="text-sm font-semibold text-gray-900">Damage hotspots</h2>
            <p className="text-xs text-gray-500">
              Open reports within {analysis.params?.eps_m} m of each other, at least {analysis.params?.min_reports} per group.{' '}
              {analysis.unclustered_reports} of {analysis.reports_considered} open reports are isolated. Ranked by the sum of the
              official priority scores of their open reports. This view is descriptive: it does not change any report&apos;s priority.
            </p>
          </div>
          {hotspots.length === 0 ? (
            <p className="text-sm text-gray-500">No hotspots at these settings. Try a larger radius or fewer reports per group.</p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="text-gray-500">
                <tr>
                  <th scope="col" className="py-1.5 pr-3 font-medium">#</th>
                  <th scope="col" className="pr-3 font-medium">Reports</th>
                  <th scope="col" className="pr-3 font-medium">Open</th>
                  <th scope="col" className="pr-3 font-medium">Total open priority</th>
                  <th scope="col" className="pr-3 font-medium">Worst</th>
                  <th scope="col" className="pr-3 font-medium">Oldest open</th>
                  <th scope="col" className="pr-3 font-medium">Severity</th>
                  <th scope="col" className="font-medium">Top report</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 text-gray-800">
                {hotspots.map((h) => (
                  <tr key={h.rank}>
                    <td className="py-2 pr-3 font-semibold">{h.rank}</td>
                    <td className="pr-3">{h.count}</td>
                    <td className="pr-3">{h.open_count}</td>
                    <td className="pr-3">{h.total_open_priority.toFixed(0)}</td>
                    <td className="pr-3">{h.max_priority != null ? h.max_priority.toFixed(0) : '—'}</td>
                    <td className="pr-3">{h.oldest_open_days != null ? `${h.oldest_open_days} d` : '—'}</td>
                    <td className="pr-3">
                      {SEVERITY_ORDER.filter((s) => h.severity_counts[s]).map((s) => `${h.severity_counts[s]} ${s}`).join(', ') || '—'}
                    </td>
                    <td>
                      {h.reports[0] && (
                        <Link to={`/coordinator/reports/${h.reports[0].id}`} className="font-medium text-accent hover:underline">
                          {h.reports[0].public_ref}
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </div>
  );
}
