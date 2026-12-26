"use client";

import type { ReactNode } from "react";

import {
  Activity,
  Database,
  Layers,
  RefreshCw,
  ShieldCheck,
  AlertCircle,
  type LucideIcon,
} from "lucide-react";

import { useSystemHealth } from "@/hooks/use-system-health";

import type {
  LivenessResponse,
  ReadinessResponse,
} from "@/lib/api/contracts/health";

import {
  healthFailureMessage,
  type HealthDisplayStatus,
  type HealthProbeResult,
} from "@/lib/health/health-observation";

import {
  HEALTH_STATUS_PRESENTATION,
  formatHealthLatency,
  formatHealthTimestamp,
  type HealthTone,
} from "@/lib/health/health-presentation";

const toneClasses: Record<HealthTone, string> = {
  success:
    "border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  warning:
    "border-amber-500/20 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  danger:
    "border-red-500/20 bg-red-500/10 text-red-600 dark:text-red-400",
  neutral:
    "border-border bg-muted text-muted-foreground",
};

function HealthStatusBadge({
  status,
}: {
  status: HealthDisplayStatus;
}) {
  const presentation = HEALTH_STATUS_PRESENTATION[status];

  return (
    <span className={[
      "inline-flex items-center gap-2 rounded-full border px-3 py-1 text-sm font-medium",
      toneClasses[presentation.tone],
    ].join(" ")}>
      {status === "checking" ? (
        <RefreshCw
          aria-hidden="true"
          className="size-3.5 animate-spin motion-reduce:animate-none"
        />
      ) : (
        <span
          aria-hidden="true"
          className="size-1.5 rounded-full bg-current"
        />
      )}

      {presentation.label}
    </span>
  );
}

function HealthStatusCard({
  title,
  icon: Icon,
  status,
  description,
}: {
  title: string;
  icon: LucideIcon;
  status: HealthDisplayStatus;
  description: string;
}) {
  return (
    <section className="min-w-0 space-y-5 rounded-xl border bg-card p-5">
      <div className="flex items-center gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
          <Icon
            aria-hidden="true"
            className="size-5 text-muted-foreground"
          />
        </div>

        <h2 className="text-sm font-semibold">
          {title}
        </h2>
      </div>

      <HealthStatusBadge status={status} />

      <p className="text-xs leading-relaxed text-muted-foreground">
        {description}
      </p>
    </section>
  );
}

function DiagnosticValue({
  label,
  value,
}: {
  label: string;
  value: ReactNode;
}) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-sm text-muted-foreground">
        {label}
      </dt>

      <dd className="break-words text-sm font-medium tabular-nums">
        {value}
      </dd>
    </div>
  );
}

function HealthCheckDiagnostics({
  title,
  endpoint,
  result,
  checking,
  status,
}: {
  title: string;
  endpoint: string;
  result:
    | HealthProbeResult<LivenessResponse | ReadinessResponse>
    | undefined;
  checking: boolean;
  status: HealthDisplayStatus;
}) {
  const observation =
    result?.state === "observed"
      ? result.observation
      : null;

  const failure =
    result?.state === "failed"
      ? result.failure
      : null;

  const metadata = observation ?? failure;

  const unexpectedFailure =
    !checking &&
    status === "unknown" &&
    !metadata;

  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <div className="space-y-2 border-b p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">
            {title}
          </h2>

          <HealthStatusBadge status={status} />
        </div>

        <code className="text-xs text-muted-foreground">
          GET {endpoint}
        </code>
      </div>

      <div className="space-y-5 p-5 sm:p-6">
        {checking && metadata ? (
          <p className="text-xs text-muted-foreground">
            Showing the previous completed check while refreshing.
          </p>
        ) : null}

        {failure ? (
          <div className="flex items-start gap-3 rounded-lg border border-amber-500/20 bg-amber-500/5 p-4">
            <AlertCircle
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400"
            />

            <div className="min-w-0 space-y-1">
              <p className="text-sm font-medium">
                {checking ? "Previous check failed" : "Check failed"}
              </p>

              <p className="text-sm leading-relaxed text-muted-foreground">
                {healthFailureMessage(failure)}
              </p>
            </div>
          </div>
        ) : null}

        {unexpectedFailure ? (
          <div className="rounded-lg border p-4 text-sm text-muted-foreground">
            No valid health observation is available. Try refreshing.
          </div>
        ) : null}

        {observation?.data.status === "not_ready" ? (
          <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-4">
            <p className="text-sm font-medium">
              Required dependencies unavailable
            </p>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              The API returned a valid readiness response reporting
              one or more unavailable dependencies.
            </p>
          </div>
        ) : null}

        <dl className="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2">
          <DiagnosticValue
            label="Service"
            value={observation?.data.service ?? "Not verified"}
          />

          <DiagnosticValue
            label="Environment"
            value={observation?.data.environment ?? "Not verified"}
          />

          <DiagnosticValue
            label="HTTP status"
            value={metadata?.httpStatus ?? "Not available"}
          />

          <DiagnosticValue
            label="Request latency"
            value={formatHealthLatency(metadata?.elapsedMs)}
          />

          <DiagnosticValue
            label="Last completed check"
            value={formatHealthTimestamp(metadata?.checkedAt)}
          />
        </dl>

        <div className="space-y-2 border-t pt-5">
          <p className="text-sm text-muted-foreground">
            Correlation ID
          </p>

          {metadata?.correlationId ? (
            <code className="block select-all break-all rounded-md bg-muted/50 px-3 py-2 text-xs">
              {metadata.correlationId}
            </code>
          ) : (
            <p className="text-sm font-medium">
              Not available
            </p>
          )}
        </div>
      </div>
    </section>
  );
}

export function SystemHealthWorkspace() {
  const health = useSystemHealth();

  return (
    <div className="min-w-0 space-y-6">
      <section className="flex flex-col gap-5 rounded-xl border bg-card p-5 sm:p-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="space-y-2">
          <h2 className="text-base font-semibold">
            Health checks
          </h2>

          <p
            aria-live="polite"
            className="text-sm text-muted-foreground"
          >
            {health.isChecking
              ? "Checking platform availability and dependencies."
              : "Refresh to check the latest operational status."}
          </p>
        </div>

        <div className="flex flex-col items-stretch gap-4 sm:flex-row sm:items-center">
          <label className="flex cursor-pointer items-center gap-2.5 text-sm">
            <input
              type="checkbox"
              checked={health.autoRefresh}
              onChange={(event) =>
                health.setAutoRefresh(event.target.checked)
              }
              className="size-4 shrink-0 accent-primary"
            />

            <span>Auto-refresh every 60 seconds</span>
          </label>

          <button
            type="button"
            disabled={health.isChecking}
            onClick={() => void health.refreshAll()}
            className="inline-flex min-h-10 items-center justify-center gap-2 whitespace-nowrap rounded-lg border bg-background px-4 text-sm font-medium hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              aria-hidden="true"
              className={[
                "size-4",
                health.isChecking
                  ? "animate-spin motion-reduce:animate-none"
                  : "",
              ].join(" ")}
            />

            {health.isChecking ? "Checking..." : "Refresh now"}
          </button>
        </div>
      </section>

      <div className="grid min-w-0 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <HealthStatusCard
          title="API availability"
          icon={Activity}
          status={health.livenessStatus}
          description="FastAPI liveness check."
        />

        <HealthStatusCard
          title="System readiness"
          icon={ShieldCheck}
          status={health.readinessStatus}
          description="Required dependency availability."
        />

        <HealthStatusCard
          title="PostgreSQL"
          icon={Database}
          status={health.postgresStatus}
          description="Relational database connectivity."
        />

        <HealthStatusCard
          title="Qdrant"
          icon={Layers}
          status={health.qdrantStatus}
          description="Vector database connectivity."
        />
      </div>

      <div className="grid min-w-0 items-start gap-6 xl:grid-cols-2">
        <HealthCheckDiagnostics
          title="API liveness diagnostics"
          endpoint="/health"
          result={health.liveness}
          checking={health.livenessChecking}
          status={health.livenessStatus}
        />

        <HealthCheckDiagnostics
          title="Dependency readiness diagnostics"
          endpoint="/health/ready"
          result={health.readiness}
          checking={health.readinessChecking}
          status={health.readinessStatus}
        />
      </div>

      <section className="space-y-3 rounded-xl border bg-card p-5 sm:p-6">
        <h2 className="text-sm font-semibold">
          Health check scope
        </h2>

        <div className="space-y-2 text-sm leading-relaxed text-muted-foreground">
          <p>
            Liveness verifies API availability. Readiness checks
            connectivity to PostgreSQL and Qdrant.
          </p>

          <p>
            Request latency is measured through the application gateway,
            including response handling. It is not a measurement of
            end-to-end RAG performance.
          </p>

          <p>
            Automatic refresh pauses when the browser tab is inactive.
            Model-provider availability and infrastructure resource
            utilization are not assessed by these endpoints.
          </p>
        </div>
      </section>
    </div>
  );
}
