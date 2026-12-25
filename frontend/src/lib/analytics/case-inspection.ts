import type {
  AnswerQualityCase,
} from "../api/contracts/analytics";

export type BehaviorFilter =
  | "all"
  | "matched"
  | "mismatched"
  | "unassessed";

export type CaseFilters = {
  search: string;
  category: AnswerQualityCase["category"] | "all";
  difficulty: AnswerQualityCase["difficulty"] | "all";
  behavior: BehaviorFilter;
};

export const DEFAULT_CASE_FILTERS: CaseFilters = {
  search: "",
  category: "all",
  difficulty: "all",
  behavior: "all",
};

export const CASE_PAGE_SIZE = 10;

export const CASE_CATEGORY_LABELS: Record<
  AnswerQualityCase["category"],
  string
> = {
  direct_factual: "Direct factual",
  multi_part: "Multi-part",
  cross_document: "Cross-document",
  unanswerable: "Unanswerable",
  ambiguous: "Ambiguous",
};

export const CASE_DIFFICULTY_LABELS: Record<
  AnswerQualityCase["difficulty"],
  string
> = {
  easy: "Easy",
  medium: "Medium",
  hard: "Hard",
};

export const EXPECTED_BEHAVIOR_LABELS: Record<
  AnswerQualityCase["expected_behavior"],
  string
> = {
  answerable: "Answerable",
  insufficient_evidence: "Insufficient evidence",
  clarification_required: "Clarification required",
};

export const ACTUAL_STATUS_LABELS: Record<
  AnswerQualityCase["actual_status"],
  string
> = {
  answered: "Answered",
  insufficient_evidence: "Insufficient evidence",
};

export function behaviorOutcome(
  value: boolean | null,
): Exclude<BehaviorFilter, "all"> {
  if (value === null) {
    return "unassessed";
  }

  return value ? "matched" : "mismatched";
}

export function behaviorOutcomeLabel(
  value: boolean | null,
): string {
  switch (behaviorOutcome(value)) {
    case "matched":
      return "Matched";
    case "mismatched":
      return "Mismatch";
    case "unassessed":
      return "Not assessed";
  }
}

export function filterEvaluationCases(
  cases: readonly AnswerQualityCase[],
  filters: CaseFilters,
): AnswerQualityCase[] {
  const query = filters.search.trim().toLowerCase();

  return cases.filter((item) => {
    if (
      query &&
      !item.case_id.toLowerCase().includes(query)
    ) {
      return false;
    }

    if (
      filters.category !== "all" &&
      item.category !== filters.category
    ) {
      return false;
    }

    if (
      filters.difficulty !== "all" &&
      item.difficulty !== filters.difficulty
    ) {
      return false;
    }

    if (
      filters.behavior !== "all" &&
      behaviorOutcome(item.behavior_correct) !== filters.behavior
    ) {
      return false;
    }

    return true;
  });
}

export function paginateEvaluationCases(
  cases: readonly AnswerQualityCase[],
  requestedPage: number,
) {
  const pageCount = Math.max(
    1,
    Math.ceil(cases.length / CASE_PAGE_SIZE),
  );

  const page = Math.min(
    pageCount,
    Math.max(
      1,
      Number.isFinite(requestedPage)
        ? Math.trunc(requestedPage)
        : 1,
    ),
  );

  const offset = (page - 1) * CASE_PAGE_SIZE;

  return {
    page,
    pageCount,
    items: cases.slice(offset, offset + CASE_PAGE_SIZE),
    total: cases.length,
  };
}

export function resolveCaseSelection(
  cases: readonly AnswerQualityCase[],
  requestedId: string | null,
): AnswerQualityCase | null {
  return (
    cases.find((item) => item.case_id === requestedId) ??
    cases[0] ??
    null
  );
}
