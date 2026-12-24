"""Bounded, read-only loading of registered JSON artifacts."""

import json
import math
import re
from pathlib import Path
from typing import Any

from app.analytics.registry import get_report_spec

EVALUATION_ROOT = (
    Path(__file__).resolve().parents[2] / "data" / "evaluation"
)

MAX_ARTIFACT_BYTES = 5 * 1024 * 1024

_FILENAME_PATTERN = re.compile(
    r"[A-Za-z0-9_-]+[.]json"
)


class ReportArtifactError(RuntimeError):
    """Raised when a registered artifact cannot be safely loaded."""


def _reject_constant(value: str) -> None:
    raise ValueError("Non-finite JSON constant.")


def _parse_float(value: str) -> float:
    parsed = float(value)

    if not math.isfinite(parsed):
        raise ValueError("Non-finite JSON number.")

    return parsed


def _unique_object(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    result: dict[str, Any] = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key.")

        result[key] = value

    return result


def _read_json_artifact(
    filename: str,
    root: Path,
) -> dict[str, Any]:
    """Read a bounded JSON object from the evaluation directory."""

    try:
        if not _FILENAME_PATTERN.fullmatch(filename):
            raise ValueError("Invalid artifact filename.")

        resolved_root = root.resolve(strict=True)
        candidate = resolved_root / filename

        if candidate.is_symlink():
            raise ValueError("Artifact cannot be a symbolic link.")

        path = candidate.resolve(strict=True)

        if path.parent != resolved_root or not path.is_file():
            raise ValueError("Invalid artifact location.")

        with path.open("rb") as file:
            content = file.read(MAX_ARTIFACT_BYTES + 1)

        if len(content) > MAX_ARTIFACT_BYTES:
            raise ValueError("Artifact exceeds the size limit.")

        result = json.loads(
            content.decode("utf-8-sig"),
            parse_constant=_reject_constant,
            parse_float=_parse_float,
            object_pairs_hook=_unique_object,
        )

        if not isinstance(result, dict):
            raise ValueError("Artifact root must be a JSON object.")

        return result

    except (OSError, ValueError, RuntimeError) as exc:
        raise ReportArtifactError(
            "Analytics artifact is unavailable or invalid."
        ) from exc


def load_report_artifact(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> dict[str, Any]:
    """Load an artifact using its registered report identifier."""

    spec = get_report_spec(report_id)

    return _read_json_artifact(
        spec.artifact_filename,
        root,
    )


def load_report_dataset(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> dict[str, Any]:
    """Load the registered dataset for coverage verification."""

    spec = get_report_spec(report_id)

    return _read_json_artifact(
        spec.dataset_filename,
        root,
    )
