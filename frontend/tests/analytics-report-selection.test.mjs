import test from "node:test";
import assert from "node:assert/strict";

import {
  resolveReportSelection,
  groupEvaluationReports,
  formatEvaluationTimestamp,
} from "../src/lib/analytics/report-selection.ts";

function catalog() {
  return {
    items: [
      {
        report_id: "answer-quality-baseline",
        metric_family: "deterministic_answer_quality",
      },
      {
        report_id: "retrieval-v2",
        metric_family: "chunk_ranking",
      },
      {
        report_id: "retrieval-chunking-invariant",
        metric_family: "evidence_retrieval",
      },
    ],
    default_report_id: "answer-quality-baseline",
  };
}

test("selects the registered default report", () => {
  assert.equal(
    resolveReportSelection(catalog(), null),
    "answer-quality-baseline",
  );
});

test("preserves a valid explicit report selection", () => {
  assert.equal(
    resolveReportSelection(catalog(), "retrieval-v2"),
    "retrieval-v2",
  );
});

test("falls back to the default for a missing selection", () => {
  assert.equal(
    resolveReportSelection(catalog(), "missing-report"),
    "answer-quality-baseline",
  );
});

test("falls back to the first report without a default", () => {
  const data = catalog();

  data.default_report_id = null;

  assert.equal(
    resolveReportSelection(data, null),
    data.items[0].report_id,
  );
});

test("returns no selection for an unavailable catalog", () => {
  assert.equal(
    resolveReportSelection(undefined, null),
    null,
  );
});

test("returns no selection for an empty catalog", () => {
  assert.equal(
    resolveReportSelection(
      { items: [], default_report_id: null },
      "old-report",
    ),
    null,
  );
});

test("groups reports by their metric family", () => {
  const result = groupEvaluationReports(catalog().items);

  assert.equal(result.deterministic_answer_quality.length, 1);
  assert.equal(result.chunk_ranking.length, 1);
  assert.equal(result.evidence_retrieval.length, 1);
});

test("preserves empty metric family groups", () => {
  const result = groupEvaluationReports([]);

  assert.deepEqual(result, {
    deterministic_answer_quality: [],
    chunk_ranking: [],
    evidence_retrieval: [],
  });
});

test("formats recorded timestamps explicitly in UTC", () => {
  const result = formatEvaluationTimestamp(
    "2026-12-18T09:52:20Z",
  );

  assert.match(result, /18 Dec 2026/);
  assert.match(result, /UTC$/);
});

test("does not invent missing timestamps", () => {
  assert.equal(
    formatEvaluationTimestamp(null),
    "Not recorded",
  );
});
