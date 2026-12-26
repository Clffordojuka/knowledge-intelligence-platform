import { requestJsonWithMetadata } from "./client.ts";

import {
  decodeLivenessResponse,
  decodeReadinessResponse,
} from "./decoders/health.ts";

import type {
  HealthObservation,
  LivenessResponse,
  ReadinessResponse,
} from "./contracts/health";

async function observeHealth<T>(
  path: "/health" | "/health/ready",
  decode: (payload: unknown, httpStatus: number) => T,
  signal?: AbortSignal,
  acceptedStatuses: readonly number[] = [],
): Promise<HealthObservation<T>> {
  const started = performance.now();

  const result = await requestJsonWithMetadata(path, {
    method: "GET",
    signal,
    acceptedStatuses,
    decode: (payload, metadata) => ({
      data: decode(payload, metadata.status),
      httpStatus: metadata.status,
      correlationId: metadata.correlationId ?? null,
    }),
  });

  return {
    ...result,
    elapsedMs: performance.now() - started,
    checkedAt: new Date().toISOString(),
  };
}

export function getLiveness(
  signal?: AbortSignal,
): Promise<HealthObservation<LivenessResponse>> {
  return observeHealth(
    "/health",
    decodeLivenessResponse,
    signal,
  );
}

export function getReadiness(
  signal?: AbortSignal,
): Promise<HealthObservation<ReadinessResponse>> {
  return observeHealth(
    "/health/ready",
    decodeReadinessResponse,
    signal,
    [503],
  );
}
