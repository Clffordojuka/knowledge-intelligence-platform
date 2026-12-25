import {
  ANSWER_CATEGORIES,
} from "../api/contracts/analytics.ts";

import type {
  AnswerCategory,
  AnswerQualityMetric,
  AnswerQualityMetricSummaries,
  AnswerQualityReportDetail,
  ScoreSummary,
} from "../api/contracts/analytics";

const percentageFormatter = new Intl.NumberFormat(
  "en-US",
  {
    style: "percent",
    maximumFractionDigits: 2,
  },
);

const durationFormatter = new Intl.NumberFormat(
  "en-US",
  {
    maximumFractionDigits: 2,
  },
);

export const QUALITY_METRIC_LABELS: Record<
  AnswerQualityMetric,
  string
> = {
  lexical_fact_coverage: "Lexical fact coverage",
  source_precision: "Source precision",
  source_recall: "Source recall",
  evidence_coverage: "Evidence coverage",
};

const QUALITY_DISPLAY_ORDER: AnswerQualityMetric[] = [
  "source_recall",
  "evidence_coverage",
  "source_precision",
  "lexical_fact_coverage",
];

export const CATEGORY_LABELS: Record<
  AnswerCategory,
  string
> = {
  direct_factual: "Direct factual",
  multi_part: "Multi-part",
  cross_document: "Cross-document",
  unanswerable: "Unanswerable",
  ambiguous: "Ambiguous",
};

export function formatScore(
  value: number | null,
): string {
  return value === null
    ? "Not measured"
    : percentageFormatter.format(value);
}

export function formatLatency(
  value: number | null,
): string {
  if (value === null) {
    return "Not measured";
  }

  if (value >= 1000) {
    return `${durationFormatter.format(value / 1000)} s`;
  }

  return `${durationFormatter.format(value)} ms`;
}

export function formatMetricSamples(
  measurement: ScoreSummary | null,
): string {
  if (measurement === null) {
    return "Measurement unavailable";
  }

  if (measurement.count === 0) {
    return "No measured cases";
  }

  return `${measurement.count} measured ${
    measurement.count === 1 ? "case" : "cases"
  }`;
}

export function getAnswerQualityMetricRows(
  metrics: AnswerQualityMetricSummaries,
) {
  return QUALITY_DISPLAY_ORDER.map((key) => ({
    key,
    label: QUALITY_METRIC_LABELS[key],
    measurement: metrics[key],
  }));
}

export function getAnswerQualityCategoryRows(
  report: Pick<AnswerQualityReportDetail, "by_category">,
) {
  return ANSWER_CATEGORIES.flatMap((category) => {
    const aggregate = report.by_category[category];

    if (!aggregate) {
      return [];
    }

    return [{
      category,
      label: CATEGORY_LABELS[category],
      aggregate,
    }];
  });
}
