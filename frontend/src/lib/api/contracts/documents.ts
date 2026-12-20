/**
 * Public document contracts aligned with the FastAPI backend.
 *
 * Document processing and vector indexing have independent
 * lifecycle states.
 */

export type DocumentLifecycleStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

export interface DocumentResponse {
  id: string;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  status: DocumentLifecycleStatus;
  indexing_status: DocumentLifecycleStatus;
  created_at: string;
  chunk_count: number;
}

export interface DocumentListResponse {
  items: DocumentResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentDetailResponse extends DocumentResponse {
  updated_at: string;
  page_count: number | null;
  extracted_char_count: number | null;
}

export interface DocumentListParams {
  limit?: number;
  offset?: number;
}
