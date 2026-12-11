"""Unit tests for EVM address validation, wei conversion, and WalletService."""

import asyncio
import logging
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from web3.exceptions import Web3Exception

from nodara.blockchain.base import RPCProvider
from nodara.blockchain.rpc import Web3RPCProvider
from nodara.blockchain.wallet import (
    WalletService,
    format_eth_decimal,
    validate_evm_address,
    wei_to_eth,
)
from nodara.core.config import Settings
from nodara.core.exceptions import (
    BlockchainConnectionError,
    ChainMismatchError,
    InvalidWalletAddressError,
)
from nodara.schemas.wallet import WalletOverviewResponse

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
UPPERCASE_ADDR = "0xD8DA6BF26964AF9D7EED9E03E53415D37AA96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
ZERO_ADDR = "0x0000000000000000000000000000000000000000"
MAX_UINT256 = (1 << 256) - 1


class _MockEthBalanceModule:
    """Mock AsyncWeb3.eth namespace supporting chain_id, block_number, and get_balance."""

    def __init__(
        self,
        *,
        chain_id_result: Any = 8453,
        block_number_result: Any = 25_000_000,
        balance_result: Any = 1_500_000_000_000_000_000,
        raise_error: Exception | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self._chain_id_result = chain_id_result
        self._block_number_result = block_number_result
        self._balance_result = balance_result
        self._raise_error = raise_error
        self._delay_seconds = delay_seconds
        self.requested_addresses: list[str] = []

    @property
    async def chain_id(self) -> Any:
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        return self._chain_id_result

    @property
    async def block_number(self) -> Any:
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        return self._block_number_result

    async def get_balance(self, address: str) -> Any:
        self.requested_addresses.append(address)
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        return self._balance_result


class _MockProvider:
    """Mock AsyncHTTPProvider tracking disconnect() calls."""

    async def disconnect(self) -> None:
        return None


def _build_mock_web3(**kwargs: Any) -> Any:
    return SimpleNamespace(eth=_MockEthBalanceModule(**kwargs), provider=_MockProvider())


class _StubRPCProvider(RPCProvider):
    """Stub RPCProvider for isolated WalletService unit tests."""

    def __init__(
        self,
        *,
        chain_id: int = 8453,
        latest_block: int = 25_100_000,
        balance_wei: int = 2_500_000_000_000_000_000,
        error: Exception | None = None,
    ) -> None:
        self.chain_id = chain_id
        self.latest_block = latest_block
        self.balance_wei = balance_wei
        self.error = error
        self.queried_addresses: list[str] = []

    @property
    def provider_name(self) -> str:
        return "stub-rpc"

    async def get_chain_id(self) -> int:
        if self.error is not None:
            raise self.error
        return self.chain_id

    async def get_latest_block_number(self) -> int:
        if self.error is not None:
            raise self.error
        return self.latest_block

    async def get_balance_wei(self, address: str) -> int:
        self.queried_addresses.append(address)
        if self.error is not None:
            raise self.error
        return self.balance_wei


def test_validate_evm_address_accepts_and_normalizes_valid_addresses() -> None:
    """Valid 20-byte 0x-prefixed hex addresses normalize to EIP-55 checksum form."""
    assert validate_evm_address(LOWERCASE_ADDR) == CHECKSUM_ADDR
    assert validate_evm_address(UPPERCASE_ADDR) == CHECKSUM_ADDR
    assert validate_evm_address(CHECKSUM_ADDR) == CHECKSUM_ADDR
    assert validate_evm_address(ZERO_ADDR) == ZERO_ADDR


@pytest.mark.parametrize(
    "bad_address",
    [
        "",
        "0x",
        "0x1234",
        "d8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
        "0Xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
        f" {CHECKSUM_ADDR}",
        f"{CHECKSUM_ADDR} ",
        f"{CHECKSUM_ADDR}00",
        CHECKSUM_ADDR[:-2],
        "0xGGGG6BF26964aF9D7eEd9e03E53415D37aA96045",
        "vitalik.eth",
        "0xD8da6BF26964aF9D7eEd9e03E53415D37aA96045",
    ],
)
def test_validate_evm_address_rejects_malformed_inputs(bad_address: str) -> None:
    """Malformed, non-prefixed, wrong-length, or bad-checksum addresses raise 400 error."""
    with pytest.raises(InvalidWalletAddressError) as exc_info:
        validate_evm_address(bad_address)
    assert exc_info.value.code == "INVALID_WALLET_ADDRESS"
    assert exc_info.value.status_code == 400


def test_wei_to_eth_preserves_exact_decimal_precision() -> None:
    """Wei-to-ETH conversion uses Decimal and preserves single-wei precision."""
    assert wei_to_eth(0) == Decimal("0")
    assert format_eth_decimal(wei_to_eth(0)) == "0"

    one_wei_eth = wei_to_eth(1)
    assert one_wei_eth == Decimal("1E-18")
    assert format_eth_decimal(one_wei_eth) == "0.000000000000000001"

    one_half_eth = wei_to_eth(1_500_000_000_000_000_000)
    assert one_half_eth == Decimal("1.500000000000000000")
    assert format_eth_decimal(one_half_eth) == "1.5"

    huge_wei = 123_456_789 * 10**18 + 1
    huge_eth = wei_to_eth(huge_wei)
    assert format_eth_decimal(huge_eth) == "123456789.000000000000000001"


def test_wei_to_eth_and_formatting_exact_for_full_uint256_range() -> None:
    """Values exceeding 50 significant digits up to MAX_UINT256 preserve every single digit."""
    # 65-digit wei value (>50 significant digits, non-zero trailing wei)
    sixty_five_digit_wei = int("9" * 47 + "123456789012345679")
    sixty_five_digit_eth = wei_to_eth(sixty_five_digit_wei)
    assert format_eth_decimal(sixty_five_digit_eth) == f"{'9' * 47}.123456789012345679"

    # Full 78-digit uint256 maximum: 2**256 - 1
    max_eth = wei_to_eth(MAX_UINT256)
    expected_max_eth = (
        "115792089237316195423570985008687907853269984665640564039457"
        ".584007913129639935"
    )
    assert format_eth_decimal(max_eth) == expected_max_eth

    # Exact multiple of 10**18 near uint256 max (trailing fractional zeros trimmed cleanly)
    exact_whole_large_wei = (MAX_UINT256 // 10**18) * 10**18
    assert format_eth_decimal(wei_to_eth(exact_whole_large_wei)) == (
        "115792089237316195423570985008687907853269984665640564039457"
    )


def test_wei_to_eth_rejects_invalid_values() -> None:
    """Negative, boolean, or above-uint256 wei inputs raise ValueError."""
    with pytest.raises(ValueError):
        wei_to_eth(-1)
    with pytest.raises(ValueError):
        wei_to_eth(True)
    with pytest.raises(ValueError):
        wei_to_eth(MAX_UINT256 + 1)


@pytest.mark.anyio
async def test_web3_provider_get_balance_wei_normalizes_and_validates() -> None:
    """Web3RPCProvider normalizes address before eth_getBalance and validates integer output."""
    mock_w3 = _build_mock_web3(balance_result=3_250_000_000_000_000_000)
    async with Web3RPCProvider("https://mainnet.base.org", client=mock_w3) as provider:
        balance = await provider.get_balance_wei(LOWERCASE_ADDR)
        assert balance == 3_250_000_000_000_000_000
        assert mock_w3.eth.requested_addresses == [CHECKSUM_ADDR]

    zero_w3 = _build_mock_web3(balance_result=0)
    async with Web3RPCProvider("https://mainnet.base.org", client=zero_w3) as provider:
        assert await provider.get_balance_wei(ZERO_ADDR) == 0


@pytest.mark.anyio
async def test_web3_provider_get_balance_wei_handles_errors_and_timeouts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Timeouts, Web3 errors, and malformed balance responses raise BlockchainConnectionError."""
    secret_url = "https://base-mainnet.g.alchemy.com/v2/WALLET_SECRET_KEY_123"
    timeout_w3 = _build_mock_web3(delay_seconds=0.2)
    async with Web3RPCProvider(secret_url, timeout_seconds=0.01, client=timeout_w3) as provider:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(BlockchainConnectionError) as exc_info:
                await provider.get_balance_wei(CHECKSUM_ADDR)
    assert exc_info.value.code == "BLOCKCHAIN_UNAVAILABLE"
    assert "WALLET_SECRET_KEY_123" not in exc_info.value.message
    assert "WALLET_SECRET_KEY_123" not in caplog.text

    err_w3 = _build_mock_web3(raise_error=Web3Exception(f"Upstream error {secret_url}"))
    async with Web3RPCProvider(secret_url, client=err_w3) as provider:
        with pytest.raises(BlockchainConnectionError) as exc_info:
            await provider.get_balance_wei(CHECKSUM_ADDR)
    assert "WALLET_SECRET_KEY_123" not in exc_info.value.message

    for bad_balance in (True, False, None, "0x10", -5):
        bad_w3 = _build_mock_web3(balance_result=bad_balance)
        async with Web3RPCProvider("https://mainnet.base.org", client=bad_w3) as provider:
            with pytest.raises(BlockchainConnectionError):
                await provider.get_balance_wei(CHECKSUM_ADDR)


@pytest.mark.anyio
async def test_wallet_service_returns_overview_and_verifies_chain() -> None:
    """WalletService normalizes address, checks chain ID 8453, and converts wei to ETH."""
    settings = Settings(_env_file=None, default_network="base-mainnet", default_chain_id=8453)
    provider = _StubRPCProvider(
        chain_id=8453,
        latest_block=25_555_000,
        balance_wei=1_250_000_000_000_000_000,
    )
    service = WalletService(provider=provider, settings=settings)

    overview: WalletOverviewResponse = await service.get_wallet_overview(LOWERCASE_ADDR)
    assert provider.queried_addresses == [CHECKSUM_ADDR]
    assert overview.address == CHECKSUM_ADDR
    assert overview.network == "base-mainnet"
    assert overview.chain_id == 8453
    assert overview.native_symbol == "ETH"
    assert overview.native_balance_eth == Decimal("1.250000000000000000")
    assert overview.native_balance_wei == "1250000000000000000"
    assert overview.latest_block == 25_555_000
    assert overview.provider == "stub-rpc"

    wrong_chain_provider = _StubRPCProvider(chain_id=1)
    wrong_chain_service = WalletService(provider=wrong_chain_provider, settings=settings)
    with pytest.raises(ChainMismatchError):
        await wrong_chain_service.get_wallet_overview(CHECKSUM_ADDR)
    assert wrong_chain_provider.queried_addresses == []
