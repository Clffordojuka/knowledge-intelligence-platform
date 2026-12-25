import type {
  AnswerQualityReportDetail,
  ScoreSummary,
} from "@/lib/api/contracts/analytics";

import {
  formatLatency,
  formatMetricSamples,
  formatScore,
  getAnswerQualityCategoryRows,
  getAnswerQualityMetricRows,
} from "@/lib/analytics/metric-format";

function MetricCard({
  label,
  value,
  description,
}: {
  label: string;
  value: string;
  description: string;
}) {
  return (
    <div className="min-w-0 rounded-xl border bg-card p-5">
      <p className="text-sm font-medium text-muted-foreground">
        {label}
      </p>

      <p className="mt-3 break-words text-2xl font-semibold tracking-tight tabular-nums">
        {value}
      </p>

      <p className="mt-2 text-xs leading-5 text-muted-foreground">
        {description}
      </p>
    </div>
  );
}

function QualityMetricBar({
  label,
  measurement,
}: {
  label: string;
  measurement: ScoreSummary | null;
}) {
  const mean = measurement?.mean ?? null;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm font-medium">
          {label}
        </span>

        <span className="text-sm font-medium tabular-nums">
          {formatScore(mean)}
        </span>
      </div>

      {mean !== null ? (
        <div
          aria-hidden="true"
          className="h-2.5 overflow-hidden rounded-full bg-muted"
        >
          <div
            className="h-full rounded-full bg-emerald-500"
            style={{ width: `${mean * 100}%` }}
          />
        </div>
      ) : (
        <div
          aria-hidden="true"
          className="h-2.5 rounded-full border border-dashed"
        />
      )}

      <p className="text-xs text-muted-foreground">
        {formatMetricSamples(measurement)}
      </p>
    </div>
  );
}

function CategoryBreakdown({
  report,
}: {
  report: AnswerQualityReportDetail;
}) {
  const categories = getAnswerQualityCategoryRows(
    report,
  );

  return (
    <section
      aria-labelledby="answer-category-heading"
      className="min-w-0 overflow-hidden rounded-xl border bg-card"
    >
      <header className="border-b p-5">
        <h3
          id="answer-category-heading"
          className="font-semibold"
        >
          Category breakdown
        </h3>

        <p className="mt-1 text-sm text-muted-foreground">
          Evaluation results by question category.
        </p>
      </header>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] border-collapse text-left text-sm">
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-3 font-medium">
                Category
              </th>

              <th scope="col" className="px-3 py-3 text-right font-medium">
                Cases
              </th>

              <th scope="col" className="px-3 py-3 text-right font-medium">
                Assessable
              </th>

              <th scope="col" className="px-3 py-3 text-right font-medium">
                Behavior accuracy
              </th>

              <th scope="col" className="px-5 py-3 text-right font-medium">
                Evidence coverage
              </th>
            </tr>
          </thead>

          <tbody>
            {categories.map((item) => (
              <tr
                key={item.category}
                className="border-t"
              >
                <th
                  scope="row"
                  className="px-5 py-4 font-medium"
                >
                  {item.label}
                </th>

                <td className="px-3 py-4 text-right tabular-nums">
                  {item.aggregate.case_count}
                </td>

                <td className="px-3 py-4 text-right tabular-nums">
                  {item.aggregate.assessable_behavior_count}
                </td>

                <td className="px-3 py-4 text-right tabular-nums">
                  {item.aggregate.behavior_accuracy === null
                    ? "Not assessed"
                    : formatScore(
                        item.aggregate.behavior_accuracy,
                      )}
                </td>

                <td className="px-5 py-4 text-right tabular-nums">
                  {formatScore(
                    item.aggregate.quality_metrics
                      .evidence_coverage?.mean ?? null,
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function OperationalMeasurements({
  report,
}: {
  report: AnswerQualityReportDetail;
}) {
  const operational = report.operational_metrics;
  const latency = operational.request_latency;

  const measurements = [
    {
      label: "Mean latency",
      value: formatLatency(latency.mean_ms),
    },
    {
      label: "Median latency",
      value: formatLatency(latency.median_ms),
    },
    {
      label: "Minimum latency",
      value: formatLatency(latency.min_ms),
    },
    {
      label: "Maximum latency",
      value: formatLatency(latency.max_ms),
    },
    {
      label: "Token usage",
      value: "Not measured",
    },
    {
      label: "API cost",
      value: "Not measured",
    },
  ];

  return (
    <section
      aria-labelledby="operational-measurements-heading"
      className="min-w-0 rounded-xl border bg-card p-5"
    >
      <h3
        id="operational-measurements-heading"
        className="font-semibold"
      >
        Operational measurements
      </h3>

      <p className="mt-1 text-sm text-muted-foreground">
        {latency.count} recorded request latency measurements.
      </p>

      <dl className="mt-5 grid grid-cols-2 gap-5 lg:grid-cols-3">
        {measurements.map((item) => (
          <div
            key={item.label}
            className="min-w-0 space-y-1"
          >
            <dt className="text-xs text-muted-foreground">
              {item.label}
            </dt>

            <dd className="break-words text-sm font-medium tabular-nums">
              {item.value}
            </dd>
          </div>
        ))}
      </dl>

      {operational.token_and_cost_note ? (
        <p className="mt-5 border-t pt-4 text-xs leading-5 text-muted-foreground">
          {operational.token_and_cost_note}
        </p>
      ) : null}
    </section>
  );
}

export function AnswerQualityDashboard({
  report,
}: {
  report: AnswerQualityReportDetail;
}) {
  const overall = report.overall;
  const quality = overall.quality_metrics;

  const latency =
    report.operational_metrics.request_latency;

  const metricRows = getAnswerQualityMetricRows(
    quality,
  );

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <section
        aria-label="Answer quality overview"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <MetricCard
          label="Behavior accuracy"
          value={formatScore(
            overall.behavior_accuracy,
          )}
          description={
            `${overall.assessable_behavior_count} of ${overall.case_count} cases assessable`
          }
        />

        <MetricCard
          label="Source recall"
          value={formatScore(
            quality.source_recall?.mean ?? null,
          )}
          description={formatMetricSamples(
            quality.source_recall,
          )}
        />

        <MetricCard
          label="Evidence coverage"
          value={formatScore(
            quality.evidence_coverage?.mean ?? null,
          )}
          description={formatMetricSamples(
            quality.evidence_coverage,
          )}
        />

        <MetricCard
          label="Mean request latency"
          value={formatLatency(latency.mean_ms)}
          description={
            `${latency.count} measured ${
              latency.count === 1 ? "request" : "requests"
            }`
          }
        />
      </section>

      <section
        aria-labelledby="quality-measurements-heading"
        className="min-w-0 rounded-xl border bg-card p-5 sm:p-6"
      >
        <h3
          id="quality-measurements-heading"
          className="font-semibold"
        >
          Answer quality measurements
        </h3>

        <p className="mt-1 text-sm text-muted-foreground">
          Deterministic evaluation metrics
        </p>

        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          {metricRows.map((item) => (
            <QualityMetricBar
              key={item.key}
              label={item.label}
              measurement={item.measurement}
            />
          ))}
        </div>

        <p className="mt-6 border-t pt-4 text-xs leading-5 text-muted-foreground">
          Behavior accuracy measures answer-versus-abstention behavior.
          These deterministic quality scores do not establish
          semantic correctness or faithfulness.
        </p>
      </section>

      <CategoryBreakdown report={report} />

      <OperationalMeasurements report={report} />
    </div>
  );
}
