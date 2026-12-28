export const WORKSPACE_PREFERENCES_KEY =
  "kip-workspace-preferences";

export const WORKSPACE_PREFERENCES_VERSION = 1;

export const DOCUMENT_PAGE_SIZES = [10, 20, 50] as const;

export type DocumentPageSize =
  (typeof DOCUMENT_PAGE_SIZES)[number];

export type WorkspacePreferences = Readonly<{
  documentPageSize: DocumentPageSize;
  healthAutoRefresh: boolean;
}>;

export type PreferencePersistence =
  | "pending"
  | "local"
  | "memory";

export type PreferenceSnapshot = Readonly<{
  preferences: WorkspacePreferences;
  persistence: PreferencePersistence;
}>;

export interface PreferenceStorageAdapter {
  read(): string | null;
  write(value: string): void;
  subscribe?(listener: () => void): () => void;
}

export const DEFAULT_WORKSPACE_PREFERENCES: WorkspacePreferences =
  Object.freeze({
    documentPageSize: 10,
    healthAutoRefresh: false,
  });

const SERVER_SNAPSHOT: PreferenceSnapshot = Object.freeze({
  preferences: DEFAULT_WORKSPACE_PREFERENCES,
  persistence: "pending",
});

export function isDocumentPageSize(
  value: unknown,
): value is DocumentPageSize {
  return DOCUMENT_PAGE_SIZES.some(
    (size) => size === value,
  );
}

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value)
  );
}

export function decodeWorkspacePreferences(
  value: unknown,
): WorkspacePreferences {
  if (
    !isRecord(value) ||
    value.version !== WORKSPACE_PREFERENCES_VERSION
  ) {
    return DEFAULT_WORKSPACE_PREFERENCES;
  }

  return Object.freeze({
    documentPageSize:
      isDocumentPageSize(value.documentPageSize)
        ? value.documentPageSize
        : DEFAULT_WORKSPACE_PREFERENCES.documentPageSize,

    healthAutoRefresh:
      typeof value.healthAutoRefresh === "boolean"
        ? value.healthAutoRefresh
        : DEFAULT_WORKSPACE_PREFERENCES.healthAutoRefresh,
  });
}

export function deserializeWorkspacePreferences(
  value: string | null,
): WorkspacePreferences {
  if (value === null) {
    return DEFAULT_WORKSPACE_PREFERENCES;
  }

  try {
    return decodeWorkspacePreferences(JSON.parse(value));
  } catch {
    return DEFAULT_WORKSPACE_PREFERENCES;
  }
}

export function serializeWorkspacePreferences(
  preferences: WorkspacePreferences,
): string {
  return JSON.stringify({
    version: WORKSPACE_PREFERENCES_VERSION,
    documentPageSize: preferences.documentPageSize,
    healthAutoRefresh: preferences.healthAutoRefresh,
  });
}

function preferencesEqual(
  first: WorkspacePreferences,
  second: WorkspacePreferences,
): boolean {
  return (
    first.documentPageSize === second.documentPageSize &&
    first.healthAutoRefresh === second.healthAutoRefresh
  );
}

export function createWorkspacePreferencesStore(
  adapter: PreferenceStorageAdapter,
) {
  let snapshot = SERVER_SNAPSHOT;

  const listeners = new Set<() => void>();

  let unsubscribeExternal: (() => void) | undefined;

  function publish(
    preferences: WorkspacePreferences,
    persistence: PreferencePersistence,
  ) {
    if (
      preferencesEqual(snapshot.preferences, preferences) &&
      snapshot.persistence === persistence
    ) {
      return;
    }

    snapshot = Object.freeze({
      preferences: Object.freeze({ ...preferences }),
      persistence,
    });

    for (const listener of [...listeners]) {
      listener();
    }
  }

  function loadFromStorage() {
    let raw: string | null;

    try {
      raw = adapter.read();
    } catch {
      publish(snapshot.preferences, "memory");
      return;
    }

    publish(
      deserializeWorkspacePreferences(raw),
      "local",
    );
  }

  function getSnapshot(): PreferenceSnapshot {
    if (snapshot.persistence === "pending") {
      loadFromStorage();
    }

    return snapshot;
  }

  function getServerSnapshot(): PreferenceSnapshot {
    return SERVER_SNAPSHOT;
  }

  function subscribe(listener: () => void) {
    const firstSubscriber = listeners.size === 0;

    listeners.add(listener);

    if (firstSubscriber) {
      unsubscribeExternal =
        adapter.subscribe?.(loadFromStorage);

      if (snapshot.persistence !== "memory") {
        loadFromStorage();
      }
    }

    return () => {
      listeners.delete(listener);

      if (listeners.size === 0) {
        unsubscribeExternal?.();
        unsubscribeExternal = undefined;
      }
    };
  }

  function persist(
    preferences: WorkspacePreferences,
    force = false,
  ) {
    const current = getSnapshot();

    if (
      !force &&
      current.persistence === "local" &&
      preferencesEqual(current.preferences, preferences)
    ) {
      return;
    }

    let persistence: PreferencePersistence = "local";

    try {
      adapter.write(
        serializeWorkspacePreferences(preferences),
      );
    } catch {
      persistence = "memory";
    }

    publish(preferences, persistence);
  }

  function setDocumentPageSize(value: DocumentPageSize) {
    if (!isDocumentPageSize(value)) {
      throw new TypeError("Unsupported document page size.");
    }

    persist({
      ...getSnapshot().preferences,
      documentPageSize: value,
    });
  }

  function setHealthAutoRefresh(value: boolean) {
    if (typeof value !== "boolean") {
      throw new TypeError("Invalid health refresh preference.");
    }

    persist({
      ...getSnapshot().preferences,
      healthAutoRefresh: value,
    });
  }

  function reset() {
    persist(DEFAULT_WORKSPACE_PREFERENCES, true);
  }

  return {
    getSnapshot,
    getServerSnapshot,
    subscribe,
    setDocumentPageSize,
    setHealthAutoRefresh,
    reset,
  };
}
