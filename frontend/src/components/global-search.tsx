"use client";

import { ArrowRight, ExternalLink, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { nodaraApi } from "@/lib/api";
import { baseScanBlockUrl, baseScanTxUrl, shortenHex } from "@/lib/format";
import type { InvestigationRecord } from "@/lib/types";
import {
  classifySearchInput,
  matchesShortenedAddress,
  type SearchTarget,
} from "@/lib/validation";

export function GlobalSearch({
  autoFocus = false,
  size = "compact",
  placeholder = "Search wallet address (0x…), investigation ID, tx hash, or block…",
}: {
  autoFocus?: boolean;
  size?: "compact" | "large";
  placeholder?: string;
}) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [feedback, setFeedback] = useState<SearchTarget | null>(null);
  const [matchingSaved, setMatchingSaved] = useState<InvestigationRecord[] | null>(null);
  const [resolvingSaved, setResolvingSaved] = useState(false);

  useEffect(() => {
    if (size !== "compact") return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isEditable =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        inputRef.current?.focus();
      } else if (event.key === "/" && !isEditable) {
        event.preventDefault();
        inputRef.current?.focus();
      } else if (event.key === "Escape" && document.activeElement === inputRef.current) {
        setFeedback(null);
        setMatchingSaved(null);
        inputRef.current?.blur();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [size]);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const classified = classifySearchInput(query);
    if (classified.kind === "wallet") {
      setFeedback(null);
      setMatchingSaved(null);
      router.push(`/wallets/${encodeURIComponent(classified.value)}`);
      return;
    }
    if (classified.kind === "investigation") {
      setFeedback(null);
      setMatchingSaved(null);
      router.push(`/investigations/${encodeURIComponent(classified.value)}`);
      return;
    }

    setFeedback(classified);
    setMatchingSaved(null);

    if (classified.kind === "shortened_address") {
      setResolvingSaved(true);
      try {
        const res = await nodaraApi.listInvestigations({ limit: 100, offset: 0 });
        const matches = res.data.items.filter((item) =>
          matchesShortenedAddress(item.wallet_address, classified.prefix, classified.suffix)
        );
        setMatchingSaved(matches);
      } catch {
        setMatchingSaved([]);
      } finally {
        setResolvingSaved(false);
      }
    }
  };

  return (
    <div className="relative w-full">
      <form onSubmit={handleSubmit} role="search" aria-label="Global blockchain search">
        <div
          className={`flex items-center gap-2 rounded-md border border-border bg-surface shadow-[var(--shadow-xs)] transition-all focus-within:border-border-strong focus-within:shadow-[var(--shadow-sm)] ${
            size === "large" ? "h-12 px-3.5" : "h-9 px-2.5"
          }`}
        >
          <Search
            className={`shrink-0 text-text-muted ${
              size === "large" ? "h-4 w-4" : "h-3.5 w-3.5"
            }`}
          />
          <input
            ref={inputRef}
            type="text"
            value={query}
            autoFocus={autoFocus}
            onChange={(e) => {
              setQuery(e.target.value);
              if (feedback) {
                setFeedback(null);
                setMatchingSaved(null);
              }
            }}
            placeholder={placeholder}
            aria-label="Search Base Mainnet wallet address, investigation ID, transaction hash, or block number"
            spellCheck={false}
            autoComplete="off"
            className={`w-full min-w-0 bg-transparent font-mono text-text placeholder:font-sans placeholder:text-text-muted focus:outline-none ${
              size === "large" ? "text-sm" : "text-xs"
            }`}
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setFeedback(null);
                setMatchingSaved(null);
                inputRef.current?.focus();
              }}
              aria-label="Clear search"
              className="rounded p-0.5 text-text-muted hover:text-text"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
          {size === "compact" && !query && (
            <kbd className="hidden rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text-muted sm:inline-block">
              ⌘K
            </kbd>
          )}
          {size === "large" && (
            <button
              type="submit"
              className="inline-flex shrink-0 items-center gap-1.5 rounded bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-fg transition-opacity hover:opacity-90"
            >
              Inspect
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </form>

      {feedback && (
        <div
          role="status"
          className="absolute left-0 right-0 z-30 mt-1.5 rounded-lg border border-border-strong bg-[var(--glass-bg)] p-3.5 text-xs shadow-[var(--shadow-float)] backdrop-blur-md"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0 flex-1 space-y-1.5">
              {(feedback.kind === "invalid" || feedback.kind === "incomplete_hex") && (
                <p className="text-danger-fg">{feedback.reason}</p>
              )}

              {feedback.kind === "shortened_address" && (
                <>
                  <p className="font-medium text-text">
                    Shortened address cannot be queried directly on-chain.
                  </p>
                  <p className="text-text-muted">
                    Enter the full 42-character Base Mainnet wallet address instead.
                  </p>
                  {resolvingSaved ? (
                    <p className="text-text-muted">Checking saved investigations…</p>
                  ) : matchingSaved && matchingSaved.length > 0 ? (
                    <div className="space-y-1 border-t border-border pt-2">
                      <div className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                        Matching saved investigations
                      </div>
                      <ul className="space-y-1">
                        {Array.from(
                          new Map(
                            matchingSaved.map((m) => [m.wallet_address, m])
                          ).values()
                        ).map((item) => (
                          <li
                            key={item.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface-subtle/50 px-2.5 py-1.5"
                          >
                            <Link
                              href={`/wallets/${encodeURIComponent(item.wallet_address)}`}
                              onClick={() => {
                                setFeedback(null);
                                setMatchingSaved(null);
                              }}
                              className="font-mono text-[11px] text-text hover:underline"
                            >
                              {item.wallet_address}
                            </Link>
                            <Link
                              href={`/investigations/${encodeURIComponent(item.id)}`}
                              onClick={() => {
                                setFeedback(null);
                                setMatchingSaved(null);
                              }}
                              className="text-[11px] text-text-secondary hover:text-text hover:underline"
                            >
                              Open investigation ({shortenHex(item.id, 6, 4)})
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : matchingSaved !== null ? (
                    <p className="text-text-muted">
                      No saved investigation matched{" "}
                      <span className="font-mono text-text">{feedback.value}</span>.
                    </p>
                  ) : null}
                </>
              )}

              {feedback.kind === "transaction" && (
                <>
                  <p className="font-medium text-text">
                    Standalone transaction lookup is not available in the current backend API.
                  </p>
                  <p className="text-text-muted">
                    Transactions are inspected inside wallet transfer history and investigation
                    evidence. You can also view this hash externally:
                  </p>
                  <a
                    href={baseScanTxUrl(feedback.value)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-[11px] text-text underline underline-offset-4"
                  >
                    Open on BaseScan
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </>
              )}

              {feedback.kind === "block" && (
                <>
                  <p className="font-medium text-text">
                    Standalone block lookup is not available in the current backend API.
                  </p>
                  <p className="text-text-muted">
                    Block ranges can be filtered directly inside a wallet&apos;s transfer history
                    and activity analysis. You can also inspect block{" "}
                    <span className="font-mono text-text">{feedback.value}</span> externally:
                  </p>
                  <a
                    href={baseScanBlockUrl(feedback.value)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-[11px] text-text underline underline-offset-4"
                  >
                    Open on BaseScan
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </>
              )}
            </div>
            <button
              type="button"
              onClick={() => {
                setFeedback(null);
                setMatchingSaved(null);
              }}
              aria-label="Dismiss notice"
              className="rounded p-0.5 text-text-muted hover:text-text"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
