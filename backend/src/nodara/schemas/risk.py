"""Response schemas for deterministic, indicators-only wallet risk assessments."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from nodara.schemas.intelligence import ActivityTotals, AnalysisCoverage
from nodara.schemas.transfers import (
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
)


class RiskIndicatorStatus(StrEnum):
    """Evaluation status of a single deterministic risk indicator."""

    TRIGGERED = "triggered"
    NOT_TRIGGERED = "not_triggered"
    INSUFFICIENT_DATA = "insufficient_data"


class RiskIndicatorCategory(StrEnum):
    """Analytical domain category for a deterministic risk indicator."""

    DATA_QUALITY = "data_quality"
    CONTRACT_ACTIVITY = "contract_activity"
    SELF_ACTIVITY = "self_activity"
    VELOCITY = "velocity"
    CONCENTRATION = "concentration"
    FLOW_PATTERN = "flow_pattern"


class OverallAssessmentStatus(StrEnum):
    """Overall evaluation completeness status for a risk assessment response."""

    EVALUATED = "evaluated"
    LIMITED_DATA = "limited_data"
    NO_TRANSFERS = "no_transfers"


class EvidenceReference(BaseModel):
    """Verifiable blockchain transfer reference supporting an indicator finding."""

    unique_id: str = Field(..., min_length=1, description="Canonical transfer unique identifier.")
    tx_hash: str = Field(..., description="0x-prefixed 32-byte transaction hash.")
    block_number: int = Field(..., ge=0, description="Block height containing the transfer.")
    timestamp: datetime | None = Field(
        default=None,
        description="UTC block timestamp when available from indexed metadata.",
    )
    from_address: str = Field(..., description="EIP-55 checksummed sender address.")
    to_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed recipient address (None for contract creation).",
    )
    direction: TransferDirection = Field(
        ...,
        description="Transfer direction relative to the target wallet.",
    )
    category: TransferCategory = Field(..., description="Asset transfer category.")
    asset_key: str | None = Field(
        default=None,
        description="Derived canonical fungible asset key when applicable.",
    )
    symbol: str | None = Field(default=None, description="Asset ticker symbol when available.")
    token_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed token contract address when applicable.",
    )
    value: str | None = Field(
        default=None,
        description="Exact non-scientific Decimal transfer value when available.",
    )
    evidence_role: str = Field(
        ...,
        min_length=1,
        description="Role this transfer plays in supporting the indicator.",
    )
    pair_index: int | None = Field(
        default=None,
        ge=1,
        description="Deterministic 1-based pair index for matched pass-through evidence.",
    )


class RiskIndicatorResult(BaseModel):
    """Deterministic result for a single approved risk indicator."""

    rule_id: str = Field(..., min_length=1, description="Canonical ruleset indicator identifier.")
    name: str = Field(..., min_length=1, description="Human-readable indicator name.")
    category: RiskIndicatorCategory = Field(..., description="Analytical indicator category.")
    status: RiskIndicatorStatus = Field(
        ...,
        description="Evaluation outcome: triggered, not_triggered, or insufficient_data.",
    )
    severity: Literal[None] = Field(
        default=None,
        description="Reserved for future calibrated rulesets; strictly null in indicators_only.",
    )
    summary: str = Field(..., min_length=1, description="Neutral, evidence-backed summary.")
    observed_metrics: dict[str, Any] = Field(
        default_factory=dict,
        description="Exact deterministic metrics computed for this indicator.",
    )
    evidence: list[EvidenceReference] = Field(
        default_factory=list,
        description="Bounded list of verifiable blockchain transfer references.",
    )
    evidence_total_count: int = Field(
        ...,
        ge=0,
        description="Total matching evidence transfer records before bounding.",
    )
    evidence_returned_count: int = Field(
        ...,
        ge=0,
        description="Number of evidence transfer records included in this payload.",
    )
    evidence_truncated: bool = Field(
        ...,
        description="True when evidence_returned_count is less than evidence_total_count.",
    )
    caveats: list[str] = Field(
        default_factory=list,
        description="Explicit analytical limitations and false-positive disclosures.",
    )


class RiskRulesetMetadata(BaseModel):
    """Version and mode metadata for reproducibility of risk assessments."""

    ruleset_version: str = Field(..., min_length=1, description="Canonical ruleset version.")
    evaluation_mode: Literal["indicators_only"] = Field(
        default="indicators_only",
        description="Assessment evaluation mode (strictly indicators_only in Milestone 4).",
    )


class RiskQueryEcho(BaseModel):
    """Echo of normalized query filters applied to the assessment."""

    direction: TransferDirectionFilter = Field(..., description="Applied direction filter.")
    categories: list[TransferCategory] = Field(
        ...,
        description="Applied asset transfer categories.",
    )
    from_block: str = Field(..., description="Normalized inclusive lower block bound.")
    to_block: str = Field(..., description="Normalized inclusive upper block bound.")
    order: SortOrder = Field(..., description="Applied traversal sort order.")
    exclude_zero_value: bool = Field(
        ...,
        description="Whether zero-value fungible/native transfers were excluded.",
    )


class OverallRiskAssessment(BaseModel):
    """Aggregate status summary across all evaluated indicators (no composite score)."""

    status: OverallAssessmentStatus = Field(
        ...,
        description="Overall evaluation status following limited_data > no_transfers > evaluated.",
    )
    triggered_indicator_count: int = Field(
        ...,
        ge=0,
        description="Number of indicators returning status='triggered'.",
    )
    not_triggered_indicator_count: int = Field(
        ...,
        ge=0,
        description="Number of indicators returning status='not_triggered'.",
    )
    insufficient_data_indicator_count: int = Field(
        ...,
        ge=0,
        description="Number of indicators returning status='insufficient_data'.",
    )
    score: Literal[None] = Field(
        default=None,
        description="Strictly null in indicators_only evaluation mode.",
    )
    risk_level: Literal[None] = Field(
        default=None,
        description="Strictly null in indicators_only evaluation mode.",
    )
    disclaimer: str = Field(
        ...,
        min_length=1,
        description="Analytical disclaimer stating indicators are not proof of malicious activity.",
    )


class WalletRiskAssessmentResponse(BaseModel):
    """Response payload for GET /api/v1/wallets/{address}/risk-assessment."""

    address: str = Field(..., description="EIP-55 checksum-formatted EVM wallet address.")
    network: str = Field(..., description="Configured blockchain network identifier.")
    chain_id: int = Field(..., description="Configured EVM chain ID for the network.")
    query: RiskQueryEcho = Field(..., description="Applied normalized query filters.")
    ruleset: RiskRulesetMetadata = Field(..., description="Ruleset version and mode metadata.")
    overall_assessment: OverallRiskAssessment = Field(
        ...,
        description="Aggregate indicator status counts and disclaimer.",
    )
    indicators: list[RiskIndicatorResult] = Field(
        default_factory=list,
        description="Ordered list of deterministic indicator results.",
    )
    activity_summary: ActivityTotals = Field(
        ...,
        description="Compact incoming, outgoing, self, and total transfer counts.",
    )
    coverage: AnalysisCoverage = Field(
        ...,
        description="Data completeness, pagination counts, block range, and limitations.",
    )
    provider: str = Field(..., description="Active indexed transfer provider identifier.")
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the risk assessment was generated.",
    )
