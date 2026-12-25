import type {
  EvaluationReportDetail,
  EvaluationReportList,
} from "../contracts/analytics";

import {
  decodeEvaluationReportSummary,
  optionalNullable,
  requireArray,
  requireObject,
  requireReportId,
} from "./analytics-common.ts";

import {
  decodeAnswerQualityReportDetail,
} from "./analytics-answer-quality.ts";

import {
  decodeChunkRankingReportDetail,
  decodeEvidenceRetrievalReportDetail,
} from "./analytics-retrieval.ts";

export function decodeEvaluationReportList(
  payload: unknown,
): EvaluationReportList {
  const value = requireObject(
    payload,
    "evaluation report catalog",
  );

  const items = requireArray(
    value.items,
    "evaluation reports",
  ).map(decodeEvaluationReportSummary);

  const reportIds = new Set(
    items.map((item) => item.report_id),
  );

  if (reportIds.size !== items.length) {
    throw new TypeError(
      "Evaluation report identifiers must be unique.",
    );
  }

  const defaultReportId = optionalNullable(
    value.default_report_id,
    requireReportId,
    "default report identifier",
  );

  if (
    defaultReportId !== null &&
    !reportIds.has(defaultReportId)
  ) {
    throw new TypeError(
      "Default evaluation report is not in the catalog.",
    );
  }

  return {
    items,
    default_report_id: defaultReportId,
  };
}

export function decodeEvaluationReportDetail(
  payload: unknown,
): EvaluationReportDetail {
  const value = requireObject(
    payload,
    "evaluation report",
  );

  const summary = decodeEvaluationReportSummary(
    value.summary,
  );

  switch (summary.metric_family) {
    case "deterministic_answer_quality":
      return decodeAnswerQualityReportDetail(value);

    case "chunk_ranking":
      return decodeChunkRankingReportDetail(value);

    case "evidence_retrieval":
      return decodeEvidenceRetrievalReportDetail(value);
  }
}
