"use client";

import { ChevronDown, ChevronUp, Info } from "lucide-react";
import { useState } from "react";

import {
  Badge,
  CopyButton,
  ExternalAnchor,
  LatencyTag,
  MetricTile,
  SectionCard,
} from "@/components/ui-primitives";
import {
  baseScanBlockUrl,
  baseScanTxUrl,
  formatBlockNumber,
  formatDecimalCompact,
  formatMetricKey,
  formatMetricValue,
  formatNumber,
  formatUtcTimestamp,
  humanizeRiskCategory,
  shortenHex,
} from "@/lib/format";
import type { RiskIndicatorStatus, WalletRiskAssessmentResponse } from "@/lib/types";

function indicatorTone(status: RiskIndicatorStatus) {
  switch (status) {
    case "triggered":
      return "warn" as const;
    case "not_triggered":
      return "ok" as const;
    case "insufficient_data":
      return "neutral" as const;
  }
}

function indicatorLabel(status: RiskIndicatorStatus) {
  switch (status) {
    case "triggered":
      return "Triggered";
    case "not_triggered":
      return "Not triggered";
    case "insufficient_data":
      return "Insufficient data";
  }
}

export function WalletRiskPanel({
  assessment,
  latencyMs,
  cached,
}: {
  assessment: WalletRiskAssessmentResponse;
  latencyMs?: number | null;
  cached?: boolean;
}) {
  const [expandedRule, setExpandedRule] = useState<string | null>(
    assessment.indicators.find((ind) => ind.status === "triggered")?.rule_id ?? null
  );

  const overall = assessment.overall_assessment;

  return (
    <div className="space-y-5 nodara-enter">
      <div className="flex items-start gap-2.5 rounded-lg border border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-secondary">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-text-muted" />
        <div className="space-y-1">
          <p className="font-medium text-text">
            Indicators-only mode (<span className="font-mono">{assessment.ruleset.ruleset_version}</span>)
          </p>
          <p className="leading-relaxed">
            {overall.disclaimer} Composite risk score, risk level, and severity labels are
            intentionally omitted (<span className="font-mono">null</span>) in this ruleset.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricTile
          label="Assessment Status"
          mono={false}
          value={
            <Badge
              tone={
                overall.status === "evaluated"
                  ? "ok"
                  : overall.status === "limited_data"
                    ? "warn"
                    : "neutral"
              }
            >
              {overall.status.replace(/_/g, " ")}
            </Badge>
          }
          subtext={
            <span className="inline-flex items-center gap-2 font-mono text-[11px]">
              <span>{assessment.ruleset.evaluation_mode}</span>
              {(latencyMs !== undefined || cached) && (
                <>
                  <span>·</span>
                  <LatencyTag ms={latencyMs} cached={cached} />
                </>
              )}
            </span>
          }
        />
        <MetricTile
          label="Triggered"
          value={formatNumber(overall.triggered_indicator_count)}
          subtext="Require analyst review"
        />
        <MetricTile
          label="Not Triggered"
          value={formatNumber(overall.not_triggered_indicator_count)}
          subtext="Below starter thresholds"
        />
        <MetricTile
          label="Insufficient Data"
          value={formatNumber(overall.insufficient_data_indicator_count)}
          subtext="Sample bounds not met"
        />
      </div>

      <SectionCard
        title={`Deterministic Indicators (${assessment.indicators.length})`}
        description={`Evaluated over ${formatNumber(assessment.coverage.transfers_analyzed)} transfers (${assessment.coverage.is_complete ? "complete range" : "bounded/truncated sample"}).`}
        noPadding
      >
        <div className="divide-y divide-border">
          {assessment.indicators.map((ind) => {
            const isOpen = expandedRule === ind.rule_id;
            const metricEntries = Object.entries(ind.observed_metrics);

            return (
              <div key={ind.rule_id}>
                <button
                  type="button"
                  onClick={() => setExpandedRule(isOpen ? null : ind.rule_id)}
                  aria-expanded={isOpen}
                  className="flex w-full items-start justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-surface-hover/50"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-text">{ind.name}</span>
                      <Badge tone={indicatorTone(ind.status)}>
                        {indicatorLabel(ind.status)}
                      </Badge>
                      <span className="rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text-muted">
                        {ind.rule_id}
                      </span>
                      <span className="text-[11px] text-text-muted">
                        {humanizeRiskCategory(ind.category)}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-text-secondary">{ind.summary}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3 pt-0.5 text-text-muted">
                    <span className="hidden font-mono text-[11px] sm:inline">
                      {ind.evidence_total_count} evidence
                    </span>
                    {isOpen ? (
                      <ChevronUp className="h-4 w-4" />
                    ) : (
                      <ChevronDown className="h-4 w-4" />
                    )}
                  </div>
                </button>

                {isOpen && (
                  <div className="space-y-4 border-t border-border bg-surface-subtle/35 px-5 py-4">
                    {metricEntries.length > 0 && (
                      <div>
                        <h4 className="mb-2 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                          Observed Metrics
                        </h4>
                        <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                          {metricEntries.map(([key, val]) => (
                            <div
                              key={key}
                              className="rounded border border-border bg-surface px-3 py-2"
                            >
                              <dt className="text-[10px] uppercase tracking-wider text-text-muted">
                                {formatMetricKey(key)}
                              </dt>
                              <dd className="mt-0.5 font-mono text-xs text-text tabular-nums break-all">
                                {formatMetricValue(val)}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    )}

                    {ind.caveats.length > 0 && (
                      <div>
                        <h4 className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                          Limitations &amp; Caveats
                        </h4>
                        <ul className="space-y-1 text-xs leading-relaxed text-text-secondary">
                          {ind.caveats.map((caveat, i) => (
                            <li key={i}>• {caveat}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div>
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <h4 className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                          Verifiable Transfer Evidence ({ind.evidence_returned_count}
                          {ind.evidence_truncated ? ` of ${ind.evidence_total_count}` : ""})
                        </h4>
                        {ind.evidence_truncated && (
                          <span className="text-[11px] text-text-muted">
                            Evidence list bounded by backend limit
                          </span>
                        )}
                      </div>

                      {ind.evidence.length === 0 ? (
                        <p className="text-xs text-text-muted">
                          No transfer evidence references attached to this indicator.
                        </p>
                      ) : (
                        <div className="overflow-x-auto rounded border border-border bg-surface">
                          <table className="w-full text-left text-xs">
                            <thead>
                              <tr className="border-b border-border bg-surface-subtle/60 text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                <th className="px-3 py-2">Role</th>
                                <th className="px-3 py-2">Tx Hash</th>
                                <th className="px-3 py-2">Block</th>
                                <th className="px-3 py-2">Dir</th>
                                <th className="px-3 py-2">Value</th>
                                <th className="px-3 py-2">Timestamp</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                              {ind.evidence.map((ev) => (
                                <tr key={`${ind.rule_id}-${ev.unique_id}`}>
                                  <td className="px-3 py-2 text-text-secondary whitespace-nowrap">
                                    {ev.evidence_role.replace(/_/g, " ")}
                                    {ev.pair_index !== null ? ` #${ev.pair_index}` : ""}
                                  </td>
                                  <td className="px-3 py-2 font-mono">
                                    <span className="inline-flex items-center gap-1">
                                      <ExternalAnchor href={baseScanTxUrl(ev.tx_hash)}>
                                        {shortenHex(ev.tx_hash, 7, 5)}
                                      </ExternalAnchor>
                                      <CopyButton value={ev.tx_hash} label="Copy tx hash" />
                                    </span>
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-text-secondary">
                                    <ExternalAnchor href={baseScanBlockUrl(ev.block_number)}>
                                      {formatBlockNumber(ev.block_number)}
                                    </ExternalAnchor>
                                  </td>
                                  <td className="px-3 py-2">
                                    <Badge tone="neutral">{ev.direction}</Badge>
                                  </td>
                                  <td className="px-3 py-2 font-mono tabular-nums text-text whitespace-nowrap">
                                    {ev.value
                                      ? `${formatDecimalCompact(ev.value)} ${ev.symbol ?? ""}`.trim()
                                      : "—"}
                                  </td>
                                  <td className="px-3 py-2 font-mono text-[11px] whitespace-nowrap text-text-muted">
                                    {formatUtcTimestamp(ev.timestamp)}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </SectionCard>
    </div>
  );
}
