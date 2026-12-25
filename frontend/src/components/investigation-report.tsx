"use client";

import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import { CopyButton, ExternalAnchor, SectionCard } from "@/components/ui-primitives";
import { baseScanTxUrl, formatUtcTimestamp, shortenHex } from "@/lib/format";
import type { InvestigationSummaryResponse } from "@/lib/types";

const TX_HASH_RE = /^0x[0-9a-fA-F]{64}$/;
const RULE_ID_RE = /^IND-[A-Z0-9-]+$/;
// Match numbers with 5+ decimal places (optionally followed by a token symbol).
const LONG_DECIMAL_RE = /\b(\d{1,3}(?:,\d{3})*|\d+)\.(\d{5,})(?=\s|$|[,;.)])/g;

function formatReadableDecimal(intPart: string, fracPart: string): string {
  const cleanInt = intPart.replace(/,/g, "");
  const formattedInt = cleanInt.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const isWholeZero = /^0+$/.test(cleanInt);
  const maxFrac = isWholeZero ? 6 : 4;
  const trimmedFrac = fracPart.slice(0, maxFrac).replace(/0+$/, "");
  if (!trimmedFrac) {
    return isWholeZero ? "<0.000001" : formattedInt;
  }
  return `${formattedInt}.${trimmedFrac}`;
}

function renderTextWithReadableAmounts(segment: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  LONG_DECIMAL_RE.lastIndex = 0;

  while ((match = LONG_DECIMAL_RE.exec(segment)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(segment.slice(lastIndex, match.index));
    }
    const raw = match[0];
    const intPart = match[1] ?? "0";
    const fracPart = match[2] ?? "";
    const readable = formatReadableDecimal(intPart, fracPart);
    nodes.push(
      <span
        key={`${keyPrefix}-amt-${match.index}`}
        title={`Exact value: ${raw}`}
        className="tabular-nums underline decoration-border-strong/70 decoration-dotted underline-offset-2"
      >
        {readable}
      </span>
    );
    lastIndex = match.index + raw.length;
  }

  if (lastIndex < segment.length) {
    nodes.push(segment.slice(lastIndex));
  }
  return nodes;
}

function renderInlineFormatting(text: string): ReactNode[] {
  // Lightweight safe inline renderer supporting **bold**, `code`, and readable decimals.
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-medium text-text">
          {renderTextWithReadableAmounts(part.slice(2, -2), `b-${idx}`)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded border border-border bg-surface-subtle px-1 py-0.5 font-mono text-[11px] text-text"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{renderTextWithReadableAmounts(part, `t-${idx}`)}</span>;
  });
}

function normalizeReportLines(text: string): string[] {
  // Split inline markdown headings (e.g. "...text. ## Key Findings") onto their own lines
  // without inventing any sections that are not present in the source text.
  const withHeadingBreaks = text.replace(/\s+(#{2,3}\s+)/g, "\n\n$1");
  return withHeadingBreaks.split(/\r?\n/);
}

function splitLongParagraph(paragraph: string): string[] {
  if (paragraph.length < 420) return [paragraph];
  const sentences = paragraph.split(/(?<=[.!?])\s+(?=[A-Z0-9])/);
  if (sentences.length <= 3) return [paragraph];
  const chunks: string[] = [];
  for (let i = 0; i < sentences.length; i += 2) {
    chunks.push(sentences.slice(i, i + 2).join(" "));
  }
  return chunks;
}

export function FormattedAnalystText({ text }: { text: string }) {
  const lines = normalizeReportLines(text);
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyPrefix: string) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul
        key={`${keyPrefix}-list`}
        className="space-y-1.5 pl-4 text-sm leading-relaxed text-text-secondary"
      >
        {listItems.map((item, idx) => (
          <li key={idx} className="list-disc marker:text-border-strong">
            {renderInlineFormatting(item)}
          </li>
        ))}
      </ul>
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(`b-${idx}`);
      return;
    }

    if (line.startsWith("## ") || line.startsWith("### ")) {
      flushList(`h-${idx}`);
      const heading = line.replace(/^#{2,3}\s+/, "").trim();
      blocks.push(
        <h3
          key={`h-${idx}`}
          className="border-b border-border/70 pb-1.5 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-text first:pt-0"
        >
          {heading}
        </h3>
      );
      return;
    }

    // Treat standalone bold heading lines (e.g. "**Executive Summary**" or "**Key Findings:**")
    const boldHeadingMatch = /^\*\*([^*]{3,48}):?\*\*:?$/.exec(line);
    if (boldHeadingMatch && boldHeadingMatch[1]) {
      flushList(`bh-${idx}`);
      blocks.push(
        <h3
          key={`bh-${idx}`}
          className="border-b border-border/70 pb-1.5 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-text first:pt-0"
        >
          {boldHeadingMatch[1].trim()}
        </h3>
      );
      return;
    }

    if (line.startsWith("- ") || line.startsWith("* ")) {
      listItems.push(line.slice(2).trim());
      return;
    }

    flushList(`p-${idx}`);
    splitLongParagraph(line).forEach((chunk, chunkIdx) => {
      blocks.push(
        <p
          key={`p-${idx}-${chunkIdx}`}
          className="text-sm leading-[1.7] text-text-secondary"
        >
          {renderInlineFormatting(chunk)}
        </p>
      );
    });
  });

  flushList("end");

  return <div className="space-y-3">{blocks}</div>;
}

export function EvidenceReferenceChips({
  references,
  onSelectRuleId,
}: {
  references: string[];
  onSelectRuleId?: (ruleId: string) => void;
}) {
  if (references.length === 0) {
    return <p className="text-xs text-text-muted">No verifiable references cited.</p>;
  }

  return (
    <div className="flex flex-wrap gap-2">
      {references.map((ref, idx) => {
        if (TX_HASH_RE.test(ref)) {
          return (
            <span
              key={`${ref}-${idx}`}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface-subtle/70 px-2 py-1 font-mono text-[11px] text-text transition-colors hover:border-border-strong"
            >
              <ExternalAnchor href={baseScanTxUrl(ref)} className="text-[11px]">
                {shortenHex(ref, 8, 6)}
              </ExternalAnchor>
              <CopyButton value={ref} label="Copy transaction hash" />
            </span>
          );
        }

        if (RULE_ID_RE.test(ref) && onSelectRuleId) {
          return (
            <button
              key={`${ref}-${idx}`}
              type="button"
              onClick={() => onSelectRuleId(ref)}
              className="inline-flex items-center rounded-md border border-border bg-surface-subtle/70 px-2.5 py-1 font-mono text-[11px] font-medium text-text transition-colors hover:border-border-strong hover:bg-surface-hover"
              title="Open supporting finding"
            >
              {ref}
            </button>
          );
        }

        return (
          <span
            key={`${ref}-${idx}`}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-surface-subtle/70 px-2 py-1 font-mono text-[11px] text-text-secondary break-all"
          >
            <span>{ref}</span>
            <CopyButton value={ref} label="Copy reference" />
          </span>
        );
      })}
    </div>
  );
}

function ReportDetailsDrawer({
  title,
  count,
  defaultOpen = false,
  children,
}: {
  title: string;
  count?: number;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details
      open={defaultOpen}
      className="group rounded-lg border border-border bg-surface shadow-[var(--shadow-xs)]"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-5 py-3 text-xs font-medium text-text transition-colors hover:bg-surface-hover/50">
        <span className="inline-flex items-center gap-2">
          <span>{title}</span>
          {count !== undefined && (
            <span className="rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text-muted tabular-nums">
              {count}
            </span>
          )}
        </span>
        <ChevronDown className="h-3.5 w-3.5 text-text-muted transition-transform duration-200 group-open:rotate-180" />
      </summary>
      <div className="border-t border-border px-5 py-4 text-xs leading-relaxed text-text-secondary">
        {children}
      </div>
    </details>
  );
}

export function InvestigationReport({
  summary,
  onSelectRuleId,
}: {
  summary: InvestigationSummaryResponse;
  onSelectRuleId?: (ruleId: string) => void;
}) {
  return (
    <div className="space-y-4 nodara-enter">
      <SectionCard
        title="Analyst Investigation Report"
        description={`Prepared ${formatUtcTimestamp(summary.created_at)} · Evidence-grounded`}
      >
        <FormattedAnalystText text={summary.summary} />
      </SectionCard>

      {summary.evidence_references.length > 0 && (
        <SectionCard
          title="Cited Evidence"
          description="Click a finding ID to inspect supporting records, or a transaction hash to view on BaseScan."
        >
          <EvidenceReferenceChips
            references={summary.evidence_references}
            onSelectRuleId={onSelectRuleId}
          />
        </SectionCard>
      )}

      <div className="space-y-2.5">
        <ReportDetailsDrawer
          title="Verified Facts (Observed Evidence)"
          count={summary.observed_evidence.length}
        >
          {summary.observed_evidence.length === 0 ? (
            <p className="text-text-muted">No separate fact bullets listed.</p>
          ) : (
            <ul className="space-y-1.5">
              {summary.observed_evidence.map((item, i) => (
                <li key={i}>• {renderInlineFormatting(item)}</li>
              ))}
            </ul>
          )}
        </ReportDetailsDrawer>

        <ReportDetailsDrawer
          title="Analytical Interpretation & Hypotheses"
          count={summary.ai_interpretation.length}
        >
          {summary.ai_interpretation.length === 0 ? (
            <p className="text-text-muted">No separate interpretation bullets listed.</p>
          ) : (
            <ul className="space-y-1.5">
              {summary.ai_interpretation.map((item, i) => (
                <li key={i}>• {renderInlineFormatting(item)}</li>
              ))}
            </ul>
          )}
        </ReportDetailsDrawer>

        <ReportDetailsDrawer
          title="Confidence & Limitations"
          count={summary.limitations.length}
        >
          {summary.limitations.length === 0 ? (
            <p className="text-text-muted">No additional limitations listed.</p>
          ) : (
            <ul className="space-y-1.5">
              {summary.limitations.map((item, i) => (
                <li key={i}>• {renderInlineFormatting(item)}</li>
              ))}
            </ul>
          )}
        </ReportDetailsDrawer>
      </div>
    </div>
  );
}
