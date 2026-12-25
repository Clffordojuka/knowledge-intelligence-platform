import type {
  EvidenceRetrievalSeries,
} from "../api/contracts/analytics";

import {
  RETRIEVAL_STRATEGY_LABELS,
} from "./retrieval-presentation.ts";

export type EvidenceMetricKind =
  | "chunk_recall"
  | "chunk_hit_rate"
  | "character_recall"
  | "mrr";

export type EvidenceMetricOption = {
  id: string;
  kind: EvidenceMetricKind;
  label: string;
  threshold: number | null;
};

export function listEvidenceMetricOptions(
  series: readonly EvidenceRetrievalSeries[],
): EvidenceMetricOption[] {
  const chunkRecall = new Set<number>();
  const chunkHitRate = new Set<number>();
  const characterRecall = new Set<number>();

  let hasMrr = false;

  for (const item of series) {
    for (const score of item.metrics.recall_at_chunk_cutoffs) {
      chunkRecall.add(score.cutoff);
    }

    for (const score of item.metrics.hit_rate_at_chunk_cutoffs) {
      chunkHitRate.add(score.cutoff);
    }

    for (const score of item.metrics.recall_at_character_budgets) {
      characterRecall.add(score.character_budget);
    }

    if (item.metrics.mean_reciprocal_rank !== null) {
      hasMrr = true;
    }
  }

  const sorted = (values: Set<number>) =>
    [...values].sort((a, b) => a - b);

  const options: EvidenceMetricOption[] = [
    ...sorted(chunkRecall).map((threshold) => ({
      id: `recall-chunks-${threshold}`,
      kind: "chunk_recall" as const,
      label: `Evidence recall @ ${threshold} chunks`,
      threshold,
    })),
    ...sorted(characterRecall).map((threshold) => ({
      id: `recall-characters-${threshold}`,
      kind: "character_recall" as const,
      label: `Evidence recall @ ${threshold.toLocaleString("en-US")} characters`,
      threshold,
    })),
    ...sorted(chunkHitRate).map((threshold) => ({
      id: `hit-chunks-${threshold}`,
      kind: "chunk_hit_rate" as const,
      label: `Evidence hit rate @ ${threshold} chunks`,
      threshold,
    })),
  ];

  if (hasMrr) {
    options.push({
      id: "evidence-mrr",
      kind: "mrr",
      label: "Evidence MRR",
      threshold: null,
    });
  }

  return options;
}

export function resolveEvidenceMetric(
  options: readonly EvidenceMetricOption[],
  requestedId: string | null,
): EvidenceMetricOption | null {
  return (
    options.find((option) => option.id === requestedId) ??
    options[0] ??
    null
  );
}

export function readEvidenceMetric(
  item: EvidenceRetrievalSeries,
  option: EvidenceMetricOption,
): number | null {
  switch (option.kind) {
    case "chunk_recall":
      return item.metrics.recall_at_chunk_cutoffs.find(
        (score) => score.cutoff === option.threshold,
      )?.value ?? null;

    case "chunk_hit_rate":
      return item.metrics.hit_rate_at_chunk_cutoffs.find(
        (score) => score.cutoff === option.threshold,
      )?.value ?? null;

    case "character_recall":
      return item.metrics.recall_at_character_budgets.find(
        (score) => score.character_budget === option.threshold,
      )?.value ?? null;

    case "mrr":
      return item.metrics.mean_reciprocal_rank;
  }
}

export function conditionLabel(
  condition: EvidenceRetrievalSeries["condition"],
  budget: number | null,
): string {
  switch (condition) {
    case "retrieved_chunks":
      return "Retrieved chunks";
    case "baseline":
      return "Baseline";
    case "expanded":
      return "Expanded retrieval";
    case "expanded_context":
      return "Expanded context";
    case "assembled_context":
      return budget === null
        ? "Assembled context"
        : `Assembled context (${budget.toLocaleString("en-US")} characters)`;
  }
}

export type EvidenceConditionGroup = {
  id: string;
  label: string;
  series: EvidenceRetrievalSeries[];
};

export function groupEvidenceConditions(
  series: readonly EvidenceRetrievalSeries[],
): EvidenceConditionGroup[] {
  const groups = new Map<string, EvidenceConditionGroup>();

  for (const item of series) {
    const id = JSON.stringify([
      item.condition,
      item.assembly_budget_characters,
    ]);

    let group = groups.get(id);

    if (!group) {
      group = {
        id,
        label: conditionLabel(
          item.condition,
          item.assembly_budget_characters,
        ),
        series: [],
      };

      groups.set(id, group);
    }

    group.series.push(item);
  }

  return [...groups.values()];
}

export function groupEvidenceSeries(
  series: readonly EvidenceRetrievalSeries[],
) {
  const strategies = Object.keys(
    RETRIEVAL_STRATEGY_LABELS,
  ) as EvidenceRetrievalSeries["strategy"][];

  return strategies.map((strategy) => ({
    strategy,
    label: RETRIEVAL_STRATEGY_LABELS[strategy],
    measurements: series.filter(
      (item) => item.strategy === strategy,
    ).sort(
      (a, b) =>
        Number(a.chunking_variant === "section_aware") -
        Number(b.chunking_variant === "section_aware"),
    ),
  })).filter((group) => group.measurements.length > 0);
}

export function getEvidenceMaximumLatency(
  series: readonly EvidenceRetrievalSeries[],
): number {
  return series.reduce(
    (maximum, item) => Math.max(
      maximum,
      item.latency?.mean_latency_ms ?? 0,
    ),
    0,
  );
}
