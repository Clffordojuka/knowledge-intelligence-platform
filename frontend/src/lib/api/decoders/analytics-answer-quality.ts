import {
  ACTUAL_ANSWER_STATUSES,
  ANSWER_CATEGORIES,
  ANSWER_DIFFICULTIES,
  EXPECTED_BEHAVIORS,
} from "../contracts/analytics.ts";

import type {
  AnswerQualityAggregate,
  AnswerQualityCase,
  AnswerQualityReportDetail,
  AnswerQualityMetricSummaries,
  AnswerQualityOperationalMetrics,
  RequestLatencySummary,
  RetrievalConfigSnapshot,
  ScoreSummary,
} from "../contracts/analytics";

import {
  decodeEvaluationReportSummary,
  optionalNullable,
  requiredNullable,
  requireArray,
  requireBoolean,
  requireCount,
  requireEnum,
  requireNonNegativeNumber,
  requireObject,
  requirePositiveCount,
  requireScore,
  requireText,
} from "./analytics-common.ts";

function decodeScoreSummary(
  payload: unknown,
): ScoreSummary {
  const value = requireObject(
    payload,
    "quality metric summary",
  );

  const mean = requiredNullable(
    value.mean,
    requireScore,
    "metric mean",
  );

  const count = requireCount(
    value.count,
    "metric sample count",
  );

  if ((count === 0) !== (mean === null)) {
    throw new TypeError(
      "Metric mean and sample count are inconsistent.",
    );
  }

  return { mean, count };
}

function decodeMetricSummaries(
  payload: unknown,
): AnswerQualityMetricSummaries {
  const value = requireObject(
    payload,
    "quality metrics",
  );

  function decodeOptional(
    metric: unknown,
  ): ScoreSummary | null {
    return metric == null
      ? null
      : decodeScoreSummary(metric);
  }

  return {
    lexical_fact_coverage: decodeOptional(
      value.lexical_fact_coverage,
    ),
    source_precision: decodeOptional(
      value.source_precision,
    ),
    source_recall: decodeOptional(
      value.source_recall,
    ),
    evidence_coverage: decodeOptional(
      value.evidence_coverage,
    ),
  };
}

function decodeAggregate(
  payload: unknown,
): AnswerQualityAggregate {
  const value = requireObject(
    payload,
    "answer quality aggregate",
  );

  const caseCount = requireCount(
    value.case_count,
    "aggregate case count",
  );

  const assessableCount = requireCount(
    value.assessable_behavior_count,
    "assessable behavior count",
  );

  const unassessableCount = requireCount(
    value.unassessable_behavior_count,
    "unassessable behavior count",
  );

  const accuracy = requiredNullable(
    value.behavior_accuracy,
    requireScore,
    "behavior accuracy",
  );

  if (
    assessableCount + unassessableCount !== caseCount
  ) {
    throw new TypeError(
      "Aggregate behavior counts are inconsistent.",
    );
  }

  if (
    (assessableCount === 0) !== (accuracy === null)
  ) {
    throw new TypeError(
      "Behavior accuracy and assessable count are inconsistent.",
    );
  }

  const qualityMetrics = decodeMetricSummaries(
    value.quality_metrics,
  );

  for (const measurement of Object.values(qualityMetrics)) {
    if (
      measurement !== null &&
      measurement.count > caseCount
    ) {
      throw new TypeError(
        "Metric sample count exceeds aggregate case count.",
      );
    }
  }

  return {
    case_count: caseCount,
    assessable_behavior_count: assessableCount,
    unassessable_behavior_count: unassessableCount,
    behavior_accuracy: accuracy,
    quality_metrics: qualityMetrics,
  };
}

function decodeCase(
  payload: unknown,
): AnswerQualityCase {
  const value = requireObject(
    payload,
    "evaluation case",
  );

  return {
    case_id: requireText(
      value.case_id,
      "case identifier",
    ),
    category: requireEnum(
      value.category,
      ANSWER_CATEGORIES,
      "case category",
    ),
    difficulty: requireEnum(
      value.difficulty,
      ANSWER_DIFFICULTIES,
      "case difficulty",
    ),
    expected_behavior: requireEnum(
      value.expected_behavior,
      EXPECTED_BEHAVIORS,
      "expected behavior",
    ),
    actual_status: requireEnum(
      value.actual_status,
      ACTUAL_ANSWER_STATUSES,
      "actual answer status",
    ),
    behavior_correct: requiredNullable(
      value.behavior_correct,
      requireBoolean,
      "behavior correctness",
    ),
    latency_ms: requiredNullable(
      value.latency_ms,
      requireNonNegativeNumber,
      "case latency",
    ),
    lexical_fact_coverage: optionalNullable(
      value.lexical_fact_coverage,
      requireScore,
      "lexical fact coverage",
    ),
    source_precision: optionalNullable(
      value.source_precision,
      requireScore,
      "source precision",
    ),
    source_recall: optionalNullable(
      value.source_recall,
      requireScore,
      "source recall",
    ),
    evidence_coverage: optionalNullable(
      value.evidence_coverage,
      requireScore,
      "evidence coverage",
    ),
    citation_count: requireCount(
      value.citation_count,
      "citation count",
    ),
    expected_sources_found_count: requireCount(
      value.expected_sources_found_count,
      "expected sources found count",
    ),
    unexpected_sources_count: requireCount(
      value.unexpected_sources_count,
      "unexpected sources count",
    ),
    missing_evidence_count: requireCount(
      value.missing_evidence_count,
      "missing evidence count",
    ),
  };
}

function decodeLatency(
  payload: unknown,
): RequestLatencySummary {
  const value = requireObject(
    payload,
    "request latency summary",
  );

  const count = requireCount(
    value.count,
    "latency sample count",
  );

  const mean = requiredNullable(
    value.mean_ms,
    requireNonNegativeNumber,
    "mean latency",
  );

  const median = requiredNullable(
    value.median_ms,
    requireNonNegativeNumber,
    "median latency",
  );

  const min = requiredNullable(
    value.min_ms,
    requireNonNegativeNumber,
    "minimum latency",
  );

  const max = requiredNullable(
    value.max_ms,
    requireNonNegativeNumber,
    "maximum latency",
  );

  if (count === 0) {
    if ([mean, median, min, max].some(
      (measurement) => measurement !== null,
    )) {
      throw new TypeError(
        "Empty latency measurements must be null.",
      );
    }
  } else {
    if (
      mean === null ||
      median === null ||
      min === null ||
      max === null ||
      min > max ||
      mean < min ||
      mean > max ||
      median < min ||
      median > max
    ) {
      throw new TypeError(
        "Latency summary measurements are inconsistent.",
      );
    }
  }

  return {
    count,
    mean_ms: mean,
    median_ms: median,
    min_ms: min,
    max_ms: max,
  };
}

function decodeOperationalMetrics(
  payload: unknown,
): AnswerQualityOperationalMetrics {
  const value = requireObject(
    payload,
    "operational metrics",
  );

  if (
    value.token_usage != null ||
    value.api_cost != null
  ) {
    throw new TypeError(
      "Unsupported token usage or cost measurements.",
    );
  }

  return {
    request_latency: decodeLatency(
      value.request_latency,
    ),
    token_usage: null,
    api_cost: null,
    token_and_cost_note: optionalNullable(
      value.token_and_cost_note,
      requireText,
      "token and cost note",
    ),
  };
}

function decodeRetrievalConfig(
  payload: unknown,
): RetrievalConfigSnapshot | null {
  if (payload == null) {
    return null;
  }

  const value = requireObject(
    payload,
    "retrieval configuration",
  );

  function count(field: string) {
    return optionalNullable(
      value[field],
      requireCount,
      field,
    );
  }

  function positiveCount(field: string) {
    return optionalNullable(
      value[field],
      requirePositiveCount,
      field,
    );
  }

  function number(field: string) {
    return optionalNullable(
      value[field],
      requireNonNegativeNumber,
      field,
    );
  }

  function boolean(field: string) {
    return optionalNullable(
      value[field],
      requireBoolean,
      field,
    );
  }

  return {
    retrieval_limit: positiveCount("retrieval_limit"),
    candidate_limit: positiveCount("candidate_limit"),
    semantic_weight: number("semantic_weight"),
    bm25_weight: number("bm25_weight"),
    rerank: boolean("rerank"),
    expand_context: boolean("expand_context"),
    expansion_before: count("expansion_before"),
    expansion_after: count("expansion_after"),
    max_expanded_context_chars: positiveCount(
      "max_expanded_context_chars",
    ),
    context_selection_enabled: boolean(
      "context_selection_enabled",
    ),
    selection_max_context_chars: positiveCount(
      "selection_max_context_chars",
    ),
    max_context_chars: positiveCount(
      "max_context_chars",
    ),
    max_overlap_chars: count("max_overlap_chars"),
  };
}

function decodeTextRecord(
  payload: unknown,
  field: string,
): Record<string, string> {
  if (payload === undefined) {
    return {};
  }

  const value = requireObject(payload, field);

  return Object.fromEntries(
    Object.entries(value).map(
      ([key, text]) => [
        key,
        requireText(text, field),
      ],
    ),
  );
}

export function decodeAnswerQualityReportDetail(
  payload: unknown,
): AnswerQualityReportDetail {
  const value = requireObject(
    payload,
    "answer quality report",
  );

  const summary = decodeEvaluationReportSummary(
    value.summary,
  );

  if (
    summary.metric_family !==
    "deterministic_answer_quality"
  ) {
    throw new TypeError(
      "Expected an answer quality report.",
    );
  }

  const overall = decodeAggregate(value.overall);

  const cases = requireArray(
    value.cases,
    "evaluation cases",
  ).map(decodeCase);

  const identifiers = new Set(
    cases.map((item) => item.case_id),
  );

  if (
    identifiers.size !== cases.length ||
    cases.length !== summary.sample_count ||
    cases.length !== overall.case_count
  ) {
    throw new TypeError(
      "Evaluation case counts or identifiers are inconsistent.",
    );
  }

  const assessableCount = cases.filter(
    (item) => item.behavior_correct !== null,
  ).length;

  if (
    assessableCount !== overall.assessable_behavior_count
  ) {
    throw new TypeError(
      "Assessable evaluation case counts are inconsistent.",
    );
  }

  const rawCategories = requireObject(
    value.by_category,
    "category aggregates",
  );

  const byCategory: AnswerQualityReportDetail[
    "by_category"
  ] = {};

  for (const [key, rawAggregate] of Object.entries(
    rawCategories,
  )) {
    const category = requireEnum(
      key,
      ANSWER_CATEGORIES,
      "report category",
    );

    const aggregate = decodeAggregate(
      rawAggregate,
    );

    const categoryCases = cases.filter(
      (item) => item.category === category,
    );

    if (
      categoryCases.length === 0 ||
      categoryCases.length !== aggregate.case_count ||
      categoryCases.filter(
        (item) => item.behavior_correct !== null,
      ).length !== aggregate.assessable_behavior_count
    ) {
      throw new TypeError(
        "Category aggregate counts are inconsistent.",
      );
    }

    byCategory[category] = aggregate;
  }

  const observedCategories = new Set(
    cases.map((item) => item.category),
  );

  if (
    Object.keys(byCategory).length !==
      observedCategories.size ||
    [...observedCategories].some(
      (category) => !byCategory[category],
    )
  ) {
    throw new TypeError(
      "Evaluation category coverage is inconsistent.",
    );
  }

  const operationalMetrics = decodeOperationalMetrics(
    value.operational_metrics,
  );

  if (
    operationalMetrics.request_latency.count !==
    cases.filter((item) => item.latency_ms !== null).length
  ) {
    throw new TypeError(
      "Latency measurement counts are inconsistent.",
    );
  }

  return {
    summary,
    method: requireText(
      value.method,
      "evaluation method",
    ),
    chunking_strategy: optionalNullable(
      value.chunking_strategy,
      requireText,
      "chunking strategy",
    ),
    corpus_document_count: requireCount(
      value.corpus_document_count,
      "corpus document count",
    ),
    retrieval_config: decodeRetrievalConfig(
      value.retrieval_config,
    ),
    quality_methodology: requireText(
      value.quality_methodology,
      "quality methodology",
    ),
    metric_definitions: decodeTextRecord(
      value.metric_definitions,
      "metric definitions",
    ),
    unimplemented_quality_dimensions: decodeTextRecord(
      value.unimplemented_quality_dimensions,
      "unimplemented quality dimensions",
    ),
    clarification_handling: requireText(
      value.clarification_handling,
      "clarification handling",
    ),
    operational_measurements: requireText(
      value.operational_measurements,
      "operational measurements",
    ),
    overall,
    by_category: byCategory,
    operational_metrics: operationalMetrics,
    cases,
  };
}
