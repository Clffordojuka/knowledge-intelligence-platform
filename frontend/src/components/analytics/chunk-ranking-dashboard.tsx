"use client";

import { useState } from "react";

import type {
  ChunkRankingReportDetail,
} from "@/lib/api/contracts/analytics";

import {
  formatLatency,
  formatScore,
} from "@/lib/analytics/metric-format";

import {
  RANKING_METRIC_KEYS,
  RETRIEVAL_STRATEGY_LABELS,
  chunkingVariantLabel,
  getLatencyFraction,
  getMaximumLatency,
  groupRankingSeries,
  rankingMetricLabel,
} from "@/lib/analytics/retrieval-presentation";

import type {
  RankingMetric,
} from "@/lib/analytics/retrieval-presentation";

import {
  RetrievalComparisonBar,
} from "./retrieval-comparison-bar";

function RankingPerformance({
  report,
}: {
  report: ChunkRankingReportDetail;
}) {
  const [metric, setMetric] =
    useState<RankingMetric>("ndcg_at_k");

  const groups = groupRankingSeries(report.series);

  const showVariant = report.series.some(
    (item) => item.chunking_variant !== null,
  );

  return (
    <section className="min-w-0 rounded-xl border bg-card p-5 sm:p-6">
      <h3 className="font-semibold">
        Ranking performance
      </h3>

      <p className="mt-1 text-sm text-muted-foreground">
        Compare retrieval scores at cutoff {report.evaluation_cutoff}.
      </p>

      <div
        role="group"
        aria-label="Ranking metric"
        className="mt-4 flex flex-wrap gap-2"
      >
        {RANKING_METRIC_KEYS.map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={metric === key}
            onClick={() => setMetric(key)}
            className={`rounded-lg border px-3 py-2 text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring ${
              metric === key
                ? "border-primary bg-primary text-primary-foreground"
                : "bg-background text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            {rankingMetricLabel(
              key,
              report.evaluation_cutoff,
            )}
          </button>
        ))}
      </div>

      <div className="mt-6 space-y-5">
        {groups.map((group) => (
          <div
            key={group.strategy}
            className="space-y-3"
          >
            <p className="text-sm font-medium">
              {group.label}
            </p>

            {group.measurements.map((item) => (
              <RetrievalComparisonBar
                key={item.chunking_variant ?? "unrecorded"}
                variant={item.chunking_variant}
                value={formatScore(item.metrics[metric])}
                fraction={item.metrics[metric]}
                showVariant={showVariant}
              />
            ))}
          </div>
        ))}
      </div>

      <p className="mt-6 border-t pt-4 text-xs leading-5 text-muted-foreground">
        Scores use a common 0-100% scale within the selected
        evaluation report.
      </p>
    </section>
  );
}

function RetrievalLatency({
  report,
}: {
  report: ChunkRankingReportDetail;
}) {
  const groups = groupRankingSeries(report.series);
  const maximum = getMaximumLatency(report.series);

  const showVariant = report.series.some(
    (item) => item.chunking_variant !== null,
  );

  return (
    <section className="min-w-0 rounded-xl border bg-card p-5 sm:p-6">
      <h3 className="font-semibold">
        Mean retrieval latency
      </h3>

      <p className="mt-1 text-sm text-muted-foreground">
        Recorded retrieval time by strategy.
      </p>

      <div className="mt-6 space-y-5">
        {groups.map((group) => (
          <div
            key={group.strategy}
            className="space-y-3"
          >
            <p className="text-sm font-medium">
              {group.label}
            </p>

            {group.measurements.map((item) => {
              const latency =
                item.latency?.mean_latency_ms ?? null;

              return (
                <RetrievalComparisonBar
                  key={item.chunking_variant ?? "unrecorded"}
                  variant={item.chunking_variant}
                  value={formatLatency(latency)}
                  fraction={getLatencyFraction(
                    latency,
                    maximum,
                  )}
                  showVariant={showVariant}
                  latency
                />
              );
            })}
          </div>
        ))}
      </div>

      <p className="mt-6 border-t pt-4 text-xs leading-5 text-muted-foreground">
        Historical retrieval measurements, not end-to-end
        question-answering latency.
      </p>
    </section>
  );
}

function RankingMetricsTable({
  report,
}: {
  report: ChunkRankingReportDetail;
}) {
  const showVariant = report.series.some(
    (item) => item.chunking_variant !== null,
  );

  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header className="border-b p-5 sm:p-6">
        <h3 className="font-semibold">
          Retrieval metrics
        </h3>
      </header>

      <div
        tabIndex={0}
        aria-label="Scrollable retrieval metrics table"
        className="overflow-x-auto outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <table className="w-full min-w-[40rem] border-collapse text-left text-sm">
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-3 font-medium">
                Strategy
              </th>

              {showVariant ? (
                <th scope="col" className="px-3 py-3 font-medium">
                  Chunking
                </th>
              ) : null}

              {RANKING_METRIC_KEYS.map((metric) => (
                <th
                  key={metric}
                  scope="col"
                  className="px-4 py-3 text-right font-medium"
                >
                  {rankingMetricLabel(
                    metric,
                    report.evaluation_cutoff,
                  )}
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {report.series.map((item) => (
              <tr
                key={`${item.strategy}-${item.chunking_variant}`}
                className="border-t"
              >
                <th
                  scope="row"
                  className="px-5 py-4 font-medium"
                >
                  {RETRIEVAL_STRATEGY_LABELS[item.strategy]}
                </th>

                {showVariant ? (
                  <td className="px-3 py-4 text-muted-foreground">
                    {chunkingVariantLabel(
                      item.chunking_variant,
                    )}
                  </td>
                ) : null}

                {RANKING_METRIC_KEYS.map((metric) => (
                  <td
                    key={metric}
                    className="px-4 py-4 text-right tabular-nums"
                  >
                    {formatScore(item.metrics[metric])}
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

function LatencyMetricsTable({
  report,
}: {
  report: ChunkRankingReportDetail;
}) {
  const showVariant = report.series.some(
    (item) => item.chunking_variant !== null,
  );

  const hasTrialLatency = report.series.some(
    (item) =>
      item.latency?.overall_trial_mean_latency_ms != null ||
      item.latency?.overall_trial_median_latency_ms != null,
  );

  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header className="border-b p-5 sm:p-6">
        <h3 className="font-semibold">
          Latency measurements
        </h3>
      </header>

      <div
        tabIndex={0}
        aria-label="Scrollable retrieval latency table"
        className="overflow-x-auto outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <table className="w-full min-w-[32rem] border-collapse text-left text-sm">
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-3 font-medium">
                Strategy
              </th>

              {showVariant ? (
                <th scope="col" className="px-3 py-3 font-medium">
                  Chunking
                </th>
              ) : null}

              <th scope="col" className="px-4 py-3 text-right font-medium">
                Mean
              </th>

              <th scope="col" className="px-4 py-3 text-right font-medium">
                Median
              </th>

              {hasTrialLatency ? (
                <>
                  <th scope="col" className="px-4 py-3 text-right font-medium">
                    Trial mean
                  </th>

                  <th scope="col" className="px-4 py-3 text-right font-medium">
                    Trial median
                  </th>
                </>
              ) : null}
            </tr>
          </thead>

          <tbody>
            {report.series.map((item) => (
              <tr
                key={`${item.strategy}-${item.chunking_variant}`}
                className="border-t"
              >
                <th
                  scope="row"
                  className="px-5 py-4 font-medium"
                >
                  {RETRIEVAL_STRATEGY_LABELS[item.strategy]}
                </th>

                {showVariant ? (
                  <td className="px-3 py-4 text-muted-foreground">
                    {chunkingVariantLabel(
                      item.chunking_variant,
                    )}
                  </td>
                ) : null}

                <td className="px-4 py-4 text-right tabular-nums">
                  {formatLatency(
                    item.latency?.mean_latency_ms ?? null,
                  )}
                </td>

                <td className="px-4 py-4 text-right tabular-nums">
                  {formatLatency(
                    item.latency?.median_latency_ms ?? null,
                  )}
                </td>

                {hasTrialLatency ? (
                  <>
                    <td className="px-4 py-4 text-right tabular-nums">
                      {formatLatency(
                        item.latency?.overall_trial_mean_latency_ms
                          ?? null,
                      )}
                    </td>

                    <td className="px-4 py-4 text-right tabular-nums">
                      {formatLatency(
                        item.latency?.overall_trial_median_latency_ms
                          ?? null,
                      )}
                    </td>
                  </>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {report.latency_methodology ? (
        <p className="border-t p-5 text-xs leading-5 text-muted-foreground">
          {report.latency_methodology}
        </p>
      ) : null}
    </section>
  );
}

export function ChunkRankingDashboard({
  report,
}: {
  report: ChunkRankingReportDetail;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-6">
      <div className="grid min-w-0 gap-6 xl:grid-cols-2">
        <RankingPerformance report={report} />
        <RetrievalLatency report={report} />
      </div>

      <RankingMetricsTable report={report} />

      <LatencyMetricsTable report={report} />
    </div>
  );
}
