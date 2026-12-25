import { requestJson } from "./client.ts";

import type {
  EvaluationReportDetail,
  EvaluationReportList,
} from "./contracts/analytics";

import {
  decodeEvaluationReportDetail,
  decodeEvaluationReportList,
} from "./decoders/analytics.ts";

import {
  isReportId,
} from "./decoders/analytics-common.ts";

/**
 * Retrieve the registered historical evaluation snapshots.
 */
export function listAnalyticsReports(
  signal?: AbortSignal,
): Promise<EvaluationReportList> {
  return requestJson("/analytics/reports", {
    method: "GET",
    signal,
    decode: decodeEvaluationReportList,
  });
}

/**
 * Retrieve one registered historical evaluation report.
 */
export function getAnalyticsReport(
  reportId: string,
  signal?: AbortSignal,
): Promise<EvaluationReportDetail> {
  if (!isReportId(reportId)) {
    throw new TypeError(
      "A valid evaluation report identifier is required.",
    );
  }

  return requestJson(
    `/analytics/reports/${encodeURIComponent(reportId)}`,
    {
      method: "GET",
      signal,
      decode: (payload) => {
        const report = decodeEvaluationReportDetail(
          payload,
        );

        if (report.summary.report_id !== reportId) {
          throw new TypeError(
            "Evaluation report identifier mismatch.",
          );
        }

        return report;
      },
    },
  );
}
