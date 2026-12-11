"""Reusable FastAPI dependency injection providers."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

from nodara.blockchain.base import RPCProvider
from nodara.blockchain.rpc import Web3RPCProvider
from nodara.blockchain.service import NetworkStatusService
from nodara.blockchain.wallet import WalletService
from nodara.core.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_rpc_provider(
    request: Request,
    settings: SettingsDep,
) -> AsyncIterator[RPCProvider]:
    """Yield the app-scoped RPCProvider or manage a fallback per-request provider cleanly."""
    provider = getattr(request.app.state, "rpc_provider", None)
    if isinstance(provider, RPCProvider):
        yield provider
        return

    fallback_provider = Web3RPCProvider(
        rpc_url=settings.base_rpc_url,
        timeout_seconds=settings.rpc_timeout_seconds,
    )
    try:
        yield fallback_provider
    finally:
        await fallback_provider.close()


RPCProviderDep = Annotated[RPCProvider, Depends(get_rpc_provider)]


def get_network_status_service(
    settings: SettingsDep,
    provider: RPCProviderDep,
) -> NetworkStatusService:
    """Provide the network status service wired with settings and RPC provider."""
    return NetworkStatusService(provider=provider, settings=settings)


NetworkStatusServiceDep = Annotated[
    NetworkStatusService,
    Depends(get_network_status_service),
]


def get_wallet_service(
    settings: SettingsDep,
    provider: RPCProviderDep,
) -> WalletService:
    """Provide the wallet overview service wired with settings and RPC provider."""
    return WalletService(provider=provider, settings=settings)


WalletServiceDep = Annotated[
    WalletService,
    Depends(get_wallet_service),
]
