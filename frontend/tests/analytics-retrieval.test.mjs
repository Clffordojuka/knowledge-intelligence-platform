import test from "node:test";
import assert from "node:assert/strict";

import {
  getAnalyticsReport,
} from "../src/lib/api/analytics.ts";

import { ApiError } from "../src/lib/api/client.ts";

import {
  decodeEvaluationReportDetail,
} from "../src/lib/api/decoders/analytics.ts";

import {
  decodeChunkRankingReportDetail as decodeRanking,
  decodeEvidenceRetrievalReportDetail as decodeEvidence,
} from "../src/lib/api/decoders/analytics-retrieval.ts";

import {
  isChunkRankingReport,
  isEvidenceRetrievalReport,
} from "../src/lib/api/contracts/analytics.ts";

function summary(reportId, family) {
  return {
    report_id: reportId,
    title: "Retrieval evaluation",
    kind: "retrieval",
    metric_family: family,
    source_artifact: "retrieval_results.json",
    dataset_name: "retrieval",
    dataset_version: "2.0",
    sample_count: 10,
    coverage: "full_dataset",
  };
}

function ranking() {
  return {
    summary: summary("retrieval-v2", "chunk_ranking"),
    evaluation_cutoff: 5,
    configuration: {
      top_k: 5,
      warmup_runs_per_strategy: 0,
      randomized_order: false,
    },
    series: [
      {
        strategy: "semantic",
        metrics: {
          precision_at_k: 0.26,
          recall_at_k: 1,
          mrr: 0.9,
          ndcg_at_k: 0.91,
        },
        latency: {
          mean_latency_ms: 0,
        },
      },
    ],
  };
}

function evidence() {
  return {
    summary: summary(
      "retrieval-chunking-invariant",
      "evidence_retrieval",
    ),
    relevance_unit: "source_document_evidence_span",
    configuration: {
      retrieval_limit: 24,
    },
    series: [
      {
        strategy: "semantic",
        chunking_variant: "character",
        condition: "retrieved_chunks",
        metrics: {
          recall_at_chunk_cutoffs: [
            { cutoff: 10, value: 1 },
            { cutoff: 5, value: 0.8 },
          ],
          recall_at_character_budgets: [
            { character_budget: 2000, value: 0.8 },
            { character_budget: 1000, value: 0.5 },
          ],
          mean_reciprocal_rank: 0.9,
        },
      },
    ],
  };
}

test("decodes chunk ranking measurements", () => {
  const result = decodeRanking(ranking());

  assert.equal(isChunkRankingReport(result), true);
  assert.equal(result.evaluation_cutoff, 5);
  assert.equal(result.series[0].metrics.recall_at_k, 1);
});

test("preserves zero latency and false configuration", () => {
  const result = decodeRanking(ranking());

  assert.equal(result.series[0].latency.mean_latency_ms, 0);
  assert.equal(result.series[0].latency.median_latency_ms, null);
  assert.equal(result.configuration.randomized_order, false);
  assert.equal(result.configuration.warmup_runs_per_strategy, 0);
  assert.equal(result.series[0].chunking_variant, null);
});

test("rejects invalid ranking scores", () => {
  const report = ranking();

  report.series[0].metrics.mrr = 1.1;

  assert.throws(() => decodeRanking(report), TypeError);
});

test("rejects duplicate ranking series", () => {
  const report = ranking();

  report.series.push(report.series[0]);

  assert.throws(() => decodeRanking(report), TypeError);
});

test("accepts the same strategy in distinct chunking variants", () => {
  const report = ranking();

  report.series[0].chunking_variant = "character";

  report.series.push({
    ...report.series[0],
    chunking_variant: "section_aware",
  });

  assert.equal(decodeRanking(report).series.length, 2);
});

test("rejects inconsistent ranking cutoffs", () => {
  const report = ranking();

  report.configuration.top_k = 10;

  assert.throws(() => decodeRanking(report), TypeError);
});

test("rejects an empty ranking series", () => {
  const report = ranking();

  report.series = [];

  assert.throws(() => decodeRanking(report), TypeError);
});

test("rejects negative retrieval latency", () => {
  const report = ranking();

  report.series[0].latency.mean_latency_ms = -1;

  assert.throws(() => decodeRanking(report), TypeError);
});

test("decodes evidence-level retrieval measurements", () => {
  const result = decodeEvidence(evidence());

  assert.equal(isEvidenceRetrievalReport(result), true);
  assert.equal(
    result.relevance_unit,
    "source_document_evidence_span",
  );
});

test("sorts chunk cutoffs and context character budgets", () => {
  const metrics = decodeEvidence(evidence()).series[0].metrics;

  assert.deepEqual(
    metrics.recall_at_chunk_cutoffs.map(
      (item) => item.cutoff,
    ),
    [5, 10],
  );

  assert.deepEqual(
    metrics.recall_at_character_budgets.map(
      (item) => item.character_budget,
    ),
    [1000, 2000],
  );
});

test("normalizes unavailable evidence measurements", () => {
  const result = decodeEvidence(evidence());

  assert.deepEqual(
    result.series[0].metrics.hit_rate_at_chunk_cutoffs,
    [],
  );

  assert.equal(result.series[0].latency, null);
  assert.equal(result.series[0].assembly_budget_characters, null);
});

test("accepts zero as a genuine evidence score", () => {
  const report = evidence();

  report.series[0].metrics = {
    mean_reciprocal_rank: 0,
  };

  assert.equal(
    decodeEvidence(report).series[0].metrics.mean_reciprocal_rank,
    0,
  );
});

test("rejects empty evidence measurements", () => {
  const report = evidence();

  report.series[0].metrics = {};

  assert.throws(() => decodeEvidence(report), TypeError);
});

test("rejects duplicate evidence cutoffs", () => {
  const report = evidence();

  report.series[0].metrics.recall_at_chunk_cutoffs.push({
    cutoff: 5,
    value: 0.2,
  });

  assert.throws(() => decodeEvidence(report), TypeError);
});

test("rejects invalid context character budgets", () => {
  const report = evidence();

  report.series[0].metrics.recall_at_character_budgets[0]
    .character_budget = 0;

  assert.throws(() => decodeEvidence(report), TypeError);
});

test("rejects duplicate evidence series", () => {
  const report = evidence();

  report.series.push(report.series[0]);

  assert.throws(() => decodeEvidence(report), TypeError);
});

test("requires a budget for assembled context", () => {
  const report = evidence();

  report.series[0].condition = "assembled_context";

  assert.throws(() => decodeEvidence(report), TypeError);

  report.series[0].assembly_budget_characters = 2000;

  assert.equal(
    decodeEvidence(report).series[0].assembly_budget_characters,
    2000,
  );
});

test("rejects an assembly budget for another condition", () => {
  const report = evidence();

  report.series[0].assembly_budget_characters = 2000;

  assert.throws(() => decodeEvidence(report), TypeError);
});

test("dispatches detail responses to the correct decoder", () => {
  assert.equal(
    isChunkRankingReport(
      decodeEvaluationReportDetail(ranking()),
    ),
    true,
  );

  assert.equal(
    isEvidenceRetrievalReport(
      decodeEvaluationReportDetail(evidence()),
    ),
    true,
  );
});

test("rejects a report identifier before making a request", (t) => {
  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () => {
      throw new Error("Unexpected network request.");
    },
  );

  assert.throws(
    () => getAnalyticsReport("../invalid"),
    TypeError,
  );

  assert.equal(fetchMock.mock.callCount(), 0);
});

test("requests report details through the gateway", async (t) => {
  const signal = new AbortController().signal;

  t.mock.method(
    globalThis,
    "fetch",
    async (url, options) => {
      assert.equal(
        url,
        "/api/kip/analytics/reports/retrieval-v2",
      );

      assert.equal(options.method, "GET");
      assert.equal(options.signal, signal);

      return new Response(
        JSON.stringify(ranking()),
        {
          headers: {
            "Content-Type": "application/json",
          },
        },
      );
    },
  );

  const result = await getAnalyticsReport(
    "retrieval-v2",
    signal,
  );

  assert.equal(result.summary.report_id, "retrieval-v2");
});

test("rejects a mismatched report identifier in the response", async (t) => {
  t.mock.method(
    globalThis,
    "fetch",
    async () => new Response(
      JSON.stringify(ranking()),
      {
        headers: {
          "Content-Type": "application/json",
        },
      },
    ),
  );

  await assert.rejects(
    getAnalyticsReport("different-report"),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");

      return true;
    },
  );
});
