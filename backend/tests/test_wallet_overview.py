"""Integration tests for GET /api/v1/wallets/{address}/overview."""

from datetime import datetime
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.api.dependencies import get_rpc_provider
from nodara.blockchain.base import RPCProvider
from nodara.core.exceptions import BlockchainConnectionError

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
MAX_UINT256 = (1 << 256) - 1


class FakeWalletRPCProvider(RPCProvider):
    """Deterministic RPCProvider test double for wallet endpoint tests."""

    def __init__(
        self,
        *,
        chain_id: int = 8453,
        latest_block: int = 25_321_987,
        balance_wei: int = 2_000_000_000_000_000_000,
        error: Exception | None = None,
    ) -> None:
        self._chain_id = chain_id
        self._latest_block = latest_block
        self._balance_wei = balance_wei
        self._error = error
        self.queried_addresses: list[str] = []

    @property
    def provider_name(self) -> str:
        return "mock-wallet-rpc"

    async def get_chain_id(self) -> int:
        if self._error is not None:
            raise self._error
        return self._chain_id

    async def get_latest_block_number(self) -> int:
        if self._error is not None:
            raise self._error
        return self._latest_block

    async def get_balance_wei(self, address: str) -> int:
        self.queried_addresses.append(address)
        if self._error is not None:
            raise self._error
        return self._balance_wei


def test_wallet_overview_returns_checksum_and_exact_balance(
    app: FastAPI,
    client: TestClient,
) -> None:
    """GET /api/v1/wallets/{address}/overview normalizes address and returns exact ETH balance."""
    fake_provider = FakeWalletRPCProvider(
        chain_id=8453,
        latest_block=25_400_111,
        balance_wei=123_456_789_012_345_678_901_234_567,
    )
    app.dependency_overrides[get_rpc_provider] = lambda: fake_provider

    response = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/overview",
        headers={"X-Request-ID": "trace-wallet-200"},
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-wallet-200"
    assert fake_provider.queried_addresses == [CHECKSUM_ADDR]

    body = response.json()
    assert body["address"] == CHECKSUM_ADDR
    assert body["network"] == "base-mainnet"
    assert body["chain_id"] == 8453
    assert body["native_symbol"] == "ETH"
    assert body["native_balance_eth"] == "123456789.012345678901234567"
    assert body["native_balance_wei"] == "123456789012345678901234567"
    assert body["latest_block"] == 25_400_111
    assert body["provider"] == "mock-wallet-rpc"
    parsed_ts = datetime.fromisoformat(body["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_wallet_overview_preserves_every_digit_for_uint256_max_balance(
    app: FastAPI,
    client: TestClient,
) -> None:
    """API JSON response serializes 78-digit MAX_UINT256 wei without rounding or exponent."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeWalletRPCProvider(
        chain_id=8453,
        latest_block=25_400_333,
        balance_wei=MAX_UINT256,
    )

    response = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/overview")

    assert response.status_code == 200
    body = response.json()
    assert body["native_balance_wei"] == str(MAX_UINT256)
    assert body["native_balance_eth"] == (
        "115792089237316195423570985008687907853269984665640564039457"
        ".584007913129639935"
    )
    assert "e" not in body["native_balance_eth"].lower()


def test_wallet_overview_handles_zero_balance(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Zero-wei wallet returns '0' for both native_balance_eth and native_balance_wei."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeWalletRPCProvider(
        balance_wei=0,
        latest_block=25_400_222,
    )

    response = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/overview")

    assert response.status_code == 200
    UUID(response.headers["X-Request-ID"])
    body = response.json()
    assert body["native_balance_eth"] == "0"
    assert body["native_balance_wei"] == "0"


def test_wallet_overview_rejects_invalid_address_without_rpc_call(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Malformed wallet address returns HTTP 400 INVALID_WALLET_ADDRESS before any RPC call."""
    fake_provider = FakeWalletRPCProvider()
    app.dependency_overrides[get_rpc_provider] = lambda: fake_provider

    response = client.get(
        "/api/v1/wallets/0xnotavalidaddress/overview",
        headers={"X-Request-ID": "trace-wallet-400"},
    )

    assert response.status_code == 400
    assert response.headers["X-Request-ID"] == "trace-wallet-400"
    assert fake_provider.queried_addresses == []

    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "INVALID_WALLET_ADDRESS"
    assert body["request_id"] == "trace-wallet-400"


def test_wallet_overview_handles_rpc_unavailability_and_chain_mismatch(
    app: FastAPI,
    client: TestClient,
) -> None:
    """RPC failures return HTTP 503 and wrong chain IDs return HTTP 502."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeWalletRPCProvider(
        error=BlockchainConnectionError("Base Mainnet RPC request timed out."),
    )
    timeout_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/overview")
    assert timeout_res.status_code == 503
    assert timeout_res.json()["code"] == "BLOCKCHAIN_UNAVAILABLE"

    app.dependency_overrides[get_rpc_provider] = lambda: FakeWalletRPCProvider(
        chain_id=84532,
    )
    mismatch_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/overview")
    assert mismatch_res.status_code == 502
    assert mismatch_res.json()["code"] == "CHAIN_ID_MISMATCH"
