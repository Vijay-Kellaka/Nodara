"""Domain exceptions and centralized FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from nodara.core.logging import get_logger, request_id_ctx
from nodara.schemas.common import ErrorDetail, ErrorResponse

logger = get_logger(__name__)


class NodaraError(Exception):
    """Base application exception for predictable, structured error responses."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INTERNAL_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class ConfigurationError(NodaraError):
    """Raised when required application configuration is missing or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="CONFIGURATION_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


class BadRequestError(NodaraError):
    """Raised when client input fails domain validation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "BAD_REQUEST",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details,
        )


class InvalidWalletAddressError(BadRequestError):
    """Raised when a wallet address is not a valid 20-byte 0x-prefixed hex address."""

    def __init__(
        self,
        message: str = (
            "Invalid EVM wallet address. Expected a 0x-prefixed, 40-character hexadecimal address."
        ),
    ) -> None:
        super().__init__(
            message,
            code="INVALID_WALLET_ADDRESS",
        )


class InvalidTransferFilterError(BadRequestError):
    """Raised when transfer query filter parameters are invalid."""

    def __init__(
        self,
        message: str = "Invalid transfer query filter parameter.",
        *,
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message,
            code="INVALID_TRANSFER_FILTER",
            details=details,
        )


class InvalidCursorError(BadRequestError):
    """Raised when a pagination cursor is malformed, expired, oversized, or tampered."""

    def __init__(
        self,
        message: str = "Invalid or malformed pagination cursor.",
        *,
        code: str = "INVALID_CURSOR",
    ) -> None:
        super().__init__(
            message,
            code=code,
        )


class CursorQueryMismatchError(InvalidCursorError):
    """Raised when a pagination cursor does not match the requested wallet or query filters."""

    def __init__(
        self,
        message: str = (
            "Pagination cursor does not match the requested wallet address or query filters."
        ),
    ) -> None:
        super().__init__(
            message,
            code="CURSOR_QUERY_MISMATCH",
        )


class NotFoundError(NodaraError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str, *, code: str = "NOT_FOUND") -> None:
        super().__init__(
            message,
            code=code,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class BlockchainConnectionError(NodaraError):
    """Raised when the configured blockchain RPC provider is unreachable or fails."""

    def __init__(
        self,
        message: str = "Unable to communicate with the Base Mainnet RPC provider.",
        *,
        code: str = "BLOCKCHAIN_UNAVAILABLE",
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class IndexedTransferProviderError(NodaraError):
    """Raised when the configured indexed transfer provider fails or returns invalid data."""

    def __init__(
        self,
        message: str = "Unable to retrieve indexed transfer history from the upstream provider.",
        *,
        code: str = "INDEXED_PROVIDER_UNAVAILABLE",
        status_code: int = status.HTTP_503_SERVICE_UNAVAILABLE,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
        )


class UpstreamRateLimitError(IndexedTransferProviderError):
    """Raised when the upstream indexed transfer provider rate-limits requests."""

    def __init__(
        self,
        message: str = "Upstream indexed transfer provider rate limit exceeded.",
    ) -> None:
        super().__init__(
            message,
            code="UPSTREAM_RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


class TransferOrderingResolutionError(IndexedTransferProviderError):
    """Raised when global ordering across transfer streams cannot be established safely."""

    def __init__(
        self,
        message: str = (
            "Unable to establish globally ordered wallet transfers within upstream fetch bounds."
        ),
    ) -> None:
        super().__init__(
            message,
            code="TRANSFER_ORDERING_UNRESOLVED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ChainMismatchError(NodaraError):
    """Raised when the connected RPC endpoint reports an unexpected chain ID."""

    def __init__(
        self,
        message: str = "Connected RPC endpoint reported an unexpected chain ID.",
        *,
        code: str = "CHAIN_ID_MISMATCH",
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


class AIProviderUnavailableError(NodaraError):
    """Raised when the configured AI provider is unconfigured, unreachable, or fails."""

    def __init__(
        self,
        message: str = "AI investigation provider is currently unavailable.",
        *,
        code: str = "AI_PROVIDER_UNAVAILABLE",
        status_code: int = status.HTTP_503_SERVICE_UNAVAILABLE,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
        )


class AIRateLimitError(AIProviderUnavailableError):
    """Raised when the upstream AI provider rate-limits requests."""

    def __init__(
        self,
        message: str = "AI provider rate limit exceeded. Please retry later.",
    ) -> None:
        super().__init__(
            message,
            code="AI_RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


class AIRequestLimitExceededError(NodaraError):
    """Raised when an investigation exceeds its configured AI request budget."""

    def __init__(
        self,
        message: str = "AI request limit reached for this investigation.",
    ) -> None:
        super().__init__(
            message,
            code="AI_REQUEST_LIMIT_EXCEEDED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


class AIToolLimitExceededError(BadRequestError):
    """Raised when an AI request exceeds its allowed read-only tool call limit."""

    def __init__(
        self,
        message: str = "Read-only AI tool call limit exceeded for this request.",
    ) -> None:
        super().__init__(
            message,
            code="AI_TOOL_LIMIT_EXCEEDED",
        )


def _build_error_payload(
    *,
    code: str,
    message: str,
    details: list[ErrorDetail] | None = None,
) -> dict[str, Any]:
    response = ErrorResponse(
        code=code,
        message=message,
        request_id=request_id_ctx.get(),
        details=details,
    )
    return response.model_dump(exclude_none=True)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized exception handlers to the FastAPI application."""

    @app.exception_handler(NodaraError)
    async def handle_nodara_error(request: Request, exc: NodaraError) -> JSONResponse:
        logger.warning(
            "Domain error handled",
            extra={
                "error_code": exc.code,
                "status_code": exc.status_code,
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                field=".".join(str(loc) for loc in err.get("loc", [])),
                reason=err.get("msg", "Invalid value"),
            )
            for err in exc.errors()
        ]
        logger.info(
            "Request validation failed",
            extra={"path": request.url.path, "error_count": len(details)},
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_build_error_payload(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details=details,
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error occurred."
        logger.info(
            "HTTP exception handled",
            extra={"status_code": exc.status_code, "path": request.url.path},
        )
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content=_build_error_payload(
                code=f"HTTP_{exc.status_code}",
                message=message,
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"path": request.url.path},
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_build_error_payload(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
            ),
        )
