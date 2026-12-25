// Exact TypeScript mirrors of FastAPI Pydantic schemas in backend/src/nodara/schemas/

export interface ErrorDetail {
  field: string;
  reason: string;
}

export interface ErrorResponse {
  status: string;
  code: string;
  message: string;
  request_id?: string | null;
  details?: ErrorDetail[] | null;
}

export interface NetworkInfo {
  name: string;
  chain_id: number;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  network: NetworkInfo;
  timestamp: string;
}

export interface NetworkStatusResponse {
  status: "connected";
  network: string;
  chain_id: number;
  expected_chain_id: number;
  chain_id_valid: boolean;
  latest_block: number;
  provider: string;
  timestamp: string;
}

export interface WalletOverviewResponse {
  address: string;
  network: string;
  chain_id: number;
  native_symbol: "ETH";
  native_balance_eth: string;
  native_balance_wei: string;
  latest_block: number;
  provider: string;
  timestamp: string;
}

export type TransferCategory = "external" | "internal" | "erc20" | "erc721" | "erc1155";
export type TransferDirectionFilter = "incoming" | "outgoing" | "both";
export type TransferDirection = "incoming" | "outgoing" | "self";
export type SortOrder = "asc" | "desc";

export interface Erc1155TokenTransfer {
  token_id: string;
  value: string;
}

export interface TransferMetadata {
  block_timestamp: string | null;
}

export interface NormalizedTransfer {
  unique_id: string;
  hash: string;
  block_number: number;
  timestamp: string | null;
  from_address: string;
  to_address: string | null;
  direction: TransferDirection;
  category: TransferCategory;
  value: string | null;
  raw_value: string | null;
  asset: string | null;
  token_address: string | null;
  token_decimals: number | null;
  token_id: string | null;
  erc1155_metadata: Erc1155TokenTransfer[] | null;
  metadata: TransferMetadata;
}

export interface WalletTransfersResponse {
  address: string;
  network: string;
  chain_id: number;
  direction: TransferDirectionFilter;
  categories: TransferCategory[];
  from_block: string;
  to_block: string;
  order: SortOrder;
  exclude_zero_value: boolean;
  limit: number;
  count: number;
  has_more: boolean;
  next_cursor: string | null;
  transfers: NormalizedTransfer[];
  provider: string;
  timestamp: string;
}

export interface ActivityTotals {
  total_transfers: number;
  incoming_count: number;
  outgoing_count: number;
  self_count: number;
}

export interface CategoryActivitySummary {
  category: TransferCategory;
  total_count: number;
  incoming_count: number;
  outgoing_count: number;
  self_count: number;
}

export interface AssetVolumeSummary {
  asset_key: string;
  asset_identity_status: "verified" | "missing_contract_address";
  category: "external" | "internal" | "erc20";
  symbol: string | null;
  token_address: string | null;
  token_decimals: number | null;
  incoming_count: number;
  outgoing_count: number;
  self_count: number;
  valued_transfer_count: number;
  unvalued_transfer_count: number;
  incoming_volume: string;
  outgoing_volume: string;
  self_volume: string;
  net_flow: string;
}

export interface NftActivitySummary {
  category: "erc721" | "erc1155";
  collection_name: string | null;
  token_address: string | null;
  incoming_count: number;
  outgoing_count: number;
  self_count: number;
  total_count: number;
}

export interface DailyActivityBucket {
  date: string;
  total_count: number;
  incoming_count: number;
  outgoing_count: number;
  self_count: number;
}

export interface TimelineSummary {
  first_activity_at: string | null;
  last_activity_at: string | null;
  distinct_active_days: number | null;
  timestamped_transfers: number;
  missing_timestamp_transfers: number;
  daily_activity: DailyActivityBucket[];
}

export interface AnalysisCoverage {
  transfers_analyzed: number;
  pages_fetched: number;
  max_transfers_limit: number;
  has_more_matching_transfers: boolean;
  is_complete: boolean;
  is_truncated: boolean;
  truncation_reason: "max_transfers_reached" | null;
  unidentified_asset_transfers: number;
  from_block: string;
  to_block: string;
  limitations: string[];
}

export interface WalletActivitySummaryResponse {
  address: string;
  network: string;
  chain_id: number;
  direction: TransferDirectionFilter;
  categories: TransferCategory[];
  from_block: string;
  to_block: string;
  order: SortOrder;
  exclude_zero_value: boolean;
  summary: ActivityTotals;
  category_breakdown: CategoryActivitySummary[];
  asset_flows: AssetVolumeSummary[];
  nft_activity: NftActivitySummary[];
  timeline: TimelineSummary;
  coverage: AnalysisCoverage;
  provider: string;
  timestamp: string;
}

export type RiskIndicatorStatus = "triggered" | "not_triggered" | "insufficient_data";
export type RiskIndicatorCategory =
  | "data_quality"
  | "contract_activity"
  | "self_activity"
  | "velocity"
  | "concentration"
  | "flow_pattern";
export type OverallAssessmentStatus = "evaluated" | "limited_data" | "no_transfers";

export interface EvidenceReference {
  unique_id: string;
  tx_hash: string;
  block_number: number;
  timestamp: string | null;
  from_address: string;
  to_address: string | null;
  direction: TransferDirection;
  category: TransferCategory;
  asset_key: string | null;
  symbol: string | null;
  token_address: string | null;
  value: string | null;
  evidence_role: string;
  pair_index: number | null;
}

export interface RiskIndicatorResult {
  rule_id: string;
  name: string;
  category: RiskIndicatorCategory;
  status: RiskIndicatorStatus;
  severity: null;
  summary: string;
  observed_metrics: Record<string, unknown>;
  evidence: EvidenceReference[];
  evidence_total_count: number;
  evidence_returned_count: number;
  evidence_truncated: boolean;
  caveats: string[];
}

export interface RiskRulesetMetadata {
  ruleset_version: string;
  evaluation_mode: "indicators_only";
}

export interface RiskQueryEcho {
  direction: TransferDirectionFilter;
  categories: TransferCategory[];
  from_block: string;
  to_block: string;
  order: SortOrder;
  exclude_zero_value: boolean;
}

export interface OverallRiskAssessment {
  status: OverallAssessmentStatus;
  triggered_indicator_count: number;
  not_triggered_indicator_count: number;
  insufficient_data_indicator_count: number;
  score: null;
  risk_level: null;
  disclaimer: string;
}

export interface WalletRiskAssessmentResponse {
  address: string;
  network: string;
  chain_id: number;
  query: RiskQueryEcho;
  ruleset: RiskRulesetMetadata;
  overall_assessment: OverallRiskAssessment;
  indicators: RiskIndicatorResult[];
  activity_summary: ActivityTotals;
  coverage: AnalysisCoverage;
  provider: string;
  timestamp: string;
}

export type InvestigationStatus = "in_progress" | "completed" | "failed";

export interface CreateInvestigationRequest {
  wallet_address: string;
  title?: string | null;
  notes?: string | null;
  direction?: TransferDirectionFilter;
  categories?: TransferCategory[] | null;
  from_block?: string | null;
  to_block?: string | null;
  order?: SortOrder;
  max_transfers?: number | null;
  exclude_zero_value?: boolean;
}

export interface AskInvestigationRequest {
  question: string;
}

export interface InvestigationFindingRecord {
  id: string;
  investigation_id: string;
  rule_id: string;
  finding_type: string;
  status: string;
  severity: null;
  summary: string;
  explanation: string;
  observed_metrics: Record<string, unknown>;
  evidence_references: Record<string, unknown>[];
  caveats: string[];
  created_at: string;
}

export interface AIUsageMetrics {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface InvestigationSummaryResponse {
  id: string;
  investigation_id: string;
  summary: string;
  observed_evidence: string[];
  ai_interpretation: string[];
  evidence_references: string[];
  limitations: string[];
  provider: string;
  model: string;
  usage: AIUsageMetrics;
  ai_requests_used: number;
  ai_requests_limit: number;
  created_at: string;
}

export interface InvestigationAnswerResponse {
  id: string;
  investigation_id: string;
  question: string;
  answer: string;
  observed_evidence: string[];
  ai_interpretation: string[];
  evidence_references: string[];
  limitations: string[];
  tool_calls_used: number;
  provider: string;
  model: string;
  usage: AIUsageMetrics;
  ai_requests_used: number;
  ai_requests_limit: number;
  created_at: string;
}

export interface InvestigationRecord {
  id: string;
  wallet_address: string;
  network: string;
  chain_id: number;
  status: InvestigationStatus;
  title: string | null;
  notes: string | null;
  finding_count: number;
  ai_requests_used: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface InvestigationDetailResponse {
  id: string;
  wallet_address: string;
  network: string;
  chain_id: number;
  status: InvestigationStatus;
  title: string | null;
  notes: string | null;
  wallet_overview: WalletOverviewResponse | null;
  activity_summary: WalletActivitySummaryResponse | null;
  risk_assessment: WalletRiskAssessmentResponse | null;
  coverage: AnalysisCoverage | null;
  findings: InvestigationFindingRecord[];
  latest_summary: InvestigationSummaryResponse | null;
  qa_count: number;
  ai_requests_used: number;
  ai_requests_limit: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface InvestigationListResponse {
  items: InvestigationRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface InvestigationFindingsResponse {
  investigation_id: string;
  wallet_address: string;
  findings: InvestigationFindingRecord[];
  total: number;
}
