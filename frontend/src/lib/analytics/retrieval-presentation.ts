import {
  RETRIEVAL_STRATEGIES,
} from "../api/contracts/analytics.ts";

import type {
  ChunkingVariant,
  ChunkRankingMetrics,
  ChunkRankingSeries,
  RetrievalStrategy,
} from "../api/contracts/analytics";

export const RETRIEVAL_STRATEGY_LABELS: Record<
  RetrievalStrategy,
  string
> = {
  semantic: "Semantic",
  semantic_instructed: "Semantic + instruction",
  bm25: "BM25",
  hybrid: "Hybrid",
  hybrid_instructed: "Hybrid + instruction",
  hybrid_reranked: "Hybrid + reranking",
};

export const CHUNKING_VARIANT_LABELS: Record<
  ChunkingVariant,
  string
> = {
  character: "Character-based",
  section_aware: "Section-aware",
};

export const RANKING_METRIC_KEYS = [
  "precision_at_k",
  "recall_at_k",
  "mrr",
  "ndcg_at_k",
] as const satisfies readonly (keyof ChunkRankingMetrics)[];

export type RankingMetric =
  (typeof RANKING_METRIC_KEYS)[number];

export function rankingMetricLabel(
  metric: RankingMetric,
  cutoff: number,
): string {
  switch (metric) {
    case "precision_at_k":
      return `Precision@${cutoff}`;

    case "recall_at_k":
      return `Recall@${cutoff}`;

    case "mrr":
      return "MRR";

    case "ndcg_at_k":
      return `nDCG@${cutoff}`;
  }
}

export function chunkingVariantLabel(
  variant: ChunkingVariant | null,
): string {
  return variant === null
    ? "Not recorded"
    : CHUNKING_VARIANT_LABELS[variant];
}

export function groupRankingSeries(
  series: ChunkRankingSeries[],
) {
  return RETRIEVAL_STRATEGIES.flatMap((strategy) => {
    const measurements = series.filter(
      (item) => item.strategy === strategy,
    );

    if (measurements.length === 0) {
      return [];
    }

    return [{
      strategy,
      label: RETRIEVAL_STRATEGY_LABELS[strategy],
      measurements,
    }];
  });
}

export function getMaximumLatency(
  series: ChunkRankingSeries[],
): number {
  return series.reduce(
    (maximum, item) => Math.max(
      maximum,
      item.latency?.mean_latency_ms ?? 0,
    ),
    0,
  );
}

export function getLatencyFraction(
  value: number | null,
  maximum: number,
): number | null {
  if (value === null) {
    return null;
  }

  return maximum === 0
    ? 0
    : value / maximum;
}
