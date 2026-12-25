import {
  METRIC_FAMILIES,
  REPORT_COVERAGE_VALUES,
} from "../contracts/analytics.ts";

import type {
  EvaluationReportSummary,
} from "../contracts/analytics";

export function requireObject(
  value: unknown,
  field: string,
): Record<string, unknown> {
  if (
    typeof value !== "object" ||
    value === null ||
    Array.isArray(value)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value as Record<string, unknown>;
}

export function requireArray(
  value: unknown,
  field: string,
): unknown[] {
  if (!Array.isArray(value)) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function requireText(
  value: unknown,
  field: string,
): string {
  if (
    typeof value !== "string" ||
    !value.trim()
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function requireEnum<T extends string>(
  value: unknown,
  allowed: readonly T[],
  field: string,
): T {
  if (
    typeof value !== "string" ||
    !allowed.includes(value as T)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value as T;
}

export function requireBoolean(
  value: unknown,
  field: string,
): boolean {
  if (typeof value !== "boolean") {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function requireInteger(
  value: unknown,
  field: string,
): number {
  if (
    typeof value !== "number" ||
    !Number.isSafeInteger(value)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function requireCount(
  value: unknown,
  field: string,
): number {
  const result = requireInteger(value, field);

  if (result < 0) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

export function requirePositiveCount(
  value: unknown,
  field: string,
): number {
  const result = requireCount(value, field);

  if (result === 0) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

export function requireNonNegativeNumber(
  value: unknown,
  field: string,
): number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function requireScore(
  value: unknown,
  field: string,
): number {
  const result = requireNonNegativeNumber(
    value,
    field,
  );

  if (result > 1) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

type Decoder<T> = (value: unknown, field: string) => T;

export function requiredNullable<T>(
  value: unknown,
  decode: Decoder<T>,
  field: string,
): T | null {
  return value === null
    ? null
    : decode(value, field);
}

export function optionalNullable<T>(
  value: unknown,
  decode: Decoder<T>,
  field: string,
): T | null {
  return value === undefined || value === null
    ? null
    : decode(value, field);
}

export function isReportId(
  value: unknown,
): value is string {
  return (
    typeof value === "string" &&
    value === value.trim() &&
    /^[a-z0-9][a-z0-9_-]*$/.test(value)
  );
}

export function requireReportId(
  value: unknown,
  field: string,
): string {
  if (!isReportId(value)) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

function requireArtifactFilename(
  value: unknown,
  field: string,
): string {
  const result = requireText(value, field);

  if (
    result !== result.trim() ||
    !/^[A-Za-z0-9_-]+[.]json$/.test(result)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

function requireTimestamp(
  value: unknown,
  field: string,
): string {
  const result = requireText(value, field);

  if (
    result !== result.trim() ||
    !/^[0-9]{4}-[0-9]{2}-[0-9]{2}T/.test(result) ||
    !/(?:Z|[+-][0-9]{2}:[0-9]{2})$/.test(result) ||
    !Number.isFinite(Date.parse(result))
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

export function decodeEvaluationReportSummary(
  payload: unknown,
): EvaluationReportSummary {
  const value = requireObject(
    payload,
    "evaluation report summary",
  );

  const kind = requireEnum(
    value.kind,
    ["answer_quality", "retrieval"] as const,
    "report kind",
  );

  const family = requireEnum(
    value.metric_family,
    METRIC_FAMILIES,
    "metric family",
  );

  const base = {
    report_id: requireReportId(
      value.report_id,
      "report identifier",
    ),
    title: requireText(value.title, "report title"),
    source_artifact: requireArtifactFilename(
      value.source_artifact,
      "source artifact",
    ),
    dataset_name: requireText(
      value.dataset_name,
      "dataset name",
    ),
    dataset_version: requireText(
      value.dataset_version,
      "dataset version",
    ),
    generated_at: optionalNullable(
      value.generated_at,
      requireTimestamp,
      "generation timestamp",
    ),
    sample_count: requirePositiveCount(
      value.sample_count,
      "sample count",
    ),
    coverage: requireEnum(
      value.coverage,
      REPORT_COVERAGE_VALUES,
      "dataset coverage",
    ),
  };

  switch (family) {
    case "deterministic_answer_quality":
      if (kind !== "answer_quality") {
        throw new TypeError("Report family and kind mismatch.");
      }

      return {
        ...base,
        kind,
        metric_family: family,
      };

    case "chunk_ranking":
    case "evidence_retrieval":
      if (kind !== "retrieval") {
        throw new TypeError("Report family and kind mismatch.");
      }

      return {
        ...base,
        kind,
        metric_family: family,
      };
  }
}
