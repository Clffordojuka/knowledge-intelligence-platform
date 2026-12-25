import type {
  ChunkingVariant,
} from "@/lib/api/contracts/analytics";

import {
  chunkingVariantLabel,
} from "@/lib/analytics/retrieval-presentation";

export function RetrievalComparisonBar({
  variant,
  value,
  fraction,
  showVariant,
  latency = false,
}: {
  variant: ChunkingVariant | null;
  value: string;
  fraction: number | null;
  showVariant: boolean;
  latency?: boolean;
}) {
  const color =
    variant === "character"
      ? "bg-sky-500"
      : variant === "section_aware"
        ? "bg-emerald-500"
        : latency
          ? "bg-sky-500"
          : "bg-emerald-500";

  return (
    <div className="min-w-0 space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        {showVariant ? (
          <span className="text-xs text-muted-foreground">
            {chunkingVariantLabel(variant)}
          </span>
        ) : (
          <span />
        )}

        <span className="text-sm font-medium tabular-nums">
          {value}
        </span>
      </div>

      {fraction !== null ? (
        <div
          aria-hidden="true"
          className="h-2.5 overflow-hidden rounded-full bg-muted"
        >
          <div
            className={`h-full rounded-full ${color}`}
            style={{
              width: `${Math.max(
                0,
                Math.min(1, fraction),
              ) * 100}%`,
            }}
          />
        </div>
      ) : (
        <div
          aria-hidden="true"
          className="h-2.5 rounded-full border border-dashed"
        />
      )}
    </div>
  );
}
