import assert from "node:assert/strict";
import test from "node:test";

import {
  createBrowserPreferenceStorage,
} from "../src/lib/preferences/browser-preference-storage.ts";

import {
  WORKSPACE_PREFERENCES_KEY,
  createWorkspacePreferencesStore,
} from "../src/lib/preferences/workspace-preferences.ts";

function createFakeBrowser() {
  const entries = new Map();
  const listeners = new Set();

  const localStorage = {
    getItem(key) {
      return entries.get(key) ?? null;
    },

    setItem(key, value) {
      entries.set(key, String(value));
    },

    clear() {
      entries.clear();
    },
  };

  const browser = {
    localStorage,

    addEventListener(type, listener) {
      assert.equal(type, "storage");
      listeners.add(listener);
    },

    removeEventListener(type, listener) {
      assert.equal(type, "storage");
      listeners.delete(listener);
    },
  };

  return {
    browser,
    localStorage,

    emit(event) {
      for (const listener of listeners) {
        listener(event);
      }
    },

    listenerCount() {
      return listeners.size;
    },
  };
}

test("creates the adapter without accessing browser globals", () => {
  let accesses = 0;

  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(() => {
    accesses += 1;
    return fake.browser;
  });

  assert.equal(accesses, 0);
  assert.equal(adapter.read(), null);
  assert.equal(accesses, 1);
});

test("reads and writes the dedicated preference key", () => {
  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  adapter.write("stored-value");

  assert.equal(adapter.read(), "stored-value");

  assert.equal(
    fake.localStorage.getItem(WORKSPACE_PREFERENCES_KEY),
    "stored-value",
  );
});

test("does not modify existing theme preferences", () => {
  const fake = createFakeBrowser();

  fake.localStorage.setItem("kip-theme", "dark");

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  adapter.write("workspace-value");

  assert.equal(
    fake.localStorage.getItem("kip-theme"),
    "dark",
  );
});

test("responds to relevant local storage events", () => {
  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  let notifications = 0;

  const unsubscribe = adapter.subscribe(() => {
    notifications += 1;
  });

  fake.emit({
    key: WORKSPACE_PREFERENCES_KEY,
    storageArea: fake.localStorage,
  });

  assert.equal(notifications, 1);

  unsubscribe();
});

test("ignores unrelated storage keys and storage areas", () => {
  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  let notifications = 0;

  const unsubscribe = adapter.subscribe(() => {
    notifications += 1;
  });

  fake.emit({
    key: "kip-theme",
    storageArea: fake.localStorage,
  });

  fake.emit({
    key: WORKSPACE_PREFERENCES_KEY,
    storageArea: {},
  });

  assert.equal(notifications, 0);

  unsubscribe();
});

test("responds to local storage clearing", () => {
  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  let notifications = 0;

  const unsubscribe = adapter.subscribe(() => {
    notifications += 1;
  });

  fake.emit({
    key: null,
    storageArea: fake.localStorage,
  });

  assert.equal(notifications, 1);

  unsubscribe();
});

test("removes storage listeners when unsubscribed", () => {
  const fake = createFakeBrowser();

  const adapter = createBrowserPreferenceStorage(
    () => fake.browser,
  );

  let notifications = 0;

  const unsubscribe = adapter.subscribe(() => {
    notifications += 1;
  });

  assert.equal(fake.listenerCount(), 1);

  unsubscribe();

  assert.equal(fake.listenerCount(), 0);

  fake.emit({
    key: WORKSPACE_PREFERENCES_KEY,
    storageArea: fake.localStorage,
  });

  assert.equal(notifications, 0);
});

test("synchronizes preference changes between store instances", () => {
  const fake = createFakeBrowser();

  const first = createWorkspacePreferencesStore(
    createBrowserPreferenceStorage(() => fake.browser),
  );

  const second = createWorkspacePreferencesStore(
    createBrowserPreferenceStorage(() => fake.browser),
  );

  const unsubscribe = second.subscribe(() => {});

  first.setDocumentPageSize(50);
  first.setHealthAutoRefresh(true);

  fake.emit({
    key: WORKSPACE_PREFERENCES_KEY,
    storageArea: fake.localStorage,
  });

  assert.equal(
    second.getSnapshot().preferences.documentPageSize,
    50,
  );

  assert.equal(
    second.getSnapshot().preferences.healthAutoRefresh,
    true,
  );

  unsubscribe();
});

test("handles inaccessible browser storage through the store", () => {
  const adapter = createBrowserPreferenceStorage(() => ({
    get localStorage() {
      throw new Error("Storage unavailable");
    },
  }));

  const store = createWorkspacePreferencesStore(adapter);

  assert.equal(
    store.getSnapshot().persistence,
    "memory",
  );

  store.setDocumentPageSize(20);

  assert.equal(
    store.getSnapshot().preferences.documentPageSize,
    20,
  );

  assert.equal(
    store.getSnapshot().persistence,
    "memory",
  );
});
