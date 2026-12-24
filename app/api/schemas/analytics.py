"""Validated public contracts for historical evaluation reports."""

from collections import Counter
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

NonEmptyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]

ReportId = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]*$"),
]

ArtifactFilename = Annotated[
    str,
    StringConstraints(pattern=r"^[a-zA-Z0-9_-]+[.]json$"),
]

Count = Annotated[int, Field(strict=True, ge=0)]

PositiveCount = Annotated[int, Field(strict=True, gt=0)]

Score = Annotated[
    float,
    Field(strict=True, ge=0, le=1, allow_inf_nan=False),
]

NonNegativeNumber = Annotated[
    float,
    Field(strict=True, ge=0, allow_inf_nan=False),
]

AnswerCategory = Literal[
    "direct_factual",
    "multi_part",
    "cross_document",
    "unanswerable",
    "ambiguous",
]

ExpectedBehavior = Literal[
    "answerable",
    "insufficient_evidence",
    "clarification_required",
]

AnswerStatus = Literal["answered", "insufficient_evidence"]


class AnalyticsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvaluationReportSummary(AnalyticsModel):
    report_id: ReportId
    title: NonEmptyText

    kind: Literal["answer_quality", "retrieval"]

    metric_family: Literal[
        "deterministic_answer_quality",
        "chunk_ranking",
        "evidence_retrieval",
    ]

    source_artifact: ArtifactFilename

    dataset_name: NonEmptyText
    dataset_version: NonEmptyText

    generated_at: AwareDatetime | None = None

    sample_count: PositiveCount

    coverage: Literal[
        "full_dataset",
        "focused_subset",
        "unknown",
    ]

    @model_validator(mode="after")
    def validate_metric_family(self) -> Self:
        is_answer_quality = self.kind == "answer_quality"
        is_answer_metric = (
            self.metric_family == "deterministic_answer_quality"
        )

        if is_answer_quality != is_answer_metric:
            raise ValueError("Report kind and metric family disagree.")

        return self


class EvaluationReportList(AnalyticsModel):
    items: list[EvaluationReportSummary]
    default_report_id: ReportId | None = None

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        identifiers = [item.report_id for item in self.items]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Duplicate evaluation report identifiers.")

        if (
            self.default_report_id is not None
            and self.default_report_id not in identifiers
        ):
            raise ValueError("Default report is not in the catalog.")

        return self


class ScoreSummary(AnalyticsModel):
    mean: Score | None
    count: Count

    @model_validator(mode="after")
    def validate_measurement(self) -> Self:
        if (self.count == 0) != (self.mean is None):
            raise ValueError("Score mean and measurement count disagree.")

        return self


class AnswerQualityMetricSummaries(AnalyticsModel):
    lexical_fact_coverage: ScoreSummary | None = None
    source_precision: ScoreSummary | None = None
    source_recall: ScoreSummary | None = None
    evidence_coverage: ScoreSummary | None = None


class AnswerQualityAggregate(AnalyticsModel):
    case_count: Count
    assessable_behavior_count: Count
    unassessable_behavior_count: Count
    behavior_accuracy: Score | None

    quality_metrics: AnswerQualityMetricSummaries

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if (
            self.assessable_behavior_count
            + self.unassessable_behavior_count
            != self.case_count
        ):
            raise ValueError("Behavior assessment counts disagree.")

        if (
            (self.assessable_behavior_count == 0)
            != (self.behavior_accuracy is None)
        ):
            raise ValueError("Behavior accuracy and sample count disagree.")

        for metric in (
            self.quality_metrics.lexical_fact_coverage,
            self.quality_metrics.source_precision,
            self.quality_metrics.source_recall,
            self.quality_metrics.evidence_coverage,
        ):
            if metric is not None and metric.count > self.case_count:
                raise ValueError("Metric count exceeds total case count.")

        return self


class RequestLatencySummary(AnalyticsModel):
    count: Count

    mean_ms: NonNegativeNumber | None
    median_ms: NonNegativeNumber | None
    min_ms: NonNegativeNumber | None
    max_ms: NonNegativeNumber | None

    @model_validator(mode="after")
    def validate_latency(self) -> Self:
        values = (
            self.mean_ms,
            self.median_ms,
            self.min_ms,
            self.max_ms,
        )

        if self.count == 0:
            if any(value is not None for value in values):
                raise ValueError("Latency measurements require samples.")
            return self

        if (
            self.mean_ms is None
            or self.median_ms is None
            or self.min_ms is None
            or self.max_ms is None
        ):
            raise ValueError("Latency measurements are incomplete.")

        if not (
            self.min_ms <= self.mean_ms <= self.max_ms
            and self.min_ms <= self.median_ms <= self.max_ms
        ):
            raise ValueError("Latency measurements are inconsistent.")

        return self


class AnswerQualityOperationalMetrics(AnalyticsModel):
    request_latency: RequestLatencySummary

    # The existing answer-quality reports do not expose these.
    token_usage: None = None
    api_cost: None = None

    token_and_cost_note: NonEmptyText | None = None


class AnswerQualityCase(AnalyticsModel):
    case_id: NonEmptyText
    category: AnswerCategory
    difficulty: Literal["easy", "medium", "hard"]

    expected_behavior: ExpectedBehavior
    actual_status: AnswerStatus
    behavior_correct: StrictBool | None

    latency_ms: NonNegativeNumber | None

    lexical_fact_coverage: Score | None = None
    source_precision: Score | None = None
    source_recall: Score | None = None
    evidence_coverage: Score | None = None

    citation_count: Count
    expected_sources_found_count: Count
    unexpected_sources_count: Count
    missing_evidence_count: Count


class RetrievalConfigSnapshot(AnalyticsModel):
    retrieval_limit: PositiveCount | None = None
    candidate_limit: PositiveCount | None = None

    semantic_weight: NonNegativeNumber | None = None
    bm25_weight: NonNegativeNumber | None = None

    rerank: StrictBool | None = None
    expand_context: StrictBool | None = None

    expansion_before: Count | None = None
    expansion_after: Count | None = None

    max_expanded_context_chars: PositiveCount | None = None

    context_selection_enabled: StrictBool | None = None
    selection_max_context_chars: PositiveCount | None = None

    max_context_chars: PositiveCount | None = None
    max_overlap_chars: Count | None = None


class AnswerQualityReportDetail(AnalyticsModel):
    summary: EvaluationReportSummary

    method: NonEmptyText
    chunking_strategy: NonEmptyText | None = None
    corpus_document_count: Count

    retrieval_config: RetrievalConfigSnapshot | None = None

    quality_methodology: NonEmptyText
    metric_definitions: dict[str, NonEmptyText] = Field(
        default_factory=dict
    )
    unimplemented_quality_dimensions: dict[
        str, NonEmptyText
    ] = Field(default_factory=dict)

    clarification_handling: NonEmptyText
    operational_measurements: NonEmptyText

    overall: AnswerQualityAggregate
    by_category: dict[AnswerCategory, AnswerQualityAggregate]

    operational_metrics: AnswerQualityOperationalMetrics
    cases: list[AnswerQualityCase]

    @model_validator(mode="after")
    def validate_report(self) -> Self:
        if self.summary.kind != "answer_quality":
            raise ValueError("Unexpected report kind.")

        if not (
            self.summary.sample_count
            == self.overall.case_count
            == len(self.cases)
        ):
            raise ValueError("Report case counts disagree.")

        case_ids = [case.case_id for case in self.cases]

        if len(case_ids) != len(set(case_ids)):
            raise ValueError("Duplicate evaluation case identifiers.")

        observed_categories = Counter(
            case.category for case in self.cases
        )

        reported_categories = {
            category: aggregate.case_count
            for category, aggregate in self.by_category.items()
        }

        if observed_categories != reported_categories:
            raise ValueError("Category case counts disagree.")

        assessed_count = sum(
            case.behavior_correct is not None
            for case in self.cases
        )

        if assessed_count != self.overall.assessable_behavior_count:
            raise ValueError("Case assessment counts disagree.")

        latency_count = sum(
            case.latency_ms is not None for case in self.cases
        )

        if latency_count != self.operational_metrics.request_latency.count:
            raise ValueError("Latency sample counts disagree.")

        return self

RetrievalStrategy = Literal[
    "semantic",
    "semantic_instructed",
    "bm25",
    "hybrid",
    "hybrid_instructed",
    "hybrid_reranked",
]

ChunkingVariant = Literal["character", "section_aware"]


class RetrievalExperimentConfig(AnalyticsModel):
    embedding_model: NonEmptyText | None = None
    top_k: PositiveCount | None = None
    retrieval_limit: PositiveCount | None = None
    hybrid_candidate_limit: PositiveCount | None = None

    warmup_runs_per_strategy: Count | None = None
    measured_trials_per_strategy: PositiveCount | None = None
    random_seed: Count | None = None
    randomized_order: StrictBool | None = None

    expansion_before: Count | None = None
    expansion_after: Count | None = None


class RetrievalLatencyMetrics(AnalyticsModel):
    mean_latency_ms: NonNegativeNumber | None = None
    median_latency_ms: NonNegativeNumber | None = None

    overall_trial_mean_latency_ms: (
        NonNegativeNumber | None
    ) = None

    overall_trial_median_latency_ms: (
        NonNegativeNumber | None
    ) = None


class ChunkRankingMetrics(AnalyticsModel):
    precision_at_k: Score
    recall_at_k: Score
    mrr: Score
    ndcg_at_k: Score


class ChunkRankingSeries(AnalyticsModel):
    strategy: RetrievalStrategy
    chunking_variant: ChunkingVariant | None = None

    metrics: ChunkRankingMetrics
    latency: RetrievalLatencyMetrics | None = None


class ChunkRankingReportDetail(AnalyticsModel):
    summary: EvaluationReportSummary

    evaluation_cutoff: PositiveCount

    methodology: NonEmptyText | None = None
    latency_methodology: NonEmptyText | None = None

    configuration: RetrievalExperimentConfig | None = None

    series: list[ChunkRankingSeries] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ranking_report(self) -> Self:
        if (
            self.summary.kind != "retrieval"
            or self.summary.metric_family != "chunk_ranking"
        ):
            raise ValueError("Unexpected chunk-ranking report type.")

        identifiers = [
            (item.chunking_variant, item.strategy)
            for item in self.series
        ]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Duplicate chunk-ranking series.")

        return self


class ScoreAtChunkCutoff(AnalyticsModel):
    cutoff: PositiveCount
    value: Score


class ScoreAtCharacterBudget(AnalyticsModel):
    character_budget: PositiveCount
    value: Score


class EvidenceRetrievalMetrics(AnalyticsModel):
    recall_at_chunk_cutoffs: list[ScoreAtChunkCutoff] = Field(
        default_factory=list
    )

    hit_rate_at_chunk_cutoffs: list[ScoreAtChunkCutoff] = Field(
        default_factory=list
    )

    recall_at_character_budgets: list[
        ScoreAtCharacterBudget
    ] = Field(default_factory=list)

    mean_reciprocal_rank: Score | None = None

    @model_validator(mode="after")
    def validate_evidence_metrics(self) -> Self:
        groups = (
            [item.cutoff for item in self.recall_at_chunk_cutoffs],
            [item.cutoff for item in self.hit_rate_at_chunk_cutoffs],
            [
                item.character_budget
                for item in self.recall_at_character_budgets
            ],
        )

        for identifiers in groups:
            if len(identifiers) != len(set(identifiers)):
                raise ValueError("Duplicate evidence metric cutoff.")

        if not (
            self.recall_at_chunk_cutoffs
            or self.hit_rate_at_chunk_cutoffs
            or self.recall_at_character_budgets
            or self.mean_reciprocal_rank is not None
        ):
            raise ValueError("Evidence metrics contain no measurements.")

        return self


class EvidenceRetrievalSeries(AnalyticsModel):
    strategy: RetrievalStrategy
    chunking_variant: ChunkingVariant

    condition: Literal[
        "retrieved_chunks",
        "baseline",
        "expanded",
        "expanded_context",
        "assembled_context",
    ]

    assembly_budget_characters: PositiveCount | None = None

    metrics: EvidenceRetrievalMetrics
    latency: RetrievalLatencyMetrics | None = None

    @model_validator(mode="after")
    def validate_assembly_budget(self) -> Self:
        is_assembled = self.condition == "assembled_context"

        if is_assembled != (
            self.assembly_budget_characters is not None
        ):
            raise ValueError("Assembly condition and budget disagree.")

        return self


class EvidenceRetrievalReportDetail(AnalyticsModel):
    summary: EvaluationReportSummary

    relevance_unit: NonEmptyText

    methodology: NonEmptyText | None = None
    latency_methodology: NonEmptyText | None = None

    configuration: RetrievalExperimentConfig | None = None

    series: list[EvidenceRetrievalSeries] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_evidence_report(self) -> Self:
        if (
            self.summary.kind != "retrieval"
            or self.summary.metric_family != "evidence_retrieval"
        ):
            raise ValueError("Unexpected evidence retrieval report type.")

        identifiers = [
            (
                item.chunking_variant,
                item.strategy,
                item.condition,
                item.assembly_budget_characters,
            )
            for item in self.series
        ]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Duplicate evidence retrieval series.")

        return self


EvaluationReportDetail = (
    AnswerQualityReportDetail
    | ChunkRankingReportDetail
    | EvidenceRetrievalReportDetail
)
