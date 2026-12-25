"use client";

import { ChevronLeft, ChevronRight, Plus, RefreshCw, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  LOADING_MESSAGES,
  LoadingStatus,
  SkeletonBlock,
} from "@/components/loading-indicator";
import {
  Badge,
  CopyButton,
  EmptyState,
  ErrorBanner,
  LatencyTag,
  SectionCard,
} from "@/components/ui-primitives";
import { ApiError, nodaraApi } from "@/lib/api";
import { formatUtcTimestamp, humanizeCategory, shortenHex } from "@/lib/format";
import type {
  InvestigationListResponse,
  InvestigationStatus,
  SortOrder,
  TransferCategory,
  TransferDirectionFilter,
} from "@/lib/types";
import { isValidEvmAddress } from "@/lib/validation";

const ALL_CATEGORIES: TransferCategory[] = [
  "external",
  "internal",
  "erc20",
  "erc721",
  "erc1155",
];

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

export function InvestigationsListClient() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [showCreate, setShowCreate] = useState(searchParams.get("create") === "1");
  const [walletFilter, setWalletFilter] = useState("");
  const [appliedWalletFilter, setAppliedWalletFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<InvestigationStatus | "">("");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const [list, setList] = useState<InvestigationListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [cached, setCached] = useState(false);

  // Create form state
  const [newWallet, setNewWallet] = useState(searchParams.get("wallet") ?? "");
  const [newTitle, setNewTitle] = useState("");
  const [newNotes, setNewNotes] = useState("");
  const [newDirection, setNewDirection] = useState<TransferDirectionFilter>("both");
  const [newOrder, setNewOrder] = useState<SortOrder>("desc");
  const [newCategories, setNewCategories] = useState<TransferCategory[]>([...ALL_CATEGORIES]);
  const [newFromBlock, setNewFromBlock] = useState("");
  const [newToBlock, setNewToBlock] = useState("");
  const [newMaxTransfers, setNewMaxTransfers] = useState("");
  const [newExcludeZero, setNewExcludeZero] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<ApiError | Error | string | null>(null);

  const loadList = useCallback(
    (bypassCache = false) => {
      setLoading(true);
      setError(null);
      nodaraApi
        .listInvestigations(
          {
            wallet_address: appliedWalletFilter.trim() || undefined,
            status: statusFilter || undefined,
            limit,
            offset,
          },
          { bypassCache }
        )
        .then((res) => {
          setList(res.data);
          setLatencyMs(res.durationMs);
          setCached(res.cached);
          setLoading(false);
        })
        .catch((err) => {
          setError(err instanceof Error ? err : new Error("Failed to load investigations"));
          setLatencyMs(err instanceof ApiError ? err.durationMs : null);
          setLoading(false);
        });
    },
    [appliedWalletFilter, statusFilter, limit, offset]
  );

  useEffect(() => {
    loadList(false);
  }, [loadList]);

  const toggleNewCategory = (cat: TransferCategory) => {
    setNewCategories((prev) => {
      if (prev.includes(cat)) {
        if (prev.length === 1) return prev;
        return prev.filter((c) => c !== cat);
      }
      return [...prev, cat];
    });
  };

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    setCreateError(null);

    const trimmedWallet = newWallet.trim();
    if (!isValidEvmAddress(trimmedWallet)) {
      setCreateError("Please enter a valid 42-character 0x-prefixed EVM wallet address.");
      return;
    }

    const parsedMax = newMaxTransfers.trim() ? Number(newMaxTransfers.trim()) : undefined;
    if (
      parsedMax !== undefined &&
      (!Number.isInteger(parsedMax) || parsedMax < 1)
    ) {
      setCreateError("Max transfers must be a positive integer.");
      return;
    }

    setCreating(true);
    try {
      const res = await nodaraApi.createInvestigation({
        wallet_address: trimmedWallet,
        title: newTitle.trim() || undefined,
        notes: newNotes.trim() || undefined,
        direction: newDirection,
        categories:
          newCategories.length === ALL_CATEGORIES.length ? undefined : newCategories,
        from_block: newFromBlock.trim() || undefined,
        to_block: newToBlock.trim() || undefined,
        order: newOrder,
        max_transfers: parsedMax,
        exclude_zero_value: newExcludeZero,
      });
      router.push(`/investigations/${encodeURIComponent(res.data.id)}`);
    } catch (err) {
      setCreateError(
        err instanceof Error ? err : "Failed to create investigation."
      );
      setCreating(false);
    }
  };

  const total = list?.total ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + limit < total;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-5">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-text">Investigations</h1>
          <p className="mt-1 text-sm text-text-secondary">
            Persistent Base Mainnet wallet investigations with stored snapshots, deterministic
            findings, and evidence-grounded AI analysis.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => loadList(true)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setShowCreate((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90"
          >
            {showCreate ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
            {showCreate ? "Close form" : "New Investigation"}
          </button>
        </div>
      </div>

      {showCreate && (
        <SectionCard
          title="Create Wallet Investigation"
          description="Collects live wallet overview, activity summary, and risk indicators into a persistent record."
        >
          <form onSubmit={handleCreate} className="space-y-4">
            {createError && (
              <ErrorBanner title="Could not create investigation" error={createError} />
            )}

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <label className="space-y-1 text-xs md:col-span-2">
                <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  Wallet Address *
                </span>
                <input
                  type="text"
                  required
                  value={newWallet}
                  onChange={(e) => setNewWallet(e.target.value)}
                  placeholder="0x…"
                  spellCheck={false}
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 font-mono text-xs text-text placeholder:font-sans placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                />
              </label>

              <label className="space-y-1 text-xs">
                <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  Title (optional)
                </span>
                <input
                  type="text"
                  maxLength={160}
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="e.g. Treasury outbound flow review"
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 text-xs text-text placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    Direction
                  </span>
                  <select
                    value={newDirection}
                    onChange={(e) => setNewDirection(e.target.value as TransferDirectionFilter)}
                    className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-text focus:border-border-strong focus:outline-none"
                  >
                    <option value="both">Both</option>
                    <option value="incoming">Incoming</option>
                    <option value="outgoing">Outgoing</option>
                  </select>
                </label>

                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    Order
                  </span>
                  <select
                    value={newOrder}
                    onChange={(e) => setNewOrder(e.target.value as SortOrder)}
                    className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-text focus:border-border-strong focus:outline-none"
                  >
                    <option value="desc">Newest first</option>
                    <option value="asc">Oldest first</option>
                  </select>
                </label>
              </div>

              <label className="space-y-1 text-xs md:col-span-2">
                <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  Analyst Notes (optional)
                </span>
                <textarea
                  rows={2}
                  maxLength={2000}
                  value={newNotes}
                  onChange={(e) => setNewNotes(e.target.value)}
                  placeholder="Context, hypothesis, or scope notes persisted with this investigation."
                  className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-text placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                />
              </label>

              <div className="space-y-1.5 md:col-span-2">
                <div className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                  Categories
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {ALL_CATEGORIES.map((cat) => {
                    const active = newCategories.includes(cat);
                    return (
                      <button
                        key={cat}
                        type="button"
                        onClick={() => toggleNewCategory(cat)}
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

              <div className="grid grid-cols-3 gap-3 md:col-span-2">
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    From Block
                  </span>
                  <input
                    type="text"
                    value={newFromBlock}
                    onChange={(e) => setNewFromBlock(e.target.value)}
                    placeholder="0x0"
                    className="h-9 w-full rounded-md border border-border bg-surface px-2.5 font-mono text-xs text-text placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                </label>
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    To Block
                  </span>
                  <input
                    type="text"
                    value={newToBlock}
                    onChange={(e) => setNewToBlock(e.target.value)}
                    placeholder="latest"
                    className="h-9 w-full rounded-md border border-border bg-surface px-2.5 font-mono text-xs text-text placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                </label>
                <label className="space-y-1 text-xs">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    Max Transfers
                  </span>
                  <input
                    type="number"
                    min={1}
                    value={newMaxTransfers}
                    onChange={(e) => setNewMaxTransfers(e.target.value)}
                    placeholder="Default"
                    className="h-9 w-full rounded-md border border-border bg-surface px-2.5 font-mono text-xs text-text placeholder:font-sans placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                </label>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-text-secondary">
                <input
                  type="checkbox"
                  checked={newExcludeZero}
                  onChange={(e) => setNewExcludeZero(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-border-strong accent-text"
                />
                Exclude zero-value transfers
              </label>

              <div className="flex items-center gap-3">
                {creating && (
                  <LoadingStatus messages={LOADING_MESSAGES.investigationCreate} compact />
                )}
                <button
                  type="submit"
                  disabled={creating}
                  className="inline-flex items-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-medium text-accent-fg hover:opacity-90 disabled:opacity-50"
                >
                  {creating ? "Running…" : "Run & Save Investigation"}
                </button>
              </div>
            </div>
          </form>
        </SectionCard>
      )}

      <SectionCard
        noPadding
        title={`History (${total})`}
        description="Filter persisted investigations by wallet address or lifecycle status."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <LatencyTag ms={latencyMs} cached={cached} />
            <input
              type="text"
              value={walletFilter}
              onChange={(e) => setWalletFilter(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setAppliedWalletFilter(walletFilter);
                  setOffset(0);
                }
              }}
              placeholder="Filter wallet 0x…"
              className="h-8 w-40 rounded-md border border-border bg-surface px-2.5 font-mono text-[11px] text-text placeholder:font-sans placeholder:text-text-muted focus:border-border-strong focus:outline-none"
            />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as InvestigationStatus | "");
                setOffset(0);
              }}
              aria-label="Filter by status"
              className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-text focus:border-border-strong focus:outline-none"
            >
              <option value="">All statuses</option>
              <option value="completed">Completed</option>
              <option value="in_progress">In progress</option>
              <option value="failed">Failed</option>
            </select>
            <button
              type="button"
              onClick={() => {
                setAppliedWalletFilter(walletFilter);
                setOffset(0);
              }}
              className="h-8 rounded-md border border-border-strong bg-surface-subtle px-2.5 text-xs font-medium text-text hover:bg-surface-hover"
            >
              Filter
            </button>
          </div>
        }
      >
        {loading ? (
          <div className="space-y-3 p-5">
            <SkeletonBlock className="h-9 w-full" />
            <SkeletonBlock className="h-9 w-full" />
            <SkeletonBlock className="h-9 w-2/3" />
          </div>
        ) : error ? (
          <div className="p-5">
            <ErrorBanner
              title="Could not load investigations"
              error={error}
              onRetry={() => loadList(true)}
            />
          </div>
        ) : !list || list.items.length === 0 ? (
          <div className="p-5">
            <EmptyState
              title="No matching investigations"
              description="Adjust your filters or create a new Base Mainnet wallet investigation to begin."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle/60 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                    <th className="px-5 py-2.5">Investigation</th>
                    <th className="px-4 py-2.5">Wallet</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Findings</th>
                    <th className="px-4 py-2.5 text-right">AI Calls</th>
                    <th className="px-5 py-2.5 text-right">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {list.items.map((item) => (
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
                        <div className="font-mono text-[10px] text-text-muted">{item.id}</div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1 font-mono text-text-secondary">
                          <Link
                            href={`/wallets/${encodeURIComponent(item.wallet_address)}`}
                            className="hover:text-text hover:underline"
                          >
                            {shortenHex(item.wallet_address)}
                          </Link>
                          <CopyButton value={item.wallet_address} label="Copy wallet" />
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
                      <td className="px-4 py-3 text-right font-mono tabular-nums text-text-secondary">
                        {item.ai_requests_used}
                      </td>
                      <td className="px-5 py-3 text-right font-mono text-[11px] whitespace-nowrap text-text-muted">
                        {formatUtcTimestamp(item.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-border px-5 py-3 text-xs text-text-muted">
              <span className="font-mono tabular-nums">
                Showing {offset + 1}–{Math.min(offset + list.items.length, total)} of {total}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!hasPrev}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                  className="inline-flex items-center gap-1 rounded border border-border bg-surface px-2.5 py-1 text-xs text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={!hasNext}
                  onClick={() => setOffset(offset + limit)}
                  className="inline-flex items-center gap-1 rounded border border-border bg-surface px-2.5 py-1 text-xs text-text-secondary hover:bg-surface-subtle hover:text-text disabled:opacity-40"
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </>
        )}
      </SectionCard>
    </div>
  );
}
