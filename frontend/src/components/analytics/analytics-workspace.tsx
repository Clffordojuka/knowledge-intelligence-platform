"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  BarChart3,
  RefreshCw,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { AnswerQualityDashboard } from "./answer-quality-dashboard";
import { ChunkRankingDashboard } from "./chunk-ranking-dashboard";
import { EvidenceRetrievalDashboard } from "./evidence-retrieval-dashboard";
import { EvaluationCaseInspector } from "./evaluation-case-inspector";
import { EvaluationMethodology } from "./evaluation-methodology";
import { ApiError } from "@/lib/api/client";
import {
  getAnalyticsReport,
  listAnalyticsReports,
} from "@/lib/api/analytics";

import {
  METRIC_FAMILIES,
  isAnswerQualityReport,
  isChunkRankingReport,
  isEvidenceRetrievalReport,
} from "@/lib/api/contracts/analytics";

import type {
  EvaluationReportDetail,
  EvaluationReportSummary,
} from "@/lib/api/contracts/analytics";

import {
  REPORT_COVERAGE_LABELS,
  REPORT_FAMILY_LABELS,
  formatEvaluationTimestamp,
  groupEvaluationReports,
  resolveReportSelection,
} from "@/lib/analytics/report-selection";

const REPORT_STALE_TIME = 5 * 60 * 1000;

function LoadingPanel({
  label,
}: {
  label: string;
}) {
  return (
    <section
      role="status"
      aria-busy="true"
      className="rounded-xl border bg-card p-5 sm:p-6"
    >
      <p className="text-sm text-muted-foreground">
        {label}
      </p>

      <div
        aria-hidden="true"
        className="mt-5 space-y-3 motion-safe:animate-pulse"
      >
        <div className="h-5 w-2/5 rounded bg-muted" />
        <div className="h-4 w-full rounded bg-muted" />
        <div className="h-4 w-3/4 rounded bg-muted" />
      </div>
    </section>
  );
}

function ErrorPanel({
  title,
  error,
  onRetry,
  retrying,
}: {
  title: string;
  error: unknown;
  onRetry: () => void;
  retrying: boolean;
}) {
  const message =
    error instanceof ApiError
      ? error.message
      : "The evaluation report could not be loaded.";

  return (
    <section
      role="alert"
      className="rounded-xl border border-destructive/30 bg-destructive/5 p-5 sm:p-6"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 size-5 shrink-0 text-destructive" />

        <div className="min-w-0 flex-1 space-y-3">
          <h2 className="font-semibold text-destructive">
            {title}
          </h2>

          <p className="break-words text-sm leading-6">
            {message}
          </p>

          {error instanceof ApiError &&
          error.correlationId ? (
            <p className="break-all text-xs text-muted-foreground">
              Request ID: {error.correlationId}
            </p>
          ) : null}

          <Button
            type="button"
            variant="outline"
            disabled={retrying}
            onClick={onRetry}
          >
            <RefreshCw
              className={
                retrying ? "animate-spin" : undefined
              }
            />
            {retrying ? "Retrying..." : "Try again"}
          </Button>
        </div>
      </div>
    </section>
  );
}

function EmptyCatalog() {
  return (
    <section className="rounded-xl border border-dashed p-8 text-center">
      <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
        <BarChart3 className="size-6 text-muted-foreground" />
      </div>

      <h2 className="mt-4 font-semibold">
        No evaluation reports available
      </h2>

      <p className="mt-2 text-sm leading-6 text-muted-foreground">
        Registered historical evaluation reports will
        appear here when available.
      </p>
    </section>
  );
}

function CoverageBadge({
  coverage,
}: {
  coverage: EvaluationReportSummary["coverage"];
}) {
  const appearance =
    coverage === "full_dataset"
      ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
      : coverage === "focused_subset"
        ? "border-amber-500/20 bg-amber-500/10 text-amber-700 dark:text-amber-400"
        : "border-border bg-muted text-muted-foreground";

  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium ${appearance}`}
    >
      {REPORT_COVERAGE_LABELS[coverage]}
    </span>
  );
}

function MetadataItem({
  label,
  value,
  breakAll = false,
}: {
  label: string;
  value: string;
  breakAll?: boolean;
}) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-xs text-muted-foreground">
        {label}
      </dt>

      <dd
        className={`text-sm font-medium ${
          breakAll ? "break-all" : "break-words"
        }`}
      >
        {value}
      </dd>
    </div>
  );
}

function ReportMetadata({
  report,
}: {
  report: EvaluationReportDetail;
}) {
  const summary = report.summary;

  const sampleType =
    summary.kind === "answer_quality"
      ? "evaluation cases"
      : "retrieval queries";

  return (
    <section
      aria-labelledby="evaluation-report-title"
      className="min-w-0 overflow-hidden rounded-xl border bg-card"
    >
      <header className="space-y-3 p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-muted-foreground">
            {REPORT_FAMILY_LABELS[summary.metric_family]}
          </span>

          <CoverageBadge coverage={summary.coverage} />
        </div>

        <h2
          id="evaluation-report-title"
          className="break-words text-lg font-semibold tracking-tight"
        >
          {summary.title}
        </h2>

        <dl className="grid grid-cols-1 gap-4 border-t pt-4 sm:grid-cols-3">
          <MetadataItem
            label="Sample size"
            value={`${summary.sample_count} ${sampleType}`}
          />

          <MetadataItem
            label="Dataset version"
            value={summary.dataset_version}
          />

          <MetadataItem
            label="Generated at"
            value={formatEvaluationTimestamp(
              summary.generated_at,
            )}
          />
        </dl>
      </header>

      <details className="border-t">
        <summary className="cursor-pointer px-5 py-3 text-sm font-medium text-muted-foreground hover:text-foreground sm:px-6">
          Report provenance
        </summary>

        <dl className="grid grid-cols-1 gap-4 px-5 pb-5 pt-2 sm:grid-cols-2 sm:px-6">
          <MetadataItem
            label="Dataset"
            value={summary.dataset_name}
            breakAll
          />

          <MetadataItem
            label="Source artifact"
            value={summary.source_artifact}
            breakAll
          />
        </dl>
      </details>
    </section>
  );
}

export function AnalyticsWorkspace() {
  const [requestedReportId, setRequestedReportId] =
    useState<string | null>(null);

  const catalogQuery = useQuery({
    queryKey: ["analytics", "reports"],
    queryFn: ({ signal }) =>
      listAnalyticsReports(signal),
    staleTime: REPORT_STALE_TIME,
    retry: false,
    refetchOnWindowFocus: false,
  });

  const selectedReportId = resolveReportSelection(
    catalogQuery.data,
    requestedReportId,
  );

  const detailQuery = useQuery({
    queryKey: [
      "analytics",
      "report",
      selectedReportId,
    ],
    queryFn: ({ signal }) => {
      if (selectedReportId === null) {
        throw new Error(
          "No evaluation report has been selected.",
        );
      }

      return getAnalyticsReport(
        selectedReportId,
        signal,
      );
    },
    enabled:
      catalogQuery.isSuccess &&
      selectedReportId !== null,
    staleTime: REPORT_STALE_TIME,
    retry: false,
    refetchOnWindowFocus: false,
  });

  if (catalogQuery.isPending) {
    return (
      <LoadingPanel label="Loading evaluation reports..." />
    );
  }

  if (catalogQuery.isError) {
    return (
      <ErrorPanel
        title="Unable to load evaluation reports"
        error={catalogQuery.error}
        onRetry={() => {
          void catalogQuery.refetch();
        }}
        retrying={catalogQuery.isFetching}
      />
    );
  }

  const catalog = catalogQuery.data;
  const groups = groupEvaluationReports(catalog.items);

  const refreshing =
    catalogQuery.isFetching || detailQuery.isFetching;

  function refreshReports() {
    void catalogQuery.refetch();

    if (selectedReportId !== null) {
      void detailQuery.refetch();
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <section className="min-w-0 rounded-xl border bg-card p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <label
                htmlFor="analytics-report-selector"
                className="text-sm font-medium"
              >
                Evaluation report
              </label>

              <span className="text-xs text-muted-foreground">
                {catalog.items.length} available
              </span>
            </div>

            <select
              id="analytics-report-selector"
              value={selectedReportId ?? ""}
              disabled={catalog.items.length === 0}
              onChange={(event) => {
                setRequestedReportId(
                  event.target.value,
                );
              }}
              className="h-10 w-full min-w-0 rounded-lg border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            >
              {catalog.items.length === 0 ? (
                <option value="">
                  No reports available
                </option>
              ) : null}

              {METRIC_FAMILIES.map((family) => (
                groups[family].length > 0 ? (
                  <optgroup
                    key={family}
                    label={REPORT_FAMILY_LABELS[family]}
                  >
                    {groups[family].map((item) => (
                      <option
                        key={item.report_id}
                        value={item.report_id}
                      >
                        {item.title}
                      </option>
                    ))}
                  </optgroup>
                ) : null
              ))}
            </select>
          </div>

          <Button
            type="button"
            variant="outline"
            className="h-10"
            disabled={refreshing}
            onClick={refreshReports}
          >
            <RefreshCw
              className={
                refreshing ? "animate-spin" : undefined
              }
            />
            {refreshing ? "Loading..." : "Refresh"}
          </Button>
        </div>
      </section>

      {selectedReportId === null ? (
        <EmptyCatalog />
      ) : detailQuery.isError ? (
        <ErrorPanel
          title="Unable to load evaluation report"
          error={detailQuery.error}
          onRetry={() => {
            void detailQuery.refetch();
          }}
          retrying={detailQuery.isFetching}
        />
      ) : detailQuery.data ? (
        <>
          <ReportMetadata report={detailQuery.data} />

          {isAnswerQualityReport(detailQuery.data) ? (
            <AnswerQualityDashboard
              report={detailQuery.data}
            />
          ) : null}

          {isAnswerQualityReport(detailQuery.data) ? (
            <EvaluationCaseInspector
              key={`cases:${detailQuery.data.summary.report_id}`}
              report={detailQuery.data}
            />
          ) : null}

          {isChunkRankingReport(detailQuery.data) ? (
            <ChunkRankingDashboard
              key={detailQuery.data.summary.report_id}
              report={detailQuery.data}
            />
          ) : null}

          {isEvidenceRetrievalReport(detailQuery.data) ? (
            <EvidenceRetrievalDashboard
              key={detailQuery.data.summary.report_id}
              report={detailQuery.data}
            />
          ) : null}

          <EvaluationMethodology
            key={`methodology:${detailQuery.data.summary.report_id}`}
            report={detailQuery.data}
          />
        </>
      ) : (
        <LoadingPanel label="Loading evaluation report..." />
      )}
    </div>
  );
}
