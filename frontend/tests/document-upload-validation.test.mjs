import assert from "node:assert/strict";
import test from "node:test";

import {
  DOCUMENT_UPLOAD_ACCEPT,
  MAX_DOCUMENT_UPLOAD_BYTES,
  validateDocumentUpload,
} from "../src/lib/documents/upload-validation.ts";

test("accepts PDF and TXT documents", () => {
  assert.equal(
    validateDocumentUpload({ name: "policy.pdf", size: 100 }),
    null,
  );

  assert.equal(
    validateDocumentUpload({ name: "policy.txt", size: 100 }),
    null,
  );

  assert.equal(DOCUMENT_UPLOAD_ACCEPT, ".pdf,.txt");
});

test("accepts case-insensitive supported extensions", () => {
  for (const name of ["policy.PDF", "policy.TXT", "policy.Pdf"]) {
    assert.equal(
      validateDocumentUpload({ name, size: 100 }),
      null,
    );
  }
});

test("rejects missing filenames", () => {
  assert.match(
    validateDocumentUpload({ name: "", size: 100 }),
    /filename/i,
  );
});

test("rejects unsupported document extensions", () => {
  for (const name of ["policy.docx", "policy.exe", "policy", ".pdf"]) {
    assert.match(
      validateDocumentUpload({ name, size: 100 }),
      /only pdf and txt/i,
    );
  }
});

test("rejects empty documents", () => {
  assert.match(
    validateDocumentUpload({ name: "empty.txt", size: 0 }),
    /empty/i,
  );
});

test("accepts a document exactly at the byte limit", () => {
  assert.equal(MAX_DOCUMENT_UPLOAD_BYTES, 10485760);

  assert.equal(
    validateDocumentUpload({
      name: "policy.pdf",
      size: MAX_DOCUMENT_UPLOAD_BYTES,
    }),
    null,
  );
});

test("rejects a document one byte over the limit", () => {
  assert.match(
    validateDocumentUpload({
      name: "policy.pdf",
      size: MAX_DOCUMENT_UPLOAD_BYTES + 1,
    }),
    /maximum upload size/i,
  );
});
