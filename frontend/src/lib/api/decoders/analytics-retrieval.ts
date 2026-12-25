import {
  CHUNKING_VARIANTS,
  EVIDENCE_RETRIEVAL_CONDITIONS,
  RETRIEVAL_STRATEGIES,
} from "../contracts/analytics.ts";

import type {
  ChunkRankingReportDetail,
  ChunkRankingSeries,
  EvidenceRetrievalMetrics,
  EvidenceRetrievalReportDetail,
  EvidenceRetrievalSeries,
  RetrievalExperimentConfig,
  RetrievalLatencyMetrics,
  ScoreAtCharacterBudget,
  ScoreAtChunkCutoff,
} from "../contracts/analytics";

import {
  decodeEvaluationReportSummary,
  optionalNullable,
  requireArray,
  requireBoolean,
  requireCount,
  requireEnum,
  requireInteger,
  requireNonNegativeNumber,
  requireObject,
  requirePositiveCount,
  requireScore,
  requireText,
} from "./analytics-common.ts";

function decodeConfiguration(
  payload: unknown,
): RetrievalExperimentConfig | null {
  if (payload == null) {
    return null;
  }

  const value = requireObject(
    payload,
    "retrieval experiment configuration",
  );

  function positiveCount(field: string) {
    return optionalNullable(
      value[field],
      requirePositiveCount,
      field,
    );
  }

  function count(field: string) {
    return optionalNullable(
      value[field],
      requireCount,
      field,
    );
  }

  return {
    embedding_model: optionalNullable(
      value.embedding_model,
      requireText,
      "embedding model",
    ),
    top_k: positiveCount("top_k"),
    retrieval_limit: positiveCount("retrieval_limit"),
    hybrid_candidate_limit: positiveCount(
      "hybrid_candidate_limit",
    ),
    warmup_runs_per_strategy: count(
      "warmup_runs_per_strategy",
    ),
    measured_trials_per_strategy: positiveCount(
      "measured_trials_per_strategy",
    ),
    random_seed: optionalNullable(
      value.random_seed,
      requireInteger,
      "random seed",
    ),
    randomized_order: optionalNullable(
      value.randomized_order,
      requireBoolean,
      "randomized order",
    ),
    expansion_before: count("expansion_before"),
    expansion_after: count("expansion_after"),
  };
}

function decodeLatency(
  payload: unknown,
): RetrievalLatencyMetrics | null {
  if (payload == null) {
    return null;
  }

  const value = requireObject(
    payload,
    "retrieval latency",
  );

  function latency(field: string) {
    return optionalNullable(
      value[field],
      requireNonNegativeNumber,
      field,
    );
  }

  return {
    mean_latency_ms: latency("mean_latency_ms"),
    median_latency_ms: latency("median_latency_ms"),
    overall_trial_mean_latency_ms: latency(
      "overall_trial_mean_latency_ms",
    ),
    overall_trial_median_latency_ms: latency(
      "overall_trial_median_latency_ms",
    ),
  };
}

function ensureUnique(
  keys: string[],
  field: string,
): void {
  if (new Set(keys).size !== keys.length) {
    throw new TypeError(`Duplicate ${field}.`);
  }
}

function decodeChunkRankingSeries(
  payload: unknown,
): ChunkRankingSeries {
  const value = requireObject(
    payload,
    "chunk ranking series",
  );

  const metrics = requireObject(
    value.metrics,
    "chunk ranking metrics",
  );

  return {
    strategy: requireEnum(
      value.strategy,
      RETRIEVAL_STRATEGIES,
      "retrieval strategy",
    ),
    chunking_variant: optionalNullable(
      value.chunking_variant,
      (variant, field) => requireEnum(
        variant,
        CHUNKING_VARIANTS,
        field,
      ),
      "chunking variant",
    ),
    metrics: {
      precision_at_k: requireScore(
        metrics.precision_at_k,
        "precision at cutoff",
      ),
      recall_at_k: requireScore(
        metrics.recall_at_k,
        "recall at cutoff",
      ),
      mrr: requireScore(metrics.mrr, "MRR"),
      ndcg_at_k: requireScore(
        metrics.ndcg_at_k,
        "nDCG at cutoff",
      ),
    },
    latency: decodeLatency(value.latency),
  };
}

export function decodeChunkRankingReportDetail(
  payload: unknown,
): ChunkRankingReportDetail {
  const value = requireObject(
    payload,
    "chunk ranking report",
  );

  const summary = decodeEvaluationReportSummary(
    value.summary,
  );

  if (summary.metric_family !== "chunk_ranking") {
    throw new TypeError("Expected a chunk ranking report.");
  }

  const series = requireArray(
    value.series,
    "chunk ranking series",
  ).map(decodeChunkRankingSeries);

  if (series.length === 0) {
    throw new TypeError(
      "Chunk ranking report must contain measurements.",
    );
  }

  ensureUnique(
    series.map((item) => JSON.stringify([
      item.chunking_variant,
      item.strategy,
    ])),
    "chunk ranking series",
  );

  const cutoff = requirePositiveCount(
    value.evaluation_cutoff,
    "evaluation cutoff",
  );

  const configuration = decodeConfiguration(
    value.configuration,
  );

  if (
    configuration?.top_k != null &&
    configuration.top_k !== cutoff
  ) {
    throw new TypeError(
      "Ranking evaluation cutoffs are inconsistent.",
    );
  }

  return {
    summary,
    evaluation_cutoff: cutoff,
    methodology: optionalNullable(
      value.methodology,
      requireText,
      "ranking methodology",
    ),
    latency_methodology: optionalNullable(
      value.latency_methodology,
      requireText,
      "latency methodology",
    ),
    configuration,
    series,
  };
}

function decodeCutoffScores(
  payload: unknown,
  field: string,
): ScoreAtChunkCutoff[] {
  const values = payload === undefined
    ? []
    : requireArray(payload, field);

  const scores = values.map((item) => {
    const value = requireObject(item, field);

    return {
      cutoff: requirePositiveCount(
        value.cutoff,
        "chunk cutoff",
      ),
      value: requireScore(
        value.value,
        "evidence score",
      ),
    };
  });

  ensureUnique(
    scores.map((item) => String(item.cutoff)),
    field,
  );

  return scores.sort(
    (left, right) => left.cutoff - right.cutoff,
  );
}

function decodeCharacterBudgetScores(
  payload: unknown,
): ScoreAtCharacterBudget[] {
  const values = payload === undefined
    ? []
    : requireArray(payload, "character budget scores");

  const scores = values.map((item) => {
    const value = requireObject(
      item,
      "character budget score",
    );

    return {
      character_budget: requirePositiveCount(
        value.character_budget,
        "character budget",
      ),
      value: requireScore(
        value.value,
        "evidence recall",
      ),
    };
  });

  ensureUnique(
    scores.map(
      (item) => String(item.character_budget),
    ),
    "character budgets",
  );

  return scores.sort(
    (left, right) =>
      left.character_budget - right.character_budget,
  );
}

function decodeEvidenceMetrics(
  payload: unknown,
): EvidenceRetrievalMetrics {
  const value = requireObject(
    payload,
    "evidence retrieval metrics",
  );

  const metrics = {
    recall_at_chunk_cutoffs: decodeCutoffScores(
      value.recall_at_chunk_cutoffs,
      "evidence recall cutoffs",
    ),
    hit_rate_at_chunk_cutoffs: decodeCutoffScores(
      value.hit_rate_at_chunk_cutoffs,
      "evidence hit rate cutoffs",
    ),
    recall_at_character_budgets: (
      decodeCharacterBudgetScores(
        value.recall_at_character_budgets,
      )
    ),
    mean_reciprocal_rank: optionalNullable(
      value.mean_reciprocal_rank,
      requireScore,
      "evidence MRR",
    ),
  };

  if (
    metrics.recall_at_chunk_cutoffs.length === 0 &&
    metrics.hit_rate_at_chunk_cutoffs.length === 0 &&
    metrics.recall_at_character_budgets.length === 0 &&
    metrics.mean_reciprocal_rank === null
  ) {
    throw new TypeError(
      "Evidence retrieval metrics cannot be empty.",
    );
  }

  return metrics;
}

function decodeEvidenceSeries(
  payload: unknown,
): EvidenceRetrievalSeries {
  const value = requireObject(
    payload,
    "evidence retrieval series",
  );

  const condition = requireEnum(
    value.condition,
    EVIDENCE_RETRIEVAL_CONDITIONS,
    "evidence retrieval condition",
  );

  const budget = optionalNullable(
    value.assembly_budget_characters,
    requirePositiveCount,
    "assembly character budget",
  );

  if (
    (condition === "assembled_context") !==
    (budget !== null)
  ) {
    throw new TypeError(
      "Evidence context condition and budget are inconsistent.",
    );
  }

  return {
    strategy: requireEnum(
      value.strategy,
      RETRIEVAL_STRATEGIES,
      "retrieval strategy",
    ),
    chunking_variant: requireEnum(
      value.chunking_variant,
      CHUNKING_VARIANTS,
      "chunking variant",
    ),
    condition,
    assembly_budget_characters: budget,
    metrics: decodeEvidenceMetrics(
      value.metrics,
    ),
    latency: decodeLatency(
      value.latency,
    ),
  };
}

export function decodeEvidenceRetrievalReportDetail(
  payload: unknown,
): EvidenceRetrievalReportDetail {
  const value = requireObject(
    payload,
    "evidence retrieval report",
  );

  const summary = decodeEvaluationReportSummary(
    value.summary,
  );

  if (summary.metric_family !== "evidence_retrieval") {
    throw new TypeError(
      "Expected an evidence retrieval report.",
    );
  }

  const series = requireArray(
    value.series,
    "evidence retrieval series",
  ).map(decodeEvidenceSeries);

  if (series.length === 0) {
    throw new TypeError(
      "Evidence report must contain measurements.",
    );
  }

  ensureUnique(
    series.map((item) => JSON.stringify([
      item.chunking_variant,
      item.strategy,
      item.condition,
      item.assembly_budget_characters,
    ])),
    "evidence retrieval series",
  );

  return {
    summary,
    relevance_unit: requireText(
      value.relevance_unit,
      "evidence relevance unit",
    ),
    methodology: optionalNullable(
      value.methodology,
      requireText,
      "evidence retrieval methodology",
    ),
    latency_methodology: optionalNullable(
      value.latency_methodology,
      requireText,
      "latency methodology",
    ),
    configuration: decodeConfiguration(
      value.configuration,
    ),
    series,
  };
}
