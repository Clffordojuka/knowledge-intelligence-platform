import test from "node:test";
import assert from "node:assert/strict";

import {
  decodeAnswerQualityReportDetail as decode,
} from "../src/lib/api/decoders/analytics-answer-quality.ts";

import {
  isAnswerQualityReport,
} from "../src/lib/api/contracts/analytics.ts";

function aggregate(count, assessed, accuracy, metrics = {}) {
  return {
    case_count: count,
    assessable_behavior_count: assessed,
    unassessable_behavior_count: count - assessed,
    behavior_accuracy: accuracy,
    quality_metrics: metrics,
  };
}

function fixture() {
  const quality = {
    lexical_fact_coverage: { mean: 0, count: 1 },
    source_precision: { mean: 1, count: 1 },
    source_recall: { mean: 1, count: 1 },
    evidence_coverage: { mean: 0.5, count: 1 },
  };

  return {
    summary: {
      report_id: "answer-quality-test",
      title: "Answer quality test",
      kind: "answer_quality",
      metric_family: "deterministic_answer_quality",
      source_artifact: "answer_quality_test.json",
      dataset_name: "answer_quality",
      dataset_version: "1.0",
      sample_count: 2,
      coverage: "focused_subset",
    },
    method: "Public API evaluation",
    chunking_strategy: "section_aware",
    corpus_document_count: 1,
    retrieval_config: {
      retrieval_limit: 10,
      rerank: false,
      semantic_weight: 0,
    },
    quality_methodology: "Deterministic measurements",
    clarification_handling: "Not independently assessed",
    operational_measurements: "Request wall-clock latency",
    overall: aggregate(2, 1, 1, quality),
    by_category: {
      direct_factual: aggregate(1, 1, 1, quality),
      ambiguous: aggregate(1, 0, null),
    },
    operational_metrics: {
      request_latency: {
        count: 2,
        mean_ms: 150,
        median_ms: 150,
        min_ms: 100,
        max_ms: 200,
      },
      token_usage: null,
      api_cost: null,
    },
    cases: [
      {
        case_id: "aq001",
        category: "direct_factual",
        difficulty: "easy",
        expected_behavior: "answerable",
        actual_status: "answered",
        behavior_correct: true,
        latency_ms: 100,
        lexical_fact_coverage: 0,
        source_precision: 1,
        source_recall: 1,
        evidence_coverage: 0.5,
        citation_count: 1,
        expected_sources_found_count: 1,
        unexpected_sources_count: 0,
        missing_evidence_count: 0,
      },
      {
        case_id: "aq002",
        category: "ambiguous",
        difficulty: "hard",
        expected_behavior: "clarification_required",
        actual_status: "insufficient_evidence",
        behavior_correct: null,
        latency_ms: 200,
        citation_count: 0,
        expected_sources_found_count: 0,
        unexpected_sources_count: 0,
        missing_evidence_count: 0,
      },
    ],
  };
}

test("decodes a valid answer quality report", () => {
  const result = decode(fixture());

  assert.equal(isAnswerQualityReport(result), true);
  assert.equal(result.cases.length, 2);
  assert.equal(result.overall.behavior_accuracy, 1);
});

test("preserves zero scores and unavailable scores", () => {
  const result = decode(fixture());

  assert.equal(
    result.overall.quality_metrics.lexical_fact_coverage.mean,
    0,
  );

  assert.equal(result.cases[0].lexical_fact_coverage, 0);
  assert.equal(result.cases[1].lexical_fact_coverage, null);

  assert.equal(
    result.by_category.ambiguous.behavior_accuracy,
    null,
  );
});

test("normalizes optional historical metadata", () => {
  const result = decode(fixture());

  assert.deepEqual(result.metric_definitions, {});
  assert.deepEqual(
    result.unimplemented_quality_dimensions,
    {},
  );

  assert.equal(result.summary.generated_at, null);

  assert.equal(result.operational_metrics.token_usage, null);
  assert.equal(result.operational_metrics.api_cost, null);
});

test("preserves false and zero configuration values", () => {
  const result = decode(fixture());

  assert.equal(result.retrieval_config.rerank, false);
  assert.equal(result.retrieval_config.semantic_weight, 0);
  assert.equal(result.retrieval_config.candidate_limit, null);
});

test("rejects inconsistent aggregate behavior counts", () => {
  const report = fixture();

  report.overall.assessable_behavior_count = 3;

  assert.throws(() => decode(report), TypeError);
});

test("rejects accuracy without assessable cases", () => {
  const report = fixture();

  report.by_category.ambiguous.behavior_accuracy = 0;

  assert.throws(() => decode(report), TypeError);
});

test("rejects a score mean with no samples", () => {
  const report = fixture();

  report.overall.quality_metrics.source_recall.count = 0;

  assert.throws(() => decode(report), TypeError);
});

test("rejects metric counts exceeding aggregate counts", () => {
  const report = fixture();

  report.overall.quality_metrics.source_recall.count = 5;

  assert.throws(() => decode(report), TypeError);
});

test("rejects scores outside the supported interval", () => {
  const report = fixture();

  report.cases[0].source_recall = 1.1;

  assert.throws(() => decode(report), TypeError);
});

test("rejects missing required nullable behavior fields", () => {
  const report = fixture();

  delete report.cases[1].behavior_correct;

  assert.throws(() => decode(report), TypeError);
});

test("rejects duplicate case identifiers", () => {
  const report = fixture();

  report.cases[1].case_id = report.cases[0].case_id;

  assert.throws(() => decode(report), TypeError);
});

test("rejects inconsistent report sample counts", () => {
  const report = fixture();

  report.summary.sample_count = 3;

  assert.throws(() => decode(report), TypeError);
});

test("rejects missing category aggregates", () => {
  const report = fixture();

  delete report.by_category.ambiguous;

  assert.throws(() => decode(report), TypeError);
});

test("rejects unsupported evaluation categories", () => {
  const report = fixture();

  report.cases[0].category = "unknown";

  assert.throws(() => decode(report), TypeError);
});

test("rejects inconsistent category counts", () => {
  const report = fixture();

  report.by_category.direct_factual = aggregate(2, 1, 1);

  assert.throws(() => decode(report), TypeError);
});

test("rejects inconsistent latency measurement counts", () => {
  const report = fixture();

  report.operational_metrics.request_latency.count = 1;

  assert.throws(() => decode(report), TypeError);
});

test("rejects latency mean outside the recorded range", () => {
  const report = fixture();

  report.operational_metrics.request_latency.mean_ms = 500;

  assert.throws(() => decode(report), TypeError);
});

test("preserves unavailable latency measurements", () => {
  const report = fixture();

  report.cases.forEach(
    (item) => { item.latency_ms = null; },
  );

  report.operational_metrics.request_latency = {
    count: 0,
    mean_ms: null,
    median_ms: null,
    min_ms: null,
    max_ms: null,
  };

  assert.equal(
    decode(report).operational_metrics.request_latency.mean_ms,
    null,
  );
});

test("rejects unsupported cost measurements", () => {
  const report = fixture();

  report.operational_metrics.api_cost = { usd: 0.01 };

  assert.throws(() => decode(report), TypeError);
});

test("rejects other report families", () => {
  const report = fixture();

  report.summary.kind = "retrieval";
  report.summary.metric_family = "chunk_ranking";

  assert.throws(() => decode(report), TypeError);
});

test("does not retain raw generated answers or citations", () => {
  const report = fixture();

  report.cases[0].answer = "Raw answer";
  report.cases[0].citations = [
    { evidence: "Raw evidence" },
  ];

  const result = decode(report);

  assert.equal("answer" in result.cases[0], false);
  assert.equal("citations" in result.cases[0], false);
});
