"""Request, provider, and response schemas for indexed blockchain asset transfers."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from nodara.schemas.wallet import format_eth_decimal


class TransferCategory(StrEnum):
    """Supported Alchemy asset transfer categories on Base Mainnet."""

    EXTERNAL = "external"
    INTERNAL = "internal"
    ERC20 = "erc20"
    ERC721 = "erc721"
    ERC1155 = "erc1155"


DEFAULT_TRANSFER_CATEGORIES: tuple[TransferCategory, ...] = (
    TransferCategory.EXTERNAL,
    TransferCategory.INTERNAL,
    TransferCategory.ERC20,
    TransferCategory.ERC721,
    TransferCategory.ERC1155,
)


class TransferDirectionFilter(StrEnum):
    """Requested transfer direction filter relative to the target wallet."""

    INCOMING = "incoming"
    OUTGOING = "outgoing"
    BOTH = "both"


class TransferDirection(StrEnum):
    """Wallet-relative classification of an individual transfer record."""

    INCOMING = "incoming"
    OUTGOING = "outgoing"
    SELF = "self"


class SortOrder(StrEnum):
    """Block sort order for transfer queries."""

    ASC = "asc"
    DESC = "desc"


class AssetTransferQuery(BaseModel):
    """Validated upstream query parameters for an IndexedTransferProvider request."""

    model_config = ConfigDict(frozen=True)

    from_address: str | None = Field(default=None)
    to_address: str | None = Field(default=None)
    categories: tuple[TransferCategory, ...] = Field(default=DEFAULT_TRANSFER_CATEGORIES)
    order: SortOrder = Field(default=SortOrder.DESC)
    from_block: str | int = Field(default="0x0")
    to_block: str | int = Field(default="latest")
    exclude_zero_value: bool = Field(default=True)
    with_metadata: bool = Field(default=True)
    max_count: int = Field(default=100, ge=1, le=100)
    page_key: str | None = Field(default=None)


class RawAssetTransferPage(BaseModel):
    """Raw upstream transfer page returned by an IndexedTransferProvider."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    transfers: list[dict[str, Any]] = Field(default_factory=list)
    page_key: str | None = Field(default=None)


class Erc1155TokenTransfer(BaseModel):
    """Normalized ERC-1155 token ID and quantity entry."""

    token_id: str = Field(..., description="Base-10 ERC-1155 token identifier.")
    value: str = Field(..., description="Base-10 transferred quantity for this token ID.")


class TransferMetadata(BaseModel):
    """Optional block metadata attached to a normalized asset transfer."""

    block_timestamp: datetime | None = Field(
        default=None,
        description="UTC timestamp of the block containing the transfer, if provided.",
    )


class NormalizedTransfer(BaseModel):
    """Validated, precision-preserving normalized asset transfer record."""

    unique_id: str = Field(
        ...,
        min_length=1,
        description="Deterministic unique identifier for transfer deduplication.",
    )
    hash: str = Field(
        ...,
        description="0x-prefixed 32-byte transaction hash.",
    )
    block_number: int = Field(
        ...,
        ge=0,
        description="Block height in which the transfer was included.",
    )
    timestamp: datetime | None = Field(
        default=None,
        description="UTC block timestamp when available from indexed metadata.",
    )
    from_address: str = Field(
        ...,
        description="EIP-55 checksummed sender address.",
    )
    to_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed recipient address (None for contract creation).",
    )
    direction: TransferDirection = Field(
        ...,
        description=(
            "Transfer direction relative to the requested wallet (incoming, outgoing, self)."
        ),
    )
    category: TransferCategory = Field(
        ...,
        description="Asset transfer category (external, internal, erc20, erc721, erc1155).",
    )
    value: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        description="Exact decimal token or native value without floating-point rounding.",
    )
    raw_value: str | None = Field(
        default=None,
        description="Raw base-unit integer quantity as a base-10 string when available.",
    )
    asset: str | None = Field(
        default=None,
        max_length=64,
        description="Asset or token ticker symbol if available.",
    )
    token_address: str | None = Field(
        default=None,
        description="EIP-55 checksummed token contract address for token/NFT transfers.",
    )
    token_decimals: int | None = Field(
        default=None,
        ge=0,
        le=78,
        description="Token decimal places when reported by the indexed provider.",
    )
    token_id: str | None = Field(
        default=None,
        description="Base-10 NFT token ID for ERC-721 or single-item ERC-1155 transfers.",
    )
    erc1155_metadata: list[Erc1155TokenTransfer] | None = Field(
        default=None,
        description="Batch token ID and value entries for ERC-1155 transfers.",
    )
    metadata: TransferMetadata = Field(
        default_factory=TransferMetadata,
        description="Supplementary indexed block metadata.",
    )

    @field_validator("value")
    @classmethod
    def validate_finite_non_negative_value(cls, val: Decimal | None) -> Decimal | None:
        """Ensure Decimal values are finite and non-negative."""
        if val is None:
            return None
        if not val.is_finite() or val < 0:
            raise ValueError("value must be a finite non-negative Decimal")
        return val

    @field_serializer("value")
    def serialize_value(self, value: Decimal | None) -> str | None:
        """Serialize Decimal transfer values without scientific notation."""
        if value is None:
            return None
        return format_eth_decimal(value)


class WalletTransfersResponse(BaseModel):
    """Paginated response payload for wallet transfer history endpoints."""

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
        default="0x0",
        description="Normalized inclusive lower block bound applied to the query.",
    )
    to_block: str = Field(
        default="latest",
        description="Normalized inclusive upper block bound applied to the query.",
    )
    order: SortOrder = Field(
        ...,
        description="Applied block sort order (asc or desc).",
    )
    exclude_zero_value: bool = Field(
        ...,
        description="Whether zero-value fungible/native transfers were excluded.",
    )
    limit: int = Field(
        ...,
        ge=1,
        le=100,
        description="Requested page size limit (1 to 100).",
    )
    count: int = Field(
        ...,
        ge=0,
        description="Number of normalized transfers returned in this page.",
    )
    has_more: bool = Field(
        ...,
        description="Indicates whether additional matching transfers exist.",
    )
    next_cursor: str | None = Field(
        default=None,
        description="Stateless HMAC-SHA256 signed pagination cursor for the next page.",
    )
    transfers: list[NormalizedTransfer] = Field(
        default_factory=list,
        description="Normalized asset transfers for the requested page.",
    )
    provider: str = Field(
        ...,
        description="Active indexed transfer provider identifier.",
    )
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the transfer response was generated.",
    )
