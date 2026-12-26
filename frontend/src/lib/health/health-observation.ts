import {
  ApiError,
  type ApiErrorKind,
} from "../api/client.ts";

import type {
  HealthObservation,
  LivenessResponse,
  ReadinessResponse,
} from "../api/contracts/health";

export const HEALTH_REQUEST_TIMEOUT_MS = 30_000;
export const HEALTH_REFRESH_INTERVAL_MS = 60_000;

export type HealthFailureKind =
  | ApiErrorKind
  | "timeout"
  | "unexpected";

export interface HealthCheckFailure {
  kind: HealthFailureKind;
  httpStatus: number | null;
  correlationId: string | null;
  elapsedMs: number;
  checkedAt: string;
}

export type HealthProbeResult<T> =
  | {
      state: "observed";
      observation: HealthObservation<T>;
    }
  | {
      state: "failed";
      failure: HealthCheckFailure;
    };

export type HealthDisplayStatus =
  | "not_checked"
  | "checking"
  | "available"
  | "ready"
  | "not_ready"
  | "healthy"
  | "unavailable"
  | "unknown";

export async function runHealthProbe<T>(
  request: (
    signal: AbortSignal,
  ) => Promise<HealthObservation<T>>,
  signal?: AbortSignal,
  timeoutMs = HEALTH_REQUEST_TIMEOUT_MS,
): Promise<HealthProbeResult<T>> {
  if (
    !Number.isFinite(timeoutMs) ||
    timeoutMs <= 0
  ) {
    throw new RangeError("Invalid health check deadline.");
  }

  signal?.throwIfAborted();

  const started = performance.now();
  const controller = new AbortController();

  let timedOut = false;

  function failure(
    kind: HealthFailureKind,
    error?: ApiError,
  ): HealthProbeResult<T> {
    return {
      state: "failed",
      failure: {
        kind,
        httpStatus: error?.status ?? null,
        correlationId: error?.correlationId ?? null,
        elapsedMs: performance.now() - started,
        checkedAt: new Date().toISOString(),
      },
    };
  }

  let rejectAbort: (reason?: unknown) => void =
    () => undefined;

  const abortPromise = new Promise<never>((_, reject) => {
    rejectAbort = reject;
  });

  function handleAbort() {
    rejectAbort(controller.signal.reason);
  }

  function handleParentAbort() {
    controller.abort(signal?.reason);
  }

  controller.signal.addEventListener(
    "abort",
    handleAbort,
    { once: true },
  );

  signal?.addEventListener(
    "abort",
    handleParentAbort,
    { once: true },
  );

  const timer = setTimeout(() => {
    timedOut = true;

    controller.abort(
      new DOMException(
        "Health check deadline exceeded.",
        "TimeoutError",
      ),
    );
  }, timeoutMs);

  try {
    const observation = await Promise.race([
      Promise.resolve().then(() => {
        controller.signal.throwIfAborted();

        return request(controller.signal);
      }),
      abortPromise,
    ]);

    signal?.throwIfAborted();

    if (timedOut) {
      return failure("timeout");
    }

    return {
      state: "observed",
      observation,
    };
  } catch (error) {
    if (signal?.aborted) {
      throw signal.reason;
    }

    if (timedOut) {
      return failure("timeout");
    }

    if (
      error instanceof Error &&
      error.name === "AbortError"
    ) {
      throw error;
    }

    if (error instanceof ApiError) {
      return failure(error.kind, error);
    }

    return failure("unexpected");
  } finally {
    clearTimeout(timer);

    controller.signal.removeEventListener(
      "abort",
      handleAbort,
    );

    signal?.removeEventListener(
      "abort",
      handleParentAbort,
    );
  }
}

export function deriveLivenessStatus(
  result: HealthProbeResult<LivenessResponse> | undefined,
  checking = false,
): HealthDisplayStatus {
  if (checking) {
    return "checking";
  }

  if (!result) {
    return "not_checked";
  }

  return result.state === "observed"
    ? "available"
    : "unknown";
}

export function deriveReadinessStatus(
  result: HealthProbeResult<ReadinessResponse> | undefined,
  checking = false,
): HealthDisplayStatus {
  if (checking) {
    return "checking";
  }

  if (!result) {
    return "not_checked";
  }

  return result.state === "observed"
    ? result.observation.data.status
    : "unknown";
}

export function deriveDependencyStatus(
  result: HealthProbeResult<ReadinessResponse> | undefined,
  dependency: keyof ReadinessResponse["dependencies"],
  checking = false,
): HealthDisplayStatus {
  if (checking) {
    return "checking";
  }

  if (!result) {
    return "not_checked";
  }

  if (result.state !== "observed") {
    return "unknown";
  }

  return result.observation.data.dependencies[dependency];
}

export function healthFailureMessage(
  failure: HealthCheckFailure,
): string {
  switch (failure.kind) {
    case "network":
      return "The health endpoint could not be reached.";
    case "http":
      return "The health endpoint returned an HTTP error.";
    case "invalid_response":
      return "The health response did not match the expected contract.";
    case "timeout":
      return "The health check exceeded its request deadline.";
    case "unexpected":
      return "An unexpected health check error occurred.";
  }
}
