import { useQuery } from '@tanstack/react-query';
import api from './api';

export interface CopilotStatus {
  enabled: boolean;
  documents?: number;
  chunks?: number;
  embedding_model?: string;
  llm?: { configured: boolean; provider: string; model: string | null; problem: string | null; reachable?: boolean | null };
}

export interface Citation {
  id: string;
  document_id: string;
  title: string;
  page_start: number;
  page_end: number;
  score: number;
  excerpt: string;
}

export type AnswerStatus =
  | 'answered' | 'no_context' | 'insufficient' | 'ungrounded' | 'retrieval_only' | 'llm_unavailable'
  | 'live_data' | 'unavailable';

/** What kind of answer this is: counted from the database, written by the model from cited passages,
 *  the retrieved passages themselves, or nothing reliable to give. */
export type AnswerMode = 'live_data' | 'generated' | 'passages_only' | 'unavailable';

export interface LiveData {
  columns: string[];
  rows: (string | number)[][];
  query: string;
  definitions: string[];
  as_of: string;
}

export interface CopilotAnswer {
  status: AnswerStatus;
  mode?: AnswerMode;
  data?: LiveData | null;
  answer: string;
  citations: Citation[];
  used_citation_ids: string[];
  grounding_score: number | null;
  warnings: string[];
  meta: { retrieval_ms?: number; llm_ms?: number; model?: string | null; provider?: string };
}

export interface ReportFacts {
  reference: string;
  status: string | null;
  damage_type: string | null;
  severity: string | null;
  severity_is_estimated: boolean;
  priority_score: number | null;
  priority_label: string | null;
}

export interface WorkOrderDraft {
  status: 'draft' | 'no_guidance' | 'guidance_only' | 'llm_unavailable';
  requires_approval: boolean;
  approved: boolean;
  report: ReportFacts;
  sections: { repair_approach: string | null; safety_considerations: string | null; materials_equipment: string | null };
  uncertainties: string[];
  citations: Citation[];
  warnings: string[];
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  filename: string;
  pages: number;
  chunks: number;
  source_url: string | null;
  licence_note: string | null;
}

/** Whether the AI Copilot is switched on for this deployment. Any failure means "not available": the UI hides it. */
export function useCopilotStatus(enabledForUser = true) {
  return useQuery<CopilotStatus>({
    queryKey: ['copilot-status'],
    enabled: enabledForUser,
    queryFn: () => api.get('/copilot/status').then((r) => r.data),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
}
