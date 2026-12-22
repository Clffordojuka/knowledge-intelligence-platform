import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { DocumentListResponse } from "@/lib/api/contracts/documents";

type DocumentPaginationProps = {
  page: DocumentListResponse;
  disabled?: boolean;
  onOffsetChange: (offset: number) => void;
};

export function DocumentPagination({
  page,
  disabled = false,
  onOffsetChange,
}: DocumentPaginationProps) {
  const { items, total, limit, offset } = page;

  const first = items.length > 0 ? offset + 1 : 0;
  const last = items.length > 0 ? offset + items.length : 0;

  const canGoPrevious = offset > 0;
  const canGoNext = offset + limit < total;

  return (
    <nav
      aria-label="Document pagination"
      className="flex flex-col gap-3 border-t px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5"
    >
      <p className="text-sm text-muted-foreground" aria-live="polite">
        Showing{" "}
        <span className="font-medium text-foreground tabular-nums">
          {first}-{last}
        </span>
        {" of "}
        <span className="font-medium text-foreground tabular-nums">
          {total}
        </span>
        {" documents"}
      </p>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || !canGoPrevious}
          onClick={() => onOffsetChange(Math.max(0, offset - limit))}
        >
          <ChevronLeft aria-hidden="true" />
          Previous
        </Button>

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || !canGoNext}
          onClick={() => onOffsetChange(offset + limit)}
        >
          Next
          <ChevronRight aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}
