"use client";

import { useEffect, useState } from "react";

export { LOADING_MESSAGES } from "@/lib/loading-messages";

interface LoadingStatusProps {
  messages: readonly string[];
  intervalMs?: number;
  compact?: boolean;
}

export function LoadingStatus({
  messages,
  intervalMs = 2400,
  compact = false,
}: LoadingStatusProps) {
  const [index, setIndex] = useState(0);

  useEffect(() => {
    setIndex(0);
    if (messages.length <= 1) return;
    const id = window.setInterval(() => {
      setIndex((prev) => (prev + 1) % messages.length);
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [messages, intervalMs]);

  const currentMessage = messages[index] ?? messages[0] ?? "Loading...";

  return (
    <div
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2.5 text-text-secondary ${
        compact ? "text-xs" : "text-sm"
      }`}
    >
      <span className="relative flex h-2 w-2 shrink-0" aria-hidden="true">
        <span className="h-2 w-2 rounded-full bg-text-secondary nodara-pulse" />
      </span>
      <span>{currentMessage}</span>
    </div>
  );
}

export function SkeletonBlock({ className = "h-4 w-full" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`rounded bg-surface-subtle nodara-skeleton ${className}`}
    />
  );
}

export function PanelLoadingState({
  messages,
  rows = 3,
}: {
  messages: readonly string[];
  rows?: number;
}) {
  return (
    <div className="rounded-lg border border-border bg-surface p-6">
      <div className="mb-5">
        <LoadingStatus messages={messages} />
      </div>
      <div className="space-y-3">
        {Array.from({ length: rows }).map((_, i) => (
          <SkeletonBlock
            key={i}
            className={`h-4 ${i === rows - 1 ? "w-2/3" : "w-full"}`}
          />
        ))}
      </div>
    </div>
  );
}
