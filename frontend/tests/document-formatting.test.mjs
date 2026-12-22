import assert from "node:assert/strict";
import test from "node:test";

import {
  formatDocumentDate,
  formatDocumentDateTime,
  formatDocumentType,
  formatFileSize,
} from "../src/lib/documents/formatting.ts";

test("formats file sizes in bytes", () => {
  assert.equal(formatFileSize(0), "0 B");
  assert.equal(formatFileSize(708), "708 B");
  assert.equal(formatFileSize(1023), "1023 B");
});

test("formats file sizes in KB and MB", () => {
  assert.equal(formatFileSize(1024), "1.0 KB");
  assert.equal(formatFileSize(1536), "1.5 KB");
  assert.equal(formatFileSize(1048576), "1.0 MB");
  assert.equal(formatFileSize(2097152), "2.0 MB");
});

test("formats supported document types and preserves unknown types", () => {
  assert.equal(formatDocumentType("application/pdf"), "PDF");
  assert.equal(formatDocumentType("text/plain"), "TXT");
  assert.equal(
    formatDocumentType("application/octet-stream"),
    "application/octet-stream",
  );
});

test("formats document dates in UTC across timezone boundaries", () => {
  assert.equal(
    formatDocumentDate("2026-11-24T23:59:00-02:00"),
    "25 Nov 2026",
  );
});

test("formats document timestamps with UTC date and time", () => {
  const formatted = formatDocumentDateTime(
    "2026-11-24T23:59:00-02:00",
  );

  assert.ok(formatted.includes("25 Nov 2026"));
  assert.ok(formatted.includes("01:59"));
});
