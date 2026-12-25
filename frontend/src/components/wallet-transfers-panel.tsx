"use client";

import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from "lucide-react";
import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";

import { LOADING_MESSAGES, PanelLoadingState } from "@/components/loading-indicator";
import {
  Badge,
  CopyButton,
  EmptyState,
  ErrorBanner,
  ExternalAnchor,
  LatencyTag,
  SectionCard,
} from "@/components/ui-primitives";
import { ApiError, nodaraApi } from "@/lib/api";
import {
  baseScanAddressUrl,
  baseScanBlockUrl,
  baseScanTxUrl,
  formatBlockNumber,
  formatDecimalCompact,
  formatUtcTimestamp,
  humanizeCategory,
  shortenHex,
} from "@/lib/format";
import type {
  SortOrder,
  TransferCategory,
  TransferDirectionFilter,
  WalletTransfersResponse,
} from "@/lib/types";

const ALL_CATEGORIES: TransferCategory[] = [
  "external",
  "internal",
  "erc20",
  "erc721",
  "erc1155",
];

function directionBadgeTone(direction: string) {
  if (direction === "incoming") return "ok" as const;
  if (direction === "outgoing") return "neutral" as const;
  return "info" as const;
}

export function WalletTransfersPanel({ address }: { address: string }) {
  const [direction, setDirection] = useState<TransferDirectionFilter>("both");
  const [selectedCategories, setSelectedCategories] = useState<TransferCategory[]>([
    ...ALL_CATEGORIES,
  ]);
  const [order, setOrder] = useState<SortOrder>("desc");
  const [limit, setLimit] = useState(25);
  const [excludeZero, setExcludeZero] = useState(true);
  const [fromBlock, setFromBlock] = useState("");
  const [toBlock, setToBlock] = useState("");
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);

  // Applied filter snapshot for cursor consistency
  const [appliedFromBlock, setAppliedFromBlock] = useState("");
  const [appliedToBlock, setAppliedToBlock] = useState("");

  const [cursorStack, setCursorStack] = useState<(string | null)[]>([null]);
  const [data, setData] = useState<WalletTransfersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [cached, setCached] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const currentCursor = cursorStack[cursorStack.length - 1] ?? null;
  const pageIndex = cursorStack.length;

  const fetchTransfers = useCallback(
    (bypassCache = false) => {
      setLoading(true);
      setError(null);
      setExpandedId(null);

      nodaraApi
        .getWalletTransfers(
          address,
          {
            direction,
            categories:
              selectedCategories.length === ALL_CATEGORIES.length
                ? undefined
                : selectedCategories,
            from_block: appliedFromBlock.trim() || undefined,
            to_block: appliedToBlock.trim() || undefined,
            order,
            limit,
            cursor: currentCursor,
            exclude_zero_value: excludeZero,
          },
          { bypassCache }
        )
        .then((res) => {
          setData(res.data);
          setLatencyMs(res.durationMs);
          setCached(res.cached);
          setLoading(false);
        })
        .catch((err) => {
          setError(err instanceof Error ? err : new Error("Failed to load transfers"));
          setLatencyMs(err instanceof ApiError ? err.durationMs : null);
          setLoading(false);
        });
    },
    [
      address,
      direction,
      selectedCategories,
      appliedFromBlock,
      appliedToBlock,
      order,
      limit,
      currentCursor,
      excludeZero,
    ]
  );

  useEffect(() => {
    fetchTransfers(false);
  }, [fetchTransfers]);

  const toggleCategory = (cat: TransferCategory) => {
    setSelectedCategories((prev) => {
      if (prev.includes(cat)) {
        if (prev.length === 1) return prev; // Keep at least one selected
        return prev.filter((c) => c !== cat);
      }
      return [...prev, cat];
    });
    setCursorStack([null]);
  };

  const applyBlockRange = () => {
    setAppliedFromBlock(fromBlock);
    setAppliedToBlock(toBlock);
    setCursorStack([null]);
  };

  const handleNextPage = () => {
    if (!data?.next_cursor) return;
    setCursorStack((prev) => [...prev, data.next_cursor]);
  };

  const handlePrevPage = () => {
    if (cursorStack.length <= 1) return;
    setCursorStack((prev) => prev.slice(0, -1));
  };

  const advancedFilterCount =
    (selectedCategories.length < ALL_CATEGORIES.length ? 1 : 0) +
    (appliedFromBlock.trim() || appliedToBlock.trim() ? 1 : 0) +
    (!excludeZero ? 1 : 0);

  return (
    <div className="space-y-4">
      <SectionCard
        title="Filters"
        description="Cursor-paginated indexed asset transfers on Base Mainnet."
        actions={
          <div className="flex items-center gap-3">
            <LatencyTag ms={latencyMs} cached={cached} />
            <button
              type="button"
              onClick={() => setShowAdvancedFilters((prev) => !prev)}
              aria-expanded={showAdvancedFilters}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text-secondary transition-colors hover:bg-surface-subtle hover:text-text"
            >
              <span>Advanced filters</span>
              {advancedFilterCount > 0 && (
                <span className="rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text">
                  {advancedFilterCount}
                </span>
              )}
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform duration-200 ${
                  showAdvancedFilters ? "rotate-180" : ""
                }`}
              />
            </button>
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <label className="space-y-1 text-xs">
            <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
              Direction
            </span>
            <select
              value={direction}
              onChange={(e) => {
                setDirection(e.target.value as TransferDirectionFilter);
                setCursorStack([null]);
              }}
              className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-text focus:border-border-strong focus:outline-none"
            >
              <option value="both">All (In / Out / Self)</option>
              <option value="incoming">Incoming only</option>
              <option value="outgoing">Outgoing only</option>
            </select>
          </label>

          <label className="space-y-1 text-xs">
            <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
              Sort Order
            </span>
            <select
              value={order}
              onChange={(e) => {
                setOrder(e.target.value as SortOrder);
                setCursorStack([null]);
              }}
              className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-text focus:border-border-strong focus:outline-none"
            >
              <option value="desc">Newest block first</option>
              <option value="asc">Oldest block first</option>
            </select>
          </label>

          <label className="space-y-1 text-xs">
            <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
              Page Size
            </span>
            <select
              value={limit}
              onChange={(e) => {
                setLimit(Number(e.target.value));
                setCursorStack([null]);
              }}
              className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-text focus:border-border-strong focus:outline-none"
            >
              <option value={10}>10 per page</option>
              <option value={25}>25 per page</option>
              <option value={50}>50 per page</option>
              <option value={100}>100 per page</option>
            </select>
          </label>
        </div>

        {showAdvancedFilters && (
          <div className="mt-4 space-y-4 border-t border-border pt-4">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="space-y-1.5">
                <div className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  Categories
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {ALL_CATEGORIES.map((cat) => {
                    const active = selectedCategories.includes(cat);
                    return (
                      <button
                        key={cat}
                        type="button"
                        onClick={() => toggleCategory(cat)}
                        aria-pressed={active}
                        className={`rounded border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                          active
                            ? "border-border-strong bg-surface-subtle text-text"
                            : "border-border bg-surface text-text-muted hover:text-text"
                        }`}
                      >
                        {humanizeCategory(cat)}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex flex-wrap items-end gap-2">
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    From Block
                  </span>
                  <input
                    type="text"
                    value={fromBlock}
                    onChange={(e) => setFromBlock(e.target.value)}
                    placeholder="0x0 or number"
                    className="h-8 w-28 rounded-md border border-border bg-surface px-2 font-mono text-xs text-text placeholder:font-sans placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                </label>
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    To Block
                  </span>
                  <input
                    type="text"
                    value={toBlock}
                    onChange={(e) => setToBlock(e.target.value)}
                    placeholder="latest"
                    className="h-8 w-28 rounded-md border border-border bg-surface px-2 font-mono text-xs text-text placeholder:font-sans placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                </label>
                <button
                  type="button"
                  onClick={applyBlockRange}
                  className="h-8 rounded-md border border-border-strong bg-surface-subtle px-3 text-xs font-medium text-text hover:bg-surface-hover"
                >
                  Apply
                </button>
              </div>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-text-secondary">
              <input
                type="checkbox"
                checked={excludeZero}
                onChange={(e) => {
                  setExcludeZero(e.target.checked);
                  setCursorStack([null]);
                }}
                className="h-3.5 w-3.5 rounded border-border-strong accent-text"
              />
              Exclude zero-value transfers
            </label>
          </div>
        )}
      </SectionCard>

      {loading ? (
        <PanelLoadingState messages={LOADING_MESSAGES.transfers} rows={6} />
      ) : error ? (
        <div className="space-y-3">
          <ErrorBanner
            title={
              pageIndex > 1
                ? `Could not load transfer history page ${pageIndex}`
                : "Could not load wallet transfer history"
            }
            error={error}
            onRetry={() => fetchTransfers(true)}
          />
          {pageIndex > 1 && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handlePrevPage}
                className="inline-flex items-center gap-1 rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Back to page {pageIndex - 1}
              </button>
              <button
                type="button"
                onClick={() => setCursorStack([null])}
                className="rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
              >
                Return to page 1
              </button>
            </div>
          )}
        </div>
      ) : !data || data.transfers.length === 0 ? (
        <EmptyState
          title="No matching transfers found"
          description="No indexed asset transfers matched the current direction, category, block-range, and zero-value filters."
        />
      ) : (
        <SectionCard
          noPadding
          title={`Transfers (Page ${pageIndex})`}
          description={`Showing ${data.count} normalized records · range ${data.from_block} → ${data.to_block} · provider ${data.provider}`}
          actions={
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={handlePrevPage}
                disabled={pageIndex <= 1}
                className="inline-flex items-center gap-1 rounded border border-border bg-surface px-2 py-1 text-xs text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                type="button"
                onClick={handleNextPage}
                disabled={!data.has_more || !data.next_cursor}
                className="inline-flex items-center gap-1 rounded border border-border bg-surface px-2 py-1 text-xs text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border bg-surface-subtle/60 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  <th className="w-8 px-3 py-2.5" aria-label="Expand" />
                  <th className="px-3 py-2.5">Tx Hash</th>
                  <th className="px-3 py-2.5">Block</th>
                  <th className="px-3 py-2.5">Timestamp</th>
                  <th className="px-3 py-2.5">Dir</th>
                  <th className="px-3 py-2.5">Category</th>
                  <th className="px-3 py-2.5">From</th>
                  <th className="px-3 py-2.5">To</th>
                  <th className="px-5 py-2.5 text-right">Value / Asset</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.transfers.map((tx) => {
                  const isOpen = expandedId === tx.unique_id;
                  return (
                    <Fragment key={tx.unique_id}>
                      <tr
                        onClick={() => setExpandedId(isOpen ? null : tx.unique_id)}
                        className="cursor-pointer transition-colors hover:bg-surface-hover/60"
                      >
                        <td className="px-3 py-3 text-text-muted">
                          {isOpen ? (
                            <ChevronUp className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5" />
                          )}
                        </td>
                        <td className="px-3 py-3 font-mono text-text">
                          {shortenHex(tx.hash, 8, 6)}
                        </td>
                        <td className="px-3 py-3 font-mono tabular-nums text-text-secondary">
                          {formatBlockNumber(tx.block_number)}
                        </td>
                        <td className="px-3 py-3 font-mono text-[11px] whitespace-nowrap text-text-muted">
                          {formatUtcTimestamp(tx.timestamp)}
                        </td>
                        <td className="px-3 py-3">
                          <Badge tone={directionBadgeTone(tx.direction)}>{tx.direction}</Badge>
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap text-text-secondary">
                          {humanizeCategory(tx.category)}
                        </td>
                        <td className="px-3 py-3 font-mono text-text-secondary">
                          {shortenHex(tx.from_address)}
                        </td>
                        <td className="px-3 py-3 font-mono text-text-secondary">
                          {tx.to_address ? shortenHex(tx.to_address) : "Contract creation"}
                        </td>
                        <td className="px-5 py-3 text-right font-mono tabular-nums text-text whitespace-nowrap">
                          {tx.value !== null
                            ? `${formatDecimalCompact(tx.value)} ${tx.asset || ""}`.trim()
                            : tx.token_id
                              ? `#${tx.token_id} ${tx.asset || ""}`.trim()
                              : tx.asset || "—"}
                        </td>
                      </tr>

                      {isOpen && (
                        <tr className="bg-surface-subtle/40">
                          <td colSpan={9} className="px-5 py-4">
                            <div className="grid grid-cols-1 gap-x-6 gap-y-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
                              <div>
                                <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                  Transaction Hash
                                </div>
                                <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-text break-all">
                                  <span>{tx.hash}</span>
                                  <CopyButton value={tx.hash} label="Copy transaction hash" />
                                </div>
                                <div className="mt-1">
                                  <ExternalAnchor href={baseScanTxUrl(tx.hash)} className="text-[11px]">
                                    Inspect on BaseScan
                                  </ExternalAnchor>
                                </div>
                              </div>

                              <div>
                                <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                  Block Height
                                </div>
                                <div className="mt-0.5 font-mono text-[11px] text-text tabular-nums">
                                  {formatBlockNumber(tx.block_number)}
                                </div>
                                <div className="mt-1">
                                  <ExternalAnchor
                                    href={baseScanBlockUrl(tx.block_number)}
                                    className="text-[11px]"
                                  >
                                    Block on BaseScan
                                  </ExternalAnchor>
                                </div>
                              </div>

                              <div>
                                <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                  Sender → Recipient
                                </div>
                                <div className="mt-0.5 space-y-1 font-mono text-[11px]">
                                  <div className="flex items-center gap-1">
                                    <span className="text-text-muted">From:</span>
                                    <Link
                                      href={`/wallets/${encodeURIComponent(tx.from_address)}`}
                                      className="text-text hover:underline"
                                    >
                                      {shortenHex(tx.from_address, 10, 8)}
                                    </Link>
                                    <CopyButton value={tx.from_address} label="Copy sender address" />
                                  </div>
                                  <div className="flex items-center gap-1">
                                    <span className="text-text-muted">To:</span>
                                    {tx.to_address ? (
                                      <>
                                        <Link
                                          href={`/wallets/${encodeURIComponent(tx.to_address)}`}
                                          className="text-text hover:underline"
                                        >
                                          {shortenHex(tx.to_address, 10, 8)}
                                        </Link>
                                        <CopyButton
                                          value={tx.to_address}
                                          label="Copy recipient address"
                                        />
                                      </>
                                    ) : (
                                      <span className="text-text-muted">Contract creation</span>
                                    )}
                                  </div>
                                </div>
                              </div>

                              <div>
                                <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                  Exact Value / Raw
                                </div>
                                <div className="mt-0.5 font-mono text-[11px] text-text break-all">
                                  {tx.value ?? "—"} {tx.asset ?? ""}
                                </div>
                                {tx.raw_value && (
                                  <div className="mt-0.5 font-mono text-[10px] text-text-muted break-all">
                                    raw: {tx.raw_value}
                                  </div>
                                )}
                              </div>

                              {tx.token_address && (
                                <div>
                                  <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                    Token Contract
                                  </div>
                                  <div className="mt-0.5 flex items-center gap-1 font-mono text-[11px] text-text">
                                    <ExternalAnchor href={baseScanAddressUrl(tx.token_address)}>
                                      {shortenHex(tx.token_address, 10, 8)}
                                    </ExternalAnchor>
                                    <CopyButton
                                      value={tx.token_address}
                                      label="Copy token contract"
                                    />
                                  </div>
                                  {tx.token_decimals !== null && (
                                    <div className="mt-0.5 font-mono text-[10px] text-text-muted">
                                      decimals: {tx.token_decimals}
                                    </div>
                                  )}
                                </div>
                              )}

                              <div>
                                <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                  Unique ID
                                </div>
                                <div className="mt-0.5 font-mono text-[10px] text-text-muted break-all">
                                  {tx.unique_id}
                                </div>
                              </div>

                              {tx.erc1155_metadata && tx.erc1155_metadata.length > 0 && (
                                <div className="sm:col-span-2 lg:col-span-3">
                                  <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                                    ERC-1155 Batch Entries ({tx.erc1155_metadata.length})
                                  </div>
                                  <div className="mt-1 flex flex-wrap gap-2">
                                    {tx.erc1155_metadata.map((entry, idx) => (
                                      <span
                                        key={`${entry.token_id}-${idx}`}
                                        className="rounded border border-border bg-surface px-2 py-0.5 font-mono text-[10px] text-text-secondary"
                                      >
                                        ID {entry.token_id} × {entry.value}
                                      </span>
                                    ))}
                                  </div>
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </SectionCard>
      )}
    </div>
  );
}
