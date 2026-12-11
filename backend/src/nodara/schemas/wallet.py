"""Request and response schemas for wallet overview endpoints."""

from datetime import datetime
from decimal import MAX_PREC, Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, Field, field_serializer


def format_eth_decimal(amount_eth: Decimal) -> str:
    """Render an ETH Decimal without scientific notation or precision loss."""
    if not amount_eth.is_finite():
        raise ValueError("amount_eth must be a finite Decimal")
    if amount_eth == 0:
        return "0"
    with localcontext() as ctx:
        ctx.prec = MAX_PREC
        raw = format(amount_eth, "f")
    if "." in raw:
        raw = raw.rstrip("0").rstrip(".")
    return raw if raw and raw != "-0" else "0"


class WalletOverviewResponse(BaseModel):
    """Response payload for GET /api/v1/wallets/{address}/overview."""

    address: str = Field(
        ...,
        description="EIP-55 checksum-formatted EVM wallet address.",
    )
    network: str = Field(..., description="Configured blockchain network identifier.")
    chain_id: int = Field(..., description="Verified EVM chain ID for the network.")
    native_symbol: Literal["ETH"] = Field(
        default="ETH",
        description="Native gas asset symbol for Base Mainnet.",
    )
    native_balance_eth: Decimal = Field(
        ...,
        ge=Decimal("0"),
        description="Native ETH balance converted from wei with exact decimal precision.",
    )
    native_balance_wei: str = Field(
        ...,
        description="Raw native balance in wei represented safely as a base-10 string.",
    )
    latest_block: int = Field(
        ...,
        ge=0,
        description="Latest observed block number on the connected RPC endpoint.",
    )
    provider: str = Field(..., description="Active RPC provider implementation identifier.")
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the wallet overview was retrieved.",
    )

    @field_serializer("native_balance_eth")
    def serialize_native_balance_eth(self, value: Decimal) -> str:
        """Serialize ETH balance as an exact non-scientific decimal string."""
        return format_eth_decimal(value)
