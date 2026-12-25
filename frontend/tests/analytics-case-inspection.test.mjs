import test from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_CASE_FILTERS,
  behaviorOutcome,
  behaviorOutcomeLabel,
  filterEvaluationCases,
  paginateEvaluationCases,
  resolveCaseSelection,
} from "../src/lib/analytics/case-inspection.ts";

function caseResult(overrides = {}) {
  return {
    case_id: "aq001",
    category: "direct_factual",
    difficulty: "easy",
    expected_behavior: "answerable",
    actual_status: "answered",
    behavior_correct: true,
    latency_ms: 3200,
    lexical_fact_coverage: 0.4,
    source_precision: 1,
    source_recall: 1,
    evidence_coverage: 1,
    citation_count: 2,
    expected_sources_found_count: 1,
    unexpected_sources_count: 0,
    missing_evidence_count: 0,
    ...overrides,
  };
}

const cases = [
  caseResult(),
  caseResult({
    case_id: "aq016",
    category: "cross_document",
    difficulty: "hard",
    behavior_correct: false,
  }),
  caseResult({
    case_id: "aq026",
    category: "ambiguous",
    difficulty: "hard",
    expected_behavior: "clarification_required",
    actual_status: "insufficient_evidence",
    behavior_correct: null,
    evidence_coverage: null,
  }),
];

test("preserves all cases with default filters", () => {
  assert.deepEqual(
    filterEvaluationCases(cases, DEFAULT_CASE_FILTERS),
    cases,
  );
});

test("searches case identifiers case insensitively", () => {
  const result = filterEvaluationCases(cases, {
    ...DEFAULT_CASE_FILTERS,
    search: "  AQ016  ",
  });

  assert.deepEqual(result.map((item) => item.case_id), [
    "aq016",
  ]);
});

test("supports partial case identifier searches", () => {
  assert.equal(
    filterEvaluationCases(cases, {
      ...DEFAULT_CASE_FILTERS,
      search: "aq0",
    }).length,
    3,
  );
});

test("filters by category", () => {
  const result = filterEvaluationCases(cases, {
    ...DEFAULT_CASE_FILTERS,
    category: "cross_document",
  });

  assert.equal(result[0].case_id, "aq016");
  assert.equal(result.length, 1);
});

test("filters by difficulty", () => {
  assert.equal(
    filterEvaluationCases(cases, {
      ...DEFAULT_CASE_FILTERS,
      difficulty: "hard",
    }).length,
    2,
  );
});

test("distinguishes matched mismatched and unassessed behavior", () => {
  assert.equal(behaviorOutcome(true), "matched");
  assert.equal(behaviorOutcome(false), "mismatched");
  assert.equal(behaviorOutcome(null), "unassessed");

  assert.equal(
    behaviorOutcomeLabel(null),
    "Not assessed",
  );
});

test("filters behavioral mismatches", () => {
  const result = filterEvaluationCases(cases, {
    ...DEFAULT_CASE_FILTERS,
    behavior: "mismatched",
  });

  assert.equal(result.length, 1);
  assert.equal(result[0].case_id, "aq016");
});

test("filters unassessed cases independently", () => {
  const result = filterEvaluationCases(cases, {
    ...DEFAULT_CASE_FILTERS,
    behavior: "unassessed",
  });

  assert.equal(result.length, 1);
  assert.equal(result[0].case_id, "aq026");
});

test("combines search and structured filters", () => {
  const result = filterEvaluationCases(cases, {
    search: "aq",
    category: "cross_document",
    difficulty: "hard",
    behavior: "mismatched",
  });

  assert.equal(result.length, 1);
  assert.equal(result[0].case_id, "aq016");
});

test("returns no cases when filters do not match", () => {
  assert.deepEqual(
    filterEvaluationCases(cases, {
      ...DEFAULT_CASE_FILTERS,
      search: "unknown",
    }),
    [],
  );
});

test("paginates evaluation cases without mutating the input", () => {
  const input = Array.from({ length: 30 }, (_, index) =>
    caseResult({
      case_id: `aq${String(index + 1).padStart(3, "0")}`,
    }),
  );

  const result = paginateEvaluationCases(input, 2);

  assert.equal(result.page, 2);
  assert.equal(result.pageCount, 3);
  assert.equal(result.items.length, 10);
  assert.equal(result.items[0].case_id, "aq011");
  assert.equal(input.length, 30);
});

test("clamps pagination to available pages", () => {
  assert.equal(paginateEvaluationCases(cases, 99).page, 1);
  assert.equal(paginateEvaluationCases(cases, -1).page, 1);
});

test("handles empty pagination", () => {
  const result = paginateEvaluationCases([], 3);

  assert.equal(result.page, 1);
  assert.equal(result.pageCount, 1);
  assert.deepEqual(result.items, []);
});

test("resolves valid explicit case selection", () => {
  assert.equal(
    resolveCaseSelection(cases, "aq016").case_id,
    "aq016",
  );
});

test("falls back to the first visible case", () => {
  assert.equal(
    resolveCaseSelection(cases, "missing").case_id,
    "aq001",
  );
});

test("returns no selection when there are no cases", () => {
  assert.equal(resolveCaseSelection([], null), null);
});
