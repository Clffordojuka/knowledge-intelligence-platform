import type {
  DependencyStatus,
  LivenessResponse,
  ReadinessResponse,
} from "../contracts/health";

function requireRecord(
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

function requireText(
  value: unknown,
  field: string,
): string {
  if (
    typeof value !== "string" ||
    !value.trim()
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value.trim();
}

function decodeDependencyStatus(
  value: unknown,
  field: string,
): DependencyStatus {
  if (
    value !== "healthy" &&
    value !== "unavailable"
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function decodeLivenessResponse(
  payload: unknown,
  httpStatus: number,
): LivenessResponse {
  const data = requireRecord(payload, "liveness response");

  if (
    httpStatus !== 200 ||
    data.status !== "ok"
  ) {
    throw new TypeError("Invalid liveness status.");
  }

  return {
    status: "ok",
    service: requireText(data.service, "service"),
    environment: requireText(
      data.environment,
      "environment",
    ),
  };
}

export function decodeReadinessResponse(
  payload: unknown,
  httpStatus: number,
): ReadinessResponse {
  const data = requireRecord(payload, "readiness response");

  if (
    data.status !== "ready" &&
    data.status !== "not_ready"
  ) {
    throw new TypeError("Invalid readiness status.");
  }

  const dependencies = requireRecord(
    data.dependencies,
    "dependencies",
  );

  const postgres = decodeDependencyStatus(
    dependencies.postgres,
    "PostgreSQL status",
  );

  const qdrant = decodeDependencyStatus(
    dependencies.qdrant,
    "Qdrant status",
  );

  const allHealthy =
    postgres === "healthy" &&
    qdrant === "healthy";

  const expectedStatus = allHealthy
    ? "ready"
    : "not_ready";

  const expectedHttpStatus = allHealthy
    ? 200
    : 503;

  if (
    data.status !== expectedStatus ||
    httpStatus !== expectedHttpStatus
  ) {
    throw new TypeError(
      "Inconsistent readiness response.",
    );
  }

  return {
    status: data.status,
    service: requireText(data.service, "service"),
    environment: requireText(
      data.environment,
      "environment",
    ),
    dependencies: {
      postgres,
      qdrant,
    },
  };
}
