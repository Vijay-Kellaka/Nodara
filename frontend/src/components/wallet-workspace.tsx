"use client";

import { AlertTriangle, FilePlus2, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  LOADING_MESSAGES,
  PanelLoadingState,
  SkeletonBlock,
} from "@/components/loading-indicator";
import {
  Badge,
  CopyButton,
  EmptyState,
  ErrorBanner,
  ExternalAnchor,
  LatencyTag,
  MetricTile,
  SectionCard,
} from "@/components/ui-primitives";
import {
  CategoryBreakdownBars,
  DailyActivityChart,
} from "@/components/wallet-activity-chart";
import { WalletRiskPanel } from "@/components/wallet-risk-panel";
import { WalletTransfersPanel } from "@/components/wallet-transfers-panel";
import { ApiError, nodaraApi } from "@/lib/api";
import {
  baseScanAddressUrl,
  formatBlockNumber,
  formatDecimalCompact,
  formatNumber,
  formatUtcTimestamp,
  humanizeCategory,
  shortenHex,
} from "@/lib/format";
import type {
  WalletActivitySummaryResponse,
  WalletOverviewResponse,
  WalletRiskAssessmentResponse,
} from "@/lib/types";
import { isValidEvmAddress } from "@/lib/validation";

type WalletTab = "overview" | "transfers" | "risk";

export function WalletWorkspace({ address }: { address: string }) {
  const validAddress = isValidEvmAddress(address);
  const [tab, setTab] = useState<WalletTab>("overview");

  const [overview, setOverview] = useState<WalletOverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(validAddress);
  const [overviewError, setOverviewError] = useState<ApiError | Error | null>(null);
  const [overviewLatency, setOverviewLatency] = useState<number | null>(null);
  const [overviewCached, setOverviewCached] = useState(false);

  const [activity, setActivity] = useState<WalletActivitySummaryResponse | null>(null);
  const [activityLoading, setActivityLoading] = useState(false);
  const [activityError, setActivityError] = useState<ApiError | Error | null>(null);
  const [activityLatency, setActivityLatency] = useState<number | null>(null);
  const [activityCached, setActivityCached] = useState(false);

  const [risk, setRisk] = useState<WalletRiskAssessmentResponse | null>(null);
  const [riskLoading, setRiskLoading] = useState(false);
  const [riskError, setRiskError] = useState<ApiError | Error | null>(null);
  const [riskLatency, setRiskLatency] = useState<number | null>(null);
  const [riskCached, setRiskCached] = useState(false);

  const loadOverview = useCallback(
    (bypassCache = false) => {
      if (!validAddress) return;
      setOverviewLoading(true);
      setOverviewError(null);
      nodaraApi
        .getWalletOverview(address, { bypassCache })
        .then((res) => {
          setOverview(res.data);
          setOverviewLatency(res.durationMs);
          setOverviewCached(res.cached);
          setOverviewLoading(false);
        })
        .catch((err) => {
          setOverviewError(err instanceof Error ? err : new Error("Failed to load wallet overview"));
          setOverviewLatency(err instanceof ApiError ? err.durationMs : null);
          setOverviewLoading(false);
        });
    },
    [address, validAddress]
  );

  const loadActivity = useCallback(
    (bypassCache = false) => {
      if (!validAddress) return;
      setActivityLoading(true);
      setActivityError(null);
      nodaraApi
        .getWalletActivitySummary(address, {}, { bypassCache })
        .then((res) => {
          setActivity(res.data);
          setActivityLatency(res.durationMs);
          setActivityCached(res.cached);
          setActivityLoading(false);
        })
        .catch((err) => {
          setActivityError(
            err instanceof Error ? err : new Error("Failed to load activity summary")
          );
          setActivityLatency(err instanceof ApiError ? err.durationMs : null);
          setActivityLoading(false);
        });
    },
    [address, validAddress]
  );

  const loadRisk = useCallback(
    (bypassCache = false) => {
      if (!validAddress) return;
      setRiskLoading(true);
      setRiskError(null);
      nodaraApi
        .getWalletRiskAssessment(address, {}, { bypassCache })
        .then((res) => {
          setRisk(res.data);
          setRiskLatency(res.durationMs);
          setRiskCached(res.cached);
          setRiskLoading(false);
        })
        .catch((err) => {
          setRiskError(
            err instanceof Error ? err : new Error("Failed to load risk assessment")
          );
          setRiskLatency(err instanceof ApiError ? err.durationMs : null);
          setRiskLoading(false);
        });
    },
    [address, validAddress]
  );

  // Progressive loading: overview resolves immediately; activity loads alongside it.
  // Risk assessment loads on demand when the tab is opened so we avoid unnecessary RPC work.
  useEffect(() => {
    if (!validAddress) return;
    loadOverview(false);
    loadActivity(false);
  }, [validAddress, loadOverview, loadActivity]);

  useEffect(() => {
    if (tab === "risk" && !risk && !riskLoading && !riskError && validAddress) {
      loadRisk(false);
    }
  }, [tab, risk, riskLoading, riskError, validAddress, loadRisk]);

  if (!validAddress) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <EmptyState
          title="Invalid EVM wallet address"
          description={`"${address}" is not a valid 42-character 0x-prefixed Base Mainnet address.`}
          action={
            <Link
              href="/"
              className="inline-flex items-center rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90"
            >
              Return to Dashboard
            </Link>
          }
        />
      </div>
    );
  }

  const displayAddress = overview?.address ?? address;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 border-b border-border pb-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium uppercase tracking-[0.14em] text-text-muted">
                Base Mainnet Wallet
              </span>
              {overview && (
                <Badge tone="neutral">
                  Chain {overview.chain_id}
                </Badge>
              )}
              <LatencyTag ms={overviewLatency} cached={overviewCached} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-mono text-lg font-medium tracking-tight text-text break-all sm:text-xl">
                {displayAddress}
              </h1>
              <CopyButton value={displayAddress} label="Copy checksum address" />
              <ExternalAnchor
                href={baseScanAddressUrl(displayAddress)}
                className="text-xs"
              >
                BaseScan
              </ExternalAnchor>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                loadOverview(true);
                if (tab === "overview") loadActivity(true);
                if (tab === "risk") loadRisk(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <Link
              href={`/investigations?create=1&wallet=${encodeURIComponent(displayAddress)}`}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90"
            >
              <FilePlus2 className="h-3.5 w-3.5" />
              New Investigation
            </Link>
          </div>
        </div>

        {/* Immediate Overview Metric Tiles */}
        {overviewError ? (
          <ErrorBanner
            title="Could not fetch live wallet overview"
            error={overviewError}
            onRetry={() => loadOverview(true)}
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <MetricTile
              label="Native Balance"
              value={
                overviewLoading ? (
                  <SkeletonBlock className="h-6 w-28" />
                ) : overview ? (
                  `${formatDecimalCompact(overview.native_balance_eth, 6)} ETH`
                ) : (
                  "—"
                )
              }
              subtext={
                overview ? (
                  <span className="font-mono text-[10px]">
                    {overview.native_balance_wei} wei
                  </span>
                ) : (
                  "Base Mainnet gas asset"
                )
              }
            />
            <MetricTile
              label="Observed Block"
              value={
                overviewLoading ? (
                  <SkeletonBlock className="h-6 w-28" />
                ) : overview ? (
                  formatBlockNumber(overview.latest_block)
                ) : (
                  "—"
                )
              }
              subtext={overview ? overview.provider : "RPC provider"}
            />
            <MetricTile
              label="Analyzed Transfers"
              value={
                activityLoading ? (
                  <SkeletonBlock className="h-6 w-16" />
                ) : activity ? (
                  formatNumber(activity.summary.total_transfers)
                ) : (
                  "—"
                )
              }
              subtext={
                activity
                  ? activity.coverage.is_complete
                    ? "Complete range"
                    : `Bounded (${activity.coverage.max_transfers_limit} cap)`
                  : "Activity summary"
              }
            />
            <MetricTile
              label="Risk Indicators"
              value={
                risk ? (
                  `${risk.overall_assessment.triggered_indicator_count} / ${risk.indicators.length}`
                ) : (
                  <span className="text-sm font-normal text-text-muted">On demand</span>
                )
              }
              subtext={
                risk
                  ? `Ruleset ${risk.ruleset.ruleset_version}`
                  : "Open Risk Indicators tab to evaluate"
              }
            />
          </div>
        )}
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Wallet intelligence sections"
        className="flex items-center gap-1 border-b border-border"
      >
        {(
          [
            { id: "overview", label: "Activity & Flows" },
            { id: "transfers", label: "Transfers" },
            { id: "risk", label: "Risk Indicators" },
          ] as const
        ).map(({ id, label }) => {
          const active = tab === id;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(id)}
              className={`-mb-px border-b-2 px-4 py-2.5 text-xs font-medium transition-colors ${
                active
                  ? "border-text text-text"
                  : "border-transparent text-text-muted hover:text-text"
              }`}
            >
              {label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {tab === "overview" && (
        <div className="space-y-6">
          {activityLoading ? (
            <PanelLoadingState messages={LOADING_MESSAGES.activity} rows={5} />
          ) : activityError ? (
            <ErrorBanner
              title="Could not compute wallet activity summary"
              error={activityError}
              onRetry={() => loadActivity(true)}
            />
          ) : activity ? (
            <>
              {/* Coverage Disclosure */}
              {(!activity.coverage.is_complete ||
                activity.coverage.limitations.length > 0) && (
                <div className="flex items-start gap-2.5 rounded-lg border border-warn-border bg-warn-bg px-4 py-3 text-xs text-warn-fg">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <div className="space-y-1">
                    <div className="font-medium">
                      {activity.coverage.is_truncated
                        ? `Partial dataset: analyzed ${formatNumber(activity.coverage.transfers_analyzed)} transfers (cap ${formatNumber(activity.coverage.max_transfers_limit)} reached).`
                        : "Analytical coverage disclosures"}
                    </div>
                    {activity.coverage.limitations.length > 0 && (
                      <ul className="space-y-0.5 opacity-90">
                        {activity.coverage.limitations.map((lim, i) => (
                          <li key={i}>• {lim}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                <div className="lg:col-span-2">
                  <SectionCard
                    title="Daily Activity Timeline"
                    description={`${formatUtcTimestamp(activity.timeline.first_activity_at)} → ${formatUtcTimestamp(activity.timeline.last_activity_at)}`}
                    actions={<LatencyTag ms={activityLatency} cached={activityCached} />}
                  >
                    <DailyActivityChart buckets={activity.timeline.daily_activity} />
                    <div className="mt-4 grid grid-cols-2 gap-3 border-t border-border pt-3 text-xs sm:grid-cols-4">
                      <div>
                        <span className="text-text-muted">Incoming</span>
                        <div className="font-mono font-medium tabular-nums text-text">
                          {formatNumber(activity.summary.incoming_count)}
                        </div>
                      </div>
                      <div>
                        <span className="text-text-muted">Outgoing</span>
                        <div className="font-mono font-medium tabular-nums text-text">
                          {formatNumber(activity.summary.outgoing_count)}
                        </div>
                      </div>
                      <div>
                        <span className="text-text-muted">Self</span>
                        <div className="font-mono font-medium tabular-nums text-text">
                          {formatNumber(activity.summary.self_count)}
                        </div>
                      </div>
                      <div>
                        <span className="text-text-muted">Active Days</span>
                        <div className="font-mono font-medium tabular-nums text-text">
                          {activity.timeline.distinct_active_days ?? "—"}
                        </div>
                      </div>
                    </div>
                  </SectionCard>
                </div>

                <SectionCard
                  title="Category Breakdown"
                  description="Distribution across indexed transfer types."
                >
                  <CategoryBreakdownBars
                    items={activity.category_breakdown}
                    total={activity.summary.total_transfers}
                  />
                </SectionCard>
              </div>

              <SectionCard
                title={`Fungible & Native Asset Flows (${activity.asset_flows.length})`}
                description="Exact decimal per-asset totals isolated by verified contract identity."
                noPadding
              >
                {activity.asset_flows.length === 0 ? (
                  <div className="p-5 text-xs text-text-muted">
                    No fungible or native asset flows observed in this dataset.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border bg-surface-subtle/60 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                          <th className="px-5 py-2.5">Asset</th>
                          <th className="px-4 py-2.5">Category</th>
                          <th className="px-4 py-2.5">Identity</th>
                          <th className="px-4 py-2.5 text-right">Incoming</th>
                          <th className="px-4 py-2.5 text-right">Outgoing</th>
                          <th className="px-5 py-2.5 text-right">Net Flow</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {activity.asset_flows.map((flow) => (
                          <tr key={flow.asset_key} className="hover:bg-surface-hover/50">
                            <td className="px-5 py-3">
                              <div className="font-medium text-text">
                                {flow.symbol || flow.asset_key}
                              </div>
                              {flow.token_address && (
                                <div className="font-mono text-[10px] text-text-muted">
                                  {shortenHex(flow.token_address)}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-3 text-text-secondary">
                              {humanizeCategory(flow.category)}
                            </td>
                            <td className="px-4 py-3">
                              <Badge
                                tone={
                                  flow.asset_identity_status === "verified" ? "ok" : "warn"
                                }
                              >
                                {flow.asset_identity_status === "verified"
                                  ? "verified"
                                  : "unverified"}
                              </Badge>
                            </td>
                            <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                              {formatDecimalCompact(flow.incoming_volume)}
                            </td>
                            <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                              {formatDecimalCompact(flow.outgoing_volume)}
                            </td>
                            <td className="px-5 py-3 text-right font-mono font-medium tabular-nums text-text">
                              {formatDecimalCompact(flow.net_flow)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </SectionCard>

              {activity.nft_activity.length > 0 && (
                <SectionCard
                  title={`NFT Activity (${activity.nft_activity.length} collections)`}
                  description="Separated from fungible monetary totals."
                  noPadding
                >
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border bg-surface-subtle/60 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                          <th className="px-5 py-2.5">Collection</th>
                          <th className="px-4 py-2.5">Standard</th>
                          <th className="px-4 py-2.5 text-right">In</th>
                          <th className="px-4 py-2.5 text-right">Out</th>
                          <th className="px-5 py-2.5 text-right">Total</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {activity.nft_activity.map((nft, idx) => (
                          <tr
                            key={`${nft.token_address ?? nft.collection_name ?? idx}`}
                            className="hover:bg-surface-hover/50"
                          >
                            <td className="px-5 py-3">
                              <div className="font-medium text-text">
                                {nft.collection_name || "Unnamed Collection"}
                              </div>
                              {nft.token_address && (
                                <div className="font-mono text-[10px] text-text-muted">
                                  {shortenHex(nft.token_address)}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-3 text-text-secondary">
                              {humanizeCategory(nft.category)}
                            </td>
                            <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                              {formatNumber(nft.incoming_count)}
                            </td>
                            <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                              {formatNumber(nft.outgoing_count)}
                            </td>
                            <td className="px-5 py-3 text-right font-mono font-medium tabular-nums text-text">
                              {formatNumber(nft.total_count)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </SectionCard>
              )}
            </>
          ) : null}
        </div>
      )}

      {tab === "transfers" && <WalletTransfersPanel address={displayAddress} />}

      {tab === "risk" && (
        <>
          {riskLoading ? (
            <PanelLoadingState messages={LOADING_MESSAGES.risk} rows={5} />
          ) : riskError ? (
            <ErrorBanner
              title="Could not evaluate wallet risk indicators"
              error={riskError}
              onRetry={() => loadRisk(true)}
            />
          ) : risk ? (
            <WalletRiskPanel
              assessment={risk}
              latencyMs={riskLatency}
              cached={riskCached}
            />
          ) : null}
        </>
      )}
    </div>
  );
}
