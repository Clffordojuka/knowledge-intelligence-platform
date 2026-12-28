"use client";

import { useSyncExternalStore } from "react";

import {
  createBrowserPreferenceStorage,
} from "@/lib/preferences/browser-preference-storage";

import {
  createWorkspacePreferencesStore,
} from "@/lib/preferences/workspace-preferences";

const preferencesStore =
  createWorkspacePreferencesStore(
    createBrowserPreferenceStorage(),
  );

/**
 * Subscribe to browser-local workspace preferences.
 *
 * Server rendering uses a deterministic default snapshot.
 * Stored preferences are resolved during client hydration.
 */
export function useWorkspacePreferences() {
  const snapshot = useSyncExternalStore(
    preferencesStore.subscribe,
    preferencesStore.getSnapshot,
    preferencesStore.getServerSnapshot,
  );

  return {
    ...snapshot,
    setDocumentPageSize:
      preferencesStore.setDocumentPageSize,
    setHealthAutoRefresh:
      preferencesStore.setHealthAutoRefresh,
    reset: preferencesStore.reset,
  };
}
