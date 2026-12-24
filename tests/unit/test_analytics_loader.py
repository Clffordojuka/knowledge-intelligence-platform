import json

import pytest

from app.analytics import loader
from app.analytics.loader import (
    EVALUATION_ROOT,
    ReportArtifactError,
    load_report_artifact,
    load_report_dataset,
)
from app.analytics.registry import (
    DEFAULT_REPORT_ID,
    REPORT_REGISTRY,
    ReportNotFoundError,
    get_report_spec,
    list_report_specs,
)


@pytest.fixture
def artifact_path(tmp_path):
    spec = get_report_spec(DEFAULT_REPORT_ID)
    return tmp_path / spec.artifact_filename


def test_default_report_is_full_answer_quality_baseline():
    spec = get_report_spec(DEFAULT_REPORT_ID)

    assert spec.kind == "answer_quality"
    assert spec.metric_family == "deterministic_answer_quality"
    assert "full30_baseline" in spec.artifact_filename


def test_report_registry_has_unique_identifiers_and_artifacts():
    specs = list_report_specs()

    assert len(specs) == len(REPORT_REGISTRY)
    assert len({spec.report_id for spec in specs}) == len(specs)
    assert len({spec.artifact_filename for spec in specs}) == len(specs)


def test_registry_contains_all_metric_families():
    assert {
        spec.metric_family
        for spec in list_report_specs()
    } == {
        "deterministic_answer_quality",
        "chunk_ranking",
        "evidence_retrieval",
    }


def test_registry_cannot_be_modified():
    with pytest.raises(TypeError):
        REPORT_REGISTRY["unknown"] = None


@pytest.mark.parametrize(
    "report_id",
    [
        "unknown",
        "../answer_quality_dataset_v1.json",
        "../../.env",
        "/etc/passwd",
        "C:/Windows/System32/config/SAM",
        "retrieval_results_v2.json",
    ],
)
def test_unregistered_report_identifiers_are_rejected(report_id):
    with pytest.raises(
        ReportNotFoundError,
        match="Analytics report not found",
    ):
        load_report_artifact(report_id)


def test_valid_json_artifact_is_loaded(artifact_path, tmp_path):
    artifact_path.write_text(
        json.dumps({"case_count": 30}),
        encoding="utf-8",
    )

    assert load_report_artifact(
        DEFAULT_REPORT_ID,
        root=tmp_path,
    ) == {"case_count": 30}


def test_utf8_bom_is_supported(artifact_path, tmp_path):
    artifact_path.write_text(
        '{"value": 1}',
        encoding="utf-8-sig",
    )

    assert load_report_artifact(
        DEFAULT_REPORT_ID,
        root=tmp_path,
    ) == {"value": 1}


def test_missing_artifact_is_rejected(tmp_path):
    with pytest.raises(ReportArtifactError):
        load_report_artifact(
            DEFAULT_REPORT_ID,
            root=tmp_path,
        )


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{invalid}",
        b"[]",
        b"null",
        b"42",
        b'{"value": NaN}',
        b'{"value": Infinity}',
        b'{"value": -Infinity}',
        b'{"value": 1e999}',
        b'{"value": 1, "value": 2}',
        b'{"nested": {"value": 1, "value": 2}}',
        bytes([255, 254, 255]),
    ],
)
def test_invalid_artifacts_are_rejected(
    content,
    artifact_path,
    tmp_path,
):
    artifact_path.write_bytes(content)

    with pytest.raises(
        ReportArtifactError,
        match="Analytics artifact is unavailable or invalid",
    ):
        load_report_artifact(
            DEFAULT_REPORT_ID,
            root=tmp_path,
        )


def test_oversized_artifact_is_rejected(
    monkeypatch,
    artifact_path,
    tmp_path,
):
    monkeypatch.setattr(loader, "MAX_ARTIFACT_BYTES", 32)

    artifact_path.write_text(
        json.dumps({"value": "x" * 100}),
        encoding="utf-8",
    )

    with pytest.raises(ReportArtifactError):
        load_report_artifact(
            DEFAULT_REPORT_ID,
            root=tmp_path,
        )


def test_symbolic_link_is_rejected(
    artifact_path,
    tmp_path,
):
    outside = tmp_path.parent / "outside-analytics-test.json"
    outside.write_text('{"value": 1}', encoding="utf-8")

    try:
        try:
            artifact_path.symlink_to(outside)
        except (OSError, NotImplementedError):
            pytest.skip("Symbolic links are unavailable.")

        with pytest.raises(ReportArtifactError):
            load_report_artifact(
                DEFAULT_REPORT_ID,
                root=tmp_path,
            )
    finally:
        outside.unlink(missing_ok=True)


def test_directory_cannot_be_loaded_as_artifact(
    artifact_path,
    tmp_path,
):
    artifact_path.mkdir()

    with pytest.raises(ReportArtifactError):
        load_report_artifact(
            DEFAULT_REPORT_ID,
            root=tmp_path,
        )


@pytest.mark.parametrize(
    "spec",
    list_report_specs(),
    ids=lambda spec: spec.report_id,
)
def test_registered_repository_artifacts_are_readable(spec):
    assert (EVALUATION_ROOT / spec.artifact_filename).is_file()

    report = load_report_artifact(spec.report_id)
    dataset = load_report_dataset(spec.report_id)

    assert report
    assert dataset


def test_reference_baseline_contains_thirty_cases():
    report = load_report_artifact(DEFAULT_REPORT_ID)

    assert len(report["case_results"]) == 30


def test_reference_dataset_contains_thirty_cases():
    dataset = load_report_dataset(DEFAULT_REPORT_ID)

    assert len(dataset["cases"]) == 30
