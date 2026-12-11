"""Wallet address validation, wei-to-ETH conversion, and wallet overview service."""

import re
from datetime import UTC, datetime
from decimal import MAX_PREC, Decimal, localcontext

from web3 import AsyncWeb3

from nodara.blockchain.base import RPCProvider
from nodara.core.config import Settings
from nodara.core.exceptions import ChainMismatchError, InvalidWalletAddressError
from nodara.core.logging import get_logger
from nodara.schemas.wallet import WalletOverviewResponse, format_eth_decimal

logger = get_logger(__name__)

_EVM_ADDRESS_PATTERN = re.compile(r"^0x[0-9a-fA-F]{40}$")
_WEI_DECIMALS = 18
_MAX_UINT256 = (1 << 256) - 1


def validate_evm_address(address: str) -> str:
    """Validate a 20-byte 0x-prefixed hex address and return its EIP-55 checksum form."""
    if not isinstance(address, str) or address != address.strip():
        raise InvalidWalletAddressError()
    if not _EVM_ADDRESS_PATTERN.fullmatch(address):
        raise InvalidWalletAddressError()
    if not AsyncWeb3.is_address(address):
        raise InvalidWalletAddressError()

    hex_body = address[2:]
    is_single_case = hex_body == hex_body.lower() or hex_body == hex_body.upper()
    if not is_single_case and not AsyncWeb3.is_checksum_address(address):
        raise InvalidWalletAddressError(
            "Invalid EVM wallet address checksum."
        )

    return AsyncWeb3.to_checksum_address(address)


def wei_to_eth(balance_wei: int) -> Decimal:
    """Convert an integer wei balance into an exact Decimal ETH representation."""
    if isinstance(balance_wei, bool) or not isinstance(balance_wei, int) or balance_wei < 0:
        raise ValueError("balance_wei must be a non-negative integer")
    if balance_wei > _MAX_UINT256:
        raise ValueError("balance_wei exceeds maximum uint256 value")
    if balance_wei == 0:
        return Decimal("0")
    with localcontext() as ctx:
        ctx.prec = MAX_PREC
        return Decimal(balance_wei).scaleb(-_WEI_DECIMALS)


class WalletService:
    """Retrieve Base Mainnet native wallet overview using an injected RPCProvider."""

    def __init__(self, *, provider: RPCProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def get_wallet_overview(self, address: str) -> WalletOverviewResponse:
        """Validate wallet address, verify Base Mainnet chain ID, and fetch native balance."""
        checksum_address = validate_evm_address(address)

        chain_id = await self._provider.get_chain_id()
        expected_chain_id = self._settings.default_chain_id
        if chain_id != expected_chain_id:
            logger.warning(
                "Blockchain RPC chain ID mismatch during wallet lookup",
                extra={
                    "network": self._settings.default_network,
                    "expected_chain_id": expected_chain_id,
                    "actual_chain_id": chain_id,
                    "provider": self._provider.provider_name,
                },
            )
            raise ChainMismatchError(
                f"Connected RPC reported chain ID {chain_id}; expected {expected_chain_id}."
            )

        balance_wei = await self._provider.get_balance_wei(checksum_address)
        latest_block = await self._provider.get_latest_block_number()
        balance_eth = wei_to_eth(balance_wei)

        logger.info(
            "Retrieved Base Mainnet wallet overview",
            extra={
                "network": self._settings.default_network,
                "chain_id": chain_id,
                "latest_block": latest_block,
                "provider": self._provider.provider_name,
            },
        )

        return WalletOverviewResponse(
            address=checksum_address,
            network=self._settings.default_network,
            chain_id=chain_id,
            native_symbol="ETH",
            native_balance_eth=balance_eth,
            native_balance_wei=str(balance_wei),
            latest_block=latest_block,
            provider=self._provider.provider_name,
            timestamp=datetime.now(UTC),
        )


__all__ = [
    "WalletService",
    "format_eth_decimal",
    "validate_evm_address",
    "wei_to_eth",
]