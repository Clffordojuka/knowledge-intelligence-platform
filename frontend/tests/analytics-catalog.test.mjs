import test from "node:test";
import assert from "node:assert/strict";

import {
  listAnalyticsReports,
} from "../src/lib/api/analytics.ts";

import { ApiError } from "../src/lib/api/client.ts";

import {
  decodeEvaluationReportList,
} from "../src/lib/api/decoders/analytics.ts";

import {
  decodeEvaluationReportSummary,
  isReportId,
  requireScore,
  requireCount,
  requiredNullable,
  optionalNullable,
} from "../src/lib/api/decoders/analytics-common.ts";

function summary(overrides = {}) {
  return {
    report_id: "answer-quality-baseline",
    title: "Answer quality benchmark",
    kind: "answer_quality",
    metric_family: "deterministic_answer_quality",
    source_artifact: "answer_quality_baseline.json",
    dataset_name: "answer_quality",
    dataset_version: "1.0",
    generated_at: "2026-12-18T09:52:20.562656Z",
    sample_count: 30,
    coverage: "full_dataset",
    ...overrides,
  };
}

function catalog() {
  return {
    items: [summary()],
    default_report_id: "answer-quality-baseline",
  };
}

test("decodes a valid report catalog", () => {
  assert.deepEqual(
    decodeEvaluationReportList(catalog()),
    catalog(),
  );
});

test("accepts retrieval metric families", () => {
  for (const family of [
    "chunk_ranking",
    "evidence_retrieval",
  ]) {
    const result = decodeEvaluationReportSummary(
      summary({
        kind: "retrieval",
        metric_family: family,
      }),
    );

    assert.equal(result.metric_family, family);
  }
});

test("rejects inconsistent report kinds and families", () => {
  assert.throws(
    () => decodeEvaluationReportSummary(
      summary({ kind: "retrieval" }),
    ),
    TypeError,
  );
});

test("rejects unsupported metric families", () => {
  assert.throws(
    () => decodeEvaluationReportSummary(
      summary({ metric_family: "unknown" }),
    ),
    TypeError,
  );
});

test("normalizes an omitted generation timestamp to null", () => {
  const result = decodeEvaluationReportSummary(
    summary({ generated_at: undefined }),
  );

  assert.equal(result.generated_at, null);
});

test("rejects invalid or timezone-free timestamps", () => {
  for (const timestamp of [
    "invalid",
    "2026-12-18T09:52:20",
    "",
  ]) {
    assert.throws(
      () => decodeEvaluationReportSummary(
        summary({ generated_at: timestamp }),
      ),
      TypeError,
    );
  }
});

test("rejects invalid sample counts", () => {
  for (const sampleCount of [0, -1, 1.5, "30", null]) {
    assert.throws(
      () => decodeEvaluationReportSummary(
        summary({ sample_count: sampleCount }),
      ),
      TypeError,
    );
  }
});

test("validates report identifier syntax", () => {
  assert.equal(
    isReportId("retrieval-chunking-invariant"),
    true,
  );

  for (const value of [
    "../report",
    "report.json",
    "REPORT",
    "report/other",
    "",
    " report",
    "report" + String.fromCharCode(10),
  ]) {
    assert.equal(isReportId(value), false);
  }
});

test("rejects an artifact containing a directory path", () => {
  assert.throws(
    () => decodeEvaluationReportSummary(
      summary({ source_artifact: "../report.json" }),
    ),
    TypeError,
  );
});

test("rejects duplicate catalog identifiers", () => {
  assert.throws(
    () => decodeEvaluationReportList({
      items: [summary(), summary()],
      default_report_id: null,
    }),
    TypeError,
  );
});

test("rejects a default report that is not listed", () => {
  assert.throws(
    () => decodeEvaluationReportList({
      items: [summary()],
      default_report_id: "missing",
    }),
    TypeError,
  );
});

test("accepts an empty valid catalog", () => {
  assert.deepEqual(
    decodeEvaluationReportList({ items: [] }),
    {
      items: [],
      default_report_id: null,
    },
  );
});

test("preserves focused subset coverage", () => {
  const result = decodeEvaluationReportSummary(
    summary({
      sample_count: 2,
      coverage: "focused_subset",
    }),
  );

  assert.equal(result.coverage, "focused_subset");
  assert.equal(result.sample_count, 2);
});

test("rejects invalid score values", () => {
  for (const value of [-1, 1.1, NaN, Infinity, "0.5"]) {
    assert.throws(
      () => requireScore(value, "score"),
      TypeError,
    );
  }

  assert.equal(requireScore(0, "score"), 0);
  assert.equal(requireScore(1, "score"), 1);
});

test("distinguishes nullable required and optional fields", () => {
  assert.equal(
    requiredNullable(null, requireCount, "count"),
    null,
  );

  assert.equal(
    optionalNullable(undefined, requireCount, "count"),
    null,
  );

  assert.throws(
    () => requiredNullable(
      undefined,
      requireCount,
      "count",
    ),
    TypeError,
  );

  assert.equal(
    requiredNullable(0, requireCount, "count"),
    0,
  );
});

test("requests the catalog through the same-origin gateway", async (t) => {
  const signal = new AbortController().signal;

  t.mock.method(
    globalThis,
    "fetch",
    async (url, options) => {
      assert.equal(url, "/api/kip/analytics/reports");
      assert.equal(options.method, "GET");
      assert.equal(options.signal, signal);
      assert.equal(options.cache, "no-store");

      return new Response(
        JSON.stringify(catalog()),
        {
          headers: {
            "Content-Type": "application/json",
          },
        },
      );
    },
  );

  assert.deepEqual(
    await listAnalyticsReports(signal),
    catalog(),
  );
});

test("preserves HTTP errors and correlation identifiers", async (t) => {
  t.mock.method(
    globalThis,
    "fetch",
    async () => new Response(
      JSON.stringify({
        detail: "Evaluation reports are temporarily unavailable.",
      }),
      {
        status: 503,
        headers: {
          "Content-Type": "application/json",
          "X-Correlation-ID": "kip-analytics-test-001",
        },
      },
    ),
  );

  await assert.rejects(
    listAnalyticsReports(),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 503);
      assert.equal(
        error.correlationId,
        "kip-analytics-test-001",
      );

      return true;
    },
  );
});

test("rejects malformed catalog responses", async (t) => {
  t.mock.method(
    globalThis,
    "fetch",
    async () => new Response(
      JSON.stringify({ items: "invalid" }),
      {
        headers: {
          "Content-Type": "application/json",
        },
      },
    ),
  );

  await assert.rejects(
    listAnalyticsReports(),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");

      return true;
    },
  );
});
