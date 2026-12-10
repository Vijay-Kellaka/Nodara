"""Shared API response and error envelope schemas."""

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Granular validation or domain error item."""

    field: str = Field(..., description="Field or parameter path associated with the error.")
    reason: str = Field(..., description="Human-readable explanation of the error.")


class ErrorResponse(BaseModel):
    """Standardized JSON error payload returned by all exception handlers."""

    status: str = Field(default="error", description="Response status indicator.")
    code: str = Field(..., description="Machine-readable error code.")
    message: str = Field(..., description="Safe human-readable error message.")
    request_id: str | None = Field(
        default=None,
        description="Correlation identifier for tracing logs.",
    )
    details: list[ErrorDetail] | None = Field(
        default=None,
        description="Optional list of field-level error details.",
    )
