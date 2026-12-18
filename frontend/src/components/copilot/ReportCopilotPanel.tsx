import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ClipboardCopy, FileText, Sparkles } from 'lucide-react';
import api from '../../lib/api';
import { apiErrorMessage } from '../../lib/errors';
import { useCopilotStatus, type CopilotAnswer, type WorkOrderDraft } from '../../lib/copilot';
import { Button } from '../Button';
import { Card, CardHeader, CardTitle } from '../Card';
import { Alert } from '../Feedback';
import { AnswerView, Sources } from './AnswerView';

const SECTION_LABELS: Record<string, string> = {
  repair_approach: 'Suggested repair approach',
  safety_considerations: 'Safety considerations',
  materials_equipment: 'Materials and equipment',
};

function draftAsText(d: WorkOrderDraft): string {
  const lines = [
    `WORK ORDER DRAFT — ${d.report.reference} (NOT APPROVED)`,
    `Damage: ${d.report.damage_type}; severity: ${d.report.severity}${d.report.severity_is_estimated ? ' (estimated from photo)' : ''}`,
    `Official priority (fuzzy engine): ${d.report.priority_score} (${d.report.priority_label})`,
    '',
  ];
  for (const [k, label] of Object.entries(SECTION_LABELS)) lines.push(`${label}: ${d.sections[k as keyof typeof d.sections] ?? '— not supported by the sources —'}`);
  if (d.uncertainties.length) lines.push('', 'For coordinator review:', ...d.uncertainties.map((u) => `- ${u}`));
  if (d.citations.length) lines.push('', 'Sources:', ...d.citations.map((c) => `[${c.id}] ${c.title}, p. ${c.page_start}`));
  return lines.join('\n');
}

/** Coordinator-only helper on a report: ask a question about it, or draft a work order for review. */
export function ReportCopilotPanel({ reportId }: { reportId: string }) {
  const { data: status } = useCopilotStatus();
  const [question, setQuestion] = useState('');
  const [copied, setCopied] = useState(false);

  const ask = useMutation<CopilotAnswer, unknown, string>({
    mutationFn: (q) => api.post(`/copilot/reports/${reportId}/ask`, { question: q }).then((r) => r.data),
  });
  const draft = useMutation<WorkOrderDraft>({
    mutationFn: () => api.post(`/copilot/reports/${reportId}/work-order-draft`).then((r) => r.data),
  });

  if (!status?.enabled) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <span className="inline-flex items-center gap-1.5"><Sparkles className="h-4 w-4 text-accent" aria-hidden="true" />AI Copilot</span>
        </CardTitle>
        <span className="text-[11px] text-gray-500">Assists only. Severity and priority above stay as computed.</span>
      </CardHeader>

      <form
        className="space-y-2"
        onSubmit={(e) => { e.preventDefault(); if (question.trim().length >= 3) ask.mutate(question.trim()); }}
      >
        <label htmlFor="copilot-report-question" className="text-xs font-medium text-gray-700">Ask about this report</label>
        <textarea
          id="copilot-report-question" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={1000} rows={2}
          placeholder="e.g. How should the edges of this pothole be prepared?"
          className="w-full rounded-md border border-gray-300 p-2 text-sm focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
        />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="sm" loading={ask.isPending} disabled={question.trim().length < 3}>Ask</Button>
          <Button type="button" size="sm" variant="secondary" loading={draft.isPending} icon={<FileText className="h-3.5 w-3.5" />} onClick={() => draft.mutate()}>
            Draft work order
          </Button>
        </div>
      </form>

      {ask.isError && <Alert className="mt-3" type="error" message={apiErrorMessage(ask.error, 'The Copilot could not answer.')} />}
      {ask.data && (
        <div className="mt-4 border-t border-gray-100 pt-4">
          <AnswerView status={ask.data.status} answer={ask.data.answer} citations={ask.data.citations}
            used={ask.data.used_citation_ids} warnings={ask.data.warnings} grounding={ask.data.grounding_score} />
        </div>
      )}

      {draft.isError && <Alert className="mt-3" type="error" message={apiErrorMessage(draft.error, 'The draft could not be created.')} />}
      {draft.data && (
        <div className="mt-4 space-y-3 border-t border-gray-100 pt-4">
          <Alert type="warning" title="Draft — requires coordinator review" message="Nothing has been saved, assigned or approved. Check every line against the sources before using it." />
          <dl className="grid grid-cols-2 gap-2 rounded-md bg-gray-50 p-3 text-xs">
            <div><dt className="text-gray-500">Official priority (fuzzy engine)</dt><dd className="font-medium">{draft.data.report.priority_score ?? '—'} · {draft.data.report.priority_label ?? '—'}</dd></div>
            <div><dt className="text-gray-500">Severity</dt><dd className="font-medium">{draft.data.report.severity ?? '—'}{draft.data.report.severity_is_estimated ? ' (estimated)' : ''}</dd></div>
          </dl>
          {Object.entries(SECTION_LABELS).map(([key, label]) => {
            const text = draft.data.sections[key as keyof typeof draft.data.sections];
            return (
              <div key={key}>
                <p className="text-xs font-semibold text-gray-700">{label}</p>
                <p className={`mt-0.5 whitespace-pre-wrap text-sm ${text ? 'text-gray-900' : 'italic text-gray-400'}`}>{text ?? 'Not supported by the retrieved sources.'}</p>
              </div>
            );
          })}
          {draft.data.uncertainties.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-amber-800">For coordinator review</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-amber-900">{draft.data.uncertainties.map((u) => <li key={u}>{u}</li>)}</ul>
            </div>
          )}
          {draft.data.warnings.map((w) => <p key={w} className="text-xs text-amber-800">{w}</p>)}
          <Sources citations={draft.data.citations} />
          <Button type="button" size="sm" variant="ghost" icon={<ClipboardCopy className="h-3.5 w-3.5" />}
            onClick={() => navigator.clipboard.writeText(draftAsText(draft.data)).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); })}>
            {copied ? 'Copied' : 'Copy draft text'}
          </Button>
        </div>
      )}
    </Card>
  );
}
