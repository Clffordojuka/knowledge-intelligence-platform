import { expect, test as base, type Page } from "@playwright/test";

const catalogPath = "/api/kip/analytics/reports";
const answerId = "answer-quality-test";
const rankingId = "retrieval-v2";
const evidenceId = "retrieval-chunking-invariant";

function aggregate(count: number, assessed: number, accuracy: number | null, metrics: Record<string, { mean: number; count: number }> = {}) {
  return {
    case_count: count,
    assessable_behavior_count: assessed,
    unassessable_behavior_count: count - assessed,
    behavior_accuracy: accuracy,
    quality_metrics: metrics,
  };
}

function answerFixture() {
  const quality = {
    lexical_fact_coverage: { mean: 0, count: 11 },
    source_precision: { mean: 1, count: 11 },
    source_recall: { mean: 1, count: 11 },
    evidence_coverage: { mean: 0.5, count: 11 },
  };
  const answered = Array.from({ length: 11 }, (_, index) => ({
    case_id: `aq${String(index + 1).padStart(3, "0")}`,
    category: "direct_factual",
    difficulty: "easy",
    expected_behavior: "answerable",
    actual_status: "answered",
    behavior_correct: true,
    latency_ms: 100,
    lexical_fact_coverage: 0,
    source_precision: 1,
    source_recall: 1,
    evidence_coverage: 0.5,
    citation_count: 1,
    expected_sources_found_count: 1,
    unexpected_sources_count: 0,
    missing_evidence_count: 0,
  }));
  return {
    summary: {
      report_id: answerId,
      title: "Synthetic answer quality",
      kind: "answer_quality",
      metric_family: "deterministic_answer_quality",
      source_artifact: "answer_quality_test.json",
      dataset_name: "answer_quality",
      dataset_version: "1.0",
      sample_count: 12,
      coverage: "focused_subset",
    },
    method: "Public API evaluation",
    chunking_strategy: "section_aware",
    corpus_document_count: 1,
    retrieval_config: { retrieval_limit: 10, rerank: false, semantic_weight: 0 },
    quality_methodology: "Deterministic measurements",
    clarification_handling: "Not independently assessed",
    operational_measurements: "Request wall-clock latency",
    overall: aggregate(12, 11, 1, quality),
    by_category: {
      direct_factual: aggregate(11, 11, 1, quality),
      ambiguous: aggregate(1, 0, null),
    },
    operational_metrics: {
      request_latency: {
        count: 12, mean_ms: 1300 / 12, median_ms: 100, min_ms: 100, max_ms: 200,
      },
      token_usage: null,
      api_cost: null,
    },
    cases: [
      ...answered,
      {
        case_id: "aq012",
        category: "ambiguous",
        difficulty: "hard",
        expected_behavior: "clarification_required",
        actual_status: "insufficient_evidence",
        behavior_correct: null,
        latency_ms: 200,
        citation_count: 0,
        expected_sources_found_count: 0,
        unexpected_sources_count: 0,
        missing_evidence_count: 0,
      },
    ],
  };
}

function rankingFixture() {
  return {
    summary: {
      report_id: rankingId, title: "Synthetic ranking", kind: "retrieval",
      metric_family: "chunk_ranking", source_artifact: "ranking_test.json",
      dataset_name: "retrieval", dataset_version: "2.0", sample_count: 10,
      coverage: "full_dataset",
    },
    evaluation_cutoff: 5,
    configuration: { top_k: 5, warmup_runs_per_strategy: 0, randomized_order: false },
    series: [
      {
        strategy: "semantic",
        metrics: { precision_at_k: 0.26, recall_at_k: 1, mrr: 0.9, ndcg_at_k: 0.91 },
        latency: { mean_latency_ms: 0 },
      },
      {
        strategy: "hybrid",
        metrics: { precision_at_k: 0.4, recall_at_k: 0.8, mrr: 0.75, ndcg_at_k: 0.85 },
        latency: { mean_latency_ms: 20 },
      },
    ],
  };
}

function evidenceFixture() {
  return {
    summary: {
      report_id: evidenceId, title: "Synthetic evidence retrieval", kind: "retrieval",
      metric_family: "evidence_retrieval", source_artifact: "evidence_test.json",
      dataset_name: "retrieval", dataset_version: "2.0", sample_count: 10,
      coverage: "full_dataset",
    },
    relevance_unit: "source_document_evidence_span",
    configuration: { retrieval_limit: 24 },
    series: [
      {
        strategy: "semantic", chunking_variant: "character", condition: "retrieved_chunks",
        metrics: {
          recall_at_chunk_cutoffs: [{ cutoff: 10, value: 1 }, { cutoff: 5, value: 0.8 }],
          recall_at_character_budgets: [{ character_budget: 2000, value: 0.8 }, { character_budget: 1000, value: 0.5 }],
          mean_reciprocal_rank: 0.9,
        },
      },
      {
        strategy: "semantic", chunking_variant: "section_aware", condition: "retrieved_chunks",
        metrics: {
          recall_at_chunk_cutoffs: [{ cutoff: 10, value: 1 }, { cutoff: 5, value: 0.9 }],
          recall_at_character_budgets: [{ character_budget: 2000, value: 0.9 }],
          mean_reciprocal_rank: 0.95,
        },
      },
      {
        strategy: "semantic", chunking_variant: "section_aware", condition: "expanded_context",
        metrics: {
          recall_at_character_budgets: [{ character_budget: 4000, value: 1 }],
          mean_reciprocal_rank: 0.95,
        },
      },
    ],
  };
}

type Report = ReturnType<typeof answerFixture> | ReturnType<typeof rankingFixture> | ReturnType<typeof evidenceFixture>;
type Reply = { status: number; body: unknown };
type Gateway = {
  requests: string[];
  setCatalog: (ids: string[], defaultId: string | null) => void;
  failCatalog: (value: boolean) => void;
  setDetail: (id: string, reply: Reply | null) => void;
};

const test = base.extend<{ gateway: Gateway }>({
  gateway: [async ({ context }, provideFixture) => {
    const reports = new Map<string, Report>([
      [answerId, answerFixture()], [rankingId, rankingFixture()], [evidenceId, evidenceFixture()],
    ]);
    let ids = [rankingId, answerId, evidenceId];
    let defaultId: string | null = answerId;
    let catalogFails = false;
    const replies = new Map<string, Reply>();
    const requests: string[] = [];
    const unexpected: string[] = [];
    const error = { status: 503, body: { detail: "Synthetic report unavailable" } };

    await context.route("**/api/kip/**", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname;
      if (request.method() !== "GET" || url.search ||
        (path !== catalogPath && !reports.has(path.slice(catalogPath.length + 1))) ||
        (path !== catalogPath && !path.startsWith(catalogPath + "/"))) {
        unexpected.push(`${request.method()} ${path}${url.search}`);
        await route.abort("blockedbyclient");
        return;
      }
      requests.push(path);
      let reply: Reply;
      if (path === catalogPath) {
        reply = catalogFails ? error : {
          status: 200,
          body: { items: ids.map((id) => reports.get(id)!.summary), default_report_id: defaultId },
        };
      } else {
        const id = path.slice(catalogPath.length + 1);
        reply = replies.get(id) ?? { status: 200, body: reports.get(id) };
      }
      await route.fulfill({
        status: reply.status,
        headers: { "content-type": "application/json", "x-correlation-id": "kip-analytics-browser-test" },
        body: JSON.stringify(reply.body),
      });
    });

    await provideFixture({
      requests,
      setCatalog: (nextIds, nextDefault) => { ids = nextIds; defaultId = nextDefault; },
      failCatalog: (value) => { catalogFails = value; },
      setDetail: (id, reply) => { if (reply) replies.set(id, reply); else replies.delete(id); },
    });
    expect(unexpected, "Unexpected application gateway requests").toEqual([]);
  }, { auto: true }],
});

function reportSelector(page: Page) {
  return page.getByRole("combobox", { name: "Evaluation report" });
}

async function openAnalytics(page: Page) {
  const response = await page.goto("/analytics");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "Analytics", exact: true })).toBeVisible();
}

function reportHeading(page: Page, title: string) {
  return page.getByRole("heading", { name: title, exact: true });
}

function sectionWithHeading(page: Page, title: string) {
  return page.locator("section").filter({ has: reportHeading(page, title) });
}

function detailPath(id: string) {
  return `${catalogPath}/${id}`;
}

test("empty catalog shows an explicit empty state without fetching detail", async ({ page, gateway }) => {
  gateway.setCatalog([], null);
  await openAnalytics(page);
  await expect(reportHeading(page, "No evaluation reports available")).toBeVisible();
  await expect(reportSelector(page)).toBeDisabled();
  expect(gateway.requests).toEqual([catalogPath]);
});

test("catalog default identifies the answer quality report and preserves provenance and measured zero", async ({ page, gateway }) => {
  await openAnalytics(page);
  await expect(reportHeading(page, "Synthetic answer quality")).toBeVisible();
  await expect(reportSelector(page)).toHaveValue(answerId);
  await expect(page.getByText("12 evaluation cases", { exact: true })).toBeVisible();
  await expect(page.getByText("Focused subset", { exact: true })).toBeVisible();
  const overview = page.getByRole("region", { name: "Answer quality overview" });
  await expect(overview.getByText("11 of 12 cases assessable", { exact: true })).toBeVisible();
  await expect(overview.getByText("50%", { exact: true })).toBeVisible();
  const measurements = page.locator("section[aria-labelledby='quality-measurements-heading']");
  await expect(measurements.getByText("0%", { exact: true })).toBeVisible();
  await page.getByText("Report provenance", { exact: true }).click();
  await expect(page.getByText("answer_quality_test.json", { exact: true })).toBeVisible();
  await page.getByText("Evaluation methodology", { exact: true }).click();
  await expect(page.getByText("Public API evaluation", { exact: true })).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId)]);
});

test("case pagination and combined filters preserve measured zero and unassessed behavior", async ({ page, gateway }) => {
  await openAnalytics(page);
  await expect(page.getByText("12 of 12 cases", { exact: true })).toBeVisible();
  await expect(page.getByText("Page 1 of 2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next case page" }).click();
  await expect(page.getByText("Page 2 of 2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Inspect case aq012" }).click();
  await expect(reportHeading(page, "aq012")).toBeVisible();
  const details = page.locator("section").filter({ has: reportHeading(page, "aq012") }).last();
  await expect(details.getByText("Clarification required", { exact: true })).toBeVisible();
  await expect(details.getByText("Not measured", { exact: true })).toHaveCount(4);
  await page.getByRole("combobox", { name: "Category", exact: true }).selectOption("ambiguous");
  await page.getByRole("combobox", { name: "Difficulty", exact: true }).selectOption("hard");
  await page.getByRole("combobox", { name: "Behavior", exact: true }).selectOption("unassessed");
  await expect(page.getByText("1 of 12 cases", { exact: true })).toBeVisible();
  await expect(page.getByText("Page 1 of 1", { exact: true })).toBeVisible();
  await page.getByRole("searchbox", { name: "Case ID" }).fill("not-a-case");
  await expect(reportHeading(page, "No matching evaluation cases")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).first().click();
  await expect(page.getByText("12 of 12 cases", { exact: true })).toBeVisible();
  await expect(reportHeading(page, "aq001")).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId)]);
});

test("switching to chunk ranking exposes distinct ranking metrics and recorded zero latency", async ({ page, gateway }) => {
  await openAnalytics(page);
  await expect(reportHeading(page, "Synthetic answer quality")).toBeVisible();
  await reportSelector(page).selectOption(rankingId);
  await expect(reportHeading(page, "Synthetic ranking")).toBeVisible();
  await expect(reportHeading(page, "Evaluation cases")).toHaveCount(0);
  const ranking = sectionWithHeading(page, "Ranking performance");
  const metric = page.getByRole("group", { name: "Ranking metric" });
  await expect(metric.getByRole("button", { name: "nDCG@5", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(ranking.getByText("91%", { exact: true })).toBeVisible();
  await metric.getByRole("button", { name: "Precision@5", exact: true }).click();
  await expect(ranking.getByText("26%", { exact: true })).toBeVisible();
  await expect(ranking.getByText("40%", { exact: true })).toBeVisible();
  await expect(sectionWithHeading(page, "Mean retrieval latency").getByText("0 ms", { exact: true })).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId), detailPath(rankingId)]);
});

test("evidence comparisons distinguish character-budget recall, missing measurements and evaluation conditions", async ({ page, gateway }) => {
  gateway.setCatalog([evidenceId], evidenceId);
  await openAnalytics(page);
  await expect(reportHeading(page, "Synthetic evidence retrieval")).toBeVisible();
  const chart = sectionWithHeading(page, "Evidence retrieval performance");
  const metric = page.getByRole("combobox", { name: "Evidence metric" });
  await expect(metric).toHaveValue("recall-chunks-5");
  await expect(chart.getByText("80%", { exact: true })).toBeVisible();
  await expect(chart.getByText("90%", { exact: true })).toBeVisible();
  await metric.selectOption("recall-characters-1000");
  await expect(chart.getByText("50%", { exact: true })).toBeVisible();
  await expect(chart.getByText("Not measured", { exact: true })).toBeVisible();
  await page.getByRole("combobox", { name: "Evaluation condition" }).selectOption({ label: "Expanded context" });
  await expect(metric).toHaveValue("recall-characters-4000");
  await expect(chart.getByText("100%", { exact: true })).toBeVisible();
  await expect(chart.getByText("Evaluation condition: Expanded context.", { exact: true })).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, detailPath(evidenceId)]);
});

test("catalog HTTP failure recovers only after explicit retry", async ({ page, gateway }) => {
  gateway.failCatalog(true);
  await openAnalytics(page);
  const alert = page.getByRole("alert").filter({ has: reportHeading(page, "Unable to load evaluation reports") });
  await expect(alert).toBeVisible();
  await expect(alert.getByText("Request ID: kip-analytics-browser-test", { exact: true })).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath]);
  gateway.failCatalog(false);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(reportHeading(page, "Synthetic answer quality")).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, catalogPath, detailPath(answerId)]);
});

test("report detail failure recovers without reloading the catalog", async ({ page, gateway }) => {
  gateway.setDetail(answerId, { status: 503, body: { detail: "Synthetic detail unavailable" } });
  await openAnalytics(page);
  const alert = page.getByRole("alert").filter({ has: reportHeading(page, "Unable to load evaluation report") });
  await expect(alert).toBeVisible();
  await expect(reportHeading(page, "Synthetic answer quality")).toHaveCount(0);
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId)]);
  gateway.setDetail(answerId, null);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(reportHeading(page, "Synthetic answer quality")).toBeVisible();
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId), detailPath(answerId)]);
});

test("a valid report returned for a different identifier is rejected", async ({ page, gateway }) => {
  gateway.setDetail(answerId, { status: 200, body: rankingFixture() });
  await openAnalytics(page);
  await expect(reportHeading(page, "Unable to load evaluation report")).toBeVisible();
  await expect(reportHeading(page, "Synthetic ranking")).toHaveCount(0);
  await expect(reportHeading(page, "Synthetic answer quality")).toHaveCount(0);
  expect(gateway.requests).toEqual([catalogPath, detailPath(answerId)]);
});

test("refresh replaces a removed selection with the current catalog default", async ({ page, gateway }) => {
  await openAnalytics(page);
  await expect(reportHeading(page, "Synthetic answer quality")).toBeVisible();
  await reportSelector(page).selectOption(rankingId);
  await expect(reportHeading(page, "Synthetic ranking")).toBeVisible();
  gateway.setCatalog([answerId, evidenceId], evidenceId);
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(reportSelector(page)).toHaveValue(evidenceId);
  await expect(reportHeading(page, "Synthetic evidence retrieval")).toBeVisible();
  await expect(reportHeading(page, "Synthetic ranking")).toHaveCount(0);
  expect(gateway.requests.filter((path) => path === catalogPath)).toHaveLength(2);
  expect(gateway.requests.filter((path) => path === detailPath(evidenceId))).toHaveLength(1);
});
