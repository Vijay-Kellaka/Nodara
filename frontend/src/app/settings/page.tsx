"use client";

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { LOADING_MESSAGES, LoadingStatus } from "@/components/loading-indicator";
import { useTheme } from "@/components/theme-provider";
import { ThemeToggle } from "@/components/theme-toggle";
import {
  Badge,
  ErrorBanner,
  LatencyTag,
  SectionCard,
} from "@/components/ui-primitives";
import { ApiError, clearApiCache, nodaraApi } from "@/lib/api";
import { formatBlockNumber, formatUtcTimestamp } from "@/lib/format";
import type { HealthResponse, NetworkStatusResponse } from "@/lib/types";

export default function SettingsPage() {
  const { theme, resolvedTheme } = useTheme();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLatency, setHealthLatency] = useState<number | null>(null);
  const [healthError, setHealthError] = useState<ApiError | Error | null>(null);
  const [network, setNetwork] = useState<NetworkStatusResponse | null>(null);
  const [networkLatency, setNetworkLatency] = useState<number | null>(null);
  const [networkError, setNetworkError] = useState<ApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [cacheCleared, setCacheCleared] = useState(false);

  const runDiagnostics = useCallback(() => {
    setLoading(true);
    setHealthError(null);
    setNetworkError(null);

    Promise.allSettled([
      nodaraApi.getHealth({ bypassCache: true }),
      nodaraApi.getNetworkStatus({ bypassCache: true }),
    ]).then(([healthRes, netRes]) => {
      if (healthRes.status === "fulfilled") {
        setHealth(healthRes.value.data);
        setHealthLatency(healthRes.value.durationMs);
      } else {
        setHealth(null);
        setHealthLatency(healthRes.reason instanceof ApiError ? healthRes.reason.durationMs : null);
        setHealthError(
          healthRes.reason instanceof Error ? healthRes.reason : new Error("Health check failed")
        );
      }

      if (netRes.status === "fulfilled") {
        setNetwork(netRes.value.data);
        setNetworkLatency(netRes.value.durationMs);
      } else {
        setNetwork(null);
        setNetworkLatency(netRes.reason instanceof ApiError ? netRes.reason.durationMs : null);
        setNetworkError(
          netRes.reason instanceof Error ? netRes.reason : new Error("Network check failed")
        );
      }

      setLoading(false);
    });
  }, []);

  useEffect(() => {
    runDiagnostics();
  }, [runDiagnostics]);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="border-b border-border pb-5">
        <h1 className="text-2xl font-medium tracking-tight text-text">Settings</h1>
        <p className="mt-1 text-sm text-text-secondary">
          Appearance preferences, live API diagnostics, and backend capability disclosures.
        </p>
      </div>

      <SectionCard
        title="Appearance"
        description="System is the default. Explicit theme selections persist in local browser storage."
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="text-xs text-text-secondary">
            <div>
              Selected preference:{" "}
              <span className="font-mono font-medium text-text">{theme}</span>
            </div>
            <div className="mt-0.5 text-text-muted">
              Active surface mode:{" "}
              <span className="font-mono text-text-secondary">{resolvedTheme}</span>
            </div>
          </div>
          <ThemeToggle />
        </div>
      </SectionCard>

      <SectionCard
        title="Client Cache"
        description="Read-only API responses are cached briefly in memory to avoid duplicate requests during navigation."
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="text-xs text-text-muted">
            Clearing the cache forces fresh network requests on the next view load.
          </p>
          <div className="flex items-center gap-3">
            {cacheCleared && <span className="text-xs text-ok-fg">Cache cleared</span>}
            <button
              type="button"
              onClick={() => {
                clearApiCache();
                setCacheCleared(true);
                window.setTimeout(() => setCacheCleared(false), 2000);
              }}
              className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
            >
              Clear response cache
            </button>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Backend & RPC Diagnostics"
        description="Requests are proxied server-side through Next.js rewrites to keep credentials out of the browser."
        actions={
          <button
            type="button"
            onClick={runDiagnostics}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Re-check
          </button>
        }
      >
        {loading ? (
          <LoadingStatus messages={LOADING_MESSAGES.network} />
        ) : (
          <div className="space-y-4">
            {healthError && (
              <ErrorBanner title="API health check failed" error={healthError} />
            )}
            {networkError && (
              <ErrorBanner title="RPC network status failed" error={networkError} />
            )}

            <dl className="grid grid-cols-1 gap-x-6 gap-y-4 text-xs sm:grid-cols-2">
              <div className="border-b border-border pb-3">
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  API Status
                </dt>
                <dd className="mt-1 flex items-center gap-2">
                  {health ? (
                    <Badge tone="ok">{health.status}</Badge>
                  ) : (
                    <Badge tone="danger">unreachable</Badge>
                  )}
                  <LatencyTag ms={healthLatency} />
                </dd>
              </div>
              <div className="border-b border-border pb-3">
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  Service / Version
                </dt>
                <dd className="mt-1 font-mono text-text">
                  {health ? `${health.service} v${health.version} (${health.environment})` : "—"}
                </dd>
              </div>
              <div className="border-b border-border pb-3">
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  Target Network
                </dt>
                <dd className="mt-1 font-mono text-text">
                  {health
                    ? `${health.network.name} (chain ${health.network.chain_id})`
                    : "base-mainnet (8453)"}
                </dd>
              </div>
              <div className="border-b border-border pb-3">
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  RPC Provider
                </dt>
                <dd className="mt-1 flex items-center gap-2 font-mono text-text">
                  <span>{network?.provider ?? "—"}</span>
                  <LatencyTag ms={networkLatency} />
                </dd>
              </div>
              <div className="border-b border-border pb-3 sm:border-b-0 sm:pb-0">
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  Latest Observed Block
                </dt>
                <dd className="mt-1 font-mono tabular-nums text-text">
                  {network ? formatBlockNumber(network.latest_block) : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                  Last Verified
                </dt>
                <dd className="mt-1 font-mono text-text-secondary">
                  {network ? formatUtcTimestamp(network.timestamp) : "—"}
                </dd>
              </div>
            </dl>
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="Documentation"
        description="Technical limits, analytical methodology, and platform scope disclosures."
      >
        <div className="space-y-4 text-xs leading-relaxed text-text-secondary">
          <div>
            <h3 className="font-medium text-text">Analysis Bounds &amp; Pagination</h3>
            <ul className="mt-1.5 space-y-1">
              <li>
                • Default wallet activity and risk evaluations analyze a bounded window of recent
                indexed transfers (250 transfers by default, configurable up to 1,000 server-side)
                to keep response times predictable on high-volume contracts.
              </li>
              <li>
                • Transfer history uses stateless HMAC-SHA256 signed, zlib-compressed continuation
                cursors with strict block-level ordering and deduplication.
              </li>
            </ul>
          </div>

          <div className="border-t border-border pt-3">
            <h3 className="font-medium text-text">Risk Indicators Methodology</h3>
            <p className="mt-1">
              Ruleset <span className="font-mono text-text">m4-indicators-1.0.0</span> evaluates 7
              deterministic, evidence-backed signals. Indicators are analytical observations, not
              proof of malicious activity. Composite risk scores, risk levels, and per-indicator
              severities are intentionally <span className="font-mono text-text">null</span> in
              indicators-only mode.
            </p>
          </div>

          <div className="border-t border-border pt-3">
            <h3 className="font-medium text-text">AI Grounding &amp; Privacy</h3>
            <ul className="mt-1.5 space-y-1">
              <li>
                • AI summaries and Q&amp;A responses are restricted to persisted investigation
                evidence and undergo citation verification to separate observed facts from
                interpretation.
              </li>
              <li>
                • Standalone <span className="font-mono text-text">/blocks/{"{id}"}</span> and{" "}
                <span className="font-mono text-text">/transactions/{"{hash}"}</span> endpoints
                are not exposed; transfer and evidence records are inspected inline or via BaseScan.
              </li>
              <li>
                • RPC, Alchemy, cursor-signing, and Gemini API credentials remain exclusively on
                the backend.
              </li>
            </ul>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
