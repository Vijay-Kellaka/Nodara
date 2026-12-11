"""Wallet overview endpoints for Base Mainnet native asset inspection."""

from fastapi import APIRouter, status

from nodara.api.dependencies import WalletServiceDep
from nodara.schemas.wallet import WalletOverviewResponse

router = APIRouter(prefix="/wallets", tags=["Wallets"])


@router.get(
    "/{address}/overview",
    response_model=WalletOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet wallet overview",
    description=(
        "Validate an EVM wallet address, normalize it to EIP-55 checksum format, "
        "and retrieve its native ETH balance on Base Mainnet."
    ),
)
async def get_wallet_overview(
    address: str,
    service: WalletServiceDep,
) -> WalletOverviewResponse:
    """Return checksum address, network metadata, and native ETH balance."""
    return await service.get_wallet_overview(address)
