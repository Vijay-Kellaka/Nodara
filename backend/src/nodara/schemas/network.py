"""Request and response schemas for blockchain network status endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class NetworkStatusResponse(BaseModel):
    """Response payload for GET /api/v1/network/status."""

    status: Literal["connected"] = Field(
        default="connected",
        description="Connection status with the configured Base Mainnet RPC provider.",
    )
    network: str = Field(..., description="Configured blockchain network identifier.")
    chain_id: int = Field(..., description="Chain ID reported by the connected RPC node.")
    expected_chain_id: int = Field(
        ...,
        description="Expected EVM chain ID configured for the network.",
    )
    chain_id_valid: bool = Field(
        ...,
        description="Indicates whether the reported chain ID matches expected_chain_id.",
    )
    latest_block: int = Field(
        ...,
        ge=0,
        description="Latest block number retrieved from the RPC node.",
    )
    provider: str = Field(..., description="Active RPC provider implementation identifier.")
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the network check completed.",
    )
