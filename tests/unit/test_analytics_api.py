import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.analytics.loader import ReportArtifactError
from app.analytics.registry import (
    DEFAULT_REPORT_ID,
    ReportNotFoundError,
    list_report_specs,
)
from app.analytics.service import (
    get_report_detail,
    list_evaluation_reports,
)
from app.api.routes import analytics
from app.api.schemas.analytics import (
    AnswerQualityReportDetail,
    ChunkRankingReportDetail,
    EvidenceRetrievalReportDetail,
)


@pytest.fixture
def client():
    application = FastAPI()
    application.include_router(analytics.router)

    with TestClient(application) as test_client:
        yield test_client


def test_service_catalog_contains_registered_reports():
    catalog = list_evaluation_reports()

    assert len(catalog.items) == 9
    assert catalog.default_report_id == DEFAULT_REPORT_ID

    assert [
        item.report_id
        for item in catalog.items
    ] == [
        spec.report_id
        for spec in list_report_specs()
    ]


def test_service_returns_all_metric_families():
    catalog = list_evaluation_reports()

    assert {
        item.metric_family
        for item in catalog.items
    } == {
        "deterministic_answer_quality",
        "chunk_ranking",
        "evidence_retrieval",
    }


@pytest.mark.parametrize(
    ("report_id", "expected_type"),
    [
        (
            DEFAULT_REPORT_ID,
            AnswerQualityReportDetail,
        ),
        (
            "retrieval-v2",
            ChunkRankingReportDetail,
        ),
        (
            "retrieval-chunking-invariant",
            EvidenceRetrievalReportDetail,
        ),
    ],
)
def test_service_dispatches_to_correct_adapter(
    report_id,
    expected_type,
):
    detail = get_report_detail(report_id)

    assert isinstance(detail, expected_type)
    assert detail.summary.report_id == report_id


def test_service_rejects_unknown_report():
    with pytest.raises(ReportNotFoundError):
        get_report_detail("unknown-report")


def test_service_rejects_unavailable_artifact(tmp_path):
    with pytest.raises(ReportArtifactError):
        get_report_detail(
            DEFAULT_REPORT_ID,
            root=tmp_path,
        )


def test_catalog_does_not_silently_omit_invalid_reports(
    tmp_path,
):
    with pytest.raises(ReportArtifactError):
        list_evaluation_reports(root=tmp_path)


def test_catalog_endpoint(client):
    response = client.get("/analytics/reports")

    assert response.status_code == 200

    payload = response.json()

    assert payload["default_report_id"] == DEFAULT_REPORT_ID
    assert len(payload["items"]) == 9


def test_catalog_exposes_only_summary_metadata(client):
    response = client.get("/analytics/reports")

    assert response.status_code == 200

    expected_fields = {
        "report_id",
        "title",
        "kind",
        "metric_family",
        "source_artifact",
        "dataset_name",
        "dataset_version",
        "generated_at",
        "sample_count",
        "coverage",
    }

    for item in response.json()["items"]:
        assert set(item) == expected_fields


@pytest.mark.parametrize(
    "spec",
    list_report_specs(),
    ids=lambda spec: spec.report_id,
)
def test_all_registered_reports_are_accessible(client, spec):
    response = client.get(
        f"/analytics/reports/{spec.report_id}"
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["summary"]["report_id"] == spec.report_id
    assert payload["summary"]["kind"] == spec.kind
    assert (
        payload["summary"]["metric_family"]
        == spec.metric_family
    )


def test_answer_quality_endpoint_returns_safe_projection(
    client,
):
    response = client.get(
        f"/analytics/reports/{DEFAULT_REPORT_ID}"
    )

    assert response.status_code == 200

    payload = response.json()

    assert len(payload["cases"]) == 30
    assert payload["overall"]["behavior_accuracy"] == 1.0

    for case in payload["cases"]:
        assert "answer" not in case
        assert "citations" not in case


@pytest.mark.parametrize(
    "report_id",
    [
        "unknown-report",
        "retrieval_results_v2.json",
        ".env",
    ],
)
def test_unknown_report_returns_404(client, report_id):
    response = client.get(
        f"/analytics/reports/{report_id}"
    )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Evaluation report not found.",
    }


def test_artifact_failure_returns_safe_503(
    client,
    monkeypatch,
):
    def fail(report_id):
        raise ReportArtifactError(
            "Internal artifact location and diagnostic information."
        )

    monkeypatch.setattr(
        analytics,
        "get_report_detail",
        fail,
    )

    response = client.get(
        f"/analytics/reports/{DEFAULT_REPORT_ID}"
    )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Evaluation report is temporarily unavailable.",
    }


def test_catalog_failure_returns_safe_503(
    client,
    monkeypatch,
):
    def fail():
        raise ReportArtifactError(
            "Internal catalog diagnostic information."
        )

    monkeypatch.setattr(
        analytics,
        "list_evaluation_reports",
        fail,
    )

    response = client.get("/analytics/reports")

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Evaluation reports are temporarily unavailable.",
    }


def test_analytics_endpoints_are_read_only(client):
    assert client.post(
        "/analytics/reports"
    ).status_code == 405

    assert client.delete(
        f"/analytics/reports/{DEFAULT_REPORT_ID}"
    ).status_code == 405


def test_openapi_exposes_analytics_contracts(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    schema = response.json()

    assert "/analytics/reports" in schema["paths"]

    detail = schema["paths"][
        "/analytics/reports/{report_id}"
    ]["get"]

    assert "200" in detail["responses"]
    assert "404" in detail["responses"]
    assert "503" in detail["responses"]

    components = schema["components"]["schemas"]

    for name in (
        "EvaluationReportList",
        "AnswerQualityReportDetail",
        "ChunkRankingReportDetail",
        "EvidenceRetrievalReportDetail",
    ):
        assert name in components


def test_main_application_registers_analytics_endpoints():
    from app.main import app

    schema = app.openapi()

    assert "/analytics/reports" in schema["paths"]
    assert "/analytics/reports/{report_id}" in schema["paths"]
