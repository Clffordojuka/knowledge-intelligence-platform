import test from "node:test";
import assert from "node:assert/strict";

import {
  formatConfigurationValue,
  answerQualityConfigurationRows,
  retrievalConfigurationRows,
  formatDefinitionLabel,
  definitionRows,
} from "../src/lib/analytics/methodology-format.ts";

test("formats enabled and disabled configuration values", () => {
  assert.equal(formatConfigurationValue(true), "Yes");
  assert.equal(formatConfigurationValue(false), "No");
});

test("preserves zero-valued configuration", () => {
  assert.equal(formatConfigurationValue(0), "0");
});

test("does not fabricate unavailable configuration values", () => {
  assert.equal(formatConfigurationValue(null), null);
  assert.equal(formatConfigurationValue(undefined), null);
});

test("formats character budgets", () => {
  assert.equal(formatConfigurationValue(12000), "12,000");
});

test("preserves model identifiers", () => {
  assert.equal(
    formatConfigurationValue("BAAI/bge-small-en-v1.5"),
    "BAAI/bge-small-en-v1.5",
  );
});

test("preserves answer quality configuration measurements", () => {
  const rows = answerQualityConfigurationRows({
    retrieval_limit: 10,
    semantic_weight: 1.0,
    bm25_weight: 0.5,
    rerank: false,
    expansion_before: 0,
    max_context_chars: 12000,
  });

  assert.deepEqual(rows, [
    { label: "Retrieval limit", value: "10" },
    { label: "Semantic weight", value: "1" },
    { label: "BM25 weight", value: "0.5" },
    { label: "Reranking enabled", value: "No" },
    { label: "Preceding chunks", value: "0" },
    { label: "Maximum context (characters)", value: "12,000" },
  ]);
});

test("omits unavailable answer quality configuration", () => {
  assert.deepEqual(answerQualityConfigurationRows(null), []);

  assert.deepEqual(
    answerQualityConfigurationRows({
      retrieval_limit: null,
      rerank: null,
    }),
    [],
  );
});

test("preserves repeated trial methodology configuration", () => {
  assert.deepEqual(
    retrievalConfigurationRows({
      warmup_runs_per_strategy: 1,
      measured_trials_per_strategy: 5,
      random_seed: 42,
      randomized_order: true,
    }),
    [
      { label: "Warm-up runs per strategy", value: "1" },
      { label: "Measured trials per strategy", value: "5" },
      { label: "Random seed", value: "42" },
      { label: "Randomized execution order", value: "Yes" },
    ],
  );
});

test("handles missing retrieval experiment configuration", () => {
  assert.deepEqual(retrievalConfigurationRows(null), []);
});

test("preserves established metric names", () => {
  assert.equal(formatDefinitionLabel("mrr"), "MRR");
  assert.equal(formatDefinitionLabel("ndcg_at_k"), "nDCG@K");
  assert.equal(
    formatDefinitionLabel("lexical_fact_coverage"),
    "Lexical fact coverage",
  );
});

test("formats a previously unrecognized definition label", () => {
  assert.equal(
    formatDefinitionLabel("semantic_correctness"),
    "Semantic correctness",
  );
});

test("preserves recorded metric definition text", () => {
  assert.deepEqual(
    definitionRows({
      evidence_coverage: "Recorded evidence coverage definition.",
    }),
    [{
      label: "Evidence coverage",
      value: "Recorded evidence coverage definition.",
    }],
  );
});

test("handles unavailable metric definitions", () => {
  assert.deepEqual(definitionRows({}), []);
});
