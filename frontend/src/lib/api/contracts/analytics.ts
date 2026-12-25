/**
 * Normalized public contracts for historical evaluation reports.
 */

export const METRIC_FAMILIES = [
  "deterministic_answer_quality",
  "chunk_ranking",
  "evidence_retrieval",
] as const;

export type MetricFamily = (typeof METRIC_FAMILIES)[number];

export const REPORT_COVERAGE_VALUES = [
  "full_dataset",
  "focused_subset",
  "unknown",
] as const;

export type ReportCoverage =
  (typeof REPORT_COVERAGE_VALUES)[number];

export type ReportKind = "answer_quality" | "retrieval";

interface EvaluationReportSummaryBase {
  report_id: string;
  title: string;
  source_artifact: string;
  dataset_name: string;
  dataset_version: string;
  generated_at: string | null;
  sample_count: number;
  coverage: ReportCoverage;
}

export interface AnswerQualityReportSummary
  extends EvaluationReportSummaryBase {
  kind: "answer_quality";
  metric_family: "deterministic_answer_quality";
}

export interface ChunkRankingReportSummary
  extends EvaluationReportSummaryBase {
  kind: "retrieval";
  metric_family: "chunk_ranking";
}

export interface EvidenceRetrievalReportSummary
  extends EvaluationReportSummaryBase {
  kind: "retrieval";
  metric_family: "evidence_retrieval";
}

export type EvaluationReportSummary =
  | AnswerQualityReportSummary
  | ChunkRankingReportSummary
  | EvidenceRetrievalReportSummary;

export interface EvaluationReportList {
  items: EvaluationReportSummary[];
  default_report_id: string | null;
}

export interface ScoreSummary {
  mean: number | null;
  count: number;
}

export const ANSWER_QUALITY_METRICS = [
  "lexical_fact_coverage",
  "source_precision",
  "source_recall",
  "evidence_coverage",
] as const;

export type AnswerQualityMetric =
  (typeof ANSWER_QUALITY_METRICS)[number];

export type AnswerQualityMetricSummaries = Record<
  AnswerQualityMetric,
  ScoreSummary | null
>;

export interface AnswerQualityAggregate {
  case_count: number;
  assessable_behavior_count: number;
  unassessable_behavior_count: number;
  behavior_accuracy: number | null;
  quality_metrics: AnswerQualityMetricSummaries;
}

export const ANSWER_CATEGORIES = [
  "direct_factual",
  "multi_part",
  "cross_document",
  "unanswerable",
  "ambiguous",
] as const;

export type AnswerCategory =
  (typeof ANSWER_CATEGORIES)[number];

export const ANSWER_DIFFICULTIES = [
  "easy",
  "medium",
  "hard",
] as const;

export type AnswerDifficulty =
  (typeof ANSWER_DIFFICULTIES)[number];

export const EXPECTED_BEHAVIORS = [
  "answerable",
  "insufficient_evidence",
  "clarification_required",
] as const;

export type ExpectedBehavior =
  (typeof EXPECTED_BEHAVIORS)[number];

export const ACTUAL_ANSWER_STATUSES = [
  "answered",
  "insufficient_evidence",
] as const;

export type ActualAnswerStatus =
  (typeof ACTUAL_ANSWER_STATUSES)[number];

export interface AnswerQualityCase {
  case_id: string;
  category: AnswerCategory;
  difficulty: AnswerDifficulty;
  expected_behavior: ExpectedBehavior;
  actual_status: ActualAnswerStatus;
  behavior_correct: boolean | null;
  latency_ms: number | null;
  lexical_fact_coverage: number | null;
  source_precision: number | null;
  source_recall: number | null;
  evidence_coverage: number | null;
  citation_count: number;
  expected_sources_found_count: number;
  unexpected_sources_count: number;
  missing_evidence_count: number;
}

export interface RequestLatencySummary {
  count: number;
  mean_ms: number | null;
  median_ms: number | null;
  min_ms: number | null;
  max_ms: number | null;
}

export interface AnswerQualityOperationalMetrics {
  request_latency: RequestLatencySummary;
  token_usage: null;
  api_cost: null;
  token_and_cost_note: string | null;
}

export interface RetrievalConfigSnapshot {
  retrieval_limit: number | null;
  candidate_limit: number | null;
  semantic_weight: number | null;
  bm25_weight: number | null;
  rerank: boolean | null;
  expand_context: boolean | null;
  expansion_before: number | null;
  expansion_after: number | null;
  max_expanded_context_chars: number | null;
  context_selection_enabled: boolean | null;
  selection_max_context_chars: number | null;
  max_context_chars: number | null;
  max_overlap_chars: number | null;
}

export interface AnswerQualityReportDetail {
  summary: AnswerQualityReportSummary;
  method: string;
  chunking_strategy: string | null;
  corpus_document_count: number;
  retrieval_config: RetrievalConfigSnapshot | null;
  quality_methodology: string;
  metric_definitions: Record<string, string>;
  unimplemented_quality_dimensions: Record<string, string>;
  clarification_handling: string;
  operational_measurements: string;
  overall: AnswerQualityAggregate;
  by_category: Partial<
    Record<AnswerCategory, AnswerQualityAggregate>
  >;
  operational_metrics: AnswerQualityOperationalMetrics;
  cases: AnswerQualityCase[];
}

export const RETRIEVAL_STRATEGIES = [
  "semantic",
  "semantic_instructed",
  "bm25",
  "hybrid",
  "hybrid_instructed",
  "hybrid_reranked",
] as const;

export type RetrievalStrategy =
  (typeof RETRIEVAL_STRATEGIES)[number];

export const CHUNKING_VARIANTS = [
  "character",
  "section_aware",
] as const;

export type ChunkingVariant =
  (typeof CHUNKING_VARIANTS)[number];

export interface RetrievalExperimentConfig {
  embedding_model: string | null;
  top_k: number | null;
  retrieval_limit: number | null;
  hybrid_candidate_limit: number | null;
  warmup_runs_per_strategy: number | null;
  measured_trials_per_strategy: number | null;
  random_seed: number | null;
  randomized_order: boolean | null;
  expansion_before: number | null;
  expansion_after: number | null;
}

export interface RetrievalLatencyMetrics {
  mean_latency_ms: number | null;
  median_latency_ms: number | null;
  overall_trial_mean_latency_ms: number | null;
  overall_trial_median_latency_ms: number | null;
}

export interface ChunkRankingMetrics {
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  ndcg_at_k: number;
}

export interface ChunkRankingSeries {
  strategy: RetrievalStrategy;
  chunking_variant: ChunkingVariant | null;
  metrics: ChunkRankingMetrics;
  latency: RetrievalLatencyMetrics | null;
}

export interface ChunkRankingReportDetail {
  summary: ChunkRankingReportSummary;
  evaluation_cutoff: number;
  methodology: string | null;
  latency_methodology: string | null;
  configuration: RetrievalExperimentConfig | null;
  series: ChunkRankingSeries[];
}

export interface ScoreAtChunkCutoff {
  cutoff: number;
  value: number;
}

export interface ScoreAtCharacterBudget {
  character_budget: number;
  value: number;
}

export interface EvidenceRetrievalMetrics {
  recall_at_chunk_cutoffs: ScoreAtChunkCutoff[];
  hit_rate_at_chunk_cutoffs: ScoreAtChunkCutoff[];
  recall_at_character_budgets: ScoreAtCharacterBudget[];
  mean_reciprocal_rank: number | null;
}

export const EVIDENCE_RETRIEVAL_CONDITIONS = [
  "retrieved_chunks",
  "baseline",
  "expanded",
  "expanded_context",
  "assembled_context",
] as const;

export type EvidenceRetrievalCondition =
  (typeof EVIDENCE_RETRIEVAL_CONDITIONS)[number];

export interface EvidenceRetrievalSeries {
  strategy: RetrievalStrategy;
  chunking_variant: ChunkingVariant;
  condition: EvidenceRetrievalCondition;
  assembly_budget_characters: number | null;
  metrics: EvidenceRetrievalMetrics;
  latency: RetrievalLatencyMetrics | null;
}

export interface EvidenceRetrievalReportDetail {
  summary: EvidenceRetrievalReportSummary;
  relevance_unit: string;
  methodology: string | null;
  latency_methodology: string | null;
  configuration: RetrievalExperimentConfig | null;
  series: EvidenceRetrievalSeries[];
}

export type EvaluationReportDetail =
  | AnswerQualityReportDetail
  | ChunkRankingReportDetail
  | EvidenceRetrievalReportDetail;

export function isAnswerQualityReport(
  report: EvaluationReportDetail,
): report is AnswerQualityReportDetail {
  return (
    report.summary.metric_family ===
    "deterministic_answer_quality"
  );
}

export function isChunkRankingReport(
  report: EvaluationReportDetail,
): report is ChunkRankingReportDetail {
  return report.summary.metric_family === "chunk_ranking";
}

export function isEvidenceRetrievalReport(
  report: EvaluationReportDetail,
): report is EvidenceRetrievalReportDetail {
  return report.summary.metric_family === "evidence_retrieval";
}
