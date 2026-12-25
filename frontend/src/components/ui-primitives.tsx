"use client";

import { AlertCircle, Check, ChevronDown, Copy, ExternalLink } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { ApiError } from "@/lib/api";
import { formatLatency } from "@/lib/format";

export type BadgeTone = "neutral" | "ok" | "warn" | "danger" | "info";

const toneClasses: Record<BadgeTone, string> = {
  neutral: "bg-surface-subtle text-text-secondary border-border",
  ok: "bg-ok-bg text-ok-fg border-ok-border",
  warn: "bg-warn-bg text-warn-fg border-warn-border",
  danger: "bg-danger-bg text-danger-fg border-danger-border",
  info: "bg-info-bg text-info-fg border-info-border",
};

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium tracking-wide whitespace-nowrap ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function CopyButton({
  value,
  label = "Copy",
  className = "",
}: {
  value: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable.
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      title={copied ? "Copied" : label}
      aria-label={copied ? "Copied to clipboard" : label}
      className={`inline-flex items-center justify-center rounded p-1 text-text-muted transition-colors hover:bg-surface-subtle hover:text-text ${className}`}
    >
      {copied ? <Check className="h-3.5 w-3.5 text-ok-fg" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

export function ExternalAnchor({
  href,
  children,
  className = "",
}: {
  href: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`inline-flex items-center gap-1 text-text-secondary underline-offset-4 hover:text-text hover:underline ${className}`}
    >
      {children}
      <ExternalLink className="h-3 w-3 shrink-0 opacity-70" />
    </a>
  );
}

export function SectionCard({
  title,
  description,
  actions,
  children,
  className = "",
  noPadding = false,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  noPadding?: boolean;
}) {
  return (
    <section
      className={`rounded-lg border border-border bg-surface shadow-[var(--shadow-xs)] transition-colors ${className}`}
    >
      {(title || actions) && (
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-3.5">
          <div className="min-w-0">
            {title && (
              <h2 className="text-sm font-medium tracking-tight text-text">{title}</h2>
            )}
            {description && (
              <p className="mt-0.5 text-xs text-text-muted">{description}</p>
            )}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={noPadding ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function CollapsibleSection({
  title,
  description,
  meta,
  defaultOpen = false,
  noPadding = false,
  className = "",
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  meta?: ReactNode;
  defaultOpen?: boolean;
  noPadding?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <section
      className={`rounded-lg border border-border bg-surface shadow-[var(--shadow-xs)] ${className}`}
    >
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left transition-colors hover:bg-surface-hover/50"
      >
        <div className="min-w-0">
          <div className="text-sm font-medium tracking-tight text-text">{title}</div>
          {description && (
            <p className="mt-0.5 text-xs text-text-muted">{description}</p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2.5 text-text-muted">
          {meta && <span className="text-xs">{meta}</span>}
          <ChevronDown
            className={`h-4 w-4 transition-transform duration-200 ${
              open ? "rotate-180" : ""
            }`}
          />
        </div>
      </button>
      {open && (
        <div className={`border-t border-border ${noPadding ? "" : "p-5"}`}>
          {children}
        </div>
      )}
    </section>
  );
}

export function MetricTile({
  label,
  value,
  subtext,
  mono = true,
}: {
  label: string;
  value: ReactNode;
  subtext?: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3.5 shadow-[var(--shadow-xs)] transition-shadow hover:shadow-[var(--shadow-sm)]">
      <div className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
        {label}
      </div>
      <div
        className={`mt-1.5 text-lg font-medium tracking-tight text-text tabular-nums ${
          mono ? "font-mono" : ""
        }`}
      >
        {value}
      </div>
      {subtext && <div className="mt-1 text-xs text-text-muted">{subtext}</div>}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-lg border border-dashed border-border-strong bg-surface px-6 py-10 text-center">
      <h3 className="text-sm font-medium text-text">{title}</h3>
      <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-text-muted">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  error,
  title = "Unable to load data",
  onRetry,
}: {
  error: ApiError | Error | string;
  title?: string;
  onRetry?: () => void;
}) {
  const message = typeof error === "string" ? error : error.message;
  const code =
    typeof error === "object" && error !== null && "code" in error
      ? String((error as ApiError).code)
      : null;
  const requestId =
    typeof error === "object" && error !== null && "requestId" in error
      ? (error as ApiError).requestId
      : null;

  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-lg border border-danger-border bg-danger-bg px-4 py-3.5 text-danger-fg sm:flex-row sm:items-start sm:justify-between"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        <div className="min-w-0 text-xs leading-relaxed">
          <div className="font-medium">{title}</div>
          <p className="mt-0.5 opacity-90">{message}</p>
          {(code || requestId) && (
            <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 font-mono text-[11px] opacity-80">
              {code && <span>Code: {code}</span>}
              {requestId && <span>Request ID: {requestId}</span>}
            </div>
          )}
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 self-start rounded border border-danger-border bg-surface px-3 py-1.5 text-xs font-medium text-text transition-colors hover:bg-surface-subtle"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function LatencyTag({
  ms,
  cached,
}: {
  ms: number | null | undefined;
  cached?: boolean;
}) {
  if (cached) {
    return (
      <span
        className="font-mono text-[11px] text-text-muted tabular-nums"
        title="Served from client response cache"
      >
        cached
      </span>
    );
  }
  if (ms === null || ms === undefined) return null;
  return (
    <span
      className="font-mono text-[11px] text-text-muted tabular-nums"
      title="Measured API round-trip latency"
    >
      {formatLatency(ms)}
    </span>
  );
}
