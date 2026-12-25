"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";

import type {
  AnswerQualityCase,
  AnswerQualityReportDetail,
} from "@/lib/api/contracts/analytics";

import {
  ACTUAL_STATUS_LABELS,
  behaviorOutcome,
  behaviorOutcomeLabel,
  CASE_CATEGORY_LABELS,
  CASE_DIFFICULTY_LABELS,
  DEFAULT_CASE_FILTERS,
  EXPECTED_BEHAVIOR_LABELS,
  filterEvaluationCases,
  paginateEvaluationCases,
  resolveCaseSelection,
  type CaseFilters,
} from "@/lib/analytics/case-inspection";

import {
  formatLatency,
  formatScore,
} from "@/lib/analytics/metric-format";

const filterClassName =
  "w-full min-w-0 rounded-lg border bg-background px-3 py-2.5 text-sm";

function BehaviorBadge({
  value,
}: {
  value: boolean | null;
}) {
  const outcome = behaviorOutcome(value);

  const color =
    outcome === "matched"
      ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
      : outcome === "mismatched"
        ? "border-red-500/20 bg-red-500/10 text-red-600 dark:text-red-400"
        : "border-border bg-muted text-muted-foreground";

  return (
    <span className={[
      "inline-flex whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-medium",
      color,
    ].join(" ")}>
      {behaviorOutcomeLabel(value)}
    </span>
  );
}

function Measurement({
  label,
  value,
}: {
  label: string;
  value: string | number;
}) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-sm text-muted-foreground">
        {label}
      </dt>
      <dd className="break-words text-sm font-medium tabular-nums">
        {value}
      </dd>
    </div>
  );
}

function CaseDetails({
  item,
}: {
  item: AnswerQualityCase;
}) {
  return (
    <section className="min-w-0 rounded-xl border bg-card">
      <div className="space-y-3 border-b p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-lg font-semibold">
            {item.case_id}
          </h3>
          <BehaviorBadge value={item.behavior_correct} />
        </div>

        <p className="text-sm text-muted-foreground">
          {CASE_CATEGORY_LABELS[item.category]}
          {" / "}
          {CASE_DIFFICULTY_LABELS[item.difficulty]}
        </p>
      </div>

      <div className="space-y-6 p-5">
        <div className="space-y-4">
          <h4 className="text-sm font-semibold">
            Behavioral outcome
          </h4>

          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Measurement
              label="Expected behavior"
              value={EXPECTED_BEHAVIOR_LABELS[item.expected_behavior]}
            />
            <Measurement
              label="Actual response status"
              value={ACTUAL_STATUS_LABELS[item.actual_status]}
            />
            <Measurement
              label="Behavior assessment"
              value={behaviorOutcomeLabel(item.behavior_correct)}
            />
            <Measurement
              label="Request latency"
              value={formatLatency(item.latency_ms)}
            />
          </dl>
        </div>

        <div className="space-y-4 border-t pt-5">
          <h4 className="text-sm font-semibold">
            Answer quality measurements
          </h4>

          <dl className="grid grid-cols-2 gap-4">
            <Measurement
              label="Source recall"
              value={formatScore(item.source_recall)}
            />
            <Measurement
              label="Evidence coverage"
              value={formatScore(item.evidence_coverage)}
            />
            <Measurement
              label="Source precision"
              value={formatScore(item.source_precision)}
            />
            <Measurement
              label="Lexical fact coverage"
              value={formatScore(item.lexical_fact_coverage)}
            />
          </dl>
        </div>

        <div className="space-y-4 border-t pt-5">
          <h4 className="text-sm font-semibold">
            Evidence diagnostics
          </h4>

          <dl className="grid grid-cols-2 gap-4">
            <Measurement
              label="Citations"
              value={item.citation_count}
            />
            <Measurement
              label="Expected sources found"
              value={item.expected_sources_found_count}
            />
            <Measurement
              label="Unexpected sources"
              value={item.unexpected_sources_count}
            />
            <Measurement
              label="Missing evidence"
              value={item.missing_evidence_count}
            />
          </dl>
        </div>

        <p className="border-t pt-4 text-xs leading-relaxed text-muted-foreground">
          Behavior matching does not establish semantic correctness.
          Raw generated answers and citation content are not exposed
          by the analytics API.
        </p>
      </div>
    </section>
  );
}

export function EvaluationCaseInspector({
  report,
}: {
  report: AnswerQualityReportDetail;
}) {
  const [filters, setFilters] = useState<CaseFilters>(
    DEFAULT_CASE_FILTERS,
  );

  const [requestedPage, setRequestedPage] = useState(1);

  const [requestedCaseId, setRequestedCaseId] =
    useState<string | null>(null);

  const filteredCases = filterEvaluationCases(
    report.cases,
    filters,
  );

  const pagination = paginateEvaluationCases(
    filteredCases,
    requestedPage,
  );

  const selectedCase = resolveCaseSelection(
    pagination.items,
    requestedCaseId,
  );

  function updateFilter<K extends keyof CaseFilters>(
    key: K,
    value: CaseFilters[K],
  ) {
    setFilters((previous) => ({
      ...previous,
      [key]: value,
    }));

    setRequestedPage(1);
    setRequestedCaseId(null);
  }

  function changePage(page: number) {
    setRequestedPage(page);
    setRequestedCaseId(null);
  }

  function resetFilters() {
    setFilters(DEFAULT_CASE_FILTERS);
    setRequestedPage(1);
    setRequestedCaseId(null);
  }

  const categories = Object.entries(CASE_CATEGORY_LABELS).filter(
    ([category]) =>
      report.cases.some((item) => item.category === category),
  );

  const difficulties = Object.entries(CASE_DIFFICULTY_LABELS).filter(
    ([difficulty]) =>
      report.cases.some((item) => item.difficulty === difficulty),
  );

  return (
    <section className="min-w-0 space-y-5">
      <div className="space-y-5 rounded-xl border bg-card p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold">
              Evaluation cases
            </h2>
            <p className="text-sm text-muted-foreground">
              Inspect individual answer quality outcomes and evidence diagnostics.
            </p>
          </div>

          <span
            aria-live="polite"
            className="text-sm text-muted-foreground"
          >
            {filteredCases.length} of {report.cases.length} cases
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <label className="min-w-0 space-y-2">
            <span className="block text-sm font-medium">
              Case ID
            </span>

            <div className="relative">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              />

              <input
                type="search"
                value={filters.search}
                onChange={(event) =>
                  updateFilter("search", event.target.value)
                }
                placeholder="Search case ID"
                className={`${filterClassName} pl-9`}
              />
            </div>
          </label>

          <label className="min-w-0 space-y-2">
            <span className="block text-sm font-medium">
              Category
            </span>

            <select
              value={filters.category}
              className={filterClassName}
              onChange={(event) =>
                updateFilter(
                  "category",
                  event.target.value as CaseFilters["category"],
                )
              }
            >
              <option value="all">All categories</option>

              {categories.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label className="min-w-0 space-y-2">
            <span className="block text-sm font-medium">
              Difficulty
            </span>

            <select
              value={filters.difficulty}
              className={filterClassName}
              onChange={(event) =>
                updateFilter(
                  "difficulty",
                  event.target.value as CaseFilters["difficulty"],
                )
              }
            >
              <option value="all">All difficulties</option>

              {difficulties.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label className="min-w-0 space-y-2">
            <span className="block text-sm font-medium">
              Behavior
            </span>

            <select
              value={filters.behavior}
              className={filterClassName}
              onChange={(event) =>
                updateFilter(
                  "behavior",
                  event.target.value as CaseFilters["behavior"],
                )
              }
            >
              <option value="all">All outcomes</option>
              <option value="matched">Matched</option>
              <option value="mismatched">Mismatch</option>
              <option value="unassessed">Not assessed</option>
            </select>
          </label>
        </div>

        <button
          type="button"
          onClick={resetFilters}
          className="text-sm font-medium text-muted-foreground hover:text-foreground hover:underline"
        >
          Clear filters
        </button>
      </div>

      {selectedCase ? (
        <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <div className="min-w-0 overflow-hidden rounded-xl border bg-card">
            <div
              className="overflow-x-auto"
              tabIndex={0}
              role="region"
              aria-label="Evaluation case results"
            >
              <table className="w-full text-sm">
                <thead className="bg-muted/40 text-muted-foreground">
                  <tr>
                    <th scope="col" className="whitespace-nowrap px-4 py-4 text-left font-medium">
                      Case ID
                    </th>
                    <th scope="col" className="whitespace-nowrap px-4 py-4 text-left font-medium">
                      Category
                    </th>
                    <th scope="col" className="whitespace-nowrap px-4 py-4 text-left font-medium">
                      Behavior
                    </th>
                  </tr>
                </thead>

                <tbody>
                  {pagination.items.map((item) => {
                    const isSelected =
                      item.case_id === selectedCase.case_id;

                    return (
                      <tr
                        key={item.case_id}
                        className={[
                          "border-t transition-colors",
                          isSelected
                            ? "bg-muted/70"
                            : "hover:bg-muted/30",
                        ].join(" ")}
                      >
                        <th
                          scope="row"
                          className="whitespace-nowrap px-4 py-3 text-left"
                        >
                          <button
                            type="button"
                            aria-label={`Inspect case ${item.case_id}`}
                            aria-pressed={isSelected}
                            onClick={() =>
                              setRequestedCaseId(item.case_id)
                            }
                            className={[
                              "rounded-md border px-3 py-1.5 font-mono text-xs font-medium",
                              isSelected
                                ? "border-primary bg-primary text-primary-foreground"
                                : "border-border hover:bg-background",
                            ].join(" ")}
                          >
                            {item.case_id}
                          </button>
                        </th>

                        <td className="whitespace-nowrap px-4 py-3">
                          {CASE_CATEGORY_LABELS[item.category]}
                        </td>

                        <td className="whitespace-nowrap px-4 py-3">
                          <BehaviorBadge value={item.behavior_correct} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t p-4">
              <p className="text-xs text-muted-foreground">
                Page {pagination.page} of {pagination.pageCount}
              </p>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  aria-label="Previous case page"
                  disabled={pagination.page <= 1}
                  onClick={() => changePage(pagination.page - 1)}
                  className="rounded-lg border p-2 hover:bg-muted disabled:opacity-40"
                >
                  <ChevronLeft className="size-4" />
                </button>

                <button
                  type="button"
                  aria-label="Next case page"
                  disabled={pagination.page >= pagination.pageCount}
                  onClick={() => changePage(pagination.page + 1)}
                  className="rounded-lg border p-2 hover:bg-muted disabled:opacity-40"
                >
                  <ChevronRight className="size-4" />
                </button>
              </div>
            </div>
          </div>

          <CaseDetails item={selectedCase} />
        </div>
      ) : (
        <div className="rounded-xl border border-dashed p-8 text-center">
          <h3 className="font-medium">
            No matching evaluation cases
          </h3>
          <p className="mt-2 text-sm text-muted-foreground">
            Try a different case identifier or adjust your filters.
          </p>
          <button
            type="button"
            onClick={resetFilters}
            className="mt-4 rounded-lg border px-4 py-2 text-sm font-medium hover:bg-muted"
          >
            Clear filters
          </button>
        </div>
      )}
    </section>
  );
}
