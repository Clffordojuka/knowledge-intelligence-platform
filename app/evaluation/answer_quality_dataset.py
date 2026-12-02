import json
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DIR = PROJECT_ROOT / "data" / "evaluation"
CORPUS_DIR = EVALUATION_DIR / "corpus"
DATASET_PATH = EVALUATION_DIR / "answer_quality_dataset_v1.json"


class AnswerQualityDatasetError(Exception):
    """Raised when the answer-quality dataset is invalid."""


class AnswerQualityCategory(StrEnum):
    DIRECT_FACTUAL = "direct_factual"
    MULTI_PART = "multi_part"
    CROSS_DOCUMENT = "cross_document"
    UNANSWERABLE = "unanswerable"
    AMBIGUOUS = "ambiguous"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ExpectedBehavior(StrEnum):
    ANSWERABLE = "answerable"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CLARIFICATION_REQUIRED = "clarification_required"


class DatasetModel(BaseModel):
    """Base configuration shared by dataset models."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class EvidenceReference(DatasetModel):
    filename: str
    section_title: str
    phrase: str

    @model_validator(mode="after")
    def validate_nonempty_fields(self) -> "EvidenceReference":
        for field_name in ("filename", "section_title", "phrase"):
            if not getattr(self, field_name):
                raise ValueError(f"Evidence {field_name} cannot be empty.")
        return self


class AnswerQualityCase(DatasetModel):
    id: str
    category: AnswerQualityCategory
    difficulty: Difficulty
    question: str
    expected_behavior: ExpectedBehavior
    reference_answer: str | None = None
    required_facts: list[str] = Field(default_factory=list)
    expected_sources: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    insufficient_evidence_reason: str | None = None
    clarification_question: str | None = None
    ambiguity_reason: str | None = None

    @model_validator(mode="after")
    def validate_behavior_requirements(self) -> "AnswerQualityCase":
        if not self.id:
            raise ValueError("Case ID cannot be empty.")

        if not self.question:
            raise ValueError(f"Case {self.id}: question cannot be empty.")

        if self.expected_behavior == ExpectedBehavior.ANSWERABLE:
            if self.category in {
                AnswerQualityCategory.UNANSWERABLE,
                AnswerQualityCategory.AMBIGUOUS,
            }:
                raise ValueError(
                    f"Case {self.id}: category {self.category.value!r} "
                    "cannot have answerable behavior."
                )

            if not self.reference_answer:
                raise ValueError(
                    f"Case {self.id}: answerable cases require a reference_answer."
                )

            if not self.required_facts:
                raise ValueError(
                    f"Case {self.id}: answerable cases require required_facts."
                )

            if not self.expected_sources:
                raise ValueError(
                    f"Case {self.id}: answerable cases require expected_sources."
                )

            if not self.evidence:
                raise ValueError(f"Case {self.id}: answerable cases require evidence.")

            if self.insufficient_evidence_reason:
                raise ValueError(
                    f"Case {self.id}: answerable cases cannot define "
                    "insufficient_evidence_reason."
                )

            if self.clarification_question or self.ambiguity_reason:
                raise ValueError(
                    f"Case {self.id}: answerable cases cannot define "
                    "clarification metadata."
                )

        elif self.expected_behavior == ExpectedBehavior.INSUFFICIENT_EVIDENCE:
            if self.category != AnswerQualityCategory.UNANSWERABLE:
                raise ValueError(
                    f"Case {self.id}: insufficient_evidence behavior requires "
                    "the unanswerable category."
                )

            if self.reference_answer is not None:
                raise ValueError(
                    f"Case {self.id}: insufficient-evidence cases must not "
                    "have a reference_answer."
                )

            if self.required_facts:
                raise ValueError(
                    f"Case {self.id}: insufficient-evidence cases must not "
                    "define required_facts."
                )

            if not self.insufficient_evidence_reason:
                raise ValueError(
                    f"Case {self.id}: insufficient-evidence cases require "
                    "insufficient_evidence_reason."
                )

            if self.clarification_question or self.ambiguity_reason:
                raise ValueError(
                    f"Case {self.id}: insufficient-evidence cases cannot define "
                    "clarification metadata."
                )

        elif self.expected_behavior == ExpectedBehavior.CLARIFICATION_REQUIRED:
            if self.category != AnswerQualityCategory.AMBIGUOUS:
                raise ValueError(
                    f"Case {self.id}: clarification_required behavior requires "
                    "the ambiguous category."
                )

            if self.reference_answer is not None:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases must not have a reference_answer."
                )

            if self.required_facts:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases must not define required_facts."
                )

            if self.evidence:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases must not define evidence."
                )

            if not self.clarification_question:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases require clarification_question."
                )

            if not self.ambiguity_reason:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases require ambiguity_reason."
                )

            if self.insufficient_evidence_reason:
                raise ValueError(
                    f"Case {self.id}: ambiguous cases cannot define "
                    "insufficient_evidence_reason."
                )

        for fact in self.required_facts:
            if not fact.strip():
                raise ValueError(
                    f"Case {self.id}: required_facts cannot contain empty values."
                )

        for source in self.expected_sources:
            if not source.strip():
                raise ValueError(
                    f"Case {self.id}: expected_sources cannot contain empty values."
                )

        if len(self.expected_sources) != len(set(self.expected_sources)):
            raise ValueError(
                f"Case {self.id}: expected_sources contains duplicate filenames."
            )

        return self


class AnswerQualityDataset(DatasetModel):
    dataset_name: str
    version: str
    description: str
    corpus_files: list[str]
    behavior_labels: list[ExpectedBehavior]
    cases: list[AnswerQualityCase]

    @model_validator(mode="after")
    def validate_dataset_consistency(self) -> "AnswerQualityDataset":
        for field_name in ("dataset_name", "version", "description"):
            if not getattr(self, field_name):
                raise ValueError(f"Dataset {field_name} cannot be empty.")

        if not self.corpus_files:
            raise ValueError("Dataset must declare at least one corpus file.")

        if len(self.corpus_files) != len(set(self.corpus_files)):
            raise ValueError("Dataset corpus_files contains duplicate filenames.")

        if not self.cases:
            raise ValueError("Dataset must contain at least one case.")

        expected_labels = set(ExpectedBehavior)
        actual_labels = set(self.behavior_labels)

        if actual_labels != expected_labels:
            raise ValueError(
                "behavior_labels must declare all supported labels: "
                f"{sorted(label.value for label in expected_labels)}."
            )

        if len(self.behavior_labels) != len(actual_labels):
            raise ValueError("behavior_labels contains duplicate values.")

        case_ids = [case.id for case in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("Dataset contains duplicate case IDs.")

        declared_sources = set(self.corpus_files)

        for case in self.cases:
            unknown_sources = set(case.expected_sources) - declared_sources
            if unknown_sources:
                raise ValueError(
                    f"Case {case.id}: expected_sources contains undeclared "
                    f"corpus files: {sorted(unknown_sources)}."
                )

            for evidence in case.evidence:
                if evidence.filename not in declared_sources:
                    raise ValueError(
                        f"Case {case.id}: evidence references undeclared "
                        f"corpus file {evidence.filename!r}."
                    )

                if evidence.filename not in case.expected_sources:
                    raise ValueError(
                        f"Case {case.id}: evidence file "
                        f"{evidence.filename!r} must also appear in "
                        "expected_sources."
                    )

        return self


def _normalize_text(text: str) -> str:
    """Normalize whitespace and casing for evidence comparisons."""

    return " ".join(text.casefold().split())


def _validate_corpus_filename(filename: str) -> None:
    """Prevent corpus filenames from escaping the configured corpus directory."""

    if (
        not filename
        or filename in {".", ".."}
        or Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
    ):
        raise AnswerQualityDatasetError(
            f"Unsafe corpus filename in dataset: {filename!r}."
        )


def load_answer_quality_dataset(
    dataset_path: Path | str = DATASET_PATH,
    corpus_dir: Path | str = CORPUS_DIR,
) -> AnswerQualityDataset:
    """Load and validate the answer-quality dataset and its corpus evidence."""

    dataset_path = Path(dataset_path)
    corpus_dir = Path(corpus_dir)

    try:
        raw_data: Any = json.loads(dataset_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AnswerQualityDatasetError(
            f"Answer-quality dataset not found: {dataset_path}."
        ) from exc
    except UnicodeDecodeError as exc:
        raise AnswerQualityDatasetError(
            f"Dataset is not valid UTF-8: {dataset_path}."
        ) from exc
    except json.JSONDecodeError as exc:
        raise AnswerQualityDatasetError(
            f"Dataset contains invalid JSON: {exc}."
        ) from exc
    except OSError as exc:
        raise AnswerQualityDatasetError(
            f"Could not read answer-quality dataset: {exc}."
        ) from exc

    try:
        dataset = AnswerQualityDataset.model_validate(raw_data)
    except ValidationError as exc:
        raise AnswerQualityDatasetError(
            f"Invalid answer-quality dataset schema:\n{exc}"
        ) from exc

    corpus_contents: dict[str, str] = {}

    for filename in dataset.corpus_files:
        _validate_corpus_filename(filename)

        corpus_path = corpus_dir / filename

        try:
            corpus_contents[filename] = _normalize_text(
                corpus_path.read_text(encoding="utf-8")
            )
        except FileNotFoundError as exc:
            raise AnswerQualityDatasetError(
                f"Declared corpus file does not exist: {filename}."
            ) from exc
        except UnicodeDecodeError as exc:
            raise AnswerQualityDatasetError(
                f"Corpus file is not valid UTF-8: {filename}."
            ) from exc
        except OSError as exc:
            raise AnswerQualityDatasetError(
                f"Could not read corpus file {filename}: {exc}."
            ) from exc

    for case in dataset.cases:
        for evidence in case.evidence:
            source_text = corpus_contents[evidence.filename]
            normalized_phrase = _normalize_text(evidence.phrase)
            normalized_section = _normalize_text(evidence.section_title)

            if normalized_section not in source_text:
                raise AnswerQualityDatasetError(
                    f"Case {case.id}: section title {evidence.section_title!r} "
                    f"was not found in {evidence.filename}."
                )

            if normalized_phrase not in source_text:
                raise AnswerQualityDatasetError(
                    f"Case {case.id}: evidence phrase {evidence.phrase!r} "
                    f"was not found in {evidence.filename}."
                )

    return dataset
