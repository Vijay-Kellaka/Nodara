"""Response and analytical breakdown schemas for deterministic wallet activity intelligence."""

from datetime import datetime
from decimal import MAX_PREC, Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, Field, field_serializer, field_validator

from nodara.schemas.transfers import SortOrder, TransferCategory, TransferDirectionFilter


def format_exact_decimal(amount: Decimal) -> str:
    """Render any finite signed or unsigned Decimal without scientific notation."""
    if not amount.is_finite():
        raise ValueError("amount must be a finite Decimal")
    if amount == 0:
        return "0"
    with localcontext() as ctx:
        ctx.prec = MAX_PREC
        raw = format(amount, "f")
    if "." in raw:
        raw = raw.rstrip("0").rstrip(".")
    return raw if raw and raw != "-0" else "0"


class ActivityTotals(BaseModel):
    """Wallet-relative transfer direction counts across the analyzed dataset."""

    total_transfers: int = Field(
        ...,
        ge=0,
        description="Total number of deduplicated transfers analyzed.",
    )
    incoming_count: int = Field(
        ...,
        ge=0,
        description="Number of incoming transfers received by the target wallet.",
    )
    outgoing_count: int = Field(
        ...,
        ge=0,
        description="Number of outgoing transfers sent by the target wallet.",
    )
    self_count: int = Field(
        ...,
        ge=0,
        description="Number of self-transfers where sender and recipient are the target wallet.",
    )


class CategoryActivitySummary(BaseModel):
    """Transfer activity counts grouped by transfer category."""

    category: TransferCategory = Field(
        ...,
        description="Asset transfer category (external, internal, erc20, erc721, erc1155).",
    )
    total_count: int = Field(..., ge=0, description="Total transfers in this category.")
    incoming_count: int = Field(..., ge=0, description="Incoming transfers in this category.")
    outgoing_count: int = Field(..., ge=0, description="Outgoing transfers in this category.")
    self_count: int = Field(..., ge=0, description="Self-transfers in this category.")


class AssetVolumeSummary(BaseModel):
    """Per-asset fungible or native flow metrics preserving exact Decimal precision."""

    asset_key: str = Field(
        ...,
        min_length=1,
        description="Canonical asset identity key preventing cross-token aggregation.",
    )
    asset_identity_status: Literal["verified", "missing_contract_address"] = Field(
        default="verified",
        description=(
            "Indicates whether the asset identity is canonical ('verified') or isolated "
            "due to a missing ERC-20 contract address ('missing_contract_address')."
        ),
    )
    category: Literal[
        TransferCategory.EXTERNAL,
        TransferCategory.INTERNAL,
        TransferCategory.ERC20,
    ] = Field(
        ...,
        description="Fungible or native transfer category.",
    )
    symbol: str | None = Field(
        default=None,
        description="Asset ticker symbol when available.",
    )
    token_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed ERC-20 contract address when applicable.",
    )
    token_decimals: int | None = Field(
        default=None,
        ge=0,
        le=78,
        description="Token decimals reported for this asset when available.",
    )
    incoming_count: int = Field(..., ge=0, description="Incoming transfers for this asset.")
    outgoing_count: int = Field(..., ge=0, description="Outgoing transfers for this asset.")
    self_count: int = Field(..., ge=0, description="Self-transfers for this asset.")
    valued_transfer_count: int = Field(
        ...,
        ge=0,
        description="Transfers for this asset with a verified identity and valid numeric value.",
    )
    unvalued_transfer_count: int = Field(
        ...,
        ge=0,
        description=(
            "Transfers for this asset lacking a reliable numeric value or contract identity."
        ),
    )
    incoming_volume: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        description="Exact sum of valued incoming transfers for this single verified asset.",
    )
    outgoing_volume: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        description="Exact sum of valued outgoing transfers for this single verified asset.",
    )
    self_volume: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        description="Exact sum of valued self-transfers for this single verified asset.",
    )
    net_flow: Decimal = Field(
        default=Decimal("0"),
        description="Exact signed net flow (incoming_volume - outgoing_volume) for this asset.",
    )

    @field_validator("incoming_volume", "outgoing_volume", "self_volume", "net_flow")
    @classmethod
    def validate_finite_decimal(cls, value: Decimal) -> Decimal:
        """Ensure volume fields are finite Decimal values."""
        if not value.is_finite():
            raise ValueError("Asset volume must be a finite Decimal")
        return value

    @field_serializer("incoming_volume", "outgoing_volume", "self_volume", "net_flow")
    def serialize_decimal_fields(self, value: Decimal) -> str:
        """Serialize exact Decimal volumes without scientific notation."""
        return format_exact_decimal(value)


class NftActivitySummary(BaseModel):
    """Per-collection NFT transfer counts separated from fungible monetary totals."""

    category: Literal[
        TransferCategory.ERC721,
        TransferCategory.ERC1155,
    ] = Field(
        ...,
        description="NFT transfer category (erc721 or erc1155).",
    )
    collection_name: str | None = Field(
        default=None,
        description="NFT collection name or symbol when available.",
    )
    token_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed NFT contract address when available.",
    )
    incoming_count: int = Field(..., ge=0, description="Incoming NFT transfer events.")
    outgoing_count: int = Field(..., ge=0, description="Outgoing NFT transfer events.")
    self_count: int = Field(..., ge=0, description="Self NFT transfer events.")
    total_count: int = Field(..., ge=0, description="Total NFT transfer events.")


class DailyActivityBucket(BaseModel):
    """UTC calendar-day activity breakdown for transfers with valid timestamps."""

    date: str = Field(
        ...,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="UTC calendar date in YYYY-MM-DD format.",
    )
    total_count: int = Field(..., ge=0, description="Total timestamped transfers on this date.")
    incoming_count: int = Field(
        ..., ge=0, description="Incoming timestamped transfers on this date."
    )
    outgoing_count: int = Field(
        ..., ge=0, description="Outgoing timestamped transfers on this date."
    )
    self_count: int = Field(..., ge=0, description="Self timestamped transfers on this date.")


class TimelineSummary(BaseModel):
    """Observed temporal bounds and daily activity breakdown derived from available timestamps."""

    first_activity_at: datetime | None = Field(
        default=None,
        description="Earliest observed UTC transfer timestamp, if available.",
    )
    last_activity_at: datetime | None = Field(
        default=None,
        description="Latest observed UTC transfer timestamp, if available.",
    )
    distinct_active_days: int | None = Field(
        default=None,
        ge=0,
        description=(
            "Count of distinct UTC active days when timestamps are available "
            "(0 when no transfers exist; None when analyzed transfers lack timestamps)."
        ),
    )
    timestamped_transfers: int = Field(
        ...,
        ge=0,
        description="Number of analyzed transfers containing a valid block timestamp.",
    )
    missing_timestamp_transfers: int = Field(
        ...,
        ge=0,
        description="Number of analyzed transfers missing a block timestamp.",
    )
    daily_activity: list[DailyActivityBucket] = Field(
        default_factory=list,
        description="Chronologically ordered UTC daily activity counts.",
    )


class AnalysisCoverage(BaseModel):
    """Explicit data coverage, pagination bounds, and completeness disclosure."""

    transfers_analyzed: int = Field(
        ...,
        ge=0,
        description="Number of deduplicated transfers included in this summary.",
    )
    pages_fetched: int = Field(
        ...,
        ge=0,
        description="Number of paginated transfer pages fetched during analysis.",
    )
    max_transfers_limit: int = Field(
        ...,
        ge=1,
        description="Maximum transfer analysis cap enforced for this request.",
    )
    has_more_matching_transfers: bool = Field(
        ...,
        description="Whether additional matching transfers remain beyond the analyzed dataset.",
    )
    is_complete: bool = Field(
        ...,
        description="True only when all matching transfers in the requested range were analyzed.",
    )
    is_truncated: bool = Field(
        ...,
        description="True when analysis stopped early due to reaching max_transfers_limit.",
    )
    truncation_reason: Literal["max_transfers_reached"] | None = Field(
        default=None,
        description="Machine-readable reason when is_truncated is True.",
    )
    unidentified_asset_transfers: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of ERC-20 transfers lacking a token contract address whose monetary "
            "volumes were isolated and excluded from aggregation."
        ),
    )
    from_block: str = Field(
        ...,
        description="Normalized inclusive lower block bound applied to the analysis.",
    )
    to_block: str = Field(
        ...,
        description="Normalized inclusive upper block bound applied to the analysis.",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="Explicit analytical limitations such as truncation or missing timestamps.",
    )


class WalletActivitySummaryResponse(BaseModel):
    """Response payload for GET /api/v1/wallets/{address}/activity-summary."""

    address: str = Field(
        ...,
        description="EIP-55 checksum-formatted EVM wallet address.",
    )
    network: str = Field(..., description="Configured blockchain network identifier.")
    chain_id: int = Field(..., description="Configured EVM chain ID for the network.")
    direction: TransferDirectionFilter = Field(
        ...,
        description="Applied wallet-relative direction filter.",
    )
    categories: list[TransferCategory] = Field(
        ...,
        description="Applied asset transfer categories.",
    )
    from_block: str = Field(
        ...,
        description="Normalized inclusive lower block bound applied to the analysis.",
    )
    to_block: str = Field(
        ...,
        description="Normalized inclusive upper block bound applied to the analysis.",
    )
    order: SortOrder = Field(
        ...,
        description="Traversal order used when retrieving transfers for bounded analysis.",
    )
    exclude_zero_value: bool = Field(
        ...,
        description="Whether zero-value fungible/native transfers were excluded.",
    )
    summary: ActivityTotals = Field(
        ...,
        description="High-level incoming, outgoing, self, and total transfer counts.",
    )
    category_breakdown: list[CategoryActivitySummary] = Field(
        default_factory=list,
        description="Transfer counts grouped by asset transfer category.",
    )
    asset_flows: list[AssetVolumeSummary] = Field(
        default_factory=list,
        description="Per-asset fungible and native transfer volume breakdowns.",
    )
    nft_activity: list[NftActivitySummary] = Field(
        default_factory=list,
        description="Per-collection ERC-721 and ERC-1155 transfer activity counts.",
    )
    timeline: TimelineSummary = Field(
        ...,
        description="Observed first/last activity timestamps, active days, and daily buckets.",
    )
    coverage: AnalysisCoverage = Field(
        ...,
        description="Data completeness, pagination counts, block range, and limitations.",
    )
    provider: str = Field(
        ...,
        description="Active indexed transfer provider identifier.",
    )
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the activity summary was generated.",
    )
