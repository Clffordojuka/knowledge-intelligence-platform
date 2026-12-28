import {
  WORKSPACE_PREFERENCES_KEY,
} from "./workspace-preferences.ts";

import type {
  PreferenceStorageAdapter,
} from "./workspace-preferences.ts";

/**
 * Browser-specific persistence adapter.
 *
 * Browser globals are accessed lazily so that importing
 * this module is safe during server rendering.
 */
export function createBrowserPreferenceStorage(
  getWindow: () => Window = () => window,
): PreferenceStorageAdapter {
  return {
    read() {
      return getWindow().localStorage.getItem(
        WORKSPACE_PREFERENCES_KEY,
      );
    },

    write(value) {
      getWindow().localStorage.setItem(
        WORKSPACE_PREFERENCES_KEY,
        value,
      );
    },

    subscribe(listener) {
      const browser = getWindow();

      function handleStorage(event: StorageEvent) {
        if (
          event.key !== WORKSPACE_PREFERENCES_KEY &&
          event.key !== null
        ) {
          return;
        }

        try {
          if (event.storageArea !== browser.localStorage) {
            return;
          }
        } catch {
          return;
        }

        listener();
      }

      browser.addEventListener("storage", handleStorage);

      return () => {
        browser.removeEventListener(
          "storage",
          handleStorage,
        );
      };
    },
  };
}
