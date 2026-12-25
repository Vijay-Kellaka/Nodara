"use client";

import { ArrowRight, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ChainFlowVisual } from "@/components/chain-flow-visual";
import { GlobalSearch } from "@/components/global-search";
import {
  LOADING_MESSAGES,
  LoadingStatus,
  SkeletonBlock,
} from "@/components/loading-indicator";
import {
  Badge,
  CollapsibleSection,
  CopyButton,
  EmptyState,
  ErrorBanner,
  LatencyTag,
  MetricTile,
  SectionCard,
} from "@/components/ui-primitives";
import { ApiError, nodaraApi } from "@/lib/api";
import { formatBlockNumber, formatUtcTimestamp, shortenHex } from "@/lib/format";
import type {
  HealthResponse,
  InvestigationListResponse,
  InvestigationStatus,
  NetworkStatusResponse,
} from "@/lib/types";

interface AsyncSlice<T> {
  data: T | null;
  error: ApiError | Error | null;
  loading: boolean;
  latencyMs: number | null;
  cached: boolean;
}

function statusTone(status: InvestigationStatus) {
  switch (status) {
    case "completed":
      return "ok" as const;
    case "in_progress":
      return "info" as const;
    case "failed":
      return "danger" as const;
  }
}

export function DashboardClient() {
  const [network, setNetwork] = useState<AsyncSlice<NetworkStatusResponse>>({
    data: null,
    error: null,
    loading: true,
    latencyMs: null,
    cached: false,
  });
  const [health, setHealth] = useState<AsyncSlice<HealthResponse>>({
    data: null,
    error: null,
    loading: true,
    latencyMs: null,
    cached: false,
  });
  const [investigations, setInvestigations] = useState<AsyncSlice<InvestigationListResponse>>({
    data: null,
    error: null,
    loading: true,
    latencyMs: null,
    cached: false,
  });

  const loadAll = useCallback((bypassCache = false) => {
    setNetwork((prev) => ({ ...prev, loading: true, error: null }));
    setHealth((prev) => ({ ...prev, loading: true, error: null }));
    setInvestigations((prev) => ({ ...prev, loading: true, error: null }));

    nodaraApi
      .getNetworkStatus({ bypassCache })
      .then((res) =>
        setNetwork({
          data: res.data,
          error: null,
          loading: false,
          latencyMs: res.durationMs,
          cached: res.cached,
        })
      )
      .catch((err) =>
        setNetwork({
          data: null,
          error: err instanceof Error ? err : new Error("Failed to check network status"),
          loading: false,
          latencyMs: err instanceof ApiError ? err.durationMs : null,
          cached: false,
        })
      );

    nodaraApi
      .getHealth({ bypassCache })
      .then((res) =>
        setHealth({
          data: res.data,
          error: null,
          loading: false,
          latencyMs: res.durationMs,
          cached: res.cached,
        })
      )
      .catch((err) =>
        setHealth({
          data: null,
          error: err instanceof Error ? err : new Error("Failed to check API health"),
          loading: false,
          latencyMs: err instanceof ApiError ? err.durationMs : null,
          cached: false,
        })
      );

    nodaraApi
      .listInvestigations({ limit: 8, offset: 0 }, { bypassCache })
      .then((res) =>
        setInvestigations({
          data: res.data,
          error: null,
          loading: false,
          latencyMs: res.durationMs,
          cached: res.cached,
        })
      )
      .catch((err) =>
        setInvestigations({
          data: null,
          error: err instanceof Error ? err : new Error("Failed to load investigations"),
          loading: false,
          latencyMs: err instanceof ApiError ? err.durationMs : null,
          cached: false,
        })
      );
  }, []);

  useEffect(() => {
    loadAll(false);
  }, [loadAll]);

  const anyLoading = network.loading || health.loading || investigations.loading;

  return (
    <div className="space-y-8">
      <section className="flex flex-col gap-5 border-b border-border pb-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-text-muted">
              Base Mainnet · Chain ID 8453
            </p>
            <h1 className="mt-1.5 text-2xl font-medium tracking-tight text-text sm:text-3xl">
              Blockchain Intelligence Console
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-text-secondary">
              Inspect Base Mainnet wallets, trace indexed transfer history, evaluate deterministic
              risk indicators, and manage evidence-grounded investigations.
            </p>
          </div>
          <button
            type="button"
            onClick={() => loadAll(true)}
            disabled={anyLoading}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary transition-colors hover:bg-surface-subtle hover:text-text disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${anyLoading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>

        <div className="max-w-3xl">
          <GlobalSearch
            size="large"
            placeholder="Enter a Base Mainnet wallet address (0x…) or investigation ID…"
          />
          <p className="mt-2 text-xs text-text-muted">
            Supports live lookup for EVM wallet addresses and persisted investigation UUIDs. Block
            numbers and transaction hashes link externally to BaseScan until standalone backend
            endpoints are added.
          </p>
        </div>
      </section>

      <section aria-label="Network and service telemetry" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-medium uppercase tracking-wider text-text-muted">
            System &amp; Network Status
          </h2>
          {network.loading && <LoadingStatus messages={LOADING_MESSAGES.network} compact />}
        </div>

        {network.error && (
          <ErrorBanner
            title="Base Mainnet RPC check failed"
            error={network.error}
            onRetry={() => loadAll(true)}
          />
        )}

        <ChainFlowVisual
          latestBlock={network.data?.latest_block ?? null}
          connected={Boolean(network.data?.chain_id_valid)}
        />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricTile
            label="RPC Status"
            mono={false}
            value={
              network.loading ? (
                <SkeletonBlock className="h-6 w-24" />
              ) : network.data ? (
                <Badge tone={network.data.chain_id_valid ? "ok" : "warn"}>
                  {network.data.chain_id_valid ? "Connected" : "Chain Mismatch"}
                </Badge>
              ) : (
                <Badge tone="danger">Unavailable</Badge>
              )
            }
            subtext={
              network.data ? (
                <span className="inline-flex items-center gap-2 font-mono text-[11px]">
                  <span>{network.data.provider}</span>
                  <span>·</span>
                  <LatencyTag ms={network.latencyMs} cached={network.cached} />
                </span>
              ) : (
                "No live RPC response"
              )
            }
          />

          <MetricTile
            label="Latest Block"
            value={
              network.loading ? (
                <SkeletonBlock className="h-6 w-28" />
              ) : network.data ? (
                formatBlockNumber(network.data.latest_block)
              ) : (
                "—"
              )
            }
            subtext={
              network.data ? formatUtcTimestamp(network.data.timestamp) : "Awaiting RPC"
            }
          />

          <MetricTile
            label="API Service"
            mono={false}
            value={
              health.loading ? (
                <SkeletonBlock className="h-6 w-24" />
              ) : health.data ? (
                <Badge tone="ok">Healthy</Badge>
              ) : (
                <Badge tone="danger">Offline</Badge>
              )
            }
            subtext={
              health.data ? (
                <span className="inline-flex items-center gap-2 font-mono text-[11px]">
                  <span>v{health.data.version}</span>
                  <span>·</span>
                  <span>{health.data.environment}</span>
                  <span>·</span>
                  <LatencyTag ms={health.latencyMs} cached={health.cached} />
                </span>
              ) : (
                "Backend unreachable"
              )
            }
          />

          <MetricTile
            label="Persisted Investigations"
            value={
              investigations.loading ? (
                <SkeletonBlock className="h-6 w-12" />
              ) : investigations.data ? (
                investigations.data.total
              ) : (
                "—"
              )
            }
            subtext={
              <Link
                href="/investigations"
                className="inline-flex items-center gap-1 text-text-secondary hover:text-text hover:underline"
              >
                Open history
                <ArrowRight className="h-3 w-3" />
              </Link>
            }
          />
        </div>
      </section>

      <div className="space-y-6">
        <SectionCard
          title="Recent Investigations"
          description="Persisted Base Mainnet wallet investigations stored in the backend repository."
          noPadding
          actions={
            <Link
              href="/investigations"
              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
            >
              View all
              <ArrowRight className="h-3 w-3" />
            </Link>
          }
        >
            {investigations.loading ? (
              <div className="space-y-3 p-5">
                <SkeletonBlock className="h-8 w-full" />
                <SkeletonBlock className="h-8 w-full" />
                <SkeletonBlock className="h-8 w-2/3" />
              </div>
            ) : investigations.error ? (
              <div className="p-5">
                <ErrorBanner
                  title="Could not load investigation history"
                  error={investigations.error}
                  onRetry={() => loadAll(true)}
                />
              </div>
            ) : !investigations.data || investigations.data.items.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  title="No investigations yet"
                  description="Start by inspecting a wallet address or creating a persistent investigation to store snapshots, deterministic findings, and evidence-grounded AI summaries."
                  action={
                    <Link
                      href="/investigations?create=1"
                      className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90"
                    >
                      New Investigation
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border bg-surface-subtle/60 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                      <th className="px-5 py-2.5">Investigation</th>
                      <th className="px-4 py-2.5">Wallet</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5 text-right">Findings</th>
                      <th className="px-5 py-2.5 text-right">Updated</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {investigations.data.items.map((item) => (
                      <tr
                        key={item.id}
                        className="transition-colors hover:bg-surface-hover/60"
                      >
                        <td className="px-5 py-3">
                          <Link
                            href={`/investigations/${encodeURIComponent(item.id)}`}
                            className="font-medium text-text hover:underline"
                          >
                            {item.title || `Investigation ${item.id.slice(0, 8)}`}
                          </Link>
                        </td>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center gap-1 font-mono text-text-secondary">
                            <Link
                              href={`/wallets/${encodeURIComponent(item.wallet_address)}`}
                              className="hover:text-text hover:underline"
                            >
                              {shortenHex(item.wallet_address)}
                            </Link>
                            <CopyButton value={item.wallet_address} label="Copy wallet address" />
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone={statusTone(item.status)}>
                            {item.status.replace("_", " ")}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                          {item.finding_count}
                        </td>
                        <td className="px-5 py-3 text-right font-mono text-[11px] tabular-nums text-text-muted">
                          {formatUtcTimestamp(item.updated_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
          )}
        </SectionCard>

        <CollapsibleSection
          title="Platform capabilities & API scope"
          description="Details on active Base Mainnet FastAPI endpoints and current limitations."
          meta="6 modules"
        >
          <ul className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text">Wallet Overview</div>
                <div className="mt-0.5 text-text-muted">
                  EIP-55 checksum normalization &amp; exact ETH balance
                </div>
              </div>
              <Badge tone="ok">Live</Badge>
            </li>
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text">Transfer History</div>
                <div className="mt-0.5 text-text-muted">
                  Paginated cursor history (ETH, internal, ERC-20/721/1155)
                </div>
              </div>
              <Badge tone="ok">Live</Badge>
            </li>
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text">Activity Intelligence</div>
                <div className="mt-0.5 text-text-muted">
                  Per-asset flows, NFT counts, daily timeline &amp; coverage
                </div>
              </div>
              <Badge tone="ok">Live</Badge>
            </li>
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text">Risk Indicators</div>
                <div className="mt-0.5 text-text-muted">
                  7 deterministic rules (<span className="font-mono">indicators_only</span>)
                </div>
              </div>
              <Badge tone="neutral">M4 Mode</Badge>
            </li>
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text">Investigations &amp; Grounded AI</div>
                <div className="mt-0.5 text-text-muted">
                  Persistent findings, citation-checked summary &amp; Q&amp;A
                </div>
              </div>
              <Badge tone="ok">Live</Badge>
            </li>
            <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-surface-subtle/40 p-3">
              <div>
                <div className="font-medium text-text-secondary">Standalone Block / Tx API</div>
                <div className="mt-0.5 text-text-muted">
                  Not exposed by backend; BaseScan links provided
                </div>
              </div>
              <Badge tone="neutral">N/A</Badge>
            </li>
          </ul>
        </CollapsibleSection>
      </div>
    </div>
  );
}
