import assert from "node:assert/strict";
import test from "node:test";

import {
  createWorkspacePreferencesStore,
  decodeWorkspacePreferences,
  deserializeWorkspacePreferences,
  serializeWorkspacePreferences,
  DEFAULT_WORKSPACE_PREFERENCES,
  DOCUMENT_PAGE_SIZES,
} from "../src/lib/preferences/workspace-preferences.ts";

function createFixture(initial = null) {
  let raw = initial;
  let reads = 0;
  let writes = 0;
  let failRead = false;
  let failWrite = false;

  const subscriptions = new Set();

  const adapter = {
    read() {
      reads += 1;

      if (failRead) {
        throw new Error("Storage unavailable");
      }

      return raw;
    },

    write(value) {
      if (failWrite) {
        throw new Error("Storage write failed");
      }

      writes += 1;
      raw = value;
    },

    subscribe(listener) {
      subscriptions.add(listener);

      return () => subscriptions.delete(listener);
    },
  };

  return {
    adapter,
    store: createWorkspacePreferencesStore(adapter),

    get raw() {
      return raw;
    },

    get reads() {
      return reads;
    },

    get writes() {
      return writes;
    },

    get subscriptionCount() {
      return subscriptions.size;
    },

    blockReads() {
      failRead = true;
    },

    blockWrites() {
      failWrite = true;
    },

    externalChange(value) {
      raw = value;

      for (const listener of subscriptions) {
        listener();
      }
    },
  };
}

test("preserves existing workspace defaults", () => {
  assert.deepEqual(
    DEFAULT_WORKSPACE_PREFERENCES,
    {
      documentPageSize: 10,
      healthAutoRefresh: false,
    },
  );

  assert.deepEqual(DOCUMENT_PAGE_SIZES, [10, 20, 50]);
});

test("decodes valid versioned preferences", () => {
  assert.deepEqual(
    decodeWorkspacePreferences({
      version: 1,
      documentPageSize: 50,
      healthAutoRefresh: true,
    }),
    {
      documentPageSize: 50,
      healthAutoRefresh: true,
    },
  );
});

test("normalizes invalid preference fields independently", () => {
  assert.deepEqual(
    decodeWorkspacePreferences({
      version: 1,
      documentPageSize: 500,
      healthAutoRefresh: true,
    }),
    {
      documentPageSize: 10,
      healthAutoRefresh: true,
    },
  );
});

test("does not coerce invalid stored types", () => {
  assert.deepEqual(
    decodeWorkspacePreferences({
      version: 1,
      documentPageSize: "20",
      healthAutoRefresh: "true",
    }),
    DEFAULT_WORKSPACE_PREFERENCES,
  );
});

test("falls back for unsupported versions", () => {
  assert.deepEqual(
    decodeWorkspacePreferences({
      version: 99,
      documentPageSize: 50,
      healthAutoRefresh: true,
    }),
    DEFAULT_WORKSPACE_PREFERENCES,
  );
});

test("handles missing and malformed stored data", () => {
  for (const value of [null, "", "{", "null", "[]"]) {
    assert.deepEqual(
      deserializeWorkspacePreferences(value),
      DEFAULT_WORKSPACE_PREFERENCES,
    );
  }
});

test("does not retain unexpected preference fields", () => {
  const preferences = decodeWorkspacePreferences({
    version: 1,
    documentPageSize: 20,
    healthAutoRefresh: true,
    unexpected: "discarded",
  });

  assert.equal("unexpected" in preferences, false);

  assert.deepEqual(
    JSON.parse(serializeWorkspacePreferences(preferences)),
    {
      version: 1,
      documentPageSize: 20,
      healthAutoRefresh: true,
    },
  );
});

test("provides a stable server snapshot without reading storage", () => {
  const fixture = createFixture();

  const first = fixture.store.getServerSnapshot();

  assert.equal(first.persistence, "pending");
  assert.equal(fixture.reads, 0);
  assert.equal(first, fixture.store.getServerSnapshot());
});

test("loads persisted preferences with stable snapshots", () => {
  const fixture = createFixture(
    JSON.stringify({
      version: 1,
      documentPageSize: 20,
      healthAutoRefresh: true,
    }),
  );

  const first = fixture.store.getSnapshot();

  assert.equal(first.persistence, "local");
  assert.equal(first.preferences.documentPageSize, 20);
  assert.equal(first.preferences.healthAutoRefresh, true);
  assert.equal(first, fixture.store.getSnapshot());
});

test("persists changes and preserves independent preferences", () => {
  const fixture = createFixture();

  fixture.store.setDocumentPageSize(50);
  fixture.store.setHealthAutoRefresh(true);

  const recreated = createWorkspacePreferencesStore(
    fixture.adapter,
  ).getSnapshot();

  assert.deepEqual(recreated.preferences, {
    documentPageSize: 50,
    healthAutoRefresh: true,
  });

  assert.equal(recreated.persistence, "local");
});

test("rejects unsupported runtime updates", () => {
  const fixture = createFixture();

  assert.throws(
    () => fixture.store.setDocumentPageSize(15),
    TypeError,
  );

  assert.throws(
    () => fixture.store.setHealthAutoRefresh("true"),
    TypeError,
  );

  assert.equal(fixture.writes, 0);
});

test("avoids unnecessary writes for unchanged preferences", () => {
  const fixture = createFixture();

  fixture.store.setDocumentPageSize(10);
  fixture.store.setHealthAutoRefresh(false);

  assert.equal(fixture.writes, 0);
});

test("notifies subscribers when preferences change", () => {
  const fixture = createFixture();
  let notifications = 0;

  const unsubscribe = fixture.store.subscribe(() => {
    notifications += 1;
  });

  notifications = 0;

  fixture.store.setDocumentPageSize(20);

  assert.equal(notifications, 1);
  assert.equal(
    fixture.store.getSnapshot().preferences.documentPageSize,
    20,
  );

  unsubscribe();

  assert.equal(fixture.subscriptionCount, 0);
});

test("synchronizes external storage changes", () => {
  const fixture = createFixture();

  const unsubscribe = fixture.store.subscribe(() => {});

  fixture.externalChange(JSON.stringify({
    version: 1,
    documentPageSize: 50,
    healthAutoRefresh: true,
  }));

  assert.deepEqual(
    fixture.store.getSnapshot().preferences,
    {
      documentPageSize: 50,
      healthAutoRefresh: true,
    },
  );

  fixture.externalChange(null);

  assert.deepEqual(
    fixture.store.getSnapshot().preferences,
    DEFAULT_WORKSPACE_PREFERENCES,
  );

  unsubscribe();
});

test("falls back when storage reads fail", () => {
  const fixture = createFixture();

  fixture.blockReads();

  assert.equal(
    fixture.store.getSnapshot().persistence,
    "memory",
  );

  assert.deepEqual(
    fixture.store.getSnapshot().preferences,
    DEFAULT_WORKSPACE_PREFERENCES,
  );
});

test("preserves in-memory updates when persistence fails", () => {
  const fixture = createFixture();

  fixture.blockWrites();

  fixture.store.setDocumentPageSize(50);

  assert.equal(
    fixture.store.getSnapshot().persistence,
    "memory",
  );

  const unsubscribe = fixture.store.subscribe(() => {});

  assert.equal(
    fixture.store.getSnapshot().preferences.documentPageSize,
    50,
  );

  unsubscribe();
});

test("resets and persists only workspace preferences", () => {
  const fixture = createFixture();

  fixture.store.setDocumentPageSize(50);
  fixture.store.setHealthAutoRefresh(true);
  fixture.store.reset();

  assert.deepEqual(
    fixture.store.getSnapshot().preferences,
    DEFAULT_WORKSPACE_PREFERENCES,
  );

  assert.deepEqual(
    JSON.parse(fixture.raw),
    {
      version: 1,
      documentPageSize: 10,
      healthAutoRefresh: false,
    },
  );
});
