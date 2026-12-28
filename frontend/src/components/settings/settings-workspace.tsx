"use client";

import type { ReactNode } from "react";

import {
  Monitor,
  Moon,
  RefreshCw,
  Sun,
} from "lucide-react";

import Link from "next/link";
import { useTheme } from "next-themes";

import { PageHeader } from "@/components/page-header";
import { PageContent } from "@/components/page-content";
import { Button } from "@/components/ui/button";

import {
  useWorkspacePreferences,
} from "@/hooks/use-workspace-preferences";

import {
  usePlatformInformation,
} from "@/hooks/use-platform-information";

import {
  formatHealthTimestamp,
} from "@/lib/health/health-presentation";

import {
  DEFAULT_WORKSPACE_PREFERENCES,
  DOCUMENT_PAGE_SIZES,
  isDocumentPageSize,
} from "@/lib/preferences/workspace-preferences";

import {
  PLATFORM_GATEWAY,
} from "@/lib/settings/platform-information";

import type {
  PlatformInformation,
} from "@/lib/settings/platform-information";

const THEME_OPTIONS = [
  {
    value: "light",
    label: "Light",
    icon: Sun,
  },
  {
    value: "dark",
    label: "Dark",
    icon: Moon,
  },
  {
    value: "system",
    label: "System",
    icon: Monitor,
  },
] as const;

const CONNECTION_STATES: Record<
  PlatformInformation["state"],
  {
    label: string;
    className: string;
  }
> = {
  not_checked: {
    label: "Not checked",
    className:
      "border-border bg-muted text-muted-foreground",
  },
  checking: {
    label: "Checking",
    className:
      "border-border bg-muted text-muted-foreground",
  },
  verified: {
    label: "Verified",
    className:
      "border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  },
  unavailable: {
    label: "Unverified",
    className:
      "border-amber-500/20 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  },
};

function SettingsSection({
  headingId,
  title,
  description,
  children,
}: {
  headingId: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-labelledby={headingId}
      className="min-w-0 rounded-xl border bg-card text-card-foreground shadow-sm"
    >
      <div className="space-y-1.5 border-b p-4 sm:p-6">
        <h2
          id={headingId}
          className="font-semibold tracking-tight"
        >
          {title}
        </h2>

        <p className="text-sm leading-relaxed text-muted-foreground">
          {description}
        </p>
      </div>

      <div className="min-w-0 space-y-5 p-4 sm:p-6">
        {children}
      </div>
    </section>
  );
}

function AppearanceSettings({
  ready,
}: {
  ready: boolean;
}) {
  const { theme, setTheme } = useTheme();

  return (
    <SettingsSection
      headingId="appearance-settings-heading"
      title="Appearance"
      description="Choose how the application looks on this device."
    >
      <fieldset disabled={!ready}>
        <legend className="mb-3 text-sm font-medium">
          Color theme
        </legend>

        <div className="grid grid-cols-3 gap-2 sm:gap-3">
          {THEME_OPTIONS.map((option) => {
            const Icon = option.icon;

            const selected =
              ready && theme === option.value;

            return (
              <label
                key={option.value}
                className={[
                  "flex min-w-0 cursor-pointer flex-col items-center",
                  "justify-center gap-2 rounded-xl border p-3",
                  "transition-colors hover:bg-muted/50",
                  "focus-within:ring-2 focus-within:ring-ring",
                  "has-disabled:cursor-not-allowed has-disabled:opacity-50",
                  "sm:flex-row sm:justify-start sm:p-4",
                  selected
                    ? "border-primary bg-muted"
                    : "border-border",
                ].join(" ")}
              >
                <input
                  type="radio"
                  name="workspace-theme"
                  value={option.value}
                  checked={selected}
                  onChange={() => setTheme(option.value)}
                  className="sr-only"
                />

                <Icon
                  aria-hidden="true"
                  className="size-5 shrink-0"
                />

                <span className="text-sm font-medium">
                  {option.label}
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <p className="text-xs leading-relaxed text-muted-foreground">
        System follows your device appearance preference.
      </p>
    </SettingsSection>
  );
}

function PlatformField({
  label,
  value,
  monospaced = false,
}: {
  label: string;
  value: string;
  monospaced?: boolean;
}) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-sm text-muted-foreground">
        {label}
      </dt>

      <dd
        className={[
          "break-words text-sm font-medium",
          monospaced ? "font-mono" : "",
        ].join(" ")}
      >
        {value}
      </dd>
    </div>
  );
}

function PlatformInformationSettings() {
  const {
    information,
    isChecking,
    checkConnection,
  } = usePlatformInformation();

  const status = CONNECTION_STATES[information.state];

  const verified =
    information.state === "verified"
      ? information
      : undefined;

  return (
    <SettingsSection
      headingId="platform-information-heading"
      title="Platform information"
      description="Verify the public service metadata for the connected backend."
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium">
          Backend connection
        </p>

        <span
          role="status"
          aria-live="polite"
          className={[
            "inline-flex items-center gap-2 rounded-full",
            "border px-3 py-1 text-xs font-medium",
            status.className,
          ].join(" ")}
        >
          <span
            aria-hidden="true"
            className={[
              "size-1.5 rounded-full bg-current",
              isChecking
                ? "animate-pulse motion-reduce:animate-none"
                : "",
            ].join(" ")}
          />

          {status.label}
        </span>
      </div>

      <dl className="grid min-w-0 grid-cols-1 gap-5 sm:grid-cols-2">
        <PlatformField
          label="Service"
          value={verified?.service ?? "Not verified"}
        />

        <PlatformField
          label="Environment"
          value={verified?.environment ?? "Not verified"}
        />

        <PlatformField
          label="Application gateway"
          value={PLATFORM_GATEWAY}
          monospaced
        />

        <PlatformField
          label="Verified at"
          value={
            verified
              ? formatHealthTimestamp(verified.checkedAt)
              : "Not verified"
          }
        />
      </dl>

      {information.state === "unavailable" && (
        <div
          role="alert"
          className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-sm"
        >
          <p className="font-medium">
            Connection verification failed
          </p>

          <p className="mt-1 leading-relaxed text-muted-foreground">
            The backend metadata could not be verified.
            Try again or inspect System Health for diagnostics.
          </p>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t pt-4">
        <Button
          type="button"
          variant="outline"
          disabled={isChecking}
          onClick={() => void checkConnection()}
        >
          <RefreshCw
            aria-hidden="true"
            className={[
              "size-4",
              isChecking
                ? "animate-spin motion-reduce:animate-none"
                : "",
            ].join(" ")}
          />

          {isChecking
            ? "Checking connection..."
            : "Check connection"}
        </Button>

        <Link
          href="/admin/health"
          className="rounded-sm text-sm font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-ring"
        >
          View System Health
        </Link>
      </div>
    </SettingsSection>
  );
}

export function SettingsWorkspace() {
  const {
    preferences,
    persistence,
    setDocumentPageSize,
    setHealthAutoRefresh,
    reset,
  } = useWorkspacePreferences();

  const preferencesReady =
    persistence !== "pending";

  const hasDefaultPreferences =
    preferences.documentPageSize ===
      DEFAULT_WORKSPACE_PREFERENCES.documentPageSize &&
    preferences.healthAutoRefresh ===
      DEFAULT_WORKSPACE_PREFERENCES.healthAutoRefresh;

  return (
    <>
      <PageHeader
        title="Settings"
        description="Manage workspace preferences and inspect application information."
      />

      <PageContent className="min-w-0 flex-1">
        <div className="mx-auto w-full max-w-5xl space-y-6">
          <AppearanceSettings ready={preferencesReady} />

          <SettingsSection
            headingId="workspace-preferences-heading"
            title="Workspace preferences"
            description="Customize the Knowledge Sources and System Health workspaces."
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <label
                  htmlFor="documents-per-page"
                  className="text-sm font-medium"
                >
                  Documents per page
                </label>

                <p
                  id="documents-per-page-description"
                  className="text-sm text-muted-foreground"
                >
                  Number of documents displayed in Knowledge Sources.
                </p>
              </div>

              <select
                id="documents-per-page"
                aria-describedby="documents-per-page-description"
                value={preferences.documentPageSize}
                disabled={!preferencesReady}
                onChange={(event) => {
                  const value = Number(event.target.value);

                  if (isDocumentPageSize(value)) {
                    setDocumentPageSize(value);
                  }
                }}
                className="h-10 w-full rounded-lg border bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50 sm:w-40"
              >
                {DOCUMENT_PAGE_SIZES.map((size) => (
                  <option key={size} value={size}>
                    {size} documents
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-2 border-t pt-5">
              <label className="flex cursor-pointer items-start gap-3 text-sm font-medium">
                <input
                  type="checkbox"
                  checked={preferences.healthAutoRefresh}
                  disabled={!preferencesReady}
                  aria-describedby="health-refresh-description"
                  onChange={(event) =>
                    setHealthAutoRefresh(event.target.checked)
                  }
                  className="mt-0.5 size-4 shrink-0 accent-primary"
                />

                Auto-refresh System Health every 60 seconds
              </label>

              <p
                id="health-refresh-description"
                className="pl-7 text-sm leading-relaxed text-muted-foreground"
              >
                Automatic checks run while the System Health
                workspace is open in an active browser tab.
              </p>
            </div>

            <div
              role="status"
              aria-live="polite"
              className={[
                "rounded-lg border p-3 text-xs leading-relaxed",
                persistence === "memory"
                  ? "border-amber-500/20 bg-amber-500/5 text-amber-700 dark:text-amber-400"
                  : "bg-muted/30 text-muted-foreground",
              ].join(" ")}
            >
              {persistence === "pending"
                ? "Loading workspace preferences..."
                : persistence === "memory"
                  ? "Browser storage is unavailable. Workspace preferences apply in this tab until it reloads."
                  : "Workspace preferences are saved locally in this browser."}
            </div>
          </SettingsSection>

          <PlatformInformationSettings />

          <SettingsSection
            headingId="restore-defaults-heading"
            title="Restore defaults"
            description="Reset workspace preferences to their original values. This does not change appearance or stored documents."
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-muted-foreground">
                {preferencesReady && hasDefaultPreferences
                  ? "Workspace preferences are at their defaults."
                  : "Restore 10 documents per page and disable automatic health refresh."}
              </p>

              <Button
                type="button"
                variant="outline"
                disabled={
                  !preferencesReady ||
                  (
                    hasDefaultPreferences &&
                    persistence === "local"
                  )
                }
                onClick={reset}
              >
                Restore defaults
              </Button>
            </div>
          </SettingsSection>
        </div>
      </PageContent>
    </>
  );
}
