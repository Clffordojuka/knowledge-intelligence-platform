export const MAX_QUESTION_LENGTH = 4000;

export interface QuestionRequest {
  question: string;
  document_id?: string | null;
  document_ids?: readonly string[] | null;
}

export type QuestionAnswerStatus =
  | "answered"
  | "insufficient_evidence";

export interface Citation {
  citation_id: string;
  document_id: string;
  filename: string;
  section_title: string | null;
  page_start: number | null;
  page_end: number | null;
  chunk_ids: string[];
  evidence: string;
}

export interface QuestionAnswerResponse {
  question: string;
  answer: string;
  status: QuestionAnswerStatus;
  citations: Citation[];
}
