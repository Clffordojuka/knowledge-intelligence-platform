import test from "node:test";
import assert from "node:assert/strict";

import {
  rankingMetricLabel,
  chunkingVariantLabel,
  groupRankingSeries,
  getMaximumLatency,
  getLatencyFraction,
} from "../src/lib/analytics/retrieval-presentation.ts";

function series(strategy, variant, latency) {
  return {
    strategy,
    chunking_variant: variant,
    latency: latency === null
      ? null
      : { mean_latency_ms: latency },
  };
}

test("formats ranking metric names using report cutoff", () => {
  assert.equal(
    rankingMetricLabel("precision_at_k", 5),
    "Precision@5",
  );

  assert.equal(
    rankingMetricLabel("recall_at_k", 10),
    "Recall@10",
  );

  assert.equal(
    rankingMetricLabel("ndcg_at_k", 5),
    "nDCG@5",
  );

  assert.equal(rankingMetricLabel("mrr", 5), "MRR");
});

test("labels chunking variants without inventing metadata", () => {
  assert.equal(
    chunkingVariantLabel("character"),
    "Character-based",
  );

  assert.equal(
    chunkingVariantLabel("section_aware"),
    "Section-aware",
  );

  assert.equal(
    chunkingVariantLabel(null),
    "Not recorded",
  );
});

test("groups comparison variants by retrieval strategy", () => {
  const result = groupRankingSeries([
    series("semantic", "character", 100),
    series("semantic", "section_aware", 120),
    series("bm25", "character", 5),
  ]);

  assert.equal(result.length, 2);
  assert.equal(result[0].strategy, "semantic");
  assert.equal(result[0].measurements.length, 2);
  assert.equal(result[1].strategy, "bm25");
});

test("omits strategies absent from the report", () => {
  const groups = groupRankingSeries([
    series("hybrid", null, 10),
  ]);

  assert.equal(groups.length, 1);
  assert.equal(groups[0].strategy, "hybrid");
});

test("returns no groups for empty series", () => {
  assert.deepEqual(groupRankingSeries([]), []);
});

test("uses the maximum recorded latency as the common scale", () => {
  assert.equal(
    getMaximumLatency([
      series("semantic", null, 2100),
      series("bm25", null, 8),
      series("hybrid_reranked", null, 2500),
    ]),
    2500,
  );
});

test("ignores unavailable latency when scaling", () => {
  assert.equal(
    getMaximumLatency([
      series("semantic", null, null),
      series("bm25", null, 8),
    ]),
    8,
  );
});

test("calculates proportional latency bar widths", () => {
  assert.equal(getLatencyFraction(100, 200), 0.5);
  assert.equal(getLatencyFraction(200, 200), 1);
});

test("preserves missing latency", () => {
  assert.equal(getLatencyFraction(null, 100), null);
});

test("preserves zero latency without dividing by zero", () => {
  assert.equal(getLatencyFraction(0, 0), 0);
  assert.equal(getLatencyFraction(0, 100), 0);
});

test("preserves both original comparison measurements", () => {
  const character = series("hybrid", "character", 50);
  const sectionAware = series(
    "hybrid",
    "section_aware",
    60,
  );

  const result = groupRankingSeries([
    character,
    sectionAware,
  ]);

  assert.deepEqual(
    result[0].measurements,
    [character, sectionAware],
  );
});
