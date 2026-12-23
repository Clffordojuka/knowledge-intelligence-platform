import assert from "node:assert/strict";
import test from "node:test";

import {
  parseAnswerBlocks,
  parseCitationReferences,
} from "../src/lib/assistant/answer-format.ts";

test("preserves paragraphs and line breaks", () => {
  assert.deepEqual(
    parseAnswerBlocks("First line.\r\nSecond line.\r\n\r\nNext paragraph."),
    [
      {
        kind: "paragraph",
        text: "First line.\nSecond line.",
      },
      {
        kind: "paragraph",
        text: "Next paragraph.",
      },
    ],
  );
});

test("recognizes standalone headings", () => {
  assert.deepEqual(
    parseAnswerBlocks("## Requirements\n\nProvide identification."),
    [
      {
        kind: "heading",
        level: 2,
        text: "Requirements",
      },
      {
        kind: "paragraph",
        text: "Provide identification.",
      },
    ],
  );
});

test("recognizes unordered answer lists", () => {
  assert.deepEqual(
    parseAnswerBlocks("- Identity card\n- Passport"),
    [{
      kind: "list",
      ordered: false,
      items: [
        { marker: "-", text: "Identity card" },
        { marker: "-", text: "Passport" },
      ],
    }],
  );
});

test("preserves explicit ordered-list numbering", () => {
  assert.deepEqual(
    parseAnswerBlocks("2. Review documents\n5. Approve application"),
    [{
      kind: "list",
      ordered: true,
      items: [
        { marker: "2.", text: "Review documents" },
        { marker: "5.", text: "Approve application" },
      ],
    }],
  );
});

test("preserves mixed or nested formatting literally", () => {
  for (const text of [
    "Requirements:\n- Identity card",
    "- First\n  - Nested",
    "1. First\n- Second",
  ]) {
    assert.deepEqual(
      parseAnswerBlocks(text),
      [{ kind: "paragraph", text }],
    );
  }
});

test("preserves fenced content without interpreting it", () => {
  const text = "Example:\n```\n[C1]\n```";

  assert.deepEqual(
    parseAnswerBlocks(text),
    [{ kind: "literal", text }],
  );
});

test("preserves HTML-like text rather than interpreting markup", () => {
  const text = "<script>alert('test')</script>";

  assert.deepEqual(
    parseAnswerBlocks(text),
    [{ kind: "paragraph", text }],
  );
});

test("returns no blocks for blank answers", () => {
  assert.deepEqual(parseAnswerBlocks(" \n "), []);
});

test("recognizes an explicit verified citation", () => {
  assert.deepEqual(
    parseCitationReferences("Supported claim [C4].", ["C4"]),
    [
      { kind: "text", text: "Supported claim [" },
      {
        kind: "citation",
        text: "C4",
        citationId: "C4",
      },
      { kind: "text", text: "]." },
    ],
  );
});

test("recognizes grouped verified citations", () => {
  const segments = parseCitationReferences(
    "Supported claim [C4, C7].",
    ["C4", "C7"],
  );

  assert.deepEqual(
    segments
      .filter((segment) => segment.kind === "citation")
      .map((segment) => segment.citationId),
    ["C4", "C7"],
  );
});

test("recognizes adjacent and repeated citation markers", () => {
  const segments = parseCitationReferences(
    "[C4][C7] More evidence [C4].",
    ["C4", "C7"],
  );

  assert.deepEqual(
    segments
      .filter((segment) => segment.kind === "citation")
      .map((segment) => segment.citationId),
    ["C4", "C7", "C4"],
  );
});

test("preserves unknown and invalid citation markers", () => {
  const text = "Claims [C99] [C0] [c4] [C04].";

  assert.deepEqual(
    parseCitationReferences(text, ["C4"]),
    [{ kind: "text", text }],
  );
});

test("preserves mixed valid and unknown citation groups", () => {
  const text = "Claim [C4, C99].";

  assert.deepEqual(
    parseCitationReferences(text, ["C4"]),
    [{ kind: "text", text }],
  );
});

test("does not invent references from bare citation identifiers", () => {
  const text = "The code C4 appears in this policy.";

  assert.deepEqual(
    parseCitationReferences(text, ["C4"]),
    [{ kind: "text", text }],
  );
});

test("does not link citations when no verified sources exist", () => {
  const text = "Insufficient evidence [C4].";

  assert.deepEqual(
    parseCitationReferences(text, []),
    [{ kind: "text", text }],
  );
});

test("preserves exact text and punctuation around citations", () => {
  const text = "Claim (C4,  C7).\nAnother claim [C4].";

  const segments = parseCitationReferences(
    text,
    ["C4", "C7"],
  );

  assert.equal(
    segments.map((segment) => segment.text).join(""),
    text,
  );

  assert.deepEqual(
    segments
      .filter((segment) => segment.kind === "citation")
      .map((segment) => segment.citationId),
    ["C4", "C7", "C4"],
  );
});
