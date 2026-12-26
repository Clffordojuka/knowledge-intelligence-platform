import type {
  HealthDisplayStatus,
} from "./health-observation";

export type HealthTone =
  | "success"
  | "warning"
  | "danger"
  | "neutral";

export const HEALTH_STATUS_PRESENTATION: Record<
  HealthDisplayStatus,
  {
    label: string;
    tone: HealthTone;
  }
> = {
  not_checked: {
    label: "Not checked",
    tone: "neutral",
  },
  checking: {
    label: "Checking",
    tone: "neutral",
  },
  available: {
    label: "Available",
    tone: "success",
  },
  ready: {
    label: "Ready",
    tone: "success",
  },
  not_ready: {
    label: "Not ready",
    tone: "warning",
  },
  healthy: {
    label: "Healthy",
    tone: "success",
  },
  unavailable: {
    label: "Unavailable",
    tone: "danger",
  },
  unknown: {
    label: "Unknown",
    tone: "neutral",
  },
};

const latencyFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 2,
});

export function formatHealthLatency(
  value: number | null | undefined,
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return "Not measured";
  }

  if (value >= 1000) {
    return `${latencyFormatter.format(value / 1000)} s`;
  }

  return `${latencyFormatter.format(value)} ms`;
}

export function formatHealthTimestamp(
  value: string | null | undefined,
): string {
  if (!value) {
    return "Not checked";
  }

  const date = new Date(value);

  if (!Number.isFinite(date.getTime())) {
    return "Not recorded";
  }

  return date.toISOString().slice(0, 19).replace("T", " ") + " UTC";
}
