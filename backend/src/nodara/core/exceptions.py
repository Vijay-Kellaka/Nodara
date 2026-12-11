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
    """Raised when required application configuration is invalid."""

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
            "Invalid EVM wallet address. Expected a 0x-prefixed, "
            "40-character hexadecimal address."
        ),
    ) -> None:
        super().__init__(
            message,
            code="INVALID_WALLET_ADDRESS",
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
