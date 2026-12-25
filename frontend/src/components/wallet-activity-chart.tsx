"use client";

import { useState } from "react";

import { formatNumber, humanizeCategory } from "@/lib/format";
import type { CategoryActivitySummary, DailyActivityBucket } from "@/lib/types";

export function DailyActivityChart({ buckets }: { buckets: DailyActivityBucket[] }) {
  const [hovered, setHovered] = useState<DailyActivityBucket | null>(null);

  if (buckets.length === 0) {
    return (
      <div className="rounded border border-dashed border-border py-8 text-center text-xs text-text-muted">
        No timestamped daily activity buckets available for this dataset.
      </div>
    );
  }

  const maxCount = Math.max(...buckets.map((b) => b.total_count), 1);

  return (
    <div className="space-y-3">
      <div className="flex min-h-[20px] items-center justify-between text-xs text-text-muted">
        {hovered ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-[11px] tabular-nums text-text">
            <span>{hovered.date}</span>
            <span className="text-text-secondary">
              Total: {formatNumber(hovered.total_count)}
            </span>
            <span className="text-text-secondary">
              In: {formatNumber(hovered.incoming_count)}
            </span>
            <span className="text-text-secondary">
              Out: {formatNumber(hovered.outgoing_count)}
            </span>
            {hovered.self_count > 0 && (
              <span className="text-text-secondary">
                Self: {formatNumber(hovered.self_count)}
              </span>
            )}
          </div>
        ) : (
          <span>UTC daily transfer counts ({buckets.length} active days)</span>
        )}
        <span className="font-mono text-[11px] tabular-nums">
          Peak: {formatNumber(maxCount)}/day
        </span>
      </div>

      <div
        className="flex h-36 items-end gap-[2px] rounded border border-border bg-surface-subtle/40 px-2 pb-2 pt-3"
        role="img"
        aria-label={`Daily activity bar chart across ${buckets.length} active UTC days with peak ${maxCount} transfers per day`}
      >
        {buckets.map((bucket) => {
          const heightPct = Math.max((bucket.total_count / maxCount) * 100, 4);
          const isHovered = hovered?.date === bucket.date;
          return (
            <div
              key={bucket.date}
              onMouseEnter={() => setHovered(bucket)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(bucket)}
              onBlur={() => setHovered(null)}
              tabIndex={0}
              className="group relative flex h-full min-w-[4px] flex-1 items-end focus:outline-none"
              aria-label={`${bucket.date}: ${bucket.total_count} transfers`}
            >
              <div
                style={{ height: `${heightPct}%` }}
                className={`w-full rounded-t-[2px] transition-colors ${
                  isHovered
                    ? "bg-text"
                    : "bg-text-secondary/55 group-hover:bg-text group-focus-visible:bg-text"
                }`}
              />
            </div>
          );
        })}
      </div>

      <div className="flex items-center justify-between font-mono text-[10px] text-text-muted">
        <span>{buckets[0]?.date}</span>
        <span>{buckets[buckets.length - 1]?.date}</span>
      </div>
    </div>
  );
}

export function CategoryBreakdownBars({
  items,
  total,
}: {
  items: CategoryActivitySummary[];
  total: number;
}) {
  if (items.length === 0 || total === 0) {
    return (
      <div className="text-xs text-text-muted">No transfer category activity observed.</div>
    );
  }

  const sorted = [...items].sort((a, b) => b.total_count - a.total_count);

  return (
    <div className="space-y-3">
      {sorted.map((item) => {
        const pct = total > 0 ? (item.total_count / total) * 100 : 0;
        return (
          <div key={item.category} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-text">{humanizeCategory(item.category)}</span>
              <span className="font-mono text-[11px] tabular-nums text-text-secondary">
                {formatNumber(item.total_count)}{" "}
                <span className="text-text-muted">({pct.toFixed(1)}%)</span>
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
              <div
                className="h-full rounded-full bg-text-secondary/80"
                style={{ width: `${Math.max(pct, 1)}%` }}
              />
            </div>
            <div className="flex gap-3 font-mono text-[10px] tabular-nums text-text-muted">
              <span>In {formatNumber(item.incoming_count)}</span>
              <span>Out {formatNumber(item.outgoing_count)}</span>
              {item.self_count > 0 && <span>Self {formatNumber(item.self_count)}</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
