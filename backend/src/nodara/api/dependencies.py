"""Reusable FastAPI dependency injection providers."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

from nodara.blockchain.alchemy import AlchemyTransferProvider
from nodara.blockchain.base import IndexedTransferProvider, RPCProvider
from nodara.blockchain.rpc import Web3RPCProvider
from nodara.blockchain.service import NetworkStatusService
from nodara.blockchain.transfers import WalletTransferService
from nodara.blockchain.wallet import WalletService
from nodara.core.config import Settings, get_settings
from nodara.intelligence.risk_service import WalletRiskService
from nodara.intelligence.service import WalletActivityService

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


async def get_indexed_transfer_provider(
    request: Request,
    settings: SettingsDep,
) -> AsyncIterator[IndexedTransferProvider]:
    """Yield the app-scoped IndexedTransferProvider or manage a fallback provider cleanly."""
    provider = getattr(request.app.state, "indexed_provider", None)
    if isinstance(provider, IndexedTransferProvider):
        yield provider
        return

    fallback_provider = AlchemyTransferProvider(
        api_key=settings.alchemy_api_key,
        base_url=settings.alchemy_base_url,
        timeout_seconds=settings.alchemy_timeout_seconds,
    )
    try:
        yield fallback_provider
    finally:
        await fallback_provider.close()


IndexedTransferProviderDep = Annotated[
    IndexedTransferProvider,
    Depends(get_indexed_transfer_provider),
]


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


def get_wallet_transfer_service(
    settings: SettingsDep,
    provider: IndexedTransferProviderDep,
) -> WalletTransferService:
    """Provide the indexed wallet transfer service wired with settings and indexed provider."""
    return WalletTransferService(provider=provider, settings=settings)


WalletTransferServiceDep = Annotated[
    WalletTransferService,
    Depends(get_wallet_transfer_service),
]


def get_wallet_activity_service(
    settings: SettingsDep,
    transfer_service: WalletTransferServiceDep,
) -> WalletActivityService:
    """Provide the wallet activity intelligence service wired with transfer service."""
    return WalletActivityService(transfer_service=transfer_service, settings=settings)


WalletActivityServiceDep = Annotated[
    WalletActivityService,
    Depends(get_wallet_activity_service),
]


def get_wallet_risk_service(
    settings: SettingsDep,
    transfer_service: WalletTransferServiceDep,
) -> WalletRiskService:
    """Provide the indicators-only wallet risk service wired with transfer service."""
    return WalletRiskService(transfer_service=transfer_service, settings=settings)


WalletRiskServiceDep = Annotated[
    WalletRiskService,
    Depends(get_wallet_risk_service),
]
