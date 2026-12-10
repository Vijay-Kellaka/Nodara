"""Request and response schemas for health endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class NetworkInfo(BaseModel):
    """Target blockchain network metadata exposed by the health endpoint."""

    name: str = Field(..., description="Configured blockchain network identifier.")
    chain_id: int = Field(..., description="Configured EVM chain ID.")


class HealthResponse(BaseModel):
    """Response payload for GET /api/v1/health."""

    status: Literal["ok"] = Field(
        default="ok",
        description="Operational health status of the API service.",
    )
    service: str = Field(..., description="Service display name.")
    version: str = Field(..., description="Running backend version.")
    environment: str = Field(..., description="Active deployment environment.")
    network: NetworkInfo = Field(..., description="Target blockchain metadata.")
    timestamp: datetime = Field(
        ...,
        description="UTC timestamp when the health check was evaluated.",
    )
