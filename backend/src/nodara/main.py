"""FastAPI application factory and ASGI entry point for NODARA."""

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from nodara.api.v1.router import api_v1_router
from nodara.blockchain.base import RPCProvider
from nodara.blockchain.rpc import Web3RPCProvider
from nodara.core.config import Settings, get_settings
from nodara.core.exceptions import register_exception_handlers
from nodara.core.logging import configure_logging, get_logger, request_id_ctx

logger = get_logger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def resolve_request_id(raw_request_id: str | None) -> str:
    """Validate an incoming X-Request-ID or generate a safe UUIDv4 fallback."""
    if raw_request_id is None:
        return str(uuid4())
    candidate = raw_request_id.strip()
    if _REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return str(uuid4())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle events and RPC resources."""
    settings: Settings = app.state.settings
    rpc_provider: RPCProvider = app.state.rpc_provider
    logger.info(
        "NODARA backend starting",
        extra={
            "app_name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
            "network": settings.default_network,
            "chain_id": settings.default_chain_id,
            "rpc_host": settings.base_rpc_host,
            "rpc_provider": rpc_provider.provider_name,
        },
    )
    try:
        yield
    finally:
        await rpc_provider.close()
        logger.info("NODARA backend shutting down")


def create_app(
    settings: Settings | None = None,
    rpc_provider: RPCProvider | None = None,
) -> FastAPI:
    """Create and configure the NODARA FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.log_level,
        json_logs=resolved_settings.log_json,
    )

    resolved_provider = rpc_provider or Web3RPCProvider(
        rpc_url=resolved_settings.base_rpc_url,
        timeout_seconds=resolved_settings.rpc_timeout_seconds,
    )

    application = FastAPI(
        title=resolved_settings.app_name,
        description="See Beyond the Blockchain — AI-Powered Blockchain Intelligence API",
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        docs_url=None if resolved_settings.is_production else "/docs",
        redoc_url=None if resolved_settings.is_production else "/redoc",
        openapi_url=None if resolved_settings.is_production else "/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.rpc_provider = resolved_provider

    @application.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        correlation_id = resolve_request_id(request.headers.get("X-Request-ID"))
        token = request_id_ctx.set(correlation_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = correlation_id
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return application


app = create_app()
