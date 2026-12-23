"""Request and response schemas for persistent wallet investigations and grounded AI."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from nodara.schemas.transfers import SortOrder, TransferCategory, TransferDirectionFilter


class InvestigationStatus(StrEnum):
    """Lifecycle status of a persisted wallet investigation."""

    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class CreateInvestigationRequest(BaseModel):
    """Request payload for POST /api/v1/investigations."""

    wallet_address: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Base Mainnet EVM wallet address to investigate.",
    )
    title: str | None = Field(
        default=None,
        max_length=160,
        description="Optional human-readable label for the investigation.",
    )
    notes: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional analyst notes stored with the investigation.",
    )
    direction: TransferDirectionFilter = Field(
        default=TransferDirectionFilter.BOTH,
        description="Transfer direction filter applied when gathering evidence snapshots.",
    )
    categories: list[TransferCategory] | None = Field(
        default=None,
        description="Optional subset of transfer categories (defaults to all 5).",
    )
    from_block: str | None = Field(
        default=None,
        description="Optional inclusive lower block bound.",
    )
    to_block: str | None = Field(
        default=None,
        description="Optional inclusive upper block bound.",
    )
    order: SortOrder = Field(
        default=SortOrder.DESC,
        description="Traversal order for bounded transfer analysis.",
    )
    max_transfers: int | None = Field(
        default=None,
        ge=1,
        description="Optional bounded transfer analysis cap.",
    )
    exclude_zero_value: bool = Field(
        default=True,
        description="Whether to exclude zero-value fungible/native transfers.",
    )


class AskInvestigationRequest(BaseModel):
    """Request payload for POST /api/v1/investigations/{investigation_id}/ask."""

    question: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="Natural-language question grounded in this investigation's evidence.",
    )


class InvestigationFindingRecord(BaseModel):
    """Persisted finding derived from deterministic Milestone 4 risk indicators."""

    id: str
    investigation_id: str
    rule_id: str
    finding_type: str
    status: str
    severity: Literal[None] = None
    summary: str
    explanation: str
    observed_metrics: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[dict[str, Any]] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    created_at: datetime


class AIUsageMetrics(BaseModel):
    """Token accounting returned by the configured AI provider."""

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class InvestigationSummaryResponse(BaseModel):
    """Persisted evidence-grounded AI summary for a wallet investigation."""

    id: str
    investigation_id: str
    summary: str
    observed_evidence: list[str] = Field(default_factory=list)
    ai_interpretation: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    provider: str
    model: str
    usage: AIUsageMetrics
    ai_requests_used: int = Field(..., ge=1)
    ai_requests_limit: int = Field(..., ge=1)
    created_at: datetime


class InvestigationAnswerResponse(BaseModel):
    """Persisted evidence-grounded answer to a question within an investigation."""

    id: str
    investigation_id: str
    question: str
    answer: str
    observed_evidence: list[str] = Field(default_factory=list)
    ai_interpretation: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    tool_calls_used: int = Field(default=0, ge=0)
    provider: str
    model: str
    usage: AIUsageMetrics
    ai_requests_used: int = Field(..., ge=1)
    ai_requests_limit: int = Field(..., ge=1)
    created_at: datetime


class InvestigationRecord(BaseModel):
    """Compact investigation metadata returned in list endpoints."""

    id: str
    wallet_address: str
    network: str
    chain_id: int
    status: InvestigationStatus
    title: str | None = None
    notes: str | None = None
    finding_count: int = Field(default=0, ge=0)
    ai_requests_used: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class InvestigationDetailResponse(BaseModel):
    """Full investigation detail payload including persisted snapshots and findings."""

    id: str
    wallet_address: str
    network: str
    chain_id: int
    status: InvestigationStatus
    title: str | None = None
    notes: str | None = None
    wallet_overview: dict[str, Any] | None = None
    activity_summary: dict[str, Any] | None = None
    risk_assessment: dict[str, Any] | None = None
    coverage: dict[str, Any] | None = None
    findings: list[InvestigationFindingRecord] = Field(default_factory=list)
    latest_summary: InvestigationSummaryResponse | None = None
    qa_count: int = Field(default=0, ge=0)
    ai_requests_used: int = Field(default=0, ge=0)
    ai_requests_limit: int = Field(..., ge=1)
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class InvestigationListResponse(BaseModel):
    """Paginated investigation history list."""

    items: list[InvestigationRecord] = Field(default_factory=list)
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1, le=100)
    offset: int = Field(..., ge=0)


class InvestigationFindingsResponse(BaseModel):
    """Persisted findings list for an individual investigation."""

    investigation_id: str
    wallet_address: str
    findings: list[InvestigationFindingRecord] = Field(default_factory=list)
    total: int = Field(..., ge=0)
