const API_PREFIX = "/api/kip";

export type ApiErrorKind =
  | "http"
  | "network"
  | "invalid_response";

export interface ApiValidationIssue {
  field: string;
  message: string;
}

interface ApiErrorOptions {
  kind: ApiErrorKind;
  status?: number;
  correlationId?: string;
  issues?: ApiValidationIssue[];
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | undefined;
  readonly correlationId: string | undefined;
  readonly issues: ApiValidationIssue[];

  constructor(message: string, options: ApiErrorOptions) {
    super(message);

    this.name = "ApiError";
    this.kind = options.kind;
    this.status = options.status;
    this.correlationId = options.correlationId;
    this.issues = options.issues ?? [];
  }
}

export type ApiRequestOptions<T> = RequestInit & {
  decode: (payload: unknown) => T;
};

export interface ApiResponseMetadata {
  status: number;
  correlationId: string | undefined;
}

export type ApiResponseRequestOptions<T> = RequestInit & {
  decode: (
    payload: unknown,
    metadata: ApiResponseMetadata,
  ) => T;
  acceptedStatuses?: readonly number[];
};

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value)
  );
}

function isAbortError(
  error: unknown,
  signal?: AbortSignal | null,
): boolean {
  return (
    signal?.aborted === true ||
    (error instanceof Error && error.name === "AbortError")
  );
}

function getValidationIssues(
  payload: unknown,
): ApiValidationIssue[] {
  if (!isRecord(payload) || !Array.isArray(payload.detail)) {
    return [];
  }

  const issues: ApiValidationIssue[] = [];

  for (const item of payload.detail) {
    if (!isRecord(item) || typeof item.msg !== "string") {
      continue;
    }

    const field = Array.isArray(item.loc)
      ? item.loc
          .filter(
            (part) =>
              typeof part === "string" ||
              typeof part === "number",
          )
          .join(".")
      : "";

    issues.push({
      field,
      message: item.msg,
    });
  }

  return issues;
}

function getHttpErrorMessage(
  status: number,
  payload: unknown,
): string {
  if (
    status >= 400 &&
    status < 500 &&
    isRecord(payload) &&
    typeof payload.detail === "string" &&
    payload.detail.trim()
  ) {
    return payload.detail.trim().slice(0, 300);
  }

  switch (status) {
    case 400:
      return "The request was invalid.";

    case 401:
      return "Authentication is required.";

    case 403:
      return "You do not have permission to perform this action.";

    case 404:
      return "The requested resource was not found.";

    case 409:
      return "The request conflicts with an existing resource.";

    case 413:
      return "The uploaded file is too large.";

    case 415:
      return "The file type is not supported.";

    case 422:
      return "Please review the request and correct invalid fields.";

    case 429:
      return "Too many requests. Please try again later.";

    case 503:
      return "The backend service is temporarily unavailable.";

    default:
      return status >= 500
        ? "The backend could not complete the request. Please try again."
        : "The request could not be completed.";
  }
}

/**
 * Execute a browser-side request through the same-origin KIP gateway.
 *
 * Response decoding is required so feature-specific API functions
 * can validate the data received over the network.
 */
export async function requestJson<T>(
  path: `/${string}`,
  options: ApiRequestOptions<T>,
): Promise<T> {
  const { decode, ...requestInit } = options;

  return requestJsonWithMetadata(path, {
    ...requestInit,
    decode: (payload) => decode(payload),
  });
}

/**
 * Execute a validated gateway request with HTTP response metadata.
 *
 * Additional accepted statuses are opt-in and still require
 * successful response decoding.
 */
export async function requestJsonWithMetadata<T>(
  path: `/${string}`,
  options: ApiResponseRequestOptions<T>,
): Promise<T> {
  const {
    decode,
    acceptedStatuses = [],
    ...requestInit
  } = options;

  const headers = new Headers(requestInit.headers);

  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let response: Response;

  try {
    response = await fetch(`${API_PREFIX}${path}`, {
      ...requestInit,
      headers,
      cache: "no-store",
      credentials: "same-origin",
    });
  } catch (error) {
    if (isAbortError(error, requestInit.signal)) {
      throw error;
    }

    throw new ApiError(
      "Unable to connect to the application server. Check your connection.",
      {
        kind: "network",
      },
    );
  }

  const correlationId =
    response.headers.get("x-correlation-id") ?? undefined;

  const contentType =
    response.headers.get("content-type")?.toLowerCase() ?? "";

  const isJson =
    contentType.includes("application/json") ||
    contentType.includes("+json");

  const acceptedResponse =
    response.ok || acceptedStatuses.includes(response.status);

  let payload: unknown;

  if (isJson) {
    try {
      payload = await response.json();
    } catch (error) {
      if (isAbortError(error, requestInit.signal)) {
        throw error;
      }

      if (acceptedResponse) {
        throw new ApiError(
          "The server returned malformed JSON.",
          {
            kind: "invalid_response",
            status: response.status,
            correlationId,
          },
        );
      }
    }
  }

  if (!acceptedResponse) {
    throw new ApiError(
      getHttpErrorMessage(response.status, payload),
      {
        kind: "http",
        status: response.status,
        correlationId,
        issues:
          response.status === 422
            ? getValidationIssues(payload)
            : [],
      },
    );
  }

  if (!isJson) {
    throw new ApiError(
      "The server returned an unexpected response format.",
      {
        kind: "invalid_response",
        status: response.status,
        correlationId,
      },
    );
  }

  try {
    return decode(payload, {
      status: response.status,
      correlationId,
    });
  } catch (error) {
    if (isAbortError(error, requestInit.signal)) {
      throw error;
    }

    throw new ApiError(
      "The server response did not match the expected API contract.",
      {
        kind: "invalid_response",
        status: response.status,
        correlationId,
      },
    );
  }
}
