"use client";

import { ArrowLeft, ChevronDown, ChevronUp, RefreshCw, Send } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  LOADING_MESSAGES,
  LoadingStatus,
  PanelLoadingState,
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
import { WalletRiskPanel } from "@/components/wallet-risk-panel";
import { ApiError, nodaraApi } from "@/lib/api";
import {
  baseScanAddressUrl,
  formatDecimalCompact,
  formatMetricKey,
  formatMetricValue,
  formatNumber,
  formatUtcTimestamp,
} from "@/lib/format";
import type {
  InvestigationAnswerResponse,
  InvestigationDetailResponse,
  InvestigationStatus,
  InvestigationSummaryResponse,
} from "@/lib/types";

type InvTab = "findings" | "summary" | "ask" | "snapshots";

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

function findingTone(status: string) {
  if (status === "triggered") return "warn" as const;
  if (status === "not_triggered") return "ok" as const;
  return "neutral" as const;
}

export function InvestigationWorkspace({ investigationId }: { investigationId: string }) {
  const [tab, setTab] = useState<InvTab>("findings");
  const [data, setData] = useState<InvestigationDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);

  const [expandedFinding, setExpandedFinding] = useState<string | null>(null);

  // AI Summary state
  const [summary, setSummary] = useState<InvestigationSummaryResponse | null>(null);
  const [generatingSummary, setGeneratingSummary] = useState(false);
  const [summaryError, setSummaryError] = useState<ApiError | Error | null>(null);

  // Ask AI state
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<ApiError | Error | string | null>(null);
  const [answers, setAnswers] = useState<InvestigationAnswerResponse[]>([]);

  const loadInvestigation = useCallback(
    (bypassCache = false) => {
      setLoading(true);
      setError(null);
      nodaraApi
        .getInvestigation(investigationId, { bypassCache })
        .then((res) => {
          setData(res.data);
          setSummary(res.data.latest_summary);
          setLatencyMs(res.durationMs);
          setLoading(false);
        })
        .catch((err) => {
          setError(err instanceof Error ? err : new Error("Failed to load investigation"));
          setLatencyMs(err instanceof ApiError ? err.durationMs : null);
          setLoading(false);
        });
    },
    [investigationId]
  );

  useEffect(() => {
    loadInvestigation(false);
  }, [loadInvestigation]);

  const handleGenerateSummary = async () => {
    setGeneratingSummary(true);
    setSummaryError(null);
    try {
      const res = await nodaraApi.generateInvestigationSummary(investigationId);
      setSummary(res.data);
      setData((prev) =>
        prev
          ? {
              ...prev,
              latest_summary: res.data,
              ai_requests_used: res.data.ai_requests_used,
              ai_requests_limit: res.data.ai_requests_limit,
            }
          : prev
      );
    } catch (err) {
      setSummaryError(
        err instanceof Error ? err : new Error("Failed to generate AI summary")
      );
    } finally {
      setGeneratingSummary(false);
    }
  };

  const handleAsk = async (event: FormEvent) => {
    event.preventDefault();
    setAskError(null);
    const trimmed = question.trim();
    if (!trimmed) {
      setAskError("Enter a question grounded in this investigation's evidence.");
      return;
    }

    setAsking(true);
    try {
      const res = await nodaraApi.askInvestigationQuestion(investigationId, {
        question: trimmed,
      });
      setAnswers((prev) => [res.data, ...prev]);
      setQuestion("");
      setData((prev) =>
        prev
          ? {
              ...prev,
              qa_count: prev.qa_count + 1,
              ai_requests_used: res.data.ai_requests_used,
              ai_requests_limit: res.data.ai_requests_limit,
            }
          : prev
      );
    } catch (err) {
      setAskError(err instanceof Error ? err : new Error("Failed to answer question"));
    } finally {
      setAsking(false);
    }
  };

  if (loading) {
    return <PanelLoadingState messages={LOADING_MESSAGES.investigationCreate} rows={6} />;
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <Link
          href="/investigations"
          className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to investigations
        </Link>
        <ErrorBanner
          title="Could not load investigation"
          error={error ?? "Investigation record was not returned."}
          onRetry={() => loadInvestigation(true)}
        />
      </div>
    );
  }

  const aiLimitReached = data.ai_requests_used >= data.ai_requests_limit;

  return (
    <div className="space-y-6">
      <div className="space-y-4 border-b border-border pb-6">
        <Link
          href="/investigations"
          className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          All Investigations
        </Link>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={statusTone(data.status)}>{data.status.replace("_", " ")}</Badge>
              <span className="font-mono text-[11px] text-text-muted">{data.id}</span>
              <LatencyTag ms={latencyMs} />
            </div>
            <h1 className="text-2xl font-medium tracking-tight text-text">
              {data.title || `Investigation ${data.id.slice(0, 8)}`}
            </h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
              <span>Wallet:</span>
              <Link
                href={`/wallets/${encodeURIComponent(data.wallet_address)}`}
                className="font-mono text-text hover:underline"
              >
                {data.wallet_address}
              </Link>
              <CopyButton value={data.wallet_address} label="Copy wallet address" />
              <ExternalAnchor href={baseScanAddressUrl(data.wallet_address)}>
                BaseScan
              </ExternalAnchor>
            </div>
            {data.notes && (
              <p className="max-w-3xl pt-1 text-xs leading-relaxed text-text-secondary">
                {data.notes}
              </p>
            )}
          </div>

          <button
            type="button"
            onClick={() => loadInvestigation(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary hover:bg-surface-subtle hover:text-text"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricTile
            label="Persisted Findings"
            value={formatNumber(data.findings.length)}
            subtext="Deterministic M4 ruleset"
          />
          <MetricTile
            label="AI Quota Used"
            value={`${data.ai_requests_used} / ${data.ai_requests_limit}`}
            subtext={aiLimitReached ? "Quota reached for this record" : "Remaining calls available"}
          />
          <MetricTile
            label="Q&A Exchanges"
            value={formatNumber(data.qa_count)}
            subtext="Persisted analyst questions"
          />
          <MetricTile
            label="Created"
            mono={false}
            value={
              <span className="font-mono text-sm">
                {formatUtcTimestamp(data.created_at)}
              </span>
            }
            subtext={
              data.completed_at
                ? `Completed ${formatUtcTimestamp(data.completed_at)}`
                : `Updated ${formatUtcTimestamp(data.updated_at)}`
            }
          />
        </div>
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Investigation sections"
        className="flex flex-wrap items-center gap-1 border-b border-border"
      >
        {(
          [
            { id: "findings", label: `Findings (${data.findings.length})` },
            { id: "summary", label: "AI Summary" },
            { id: "ask", label: "Ask AI" },
            { id: "snapshots", label: "Snapshots" },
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

      {/* Findings Tab */}
      {tab === "findings" && (
        <div className="space-y-4">
          {data.findings.length === 0 ? (
            <EmptyState
              title="No persisted findings"
              description="No deterministic indicator findings were stored for this investigation."
            />
          ) : (
            <SectionCard
              title="Persisted Deterministic Findings"
              description="Derived from Milestone 4 indicators-only evaluation. Severity is intentionally null."
              noPadding
            >
              <div className="divide-y divide-border">
                {data.findings.map((finding) => {
                  const isOpen = expandedFinding === finding.id;
                  const metricEntries = Object.entries(finding.observed_metrics);
                  return (
                    <div key={finding.id}>
                      <button
                        type="button"
                        onClick={() => setExpandedFinding(isOpen ? null : finding.id)}
                        aria-expanded={isOpen}
                        className="flex w-full items-start justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-surface-hover/50"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-medium text-text">
                              {finding.summary}
                            </span>
                            <Badge tone={findingTone(finding.status)}>
                              {finding.status.replace(/_/g, " ")}
                            </Badge>
                            <span className="rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text-muted">
                              {finding.rule_id}
                            </span>
                          </div>
                          <p className="text-xs leading-relaxed text-text-secondary">
                            {finding.explanation}
                          </p>
                        </div>
                        <div className="shrink-0 pt-0.5 text-text-muted">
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
                            <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                              {metricEntries.map(([key, val]) => (
                                <div
                                  key={key}
                                  className="rounded border border-border bg-surface px-3 py-2"
                                >
                                  <dt className="text-[10px] uppercase tracking-wider text-text-muted">
                                    {formatMetricKey(key)}
                                  </dt>
                                  <dd className="mt-0.5 font-mono text-xs text-text break-all">
                                    {formatMetricValue(val)}
                                  </dd>
                                </div>
                              ))}
                            </dl>
                          )}

                          {finding.caveats.length > 0 && (
                            <div>
                              <h4 className="mb-1 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                                Caveats
                              </h4>
                              <ul className="space-y-1 text-xs text-text-secondary">
                                {finding.caveats.map((c, i) => (
                                  <li key={i}>• {c}</li>
                                ))}
                              </ul>
                            </div>
                          )}

                          {finding.evidence_references.length > 0 && (
                            <div>
                              <h4 className="mb-1 text-[11px] font-medium uppercase tracking-wider text-text-muted">
                                Evidence References ({finding.evidence_references.length})
                              </h4>
                              <div className="max-h-56 overflow-y-auto rounded border border-border bg-surface p-3 font-mono text-[11px] text-text-secondary">
                                {finding.evidence_references.map((ref, idx) => (
                                  <div
                                    key={idx}
                                    className="border-b border-border py-1.5 last:border-b-0 break-all"
                                  >
                                    {JSON.stringify(ref)}
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </SectionCard>
          )}
        </div>
      )}

      {/* AI Summary Tab */}
      {tab === "summary" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-text-muted">
              Evidence-grounded summary verified against stored investigation citations.
            </div>
            <button
              type="button"
              onClick={handleGenerateSummary}
              disabled={generatingSummary || aiLimitReached}
              className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90 disabled:opacity-50"
            >
              {generatingSummary
                ? "Generating…"
                : summary
                  ? "Regenerate Summary"
                  : "Generate AI Summary"}
            </button>
          </div>

          {summaryError && (
            <ErrorBanner
              title="Could not generate AI summary"
              error={summaryError}
              onRetry={handleGenerateSummary}
            />
          )}

          {generatingSummary ? (
            <PanelLoadingState messages={LOADING_MESSAGES.aiSummary} rows={4} />
          ) : !summary ? (
            <EmptyState
              title="No AI summary generated yet"
              description="Generate a citation-checked summary grounded strictly in this investigation's persisted snapshots and deterministic findings."
            />
          ) : (
            <div className="space-y-4">
              <SectionCard
                title="Grounded Investigation Summary"
                description={`Model: ${summary.provider} / ${summary.model} · Generated ${formatUtcTimestamp(summary.created_at)}`}
                actions={
                  <span className="font-mono text-[11px] text-text-muted tabular-nums">
                    {formatNumber(summary.usage.total_tokens)} tokens
                  </span>
                }
              >
                <p className="text-sm leading-relaxed text-text whitespace-pre-wrap">
                  {summary.summary}
                </p>
              </SectionCard>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <SectionCard title="Observed Evidence">
                  {summary.observed_evidence.length === 0 ? (
                    <p className="text-xs text-text-muted">None listed.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs leading-relaxed text-text-secondary">
                      {summary.observed_evidence.map((item, i) => (
                        <li key={i}>• {item}</li>
                      ))}
                    </ul>
                  )}
                </SectionCard>

                <SectionCard title="AI Interpretation">
                  {summary.ai_interpretation.length === 0 ? (
                    <p className="text-xs text-text-muted">None listed.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs leading-relaxed text-text-secondary">
                      {summary.ai_interpretation.map((item, i) => (
                        <li key={i}>• {item}</li>
                      ))}
                    </ul>
                  )}
                </SectionCard>

                <SectionCard title="Evidence References">
                  {summary.evidence_references.length === 0 ? (
                    <p className="text-xs text-text-muted">None cited.</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {summary.evidence_references.map((ref, i) => (
                        <span
                          key={i}
                          className="rounded border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-text-secondary break-all"
                        >
                          {ref}
                        </span>
                      ))}
                    </div>
                  )}
                </SectionCard>

                <SectionCard title="Limitations">
                  {summary.limitations.length === 0 ? (
                    <p className="text-xs text-text-muted">No additional limitations listed.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs leading-relaxed text-text-secondary">
                      {summary.limitations.map((item, i) => (
                        <li key={i}>• {item}</li>
                      ))}
                    </ul>
                  )}
                </SectionCard>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Ask AI Tab */}
      {tab === "ask" && (
        <div className="space-y-5">
          <SectionCard
            title="Ask About Stored Evidence"
            description="Questions are answered strictly from this investigation's persisted blockchain evidence and read-only tools."
            actions={
              <span className="font-mono text-[11px] text-text-muted tabular-nums">
                Quota: {data.ai_requests_used}/{data.ai_requests_limit}
              </span>
            }
          >
            <form onSubmit={handleAsk} className="space-y-3">
              {askError && (
                <ErrorBanner title="Question could not be answered" error={askError} />
              )}
              <textarea
                rows={3}
                maxLength={4000}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={asking || aiLimitReached}
                placeholder={
                  aiLimitReached
                    ? "AI request quota reached for this investigation."
                    : "e.g. Which indicators triggered and what transfer evidence supports them?"
                }
                className="w-full rounded-md border border-border bg-surface px-3 py-2.5 text-xs leading-relaxed text-text placeholder:text-text-muted focus:border-border-strong focus:outline-none disabled:opacity-50"
              />
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  {asking && <LoadingStatus messages={LOADING_MESSAGES.aiAsk} compact />}
                </div>
                <button
                  type="submit"
                  disabled={asking || aiLimitReached}
                  className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-fg hover:opacity-90 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  {asking ? "Checking evidence…" : "Ask Question"}
                </button>
              </div>
            </form>
          </SectionCard>

          {answers.length === 0 ? (
            <EmptyState
              title="No questions asked in this session"
              description="Submit a question above to query this investigation's stored evidence. Answers separate observed evidence from AI interpretation."
            />
          ) : (
            <div className="space-y-4">
              {answers.map((ans) => (
                <SectionCard
                  key={ans.id}
                  title={ans.question}
                  description={`${ans.provider} / ${ans.model} · ${ans.tool_calls_used} tool call(s) · ${formatNumber(ans.usage.total_tokens)} tokens · ${formatUtcTimestamp(ans.created_at)}`}
                >
                  <div className="space-y-4 text-xs">
                    <p className="text-sm leading-relaxed text-text whitespace-pre-wrap">
                      {ans.answer}
                    </p>

                    <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 md:grid-cols-2">
                      <div>
                        <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-text-muted">
                          Observed Evidence
                        </div>
                        <ul className="space-y-1 text-text-secondary">
                          {ans.observed_evidence.length === 0 ? (
                            <li className="text-text-muted">None listed.</li>
                          ) : (
                            ans.observed_evidence.map((e, i) => <li key={i}>• {e}</li>)
                          )}
                        </ul>
                      </div>
                      <div>
                        <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-text-muted">
                          AI Interpretation
                        </div>
                        <ul className="space-y-1 text-text-secondary">
                          {ans.ai_interpretation.length === 0 ? (
                            <li className="text-text-muted">None listed.</li>
                          ) : (
                            ans.ai_interpretation.map((e, i) => <li key={i}>• {e}</li>)
                          )}
                        </ul>
                      </div>
                    </div>

                    {ans.evidence_references.length > 0 && (
                      <div className="border-t border-border pt-3">
                        <div className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-text-muted">
                          Citations
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {ans.evidence_references.map((ref, i) => (
                            <span
                              key={i}
                              className="rounded border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[10px] text-text-secondary break-all"
                            >
                              {ref}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {ans.limitations.length > 0 && (
                      <div className="border-t border-border pt-3">
                        <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-text-muted">
                          Limitations
                        </div>
                        <ul className="space-y-1 text-text-muted">
                          {ans.limitations.map((lim, i) => (
                            <li key={i}>• {lim}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </SectionCard>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Snapshots Tab */}
      {tab === "snapshots" && (
        <div className="space-y-6">
          {data.wallet_overview && (
            <SectionCard title="Persisted Wallet Overview Snapshot">
              <dl className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-3">
                <div>
                  <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                    Balance at Capture
                  </dt>
                  <dd className="mt-1 font-mono text-sm text-text">
                    {formatDecimalCompact(data.wallet_overview.native_balance_eth, 6)} ETH
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                    Observed Block
                  </dt>
                  <dd className="mt-1 font-mono text-sm text-text">
                    {formatNumber(data.wallet_overview.latest_block)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] uppercase tracking-wider text-text-muted">
                    Captured At
                  </dt>
                  <dd className="mt-1 font-mono text-xs text-text-secondary">
                    {formatUtcTimestamp(data.wallet_overview.timestamp)}
                  </dd>
                </div>
              </dl>
            </SectionCard>
          )}

          {data.risk_assessment && (
            <WalletRiskPanel assessment={data.risk_assessment} />
          )}

          {!data.wallet_overview && !data.risk_assessment && (
            <EmptyState
              title="No persisted snapshots available"
              description="This investigation record does not contain wallet overview or risk assessment snapshots."
            />
          )}
        </div>
      )}
    </div>
  );
}
