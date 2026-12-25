import test from "node:test";
import assert from "node:assert/strict";

import {
  listEvidenceMetricOptions,
  resolveEvidenceMetric,
  readEvidenceMetric,
  groupEvidenceConditions,
  groupEvidenceSeries,
  getEvidenceMaximumLatency,
} from "../src/lib/analytics/evidence-presentation.ts";

function measurement(overrides = {}) {
  return {
    strategy: "semantic",
    chunking_variant: "character",
    condition: "retrieved_chunks",
    assembly_budget_characters: null,
    metrics: {
      recall_at_chunk_cutoffs: [
        { cutoff: 10, value: 0.9 },
        { cutoff: 5, value: 0.8 },
      ],
      hit_rate_at_chunk_cutoffs: [
        { cutoff: 5, value: 1 },
      ],
      recall_at_character_budgets: [
        { character_budget: 2000, value: 0.7 },
      ],
      mean_reciprocal_rank: 0.85,
    },
    latency: {
      mean_latency_ms: 120,
    },
    ...overrides,
  };
}

test("derives metric options from recorded measurements", () => {
  const options = listEvidenceMetricOptions([measurement()]);

  assert.deepEqual(options.map((option) => option.id), [
    "recall-chunks-5",
    "recall-chunks-10",
    "recall-characters-2000",
    "hit-chunks-5",
    "evidence-mrr",
  ]);
});

test("deduplicates metric options across comparison variants", () => {
  const options = listEvidenceMetricOptions([
    measurement(),
    measurement({ chunking_variant: "section_aware" }),
  ]);

  assert.equal(options.length, 5);
});

test("selects the first recorded metric by default", () => {
  const options = listEvidenceMetricOptions([measurement()]);

  assert.equal(
    resolveEvidenceMetric(options, null).id,
    "recall-chunks-5",
  );
});

test("preserves an explicit valid metric selection", () => {
  const options = listEvidenceMetricOptions([measurement()]);

  assert.equal(
    resolveEvidenceMetric(options, "evidence-mrr").id,
    "evidence-mrr",
  );
});

test("falls back when a metric selection is unavailable", () => {
  const options = listEvidenceMetricOptions([measurement()]);

  assert.equal(
    resolveEvidenceMetric(options, "unknown-metric").id,
    "recall-chunks-5",
  );
});

test("returns no selection for empty measurements", () => {
  assert.deepEqual(listEvidenceMetricOptions([]), []);
  assert.equal(resolveEvidenceMetric([], null), null);
});

test("reads each distinct evidence metric correctly", () => {
  const item = measurement();
  const options = listEvidenceMetricOptions([item]);

  assert.deepEqual(
    options.map((option) => readEvidenceMetric(item, option)),
    [0.8, 0.9, 0.7, 1, 0.85],
  );
});

test("preserves a genuine zero score", () => {
  const item = measurement();

  item.metrics.recall_at_chunk_cutoffs[1].value = 0;

  const option = listEvidenceMetricOptions([item])[0];

  assert.equal(readEvidenceMetric(item, option), 0);
});

test("does not fabricate missing scores", () => {
  const item = measurement();

  const option = listEvidenceMetricOptions([item])[0];

  item.metrics.recall_at_chunk_cutoffs = [];

  assert.equal(readEvidenceMetric(item, option), null);
});

test("omits unrecorded evidence MRR", () => {
  const item = measurement();

  item.metrics.mean_reciprocal_rank = null;

  assert.equal(
    listEvidenceMetricOptions([item]).some(
      (option) => option.kind === "mrr",
    ),
    false,
  );
});

test("groups both chunking variants under their strategy", () => {
  const groups = groupEvidenceSeries([
    measurement({ chunking_variant: "section_aware" }),
    measurement(),
  ]);

  assert.equal(groups.length, 1);

  assert.deepEqual(
    groups[0].measurements.map(
      (item) => item.chunking_variant,
    ),
    ["character", "section_aware"],
  );
});

test("keeps distinct experimental conditions separate", () => {
  const groups = groupEvidenceConditions([
    measurement(),
    measurement({ condition: "expanded_context" }),
  ]);

  assert.equal(groups.length, 2);
  assert.equal(groups[0].label, "Retrieved chunks");
  assert.equal(groups[1].label, "Expanded context");
});

test("keeps distinct assembly budgets separate", () => {
  const groups = groupEvidenceConditions([
    measurement({
      condition: "assembled_context",
      assembly_budget_characters: 1000,
    }),
    measurement({
      condition: "assembled_context",
      assembly_budget_characters: 2000,
    }),
  ]);

  assert.equal(groups.length, 2);
  assert.notEqual(groups[0].id, groups[1].id);
});

test("uses the maximum recorded mean latency", () => {
  assert.equal(
    getEvidenceMaximumLatency([
      measurement(),
      measurement({ latency: null }),
      measurement({
        latency: { mean_latency_ms: 250 },
      }),
    ]),
    250,
  );
});

test("handles unavailable latency measurements", () => {
  assert.equal(
    getEvidenceMaximumLatency([
      measurement({ latency: null }),
    ]),
    0,
  );
});
