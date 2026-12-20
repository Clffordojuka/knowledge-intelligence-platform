import type {
  DocumentDetailResponse,
  DocumentLifecycleStatus,
  DocumentListResponse,
  DocumentResponse,
} from "../contracts/documents";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isDocumentId(value: unknown): value is string {
  return (
    typeof value === "string" &&
    UUID_PATTERN.test(value)
  );
}

function readObject(
  value: unknown,
  field: string,
): Record<string, unknown> {
  if (
    typeof value !== "object" ||
    value === null ||
    Array.isArray(value)
  ) {
    throw new TypeError(`${field} must be an object.`);
  }

  return value as Record<string, unknown>;
}

function readString(
  value: unknown,
  field: string,
): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new TypeError(
      `${field} must be a non-empty string.`,
    );
  }

  return value;
}

function readInteger(
  value: unknown,
  field: string,
  minimum = 0,
  maximum = Number.MAX_SAFE_INTEGER,
): number {
  if (
    typeof value !== "number" ||
    !Number.isSafeInteger(value) ||
    value < minimum ||
    value > maximum
  ) {
    throw new TypeError(
      `${field} must be an integer between ${minimum} and ${maximum}.`,
    );
  }

  return value;
}

function readNullableInteger(
  value: unknown,
  field: string,
): number | null {
  if (value === null) {
    return null;
  }

  return readInteger(value, field);
}

function readDateTime(
  value: unknown,
  field: string,
): string {
  const timestamp = readString(value, field);

  if (!Number.isFinite(Date.parse(timestamp))) {
    throw new TypeError(
      `${field} must contain a valid datetime.`,
    );
  }

  return timestamp;
}

function readLifecycleStatus(
  value: unknown,
  field: string,
): DocumentLifecycleStatus {
  switch (value) {
    case "pending":
    case "processing":
    case "completed":
    case "failed":
      return value;

    default:
      throw new TypeError(
        `${field} contains an unsupported lifecycle status.`,
      );
  }
}

export function decodeDocumentResponse(
  payload: unknown,
): DocumentResponse {
  const document = readObject(payload, "document");

  if (!isDocumentId(document.id)) {
    throw new TypeError("Document ID must be a valid UUID.");
  }

  return {
    id: document.id,
    filename: readString(document.filename, "filename"),
    content_type: readString(
      document.content_type,
      "content_type",
    ),
    file_size_bytes: readInteger(
      document.file_size_bytes,
      "file_size_bytes",
      1,
    ),
    status: readLifecycleStatus(
      document.status,
      "status",
    ),
    indexing_status: readLifecycleStatus(
      document.indexing_status,
      "indexing_status",
    ),
    created_at: readDateTime(
      document.created_at,
      "created_at",
    ),
    chunk_count: readInteger(
      document.chunk_count,
      "chunk_count",
    ),
  };
}

export function decodeDocumentListResponse(
  payload: unknown,
): DocumentListResponse {
  const response = readObject(payload, "document list");

  if (!Array.isArray(response.items)) {
    throw new TypeError(
      "Document list items must be an array.",
    );
  }

  return {
    items: response.items.map(decodeDocumentResponse),
    total: readInteger(response.total, "total"),
    limit: readInteger(response.limit, "limit", 1, 100),
    offset: readInteger(response.offset, "offset"),
  };
}

export function decodeDocumentDetailResponse(
  payload: unknown,
): DocumentDetailResponse {
  const document = readObject(payload, "document detail");

  return {
    ...decodeDocumentResponse(document),
    updated_at: readDateTime(
      document.updated_at,
      "updated_at",
    ),
    page_count: readNullableInteger(
      document.page_count,
      "page_count",
    ),
    extracted_char_count: readNullableInteger(
      document.extracted_char_count,
      "extracted_char_count",
    ),
  };
}
