import React, { useState, useCallback } from 'react';
import { useQuery } from '@tanstack/react-query';
import api from '../../lib/api';
import { Card } from '../Card';
import { Skeleton } from '../Feedback';
import { useDatasetAvailable, DatasetNotIncluded } from './useDatasetAvailable';
import { Search, Download, ChevronLeft, ChevronRight } from 'lucide-react';

const DAMAGE_CLASSES = ['D00','D01','D10','D11','D20','D40','D43','D44','D50','D0w0'];

interface RecordsResponse {
  items: Record<string, unknown>[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  record_type: string;
}

export function BdaDataExplorer() {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [recordType, setRecordType] = useState<'images' | 'objects'>('images');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(20);
  const [search, setSearch] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [damageClass, setDamageClass] = useState('');
  const [hasDamage, setHasDamage] = useState<string>('');
  const [minObjects, setMinObjects] = useState('');
  const [sortBy, setSortBy] = useState('');
  const [sortDesc, setSortDesc] = useState(true);

  const params = new URLSearchParams({
    record_type: recordType,
    page: page.toString(),
    page_size: pageSize.toString(),
    sort_desc: sortDesc.toString(),
  });
  if (search) params.set('search', search);
  if (damageClass) params.set('damage_class', damageClass);
  if (hasDamage) params.set('has_damage', hasDamage);
  if (minObjects) params.set('min_objects', minObjects);
  if (sortBy) params.set('sort_by', sortBy);

  const dataset = useDatasetAvailable();
  const { data, isLoading, isFetching } = useQuery<RecordsResponse>({
    queryKey: ['bda', 'records', recordType, page, search, damageClass, hasDamage, minObjects, sortBy, sortDesc],
    queryFn: () => api.get(`/bda/records?${params}`).then(r => r.data),
    enabled: dataset.ready && dataset.available,
    placeholderData: (previousData) => previousData,
  });

  const handleSearch = useCallback(() => {
    setSearch(searchInput);
    setPage(1);
  }, [searchInput]);

  const handleTypeChange = (t: 'images' | 'objects') => {
    setRecordType(t);
    setPage(1);
    setSortBy('');
    setDamageClass('');
    setHasDamage('');
    setMinObjects('');
  };

  // The export endpoint is coordinator-only, so the download has to go through the authenticated
  // API client (a plain link cannot send the Bearer token, and would also ignore VITE_API_URL).
  const handleExport = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const res = await api.get('/bda/export', {
        params: { record_type: recordType, limit: 5000, damage_class: damageClass || undefined, search: search || undefined },
        responseType: 'blob',
      });
      const url = URL.createObjectURL(res.data as Blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `rdd2022_${recordType}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setExportError(status === 503
        ? 'The analytics dataset is not available on this server.'
        : 'Export failed. Please try again.');
    } finally {
      setExporting(false);
    }
  };

  const items = data?.items ?? [];
  const columns = items.length > 0 ? Object.keys(items[0]).filter(k => !k.startsWith('_') && k !== 'image_path' && k !== 'xml_path') : [];

  if (!dataset.ready) return <Skeleton className="h-96" />;
  if (!dataset.available) return <DatasetNotIncluded what="The Data Explorer" />;

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-gray-900">Data Explorer & Exports</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Browse, filter and export records from the processed RDD2022 Parquet files.
            No citizen data is exposed here.
          </p>
        </div>
      </div>

      {/* Controls */}
      <Card>
        <div className="flex flex-wrap gap-3">
          {/* Record type */}
          <div>
            <label className="text-[10px] text-gray-500 block mb-1">Dataset</label>
            <div className="flex gap-1">
              {(['images', 'objects'] as const).map(t => (
                <button key={t} onClick={() => handleTypeChange(t)}
                  className={`px-3 py-1.5 text-xs rounded border ${recordType === t ? 'bg-gray-800 text-white border-gray-800' : 'text-gray-600 border-gray-200 hover:border-gray-400'}`}>
                  {t}
                </button>
              ))}
            </div>
          </div>

          {/* Search */}
          <div className="flex-1 min-w-48">
            <label className="text-[10px] text-gray-500 block mb-1">Search</label>
            <div className="flex gap-1">
              <input
                type="text"
                value={searchInput}
                onChange={e => setSearchInput(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && handleSearch()}
                aria-label="Search by image ID or filename"
                placeholder="image ID or filename…"
                className="flex-1 border border-gray-200 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-gray-400"
              />
              <button onClick={handleSearch} aria-label="Search records" className="p-1.5 border border-gray-200 rounded hover:border-gray-400">
                <Search className="w-3.5 h-3.5 text-gray-600" />
              </button>
            </div>
          </div>

          {/* Damage class filter */}
          <div>
            <label className="text-[10px] text-gray-500 block mb-1">Damage Class</label>
            <select aria-label="Damage class" value={damageClass} onChange={e => { setDamageClass(e.target.value); setPage(1); }}
              className="border border-gray-200 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-gray-400">
              <option value="">All Classes</option>
              {DAMAGE_CLASSES.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>

          {/* Has damage (images only) */}
          {recordType === 'images' && (
            <div>
              <label className="text-[10px] text-gray-500 block mb-1">Has Damage</label>
              <select aria-label="Has damage" value={hasDamage} onChange={e => { setHasDamage(e.target.value); setPage(1); }}
                className="border border-gray-200 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-gray-400">
                <option value="">All</option>
                <option value="true">Annotated</option>
                <option value="false">Unannotated</option>
              </select>
            </div>
          )}

          {/* Min objects */}
          {recordType === 'images' && (
            <div>
              <label className="text-[10px] text-gray-500 block mb-1">Min Objects</label>
              <input aria-label="Minimum objects" type="number" min={0} value={minObjects} onChange={e => { setMinObjects(e.target.value); setPage(1); }}
                className="w-20 border border-gray-200 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-gray-400"
                placeholder="0" />
            </div>
          )}

          {/* Sort */}
          <div>
            <label className="text-[10px] text-gray-500 block mb-1">Sort</label>
            <div className="flex gap-1">
              <select aria-label="Sort by" value={sortBy} onChange={e => { setSortBy(e.target.value); setPage(1); }}
                className="border border-gray-200 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-gray-400">
                <option value="">Default</option>
                {recordType === 'images'
                  ? ['object_count', 'image_id', 'filename'].map(c => <option key={c} value={c}>{c}</option>)
                  : ['bbox_area', 'bbox_width', 'bbox_height', 'damage_class'].map(c => <option key={c} value={c}>{c}</option>)
                }
              </select>
              <button onClick={() => setSortDesc(d => !d)}
                aria-label={sortDesc ? 'Sorted descending, switch to ascending' : 'Sorted ascending, switch to descending'}
                className="px-2 py-1.5 text-xs border border-gray-200 rounded hover:border-gray-400">
                {sortDesc ? '↓' : '↑'}
              </button>
            </div>
          </div>

          {/* Export */}
          <div className="flex items-end">
            <button onClick={handleExport} disabled={exporting}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs bg-green-700 text-white rounded hover:bg-green-800 disabled:opacity-60">
              <Download className="w-3.5 h-3.5" />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
            {exportError && <p role="alert" className="ml-3 self-center text-xs text-red-700">{exportError}</p>}
          </div>
        </div>
      </Card>

      {/* Stats bar */}
      {data && (
        <div className="flex items-center justify-between text-xs text-gray-500">
          <span>
            {data.total.toLocaleString()} record{data.total !== 1 ? 's' : ''} found
            {isFetching ? ' (refreshing…)' : ''}
          </span>
          <div className="flex items-center gap-2">
            <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page <= 1} aria-label="Previous page"
              className="p-1 border border-gray-200 rounded disabled:opacity-30 hover:border-gray-400">
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <span>Page {data.page} of {data.total_pages}</span>
            <button onClick={() => setPage(p => Math.min(data.total_pages, p + 1))} disabled={page >= data.total_pages} aria-label="Next page"
              className="p-1 border border-gray-200 rounded disabled:opacity-30 hover:border-gray-400">
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Table */}
      {isLoading ? <Skeleton className="h-64" /> : (
        <div className="overflow-x-auto border border-gray-200 rounded-md">
          <table className="w-full text-xs text-left min-w-[600px]">
            <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase font-medium">
              <tr>
                {columns.map(col => (
                  <th key={col} className="py-2 px-3 whitespace-nowrap">{col.replace(/_/g, ' ')}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {items.length === 0 ? (
                <tr><td colSpan={columns.length} className="py-8 text-center text-gray-500">No records match the current filters.</td></tr>
              ) : items.map((row, i) => (
                <tr key={i} className="hover:bg-gray-50/50">
                  {columns.map(col => {
                    const val = row[col];
                    const isNum = typeof val === 'number';
                    const isBool = typeof val === 'boolean';
                    return (
                      <td key={col} className={`py-1.5 px-3 ${col === 'image_id' || col === 'filename' ? 'font-mono' : ''} ${isNum ? 'text-right' : ''}`}>
                        {isBool ? (val ? '✓' : '') : isNum ? (Number.isInteger(val) ? (val as number).toLocaleString() : (val as number).toFixed(2)) : String(val ?? '')}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && (
        <div className="flex justify-center gap-2">
          <button onClick={() => setPage(1)} disabled={page <= 1}
            className="px-2 py-1 text-xs border rounded disabled:opacity-30">First</button>
          <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page <= 1}
            className="px-2 py-1 text-xs border rounded disabled:opacity-30">Prev</button>
          <span className="px-2 py-1 text-xs text-gray-500">Page {data.page} / {data.total_pages}</span>
          <button onClick={() => setPage(p => Math.min(data.total_pages, p + 1))} disabled={page >= data.total_pages}
            className="px-2 py-1 text-xs border rounded disabled:opacity-30">Next</button>
          <button onClick={() => setPage(data.total_pages)} disabled={page >= data.total_pages}
            className="px-2 py-1 text-xs border rounded disabled:opacity-30">Last</button>
        </div>
      )}
    </div>
  );
}
