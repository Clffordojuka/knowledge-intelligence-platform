"use client";

import { useId, useState } from "react";

import type {
  EvidenceRetrievalReportDetail,
} from "@/lib/api/contracts/analytics";

import {
  getEvidenceMaximumLatency,
  groupEvidenceConditions,
  groupEvidenceSeries,
  listEvidenceMetricOptions,
  readEvidenceMetric,
  resolveEvidenceMetric,
  type EvidenceMetricOption,
} from "@/lib/analytics/evidence-presentation";

import {
  formatLatency,
  formatScore,
} from "@/lib/analytics/metric-format";

import {
  chunkingVariantLabel,
  getLatencyFraction,
  RETRIEVAL_STRATEGY_LABELS,
} from "@/lib/analytics/retrieval-presentation";

import { RetrievalComparisonBar } from "./retrieval-comparison-bar";

type EvidenceSeries = EvidenceRetrievalReportDetail["series"][number];

function metricColumnLabel(option: EvidenceMetricOption): string {
  switch (option.kind) {
    case "chunk_recall":
      return `Recall @ ${option.threshold} chunks`;
    case "chunk_hit_rate":
      return `Hit rate @ ${option.threshold} chunks`;
    case "character_recall":
      return `Recall @ ${option.threshold?.toLocaleString("en-US")} chars`;
    case "mrr":
      return "Evidence MRR";
  }
}

function seriesKey(item: EvidenceSeries): string {
  return [
    item.strategy,
    item.chunking_variant,
    item.condition,
    item.assembly_budget_characters,
  ].join(":");
}

function EvidenceMeasurementsTable({
  series,
  options,
}: {
  series: EvidenceSeries[];
  options: EvidenceMetricOption[];
}) {
  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <div className="space-y-1 border-b p-5 sm:p-6">
        <h2 className="text-lg font-semibold">
          Evidence retrieval measurements
        </h2>
        <p className="text-sm text-muted-foreground">
          Recorded evidence scores at each available cutoff and budget.
        </p>
      </div>

      <div
        className="overflow-x-auto"
        tabIndex={0}
        role="region"
        aria-label="Evidence retrieval measurements table"
      >
        <table className="w-full text-sm">
          <thead className="bg-muted/40 text-muted-foreground">
            <tr>
              <th scope="col" className="whitespace-nowrap px-5 py-4 text-left font-medium">
                Strategy
              </th>
              <th scope="col" className="whitespace-nowrap px-5 py-4 text-left font-medium">
                Chunking
              </th>

              {options.map((option) => (
                <th
                  key={option.id}
                  scope="col"
                  className="min-w-32 px-5 py-4 text-right font-medium"
                >
                  {metricColumnLabel(option)}
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {series.map((item) => (
              <tr
                key={seriesKey(item)}
                className="border-t"
              >
                <th
                  scope="row"
                  className="whitespace-nowrap px-5 py-4 text-left font-medium"
                >
                  {RETRIEVAL_STRATEGY_LABELS[item.strategy]}
                </th>

                <td className="whitespace-nowrap px-5 py-4 text-muted-foreground">
                  {chunkingVariantLabel(item.chunking_variant)}
                </td>

                {options.map((option) => (
                  <td
                    key={option.id}
                    className="whitespace-nowrap px-5 py-4 text-right tabular-nums"
                  >
                    {formatScore(readEvidenceMetric(item, option))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function EvidenceLatencyTable({
  series,
}: {
  series: EvidenceSeries[];
}) {
  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <div className="border-b p-5 sm:p-6">
        <h2 className="text-lg font-semibold">
          Latency measurements
        </h2>
      </div>

      <div
        className="overflow-x-auto"
        role="region"
        aria-label="Evidence retrieval latency measurements"
        tabIndex={0}
      >
        <table className="w-full text-sm">
          <thead className="bg-muted/40 text-muted-foreground">
            <tr>
              {["Strategy", "Chunking", "Mean", "Median"].map(
                (label, index) => (
                  <th
                    key={label}
                    scope="col"
                    className={[
                      "whitespace-nowrap px-5 py-4 font-medium",
                      index < 2 ? "text-left" : "text-right",
                    ].join(" ")}
                  >
                    {label}
                  </th>
                ),
              )}
            </tr>
          </thead>

          <tbody>
            {series.map((item) => (
              <tr key={seriesKey(item)} className="border-t">
                <th
                  scope="row"
                  className="whitespace-nowrap px-5 py-4 text-left font-medium"
                >
                  {RETRIEVAL_STRATEGY_LABELS[item.strategy]}
                </th>

                <td className="whitespace-nowrap px-5 py-4 text-muted-foreground">
                  {chunkingVariantLabel(item.chunking_variant)}
                </td>

                <td className="whitespace-nowrap px-5 py-4 text-right tabular-nums">
                  {formatLatency(item.latency?.mean_latency_ms ?? null)}
                </td>

                <td className="whitespace-nowrap px-5 py-4 text-right tabular-nums">
                  {formatLatency(item.latency?.median_latency_ms ?? null)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function EvidenceRetrievalDashboard({
  report,
}: {
  report: EvidenceRetrievalReportDetail;
}) {
  const metricSelectId = useId();
  const conditionSelectId = useId();

  const [requestedMetricId, setRequestedMetricId] =
    useState<string | null>(null);

  const [requestedConditionId, setRequestedConditionId] =
    useState<string | null>(null);

  const conditions = groupEvidenceConditions(report.series);

  const condition =
    conditions.find(
      (item) => item.id === requestedConditionId,
    ) ?? conditions[0] ?? null;

  const series = condition?.series ?? [];

  const options = listEvidenceMetricOptions(series);

  const selectedMetric = resolveEvidenceMetric(
    options,
    requestedMetricId,
  );

  const groups = groupEvidenceSeries(series);

  const orderedSeries = groups.flatMap(
    (group) => group.measurements,
  );

  const maximumLatency = getEvidenceMaximumLatency(series);

  const hasMeanLatency = series.some(
    (item) => item.latency?.mean_latency_ms != null,
  );

  const hasLatency = series.some(
    (item) =>
      item.latency?.mean_latency_ms != null ||
      item.latency?.median_latency_ms != null,
  );

  const relevanceUnit =
    report.relevance_unit === "source_document_evidence_span"
      ? "Source-document evidence spans"
      : report.relevance_unit;

  if (!condition || !selectedMetric) {
    return (
      <section className="rounded-xl border bg-card p-6">
        <h2 className="font-semibold">
          Evidence retrieval measurements
        </h2>
        <p className="mt-2 text-sm text-muted-foreground">
          No evidence measurements are available in this report.
        </p>
      </section>
    );
  }

  return (
    <div className="min-w-0 space-y-6">
      {conditions.length > 1 ? (
        <section className="space-y-3 rounded-xl border bg-card p-5 sm:p-6">
          <label
            htmlFor={conditionSelectId}
            className="block text-sm font-medium"
          >
            Evaluation condition
          </label>

          <select
            id={conditionSelectId}
            value={condition.id}
            onChange={(event) => {
              setRequestedConditionId(event.target.value);
              setRequestedMetricId(null);
            }}
            className="w-full rounded-lg border bg-background px-3 py-3 text-sm sm:max-w-md"
          >
            {conditions.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </section>
      ) : null}

      <div className={[
        "grid min-w-0 gap-6",
        hasMeanLatency ? "xl:grid-cols-2" : "",
      ].join(" ")}>
        <section className="min-w-0 space-y-6 rounded-xl border bg-card p-5 sm:p-6">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold">
              Evidence retrieval performance
            </h2>
            <p className="text-sm text-muted-foreground">
              Compare retrieved evidence across chunking strategies.
            </p>
          </div>

          <div className="space-y-2">
            <label
              htmlFor={metricSelectId}
              className="block text-sm font-medium"
            >
              Evidence metric
            </label>

            <select
              id={metricSelectId}
              value={selectedMetric.id}
              onChange={(event) =>
                setRequestedMetricId(event.target.value)
              }
              className="w-full rounded-lg border bg-background px-3 py-3 text-sm"
            >
              {options.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-2">
              <span className="size-2.5 rounded-full bg-sky-500" />
              Character-based
            </span>
            <span className="flex items-center gap-2">
              <span className="size-2.5 rounded-full bg-emerald-500" />
              Section-aware
            </span>
          </div>

          <div className="space-y-6">
            {groups.map((group) => (
              <div key={group.strategy} className="space-y-3">
                <h3 className="text-sm font-medium">
                  {group.label}
                </h3>

                {group.measurements.map((item) => {
                  const score = readEvidenceMetric(
                    item,
                    selectedMetric,
                  );

                  return (
                    <RetrievalComparisonBar
                      key={seriesKey(item)}
                      variant={item.chunking_variant}
                      value={formatScore(score)}
                      fraction={score}
                      showVariant
                    />
                  );
                })}
              </div>
            ))}
          </div>

          <div className="space-y-2 border-t pt-4 text-xs leading-relaxed text-muted-foreground">
            <p>Relevance unit: {relevanceUnit}</p>
            <p>
              Evaluation condition: {condition.label}.
            </p>
            <p>
              Scores use a common 0-100% scale. Evidence recall
              is distinct from chunk-ranking recall.
            </p>
          </div>
        </section>

        {hasMeanLatency ? (
          <section className="min-w-0 space-y-6 rounded-xl border bg-card p-5 sm:p-6">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold">
                Mean retrieval latency
              </h2>
              <p className="text-sm text-muted-foreground">
                Recorded retrieval time by strategy and chunking variant.
              </p>
            </div>

            <div className="space-y-6">
              {groups.map((group) => (
                <div key={group.strategy} className="space-y-3">
                  <h3 className="text-sm font-medium">
                    {group.label}
                  </h3>

                  {group.measurements.map((item) => {
                    const latency =
                      item.latency?.mean_latency_ms ?? null;

                    return (
                      <RetrievalComparisonBar
                        key={seriesKey(item)}
                        variant={item.chunking_variant}
                        value={formatLatency(latency)}
                        fraction={getLatencyFraction(
                          latency,
                          maximumLatency,
                        )}
                        showVariant
                        latency
                      />
                    );
                  })}
                </div>
              ))}
            </div>

            <div className="space-y-2 border-t pt-4 text-xs leading-relaxed text-muted-foreground">
              {report.latency_methodology ? (
                <p>{report.latency_methodology}</p>
              ) : null}

              <p>
                Historical retrieval measurements, not end-to-end
                question-answering latency.
              </p>
            </div>
          </section>
        ) : null}
      </div>

      <EvidenceMeasurementsTable
        series={orderedSeries}
        options={options}
      />

      {hasLatency ? (
        <EvidenceLatencyTable series={orderedSeries} />
      ) : null}


    </div>
  );
}
