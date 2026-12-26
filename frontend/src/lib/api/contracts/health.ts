export type DependencyStatus =
  | "healthy"
  | "unavailable";

export type ReadinessStatus =
  | "ready"
  | "not_ready";

export interface LivenessResponse {
  status: "ok";
  service: string;
  environment: string;
}

export interface ReadinessResponse {
  status: ReadinessStatus;
  service: string;
  environment: string;
  dependencies: {
    postgres: DependencyStatus;
    qdrant: DependencyStatus;
  };
}

export interface HealthObservation<T> {
  data: T;
  httpStatus: number;
  correlationId: string | null;
  elapsedMs: number;
  checkedAt: string;
}
