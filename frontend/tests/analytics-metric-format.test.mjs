import test from "node:test";
import assert from "node:assert/strict";

import {
  formatScore,
  formatLatency,
  formatMetricSamples,
  getAnswerQualityMetricRows,
  getAnswerQualityCategoryRows,
} from "../src/lib/analytics/metric-format.ts";

test("formats verified baseline scores", () => {
  assert.equal(formatScore(1), "100%");
  assert.equal(formatScore(0.973684), "97.37%");
  assert.equal(formatScore(0.947368), "94.74%");
  assert.equal(formatScore(0.257895), "25.79%");
});

test("distinguishes zero scores from missing scores", () => {
  assert.equal(formatScore(0), "0%");
  assert.equal(formatScore(null), "Not measured");
});

test("formats latency in milliseconds", () => {
  assert.equal(formatLatency(8.2034), "8.2 ms");
  assert.equal(formatLatency(0), "0 ms");
});

test("formats longer latency in seconds", () => {
  assert.equal(formatLatency(3691.503), "3.69 s");
});

test("does not fabricate unavailable latency", () => {
  assert.equal(formatLatency(null), "Not measured");
});

test("formats measured case counts", () => {
  assert.equal(
    formatMetricSamples({ mean: 0.5, count: 19 }),
    "19 measured cases",
  );

  assert.equal(
    formatMetricSamples({ mean: 0.5, count: 1 }),
    "1 measured case",
  );
});

test("distinguishes unavailable and unmeasured metrics", () => {
  assert.equal(
    formatMetricSamples(null),
    "Measurement unavailable",
  );

  assert.equal(
    formatMetricSamples({ mean: null, count: 0 }),
    "No measured cases",
  );
});

test("preserves metric display order", () => {
  const result = getAnswerQualityMetricRows({
    source_recall: { mean: 0.97, count: 19 },
    evidence_coverage: { mean: 0.94, count: 19 },
    source_precision: null,
    lexical_fact_coverage: null,
  });

  assert.deepEqual(
    result.map((item) => item.key),
    [
      "source_recall",
      "evidence_coverage",
      "source_precision",
      "lexical_fact_coverage",
    ],
  );

  assert.equal(result[0].measurement.mean, 0.97);
  assert.equal(result[2].measurement, null);
});

test("includes only categories present in a focused report", () => {
  const aggregate = {
    case_count: 2,
    assessable_behavior_count: 2,
    unassessable_behavior_count: 0,
    behavior_accuracy: 1,
    quality_metrics: {},
  };

  const result = getAnswerQualityCategoryRows({
    by_category: {
      cross_document: aggregate,
    },
  });

  assert.equal(result.length, 1);
  assert.equal(result[0].label, "Cross-document");
  assert.equal(result[0].aggregate.case_count, 2);
});

test("preserves unassessable category results", () => {
  const result = getAnswerQualityCategoryRows({
    by_category: {
      ambiguous: {
        case_count: 5,
        assessable_behavior_count: 0,
        unassessable_behavior_count: 5,
        behavior_accuracy: null,
        quality_metrics: {},
      },
    },
  });

  assert.equal(result[0].label, "Ambiguous");
  assert.equal(result[0].aggregate.behavior_accuracy, null);
});
