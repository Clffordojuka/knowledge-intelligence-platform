import re
import unicodedata
from dataclasses import asdict, dataclass

from app.evaluation.answer_quality_dataset import AnswerQualityCase
from app.generation.schemas import QuestionAnswerResponse

Score = float | None
BehaviorScore = bool | None


@dataclass(frozen=True, slots=True)
class AnswerQualityMetrics:
    """Deterministic answer-quality measurements for one benchmark case."""

    case_id: str
    expected_behavior: str
    actual_status: str
    behavior_correct: BehaviorScore
    required_fact_coverage: Score
    source_precision: Score
    source_recall: Score
    evidence_coverage: Score
    expected_sources_found: tuple[str, ...]
    unexpected_sources: tuple[str, ...]
    missing_evidence: tuple[str, ...]

    @property
    def lexical_fact_coverage(self) -> Score:
        """
        Explicit name for the legacy required-fact coverage metric.

        This metric uses normalized phrase matching, not semantic evaluation.
        """

        return self.required_fact_coverage

    def to_dict(self) -> dict:
        """
        Return a JSON-serializable representation.

        The legacy required_fact_coverage key is retained for compatibility.
        lexical_fact_coverage is added as its clearer equivalent.
        """

        result = asdict(self)
        result["lexical_fact_coverage"] = self.lexical_fact_coverage
        return result


def normalize_text(value: str) -> str:
    """
    Normalize text for deterministic phrase matching.

    This performs Unicode normalization, case folding, percentage
    normalization, punctuation removal, and whitespace normalization.

    It does not perform semantic matching, stemming, or paraphrase detection.
    """

    if not isinstance(value, str):
        raise ValueError("Text to normalize must be a string.")

    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = normalized.replace("%", " percent ")
    normalized = normalized.replace("per cent", "percent")

    tokens = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)

    return " ".join(tokens)


def contains_normalized_phrase(text: str, phrase: str) -> bool:
    """Return whether a normalized phrase occurs as a contiguous token sequence."""

    normalized_text = normalize_text(text)
    normalized_phrase = normalize_text(phrase)

    if not normalized_text or not normalized_phrase:
        return False

    return f" {normalized_phrase} " in f" {normalized_text} "


def _enum_value(value: object) -> str:
    """Return an enum's value or its string representation."""

    return str(getattr(value, "value", value))


def _calculate_coverage(matched: int, total: int) -> float:
    """Calculate a bounded coverage score."""

    if total <= 0:
        raise ValueError("Coverage requires at least one expected item.")

    return matched / total


def _evaluate_required_facts(
    answer: str,
    required_facts: tuple[str, ...],
) -> float:
    """
    Measure required facts found through normalized phrase matching.

    A fact is counted only when its normalized wording occurs as a
    contiguous phrase in the generated answer.
    """

    if not required_facts:
        raise ValueError("Answerable cases must define required facts.")

    matched = sum(
        contains_normalized_phrase(answer, fact)
        for fact in required_facts
    )

    return _calculate_coverage(matched, len(required_facts))


def _evaluate_sources(
    expected_sources: tuple[str, ...],
    cited_sources: tuple[str, ...],
) -> tuple[float, float, tuple[str, ...], tuple[str, ...]]:
    """
    Measure expected-source precision and recall using unique filenames.

    A cited filename outside the expected-source set is classified as an
    additional source. This classification does not establish that the
    additional source is irrelevant or that its citation is incorrect.
    """

    expected = set(expected_sources)
    cited = set(cited_sources)

    if not expected:
        raise ValueError("Answerable cases must define expected sources.")

    correctly_cited = expected & cited
    additional_sources = cited - expected

    precision = (
        len(correctly_cited) / len(cited)
        if cited
        else 0.0
    )
    recall = len(correctly_cited) / len(expected)

    return (
        precision,
        recall,
        tuple(sorted(correctly_cited)),
        tuple(sorted(additional_sources)),
    )


def _evaluate_evidence(
    expected_evidence,
    citations,
) -> tuple[float, tuple[str, ...]]:
    """
    Measure expected evidence phrases found in citations from the right file.

    A phrase counts as covered only when it appears in the evidence text of
    at least one citation whose filename matches the expected source.
    """

    if not expected_evidence:
        raise ValueError("Answerable cases must define expected evidence.")

    missing = []

    for item in expected_evidence:
        matched = any(
            citation.filename == item.filename
            and contains_normalized_phrase(citation.evidence, item.phrase)
            for citation in citations
        )

        if not matched:
            missing.append(f"{item.filename}: {item.phrase}")

    coverage = _calculate_coverage(
        len(expected_evidence) - len(missing),
        len(expected_evidence),
    )

    return coverage, tuple(missing)


def evaluate_answer_case(
    case: AnswerQualityCase,
    response: QuestionAnswerResponse,
) -> AnswerQualityMetrics:
    """
    Evaluate one public RAG response against one answer-quality case.

    Clarification-required cases are intentionally marked as not assessable
    because QuestionAnswerResponse currently has no clarification status.

    For answerable cases, behavior correctness measures whether the service
    returned an answer rather than abstaining. Content and citation metrics
    are evaluated separately.
    """

    if not isinstance(case, AnswerQualityCase):
        raise ValueError("case must be an AnswerQualityCase instance.")

    if not isinstance(response, QuestionAnswerResponse):
        raise ValueError(
            "response must be a QuestionAnswerResponse instance."
        )

    expected_behavior = _enum_value(case.expected_behavior)
    actual_status = response.status

    if expected_behavior == "clarification_required":
        return AnswerQualityMetrics(
            case_id=case.id,
            expected_behavior=expected_behavior,
            actual_status=actual_status,
            behavior_correct=None,
            required_fact_coverage=None,
            source_precision=None,
            source_recall=None,
            evidence_coverage=None,
            expected_sources_found=(),
            unexpected_sources=(),
            missing_evidence=(),
        )

    if expected_behavior == "insufficient_evidence":
        return AnswerQualityMetrics(
            case_id=case.id,
            expected_behavior=expected_behavior,
            actual_status=actual_status,
            behavior_correct=actual_status == "insufficient_evidence",
            required_fact_coverage=None,
            source_precision=None,
            source_recall=None,
            evidence_coverage=None,
            expected_sources_found=(),
            unexpected_sources=(),
            missing_evidence=(),
        )

    if expected_behavior != "answerable":
        raise ValueError(
            f"Unsupported expected behavior: {expected_behavior}"
        )

    if actual_status != "answered":
        return AnswerQualityMetrics(
            case_id=case.id,
            expected_behavior=expected_behavior,
            actual_status=actual_status,
            behavior_correct=False,
            required_fact_coverage=0.0,
            source_precision=0.0,
            source_recall=0.0,
            evidence_coverage=0.0,
            expected_sources_found=(),
            unexpected_sources=(),
            missing_evidence=tuple(
                f"{item.filename}: {item.phrase}"
                for item in case.evidence
            ),
        )

    cited_sources = tuple(
        citation.filename for citation in response.citations
    )

    fact_coverage = _evaluate_required_facts(
        response.answer,
        case.required_facts,
    )

    (
        source_precision,
        source_recall,
        expected_sources_found,
        unexpected_sources,
    ) = _evaluate_sources(
        case.expected_sources,
        cited_sources,
    )

    evidence_coverage, missing_evidence = _evaluate_evidence(
        case.evidence,
        response.citations,
    )

    return AnswerQualityMetrics(
        case_id=case.id,
        expected_behavior=expected_behavior,
        actual_status=actual_status,
        behavior_correct=True,
        required_fact_coverage=fact_coverage,
        source_precision=source_precision,
        source_recall=source_recall,
        evidence_coverage=evidence_coverage,
        expected_sources_found=expected_sources_found,
        unexpected_sources=unexpected_sources,
        missing_evidence=missing_evidence,
    )