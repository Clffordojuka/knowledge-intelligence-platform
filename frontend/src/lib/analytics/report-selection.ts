import type {
  EvaluationReportList,
  EvaluationReportSummary,
  MetricFamily,
  ReportCoverage,
} from "../api/contracts/analytics";

export const REPORT_FAMILY_LABELS: Record<
  MetricFamily,
  string
> = {
  deterministic_answer_quality: "Answer quality",
  chunk_ranking: "Retrieval ranking",
  evidence_retrieval: "Evidence retrieval",
};

export const REPORT_COVERAGE_LABELS: Record<
  ReportCoverage,
  string
> = {
  full_dataset: "Full dataset",
  focused_subset: "Focused subset",
  unknown: "Coverage unavailable",
};

export function resolveReportSelection(
  catalog: EvaluationReportList | undefined,
  requestedId: string | null,
): string | null {
  if (!catalog || catalog.items.length === 0) {
    return null;
  }

  if (
    requestedId !== null &&
    catalog.items.some(
      (item) => item.report_id === requestedId,
    )
  ) {
    return requestedId;
  }

  if (
    catalog.default_report_id !== null &&
    catalog.items.some(
      (item) =>
        item.report_id === catalog.default_report_id,
    )
  ) {
    return catalog.default_report_id;
  }

  return catalog.items[0]?.report_id ?? null;
}

export function groupEvaluationReports(
  items: EvaluationReportSummary[],
): Record<MetricFamily, EvaluationReportSummary[]> {
  const groups: Record<
    MetricFamily,
    EvaluationReportSummary[]
  > = {
    deterministic_answer_quality: [],
    chunk_ranking: [],
    evidence_retrieval: [],
  };

  for (const item of items) {
    groups[item.metric_family].push(item);
  }

  return groups;
}

export function formatEvaluationTimestamp(
  value: string | null,
): string {
  if (value === null) {
    return "Not recorded";
  }

  const date = new Date(value);

  if (!Number.isFinite(date.getTime())) {
    return "Not recorded";
  }

  return (
    new Intl.DateTimeFormat("en-GB", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
    }).format(date) + " UTC"
  );
}
