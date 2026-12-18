import React from 'react';
import { AlertTriangle, BookOpen, Info } from 'lucide-react';
import type { AnswerStatus, Citation, LiveData } from '../../lib/copilot';

const STATUS_COPY: Record<AnswerStatus, { label: string; tone: string; note: string }> = {
  answered: { label: 'Answered from sources', tone: 'bg-green-50 text-green-800 border-green-200', note: 'Every statement should be checked against the cited passages.' },
  retrieval_only: { label: 'Passages only', tone: 'bg-stone-50 text-stone-700 border-stone-200', note: 'No language model is configured, so these are the most relevant passages. Nothing was generated.' },
  llm_unavailable: { label: 'Model unavailable', tone: 'bg-amber-50 text-amber-800 border-amber-200', note: 'The language model could not be reached, so only the retrieved passages are shown.' },
  insufficient: { label: 'Not enough information', tone: 'bg-amber-50 text-amber-800 border-amber-200', note: 'The sources do not answer this reliably. Treat the passages below as background only.' },
  ungrounded: { label: 'Answer withheld', tone: 'bg-amber-50 text-amber-800 border-amber-200', note: 'The model could not support its answer with the retrieved documents (even after a second attempt), so its text is not shown. Read the passages below directly.' },
  live_data: { label: 'Live data', tone: 'bg-sky-50 text-sky-800 border-sky-200', note: 'Counted from the live Paventra database. No language model and no documents were used.' },
  unavailable: { label: 'Not available', tone: 'bg-amber-50 text-amber-800 border-amber-200', note: 'Paventra does not hold this information, so nothing was guessed.' },
  no_context: { label: 'Nothing relevant found', tone: 'bg-amber-50 text-amber-800 border-amber-200', note: 'The knowledge base has nothing relevant to this question.' },
};

export function StatusPill({ status }: { status: AnswerStatus }) {
  const c = STATUS_COPY[status];
  return <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${c.tone}`}>{c.label}</span>;
}

/** Renders [S1]-style markers as small badges so the reader can map claims to passages. */
function WithCitations({ text }: { text: string }) {
  const parts = text.split(/(\[S\d+\])/g);
  return (
    <>
      {parts.map((p, i) =>
        /^\[S\d+\]$/.test(p) ? (
          <sup key={i} className="mx-0.5 rounded bg-accent-light px-1 text-[10px] font-semibold text-accent">{p.slice(1, -1)}</sup>
        ) : (
          <React.Fragment key={i}>{p}</React.Fragment>
        ),
      )}
    </>
  );
}

export function Sources({ citations, used }: { citations: Citation[]; used?: string[] }) {
  if (!citations.length) return null;
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-gray-700">
        <BookOpen className="h-3.5 w-3.5" aria-hidden="true" /> Sources
      </p>
      <ol className="space-y-2">
        {citations.map((c) => (
          <li key={c.id} className={`rounded-md border p-3 text-xs ${used?.includes(c.id) ? 'border-accent/40 bg-accent-light/40' : 'border-gray-200 bg-white'}`}>
            <p className="font-medium text-gray-900">
              <span className="mr-1.5 rounded bg-gray-100 px-1 text-[10px] font-semibold text-gray-600">{c.id}</span>
              {c.title}
              <span className="ml-1.5 font-normal text-gray-500">
                {c.page_start === c.page_end ? `p. ${c.page_start}` : `pp. ${c.page_start}–${c.page_end}`} · relevance {c.score.toFixed(2)}
              </span>
            </p>
            <p className="mt-1 text-gray-600">{c.excerpt}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** A small table of the numbers behind a live-data answer, so they can be read and checked. */
export function LiveDataTable({ data }: { data: LiveData }) {
  if (!data.columns.length || !data.rows.length) return null;
  return (
    <div className="overflow-x-auto rounded-md border border-sky-100">
      <table className="min-w-full text-left text-xs">
        <thead className="bg-sky-50 text-sky-900">
          <tr>{data.columns.map((c) => <th key={c} scope="col" className="px-3 py-1.5 font-semibold">{c}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {data.rows.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <td key={j} className="px-3 py-1.5 text-gray-800">{String(cell).replace(/_/g, ' ')}</td>)}</tr>
          ))}
        </tbody>
      </table>
      {data.definitions.map((d) => <p key={d} className="border-t border-sky-100 px-3 py-1.5 text-[11px] text-gray-600">{d}</p>)}
    </div>
  );
}

export function AnswerView({
  status, answer, citations, used, warnings, grounding, data,
}: {
  status: AnswerStatus; answer: string; citations: Citation[]; used?: string[]; warnings?: string[]; grounding?: number | null;
  data?: LiveData | null;
}) {
  const [main, suggestion] = answer.split('Suggestion (not stated in the sources):');
  return (
    <div className="space-y-3" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill status={status} />
        <span className="flex items-center gap-1 text-[11px] text-gray-500"><Info className="h-3 w-3" aria-hidden="true" />{STATUS_COPY[status].note}</span>
      </div>
      <p className="whitespace-pre-wrap text-sm leading-relaxed text-gray-900"><WithCitations text={main.trim()} /></p>
      {data && <LiveDataTable data={data} />}
      {suggestion && (
        <div className="rounded-md border border-dashed border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
          <p className="font-semibold">Suggestion — not stated in the sources</p>
          <p className="mt-1 whitespace-pre-wrap">{suggestion.trim()}</p>
        </div>
      )}
      {warnings?.map((w) => (
        <p key={w} className="flex items-start gap-1.5 text-xs text-amber-800"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 flex-shrink-0" aria-hidden="true" />{w}</p>
      ))}
      {grounding != null && status === 'answered' && (
        <p className="text-[11px] text-gray-500">Word overlap with the cited passages: {Math.round(grounding * 100)}% (a rough check, not proof).</p>
      )}
      <Sources citations={citations} used={used} />
    </div>
  );
}
