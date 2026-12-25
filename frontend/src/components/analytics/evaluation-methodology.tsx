import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";

import {
  isAnswerQualityReport,
  isChunkRankingReport,
  type AnswerQualityReportDetail,
  type ChunkRankingReportDetail,
  type EvidenceRetrievalReportDetail,
} from "@/lib/api/contracts/analytics";

import {
  answerQualityConfigurationRows,
  retrievalConfigurationRows,
  definitionRows,
  formatDefinitionLabel,
  type ConfigurationRow,
} from "@/lib/analytics/methodology-format";

type EvaluationDetail =
  | AnswerQualityReportDetail
  | ChunkRankingReportDetail
  | EvidenceRetrievalReportDetail;

function Disclosure({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <details className="group border-t">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-4 text-sm font-medium transition-colors hover:bg-muted/30 sm:px-6 [&::-webkit-details-marker]:hidden">
        {title}
        <ChevronDown
          aria-hidden="true"
          className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
        />
      </summary>

      <div className="space-y-5 px-5 pb-6 pt-2 sm:px-6">
        {children}
      </div>
    </details>
  );
}

function ConfigurationGrid({
  rows,
}: {
  rows: ConfigurationRow[];
}) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No configuration settings were recorded in this report.
      </p>
    );
  }

  return (
    <>
      <dl className="grid grid-cols-1 gap-x-8 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
        {rows.map((row) => (
          <div key={row.label} className="min-w-0 space-y-1">
            <dt className="text-sm text-muted-foreground">
              {row.label}
            </dt>
            <dd className="break-words text-sm font-medium tabular-nums">
              {row.value}
            </dd>
          </div>
        ))}
      </dl>

      <p className="text-xs leading-relaxed text-muted-foreground">
        Only recorded settings are shown. Omitted settings should
        not be interpreted as disabled or zero-valued.
      </p>
    </>
  );
}

function MethodologyText({
  label,
  value,
}: {
  label: string;
  value: string | null | undefined;
}) {
  if (!value) {
    return null;
  }

  return (
    <div className="space-y-2">
      <h3 className="text-sm font-medium">
        {label}
      </h3>
      <p className="break-words text-sm leading-relaxed text-muted-foreground">
        {value}
      </p>
    </div>
  );
}

function DefinitionList({
  rows,
}: {
  rows: ConfigurationRow[];
}) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No additional definitions were recorded.
      </p>
    );
  }

  return (
    <dl className="space-y-5">
      {rows.map((row) => (
        <div key={row.label} className="space-y-2">
          <dt className="text-sm font-medium">
            {row.label}
          </dt>
          <dd className="break-words text-sm leading-relaxed text-muted-foreground">
            {row.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function AnswerQualityMethodology({
  report,
}: {
  report: AnswerQualityReportDetail;
}) {
  const definitions = definitionRows(
    report.metric_definitions,
  );

  const limitations = definitionRows(
    report.unimplemented_quality_dimensions,
  );

  return (
    <>
      <Disclosure title="Evaluation methodology">
        <MethodologyText
          label="Evaluation method"
          value={report.method}
        />

        <dl className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div className="space-y-1">
            <dt className="text-sm text-muted-foreground">
              Chunking strategy
            </dt>
            <dd className="text-sm font-medium">
              {report.chunking_strategy
                ? formatDefinitionLabel(report.chunking_strategy)
                : "Not recorded"}
            </dd>
          </div>

          <div className="space-y-1">
            <dt className="text-sm text-muted-foreground">
              Corpus documents
            </dt>
            <dd className="text-sm font-medium">
              {report.corpus_document_count}
            </dd>
          </div>
        </dl>

        <MethodologyText
          label="Quality evaluation"
          value={report.quality_methodology}
        />

        <MethodologyText
          label="Clarification handling"
          value={report.clarification_handling}
        />

        <MethodologyText
          label="Operational measurements"
          value={report.operational_measurements}
        />
      </Disclosure>

      <Disclosure title="Recorded retrieval configuration">
        <ConfigurationGrid
          rows={answerQualityConfigurationRows(
            report.retrieval_config,
          )}
        />
      </Disclosure>

      <Disclosure title="Metric definitions">
        <DefinitionList rows={definitions} />
      </Disclosure>

      <Disclosure title="Evaluation limitations">
        {limitations.length > 0 ? (
          <DefinitionList rows={limitations} />
        ) : (
          <p className="text-sm text-muted-foreground">
            No additional unimplemented quality dimensions
            were recorded.
          </p>
        )}

        <p className="border-t pt-4 text-sm leading-relaxed text-muted-foreground">
          Deterministic measurements do not establish semantic
          correctness, factual faithfulness or complete answer quality.
        </p>
      </Disclosure>
    </>
  );
}

function RetrievalMethodology({
  report,
}: {
  report: ChunkRankingReportDetail | EvidenceRetrievalReportDetail;
}) {
  return (
    <>
      <Disclosure title="Evaluation methodology">
        {report.methodology ? (
          <MethodologyText
            label="Experiment methodology"
            value={report.methodology}
          />
        ) : (
          <p className="text-sm text-muted-foreground">
            Detailed evaluation methodology was not recorded.
          </p>
        )}

        {isChunkRankingReport(report) ? (
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">
              Evaluation cutoff
            </p>
            <p className="text-sm font-medium">
              Top {report.evaluation_cutoff} chunks
            </p>
          </div>
        ) : (
          <MethodologyText
            label="Relevance unit"
            value={formatDefinitionLabel(report.relevance_unit)}
          />
        )}

        <p className="text-sm leading-relaxed text-muted-foreground">
          {isChunkRankingReport(report)
            ? "Ranking metrics evaluate retrieved chunks at the recorded cutoff."
            : "Evidence retrieval metrics evaluate source evidence at recorded cutoffs or character budgets."}
        </p>
      </Disclosure>

      <Disclosure title="Recorded experiment configuration">
        <ConfigurationGrid
          rows={retrievalConfigurationRows(
            report.configuration,
          )}
        />
      </Disclosure>

      <Disclosure title="Latency methodology and limitations">
        {report.latency_methodology ? (
          <MethodologyText
            label="Measurement methodology"
            value={report.latency_methodology}
          />
        ) : (
          <p className="text-sm text-muted-foreground">
            Detailed latency methodology was not recorded.
          </p>
        )}

        <p className="text-sm leading-relaxed text-muted-foreground">
          These are historical retrieval-stage measurements.
          They do not represent end-to-end question-answering
          latency or current production performance.
        </p>
      </Disclosure>
    </>
  );
}

export function EvaluationMethodology({
  report,
}: {
  report: EvaluationDetail;
}) {
  return (
    <section className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <div className="space-y-2 p-5 sm:p-6">
        <h2 className="text-lg font-semibold">
          Methodology and configuration
        </h2>

        <p className="text-sm leading-relaxed text-muted-foreground">
          Inspect the methods, recorded settings and limitations
          associated with this historical evaluation report.
        </p>
      </div>

      {isAnswerQualityReport(report) ? (
        <AnswerQualityMethodology report={report} />
      ) : (
        <RetrievalMethodology report={report} />
      )}
    </section>
  );
}
