import type { DocumentLifecycleStatus } from "@/lib/api/contracts/documents";
import { cn } from "@/lib/utils";

type DocumentStatusBadgeProps = {
  status: DocumentLifecycleStatus;
  kind: "processing" | "indexing";
};

const statusStyles: Record<DocumentLifecycleStatus, string> = {
  pending:
    "border-border bg-muted text-muted-foreground",
  processing:
    "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900 dark:bg-blue-950/50 dark:text-blue-300",
  completed:
    "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300",
  failed:
    "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300",
};

const statusLabels = {
  processing: {
    pending: "Pending",
    processing: "Processing",
    completed: "Completed",
    failed: "Failed",
  },
  indexing: {
    pending: "Pending",
    processing: "Indexing",
    completed: "Indexed",
    failed: "Failed",
  },
} as const;

export function DocumentStatusBadge({
  status,
  kind,
}: DocumentStatusBadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex w-fit items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-medium",
        statusStyles[status],
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "size-1.5 shrink-0 rounded-full bg-current",
          status === "processing" && "animate-pulse motion-reduce:animate-none",
        )}
      />
      {statusLabels[kind][status]}
    </span>
  );
}
