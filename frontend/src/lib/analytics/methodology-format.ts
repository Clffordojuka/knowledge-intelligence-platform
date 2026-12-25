import type {
  AnswerQualityReportDetail,
  ChunkRankingReportDetail,
} from "../api/contracts/analytics";

type ConfigurationValue =
  | string
  | number
  | boolean
  | null
  | undefined;

export type ConfigurationRow = {
  label: string;
  value: string;
};

export function formatConfigurationValue(
  value: ConfigurationValue,
): string | null {
  if (value === null || value === undefined) {
    return null;
  }

  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }

  if (typeof value === "number") {
    return value.toLocaleString("en-US", {
      maximumFractionDigits: 20,
    });
  }

  return value;
}

function configurationRows(
  entries: readonly (readonly [string, ConfigurationValue])[],
): ConfigurationRow[] {
  return entries.flatMap(([label, value]) => {
    const formatted = formatConfigurationValue(value);

    return formatted === null
      ? []
      : [{ label, value: formatted }];
  });
}

export function answerQualityConfigurationRows(
  config: AnswerQualityReportDetail["retrieval_config"],
): ConfigurationRow[] {
  if (!config) {
    return [];
  }

  return configurationRows([
    ["Retrieval limit", config.retrieval_limit],
    ["Candidate limit", config.candidate_limit],
    ["Semantic weight", config.semantic_weight],
    ["BM25 weight", config.bm25_weight],
    ["Reranking enabled", config.rerank],
    ["Context expansion enabled", config.expand_context],
    ["Preceding chunks", config.expansion_before],
    ["Following chunks", config.expansion_after],
    ["Maximum expanded context (characters)", config.max_expanded_context_chars],
    ["Context selection enabled", config.context_selection_enabled],
    ["Selection context budget (characters)", config.selection_max_context_chars],
    ["Maximum context (characters)", config.max_context_chars],
    ["Maximum overlap (characters)", config.max_overlap_chars],
  ]);
}

export function retrievalConfigurationRows(
  config: ChunkRankingReportDetail["configuration"],
): ConfigurationRow[] {
  if (!config) {
    return [];
  }

  return configurationRows([
    ["Embedding model", config.embedding_model],
    ["Top K", config.top_k],
    ["Retrieval limit", config.retrieval_limit],
    ["Hybrid candidate limit", config.hybrid_candidate_limit],
    ["Warm-up runs per strategy", config.warmup_runs_per_strategy],
    ["Measured trials per strategy", config.measured_trials_per_strategy],
    ["Random seed", config.random_seed],
    ["Randomized execution order", config.randomized_order],
    ["Preceding chunks", config.expansion_before],
    ["Following chunks", config.expansion_after],
  ]);
}

const DEFINITION_LABELS: Record<string, string> = {
  behavior_accuracy: "Behavior accuracy",
  lexical_fact_coverage: "Lexical fact coverage",
  source_precision: "Source precision",
  source_recall: "Source recall",
  evidence_coverage: "Evidence coverage",
  source_document_evidence_span: "Source-document evidence spans",
  character: "Character-based",
  section_aware: "Section-aware",
  mrr: "MRR",
  ndcg_at_k: "nDCG@K",
};

export function formatDefinitionLabel(key: string): string {
  if (Object.hasOwn(DEFINITION_LABELS, key)) {
    return DEFINITION_LABELS[key];
  }

  const label = key.replaceAll("_", " ");

  return label.charAt(0).toUpperCase() + label.slice(1);
}

export function definitionRows(
  definitions: Record<string, string>,
): ConfigurationRow[] {
  return Object.entries(definitions).map(([key, value]) => ({
    label: formatDefinitionLabel(key),
    value,
  }));
}
