"""FastAPI application factory and ASGI entry point for NODARA."""

import asyncio
import inspect
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from nodara.ai.base import AIProvider
from nodara.ai.gemini import GeminiAIProvider
from nodara.api.v1.router import api_v1_router
from nodara.blockchain.alchemy import AlchemyTransferProvider
from nodara.blockchain.base import IndexedTransferProvider, RPCProvider
from nodara.blockchain.rpc import Web3RPCProvider
from nodara.core.config import Settings, get_settings
from nodara.core.exceptions import register_exception_handlers
from nodara.core.logging import configure_logging, get_logger, request_id_ctx
from nodara.db.repository import InvestigationRepository
from nodara.db.sqlite import SQLiteInvestigationRepository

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


def _close_provider_sync_best_effort(
    provider: RPCProvider | IndexedTransferProvider,
    *,
    label: str,
) -> None:
    """Best-effort cleanup if app factory fails after creating an owned provider."""
    try:
        close_coro = provider.close()
        if inspect.isawaitable(close_coro):
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(close_coro)
            except RuntimeError:
                asyncio.run(close_coro)
    except Exception:
        logger.warning(f"Best-effort cleanup of {label} provider failed during startup error")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and independent shutdown of RPC and indexed providers."""
    settings: Settings = app.state.settings
    rpc_provider: RPCProvider = app.state.rpc_provider
    indexed_provider: IndexedTransferProvider = app.state.indexed_provider
    ai_provider: AIProvider = app.state.ai_provider
    investigation_repo: InvestigationRepository = app.state.investigation_repo
    investigation_repo.initialize()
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
            "indexed_host": settings.alchemy_host,
            "indexed_provider": indexed_provider.provider_name,
            "indexed_provider_configured": settings.has_alchemy_api_key,
            "ai_host": settings.gemini_host,
            "ai_provider": ai_provider.provider_name,
            "ai_provider_configured": settings.has_gemini_api_key,
        },
    )
    try:
        yield
    finally:
        try:
            await ai_provider.close()
        except Exception:
            logger.exception("Error while closing AI provider during shutdown")
        try:
            investigation_repo.close()
        except Exception:
            logger.exception("Error while closing investigation repository during shutdown")
        try:
            await rpc_provider.close()
        except Exception:
            logger.exception("Error while closing RPC provider during shutdown")
        try:
            await indexed_provider.close()
        except Exception:
            logger.exception("Error while closing indexed transfer provider during shutdown")
        logger.info("NODARA backend shutting down")


def create_app(
    settings: Settings | None = None,
    rpc_provider: RPCProvider | None = None,
    indexed_provider: IndexedTransferProvider | None = None,
    ai_provider: AIProvider | None = None,
    investigation_repo: InvestigationRepository | None = None,
) -> FastAPI:
    """Create and configure the NODARA FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.log_level,
        json_logs=resolved_settings.log_json,
    )

    owns_rpc_provider = rpc_provider is None
    owns_indexed_provider = indexed_provider is None
    resolved_provider = rpc_provider or Web3RPCProvider(
        rpc_url=resolved_settings.base_rpc_url,
        timeout_seconds=resolved_settings.rpc_timeout_seconds,
    )

    try:
        resolved_indexed_provider = indexed_provider or AlchemyTransferProvider(
            api_key=resolved_settings.alchemy_api_key,
            base_url=resolved_settings.alchemy_base_url,
            timeout_seconds=resolved_settings.alchemy_timeout_seconds,
        )
    except Exception:
        if owns_rpc_provider:
            _close_provider_sync_best_effort(resolved_provider, label="RPC")
        raise

    try:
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
        resolved_ai_provider = ai_provider or GeminiAIProvider(
            api_key=resolved_settings.gemini_api_key,
            base_url=resolved_settings.gemini_base_url,
            model=resolved_settings.gemini_model,
            timeout_seconds=resolved_settings.gemini_timeout_seconds,
        )
        resolved_repo = investigation_repo or SQLiteInvestigationRepository(
            resolved_settings.database_path
        )
        application.state.settings = resolved_settings
        application.state.rpc_provider = resolved_provider
        application.state.indexed_provider = resolved_indexed_provider
        application.state.ai_provider = resolved_ai_provider
        application.state.investigation_repo = resolved_repo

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
    except Exception:
        if owns_indexed_provider:
            _close_provider_sync_best_effort(resolved_indexed_provider, label="indexed transfer")
        if owns_rpc_provider:
            _close_provider_sync_best_effort(resolved_provider, label="RPC")
        raise

    return application


app = create_app()
