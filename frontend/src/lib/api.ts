import type {
  AskInvestigationRequest,
  CreateInvestigationRequest,
  ErrorDetail,
  ErrorResponse,
  HealthResponse,
  InvestigationAnswerResponse,
  InvestigationDetailResponse,
  InvestigationFindingsResponse,
  InvestigationListResponse,
  InvestigationStatus,
  InvestigationSummaryResponse,
  NetworkStatusResponse,
  SortOrder,
  TransferCategory,
  TransferDirectionFilter,
  WalletActivitySummaryResponse,
  WalletOverviewResponse,
  WalletRiskAssessmentResponse,
  WalletTransfersResponse,
} from "@/lib/types";

const API_BASE = "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: ErrorDetail[] | null;
  readonly durationMs: number;
  readonly isTimeout: boolean;

  constructor(params: {
    message: string;
    status: number;
    code: string;
    requestId?: string | null;
    details?: ErrorDetail[] | null;
    durationMs: number;
    isTimeout?: boolean;
  }) {
    super(params.message);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.requestId = params.requestId ?? null;
    this.details = params.details ?? null;
    this.durationMs = params.durationMs;
    this.isTimeout = params.isTimeout ?? false;
  }
}

export interface ApiResult<T> {
  data: T;
  durationMs: number;
  requestId: string | null;
  cached: boolean;
}

interface CacheEntry {
  data: unknown;
  requestId: string | null;
  expiresAt: number;
}

const responseCache = new Map<string, CacheEntry>();
const inFlightRequests = new Map<string, Promise<ApiResult<unknown>>>();

function buildQuery(params: Record<string, string | number | boolean | string[] | undefined | null>) {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      if (value.length > 0) {
        sp.set(key, value.join(","));
      }
    } else {
      sp.set(key, String(value));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

async function request<T>(
  path: string,
  options: {
    method?: "GET" | "POST";
    body?: unknown;
    timeoutMs?: number;
    cacheTtlMs?: number;
    bypassCache?: boolean;
    signal?: AbortSignal;
  } = {}
): Promise<ApiResult<T>> {
  const method = options.method ?? "GET";
  const url = `${API_BASE}${path}`;
  const cacheKey = `${method}:${url}`;
  const cacheTtlMs = method === "GET" ? (options.cacheTtlMs ?? 0) : 0;

  if (method === "GET" && !options.bypassCache && cacheTtlMs > 0) {
    const cached = responseCache.get(cacheKey);
    if (cached && cached.expiresAt > Date.now()) {
      return {
        data: cached.data as T,
        durationMs: 0,
        requestId: cached.requestId,
        cached: true,
      };
    }
  }

  if (method === "GET" && !options.signal) {
    const existing = inFlightRequests.get(cacheKey);
    if (existing) {
      return existing as Promise<ApiResult<T>>;
    }
  }

  const execute = async (): Promise<ApiResult<T>> => {
    const start = performance.now();
    const timeoutMs = options.timeoutMs ?? 20_000;
    const controller = new AbortController();
    let timedOut = false;

    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);

    const onExternalAbort = () => controller.abort();
    options.signal?.addEventListener("abort", onExternalAbort, { once: true });

    try {
      const res = await fetch(url, {
        method,
        headers: {
          Accept: "application/json",
          ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
        },
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        signal: controller.signal,
      });

      const durationMs = Math.round(performance.now() - start);
      const requestId = res.headers.get("x-request-id");

      if (!res.ok) {
        let errorPayload: Partial<ErrorResponse> | null = null;
        try {
          errorPayload = (await res.json()) as Partial<ErrorResponse>;
        } catch {
          errorPayload = null;
        }
        throw new ApiError({
          message:
            res.status === 429 || errorPayload?.code === "AI_REQUEST_LIMIT_EXCEEDED"
              ? "AI usage quota reached. Please try again after your quota resets."
              : errorPayload?.message ||
                (res.status === 431 || res.status === 414
                  ? "Pagination request URL or headers exceeded server limits. Try returning to page 1 or adjusting filters."
                  : res.status === 502 || res.status === 503 || res.status === 504
                    ? "Upstream blockchain or backend service is temporarily unavailable."
                    : `Request failed with status ${res.status}.`),
          status: res.status,
          code: errorPayload?.code || `HTTP_${res.status}`,
          requestId: errorPayload?.request_id ?? requestId,
          details: errorPayload?.details ?? null,
          durationMs,
        });
      }

      const data = (await res.json()) as T;

      if (method === "GET" && cacheTtlMs > 0) {
        responseCache.set(cacheKey, {
          data,
          requestId,
          expiresAt: Date.now() + cacheTtlMs,
        });
      }

      return { data, durationMs, requestId, cached: false };
    } catch (err) {
      const durationMs = Math.round(performance.now() - start);
      if (err instanceof ApiError) {
        throw err;
      }
      if (timedOut) {
        throw new ApiError({
          message: `Request timed out after ${Math.round(timeoutMs / 1000)}s. The RPC or backend provider may be slow.`,
          status: 504,
          code: "REQUEST_TIMEOUT",
          durationMs,
          isTimeout: true,
        });
      }
      if (err instanceof DOMException && err.name === "AbortError") {
        throw err;
      }
      throw new ApiError({
        message: "Unable to reach the NODARA API backend. Verify the FastAPI server is running.",
        status: 0,
        code: "NETWORK_ERROR",
        durationMs,
      });
    } finally {
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", onExternalAbort);
      if (method === "GET" && !options.signal) {
        inFlightRequests.delete(cacheKey);
      }
    }
  };

  const promise = execute();
  if (method === "GET" && !options.signal) {
    inFlightRequests.set(cacheKey, promise as Promise<ApiResult<unknown>>);
  }
  return promise;
}

export function clearApiCache(prefix?: string) {
  if (!prefix) {
    responseCache.clear();
    return;
  }
  for (const key of responseCache.keys()) {
    if (key.includes(prefix)) {
      responseCache.delete(key);
    }
  }
}

export const nodaraApi = {
  getHealth(opts?: { bypassCache?: boolean }) {
    return request<HealthResponse>("/health", {
      timeoutMs: 8_000,
      cacheTtlMs: 15_000,
      bypassCache: opts?.bypassCache,
    });
  },

  getNetworkStatus(opts?: { bypassCache?: boolean }) {
    return request<NetworkStatusResponse>("/network/status", {
      timeoutMs: 12_000,
      cacheTtlMs: 15_000,
      bypassCache: opts?.bypassCache,
    });
  },

  getWalletOverview(address: string, opts?: { bypassCache?: boolean }) {
    return request<WalletOverviewResponse>(
      `/wallets/${encodeURIComponent(address)}/overview`,
      {
        timeoutMs: 15_000,
        cacheTtlMs: 20_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  getWalletTransfers(
    address: string,
    params: {
      direction?: TransferDirectionFilter;
      categories?: TransferCategory[];
      from_block?: string;
      to_block?: string;
      order?: SortOrder;
      limit?: number;
      cursor?: string | null;
      exclude_zero_value?: boolean;
    } = {},
    opts?: { bypassCache?: boolean }
  ) {
    const qs = buildQuery({
      direction: params.direction,
      categories: params.categories,
      from_block: params.from_block,
      to_block: params.to_block,
      order: params.order,
      limit: params.limit,
      cursor: params.cursor ?? undefined,
      exclude_zero_value: params.exclude_zero_value,
    });
    return request<WalletTransfersResponse>(
      `/wallets/${encodeURIComponent(address)}/transfers${qs}`,
      {
        timeoutMs: 25_000,
        cacheTtlMs: 20_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  getWalletActivitySummary(
    address: string,
    params: {
      direction?: TransferDirectionFilter;
      categories?: TransferCategory[];
      from_block?: string;
      to_block?: string;
      order?: SortOrder;
      max_transfers?: number;
      exclude_zero_value?: boolean;
    } = {},
    opts?: { bypassCache?: boolean }
  ) {
    const qs = buildQuery({
      direction: params.direction,
      categories: params.categories,
      from_block: params.from_block,
      to_block: params.to_block,
      order: params.order,
      max_transfers: params.max_transfers,
      exclude_zero_value: params.exclude_zero_value,
    });
    return request<WalletActivitySummaryResponse>(
      `/wallets/${encodeURIComponent(address)}/activity-summary${qs}`,
      {
        timeoutMs: 35_000,
        cacheTtlMs: 30_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  getWalletRiskAssessment(
    address: string,
    params: {
      direction?: TransferDirectionFilter;
      categories?: TransferCategory[];
      from_block?: string;
      to_block?: string;
      order?: SortOrder;
      max_transfers?: number;
      exclude_zero_value?: boolean;
    } = {},
    opts?: { bypassCache?: boolean }
  ) {
    const qs = buildQuery({
      direction: params.direction,
      categories: params.categories,
      from_block: params.from_block,
      to_block: params.to_block,
      order: params.order,
      max_transfers: params.max_transfers,
      exclude_zero_value: params.exclude_zero_value,
    });
    return request<WalletRiskAssessmentResponse>(
      `/wallets/${encodeURIComponent(address)}/risk-assessment${qs}`,
      {
        timeoutMs: 35_000,
        cacheTtlMs: 30_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  listInvestigations(
    params: {
      wallet_address?: string;
      status?: InvestigationStatus;
      limit?: number;
      offset?: number;
    } = {},
    opts?: { bypassCache?: boolean }
  ) {
    const qs = buildQuery({
      wallet_address: params.wallet_address,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    return request<InvestigationListResponse>(`/investigations${qs}`, {
      timeoutMs: 12_000,
      cacheTtlMs: 10_000,
      bypassCache: opts?.bypassCache,
    });
  },

  createInvestigation(payload: CreateInvestigationRequest) {
    clearApiCache("/investigations");
    return request<InvestigationDetailResponse>("/investigations", {
      method: "POST",
      body: payload,
      timeoutMs: 60_000,
    });
  },

  getInvestigation(investigationId: string, opts?: { bypassCache?: boolean }) {
    return request<InvestigationDetailResponse>(
      `/investigations/${encodeURIComponent(investigationId)}`,
      {
        timeoutMs: 12_000,
        cacheTtlMs: 10_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  getInvestigationFindings(investigationId: string, opts?: { bypassCache?: boolean }) {
    return request<InvestigationFindingsResponse>(
      `/investigations/${encodeURIComponent(investigationId)}/findings`,
      {
        timeoutMs: 12_000,
        cacheTtlMs: 10_000,
        bypassCache: opts?.bypassCache,
      }
    );
  },

  generateInvestigationSummary(investigationId: string) {
    clearApiCache(`/investigations/${encodeURIComponent(investigationId)}`);
    return request<InvestigationSummaryResponse>(
      `/investigations/${encodeURIComponent(investigationId)}/summary`,
      {
        method: "POST",
        timeoutMs: 75_000,
      }
    );
  },

  askInvestigationQuestion(investigationId: string, payload: AskInvestigationRequest) {
    clearApiCache(`/investigations/${encodeURIComponent(investigationId)}`);
    return request<InvestigationAnswerResponse>(
      `/investigations/${encodeURIComponent(investigationId)}/ask`,
      {
        method: "POST",
        body: payload,
        timeoutMs: 75_000,
      }
    );
  },
};
