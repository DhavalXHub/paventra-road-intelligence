import React from 'react';
import { useQuery } from '@tanstack/react-query';
import api from '../../lib/api';
import { Card, CardHeader, CardTitle } from '../Card';
import { Skeleton } from '../Feedback';
import { CheckCircle, XCircle, AlertTriangle, Clock, FileText, Database, Cpu } from 'lucide-react';

function StageRow({ stage, description, status, detail }: {
  stage: string; description: string; status: string; detail?: string;
}) {
  const Icon = status === 'complete' ? CheckCircle : status === 'missing' ? XCircle : AlertTriangle;
  const color = status === 'complete' ? 'text-green-700' : status === 'missing' ? 'text-red-600' : 'text-amber-500';
  return (
    <div className="flex items-start gap-3 py-3 border-b border-gray-100 last:border-0">
      <Icon className={`w-4 h-4 mt-0.5 flex-shrink-0 ${color}`} />
      <div className="flex-1 min-w-0">
        <p className="text-xs font-semibold text-gray-800">{stage}</p>
        <p className="text-xs text-gray-600 mt-0.5">{description}</p>
        {detail && <p className="text-[11px] text-gray-500 mt-0.5 font-mono">{detail}</p>}
      </div>
      <span className={`text-[10px] font-medium rounded px-2 py-0.5 flex-shrink-0 ${
        status === 'complete' ? 'bg-green-50 text-green-700 border border-green-200' :
        status === 'missing' ? 'bg-red-50 text-red-600 border border-red-200' :
        'bg-amber-50 text-amber-700 border border-amber-200'
      }`}>{status}</span>
    </div>
  );
}

function FileRow({ name, info }: { name: string; info: any }) {
  return (
    <tr className="hover:bg-gray-50/50">
      <td className="py-1.5 px-3 font-mono text-xs text-gray-700">{name}</td>
      <td className="py-1.5 px-3 text-center">
        {info.exists
          ? <CheckCircle className="w-3.5 h-3.5 text-green-700 mx-auto" />
          : <XCircle className="w-3.5 h-3.5 text-red-600 mx-auto" />}
      </td>
      <td className="py-1.5 px-3 text-right text-xs text-gray-600">{info.exists ? `${info.size_kb} KB` : '—'}</td>
    </tr>
  );
}

export function BdaProcessingCentre() {
  const { data, isLoading, isError } = useQuery<Record<string, any>>({
    queryKey: ['bda', 'processing-status'],
    queryFn: () => api.get('/bda/processing-status').then(r => r.data),
    staleTime: 60000,
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (isError || !data) return (
    <Card><p className="text-sm text-red-600">Processing status unavailable.</p></Card>
  );

  const { pipeline_stages, output_files, preprocessing, spark, inspection, execution_report_md } = data;

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-gray-900">Big Data Processing Centre</h2>
        <p className="text-xs text-gray-500 mt-0.5">
          Full BDA pipeline status: data ingestion → Spark processing → API materialisation.
          All metrics read from materialised offline outputs.
        </p>
      </div>

      {/* Pipeline stages */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-blue-600" />
            <CardTitle>Processing Pipeline Stages</CardTitle>
          </div>
        </CardHeader>
        <div className="divide-y divide-gray-100">
          {pipeline_stages.map((s: any, i: number) => (
            <StageRow key={i} stage={s.stage} description={s.description} status={s.status} detail={s.detail} />
          ))}
        </div>
      </Card>

      {/* Spark configuration */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Database className="w-4 h-4 text-purple-600" />
              <CardTitle>Spark Configuration</CardTitle>
            </div>
          </CardHeader>
          <div className="space-y-2 text-xs">
            {[
              { label: 'PySpark Version', value: spark.pyspark_version },
              { label: 'Java Version', value: spark.java_version },
              { label: 'Spark Master', value: spark.master },
              { label: 'Startup Time', value: spark.startup_seconds != null ? `${spark.startup_seconds}s` : 'N/A' },
              { label: 'Query Time (after cache)', value: spark.query_seconds != null ? `${spark.query_seconds}s` : 'N/A' },
              { label: 'Pandas Equivalent Time', value: spark.pandas_seconds != null ? `${spark.pandas_seconds}s` : 'N/A' },
              { label: 'Results Equivalent', value: spark.results_equivalent ? 'Yes ✓' : 'No ✗' },
            ].map(({ label, value }) => (
              <div key={label} className="flex justify-between border-b border-gray-100 pb-1.5">
                <span className="text-gray-500">{label}</span>
                <span className="font-mono font-medium text-gray-900">{value}</span>
              </div>
            ))}
          </div>
          {spark.fairness_note && (
            <p className="text-[10px] text-gray-500 mt-3">{spark.fairness_note}</p>
          )}
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-amber-700" />
              <CardTitle>Preprocessing Summary</CardTitle>
            </div>
          </CardHeader>
          <div className="space-y-2 text-xs">
            {[
              { label: 'Image Records', value: preprocessing.total_images?.toLocaleString() ?? '—' },
              { label: 'Object Records', value: preprocessing.total_objects?.toLocaleString() ?? '—' },
              { label: 'Images with Damage', value: preprocessing.images_with_damage?.toLocaleString() ?? '—' },
              { label: 'Images without Damage', value: preprocessing.images_without_damage?.toLocaleString() ?? '—' },
              { label: 'Preprocessing Errors', value: preprocessing.errors?.toString() ?? '0' },
              { label: 'Total Annotations (Inspection)', value: inspection.total_annotations?.toLocaleString() ?? '—' },
              { label: 'Empty XMLs (No Annotations)', value: inspection.empty_xml_count?.toLocaleString() ?? '—' },
            ].map(({ label, value }) => (
              <div key={label} className="flex justify-between border-b border-gray-100 pb-1.5">
                <span className="text-gray-500">{label}</span>
                <span className="font-mono font-medium text-gray-900">{value}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Output files */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-gray-600" />
            <CardTitle>Output File Inventory</CardTitle>
          </div>
        </CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="bg-gray-50 border-b border-gray-200 text-gray-500 uppercase text-[10px] font-medium">
              <tr>
                <th className="py-2 px-3">File</th>
                <th className="py-2 px-3 text-center">Exists</th>
                <th className="py-2 px-3 text-right">Size</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {Object.entries(output_files as Record<string, any>).map(([name, info]) => (
                <FileRow key={name} name={name.replace(/_/g, ' ')} info={info} />
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Execution report */}
      {execution_report_md && (
        <Card>
          <CardHeader><CardTitle>BDA Execution Report</CardTitle></CardHeader>
          <pre tabIndex={0} aria-label="Processing log output" className="text-[11px] text-gray-700 bg-gray-50 rounded-md p-4 overflow-auto max-h-80 whitespace-pre-wrap font-mono">
            {execution_report_md}
          </pre>
        </Card>
      )}

      {/* Provenance */}
      <Card className="border-blue-200 bg-blue-50">
        <CardHeader><CardTitle className="text-blue-800">About these results</CardTitle></CardHeader>
        <p className="text-xs text-blue-900">
          These figures are a stored snapshot of an offline Spark analysis of the RDD2022 India training set.
          The raw dataset and the Spark pipeline are not part of this deployment, so nothing here is recomputed
          when the page loads and no Spark job ever runs inside a web request.
        </p>
      </Card>
    </div>
  );
}
