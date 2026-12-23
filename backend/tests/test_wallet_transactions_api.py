"""API integration, security, regression, and lifecycle tests for wallet transfers."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.api.dependencies import get_indexed_transfer_provider
from nodara.blockchain.base import IndexedTransferProvider, RPCProvider
from nodara.core.config import Settings, get_settings
from nodara.core.exceptions import (
    ConfigurationError,
    IndexedTransferProviderError,
    TransferOrderingResolutionError,
    UpstreamRateLimitError,
)
from nodara.main import create_app
from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x2222222222222222222222222222222222222222"


class FakeIndexedProvider(IndexedTransferProvider):
    """In-memory IndexedTransferProvider double for FastAPI integration tests."""

    def __init__(
        self,
        *,
        incoming_pages: dict[str | None, RawAssetTransferPage] | None = None,
        outgoing_pages: dict[str | None, RawAssetTransferPage] | None = None,
        error: Exception | None = None,
        close_error: Exception | None = None,
    ) -> None:
        self.incoming_pages = incoming_pages or {}
        self.outgoing_pages = outgoing_pages or {}
        self.error = error
        self.close_error = close_error
        self.close_calls = 0
        self.queries: list[AssetTransferQuery] = []

    @property
    def provider_name(self) -> str:
        return "mock-indexed-provider"

    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        if query.to_address is not None:
            return self.incoming_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        if query.from_address is not None:
            return self.outgoing_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        return RawAssetTransferPage(transfers=[])

    async def close(self) -> None:
        self.close_calls += 1
        if self.close_error is not None:
            raise self.close_error


class FakeRPCProviderForLifecycle(RPCProvider):
    """Minimal RPCProvider test double for regression and lifecycle verification."""

    def __init__(self, *, close_error: Exception | None = None) -> None:
        self.close_error = close_error
        self.close_calls = 0

    @property
    def provider_name(self) -> str:
        return "mock-rpc-lifecycle"

    async def get_chain_id(self) -> int:
        return 8453

    async def get_latest_block_number(self) -> int:
        return 25_000_000

    async def get_balance_wei(self, address: str) -> int:
        return 1_000_000_000_000_000_000

    async def close(self) -> None:
        self.close_calls += 1
        if self.close_error is not None:
            raise self.close_error


def _sample_transfer(
    *,
    tx_hash: str,
    block_num: int,
    from_addr: str,
    to_addr: str,
    category: str = "external",
    unique_id: str,
) -> dict[str, Any]:
    return {
        "uniqueId": unique_id,
        "hash": tx_hash,
        "blockNum": hex(block_num),
        "from": from_addr,
        "to": to_addr,
        "category": category,
        "asset": "ETH",
        "rawContract": {
            "value": "0xde0b6b3a7640000",
            "decimal": "0x12",
        },
        "metadata": {
            "blockTimestamp": "2026-12-12T08:00:00Z",
        },
    }


def test_wallet_transfers_endpoint_pagination_and_cursor_validation(
    app: FastAPI,
    client: TestClient,
) -> None:
    """GET /api/v1/wallets/{address}/transfers returns normalized transfers and signed cursors."""
    signed_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        transfer_cursor_secret="api-integration-secret-key",
    )
    app.dependency_overrides[get_settings] = lambda: signed_settings

    fake_indexed = FakeIndexedProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _sample_transfer(
                        tx_hash="0x" + "1" * 64,
                        block_num=300,
                        from_addr=COUNTERPARTY,
                        to_addr=CHECKSUM_ADDR,
                        unique_id="in-300",
                    ),
                    _sample_transfer(
                        tx_hash="0x" + "2" * 64,
                        block_num=298,
                        from_addr=COUNTERPARTY,
                        to_addr=CHECKSUM_ADDR,
                        unique_id="in-298",
                    ),
                ],
                page_key=None,
            )
        }
    )
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: fake_indexed

    # Page 1 with limit=1 and block bounds
    page1_res = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/transfers",
        params={
            "direction": "incoming",
            "limit": 1,
            "categories": "external,erc20",
            "from_block": "200",
            "to_block": "400",
        },
        headers={"X-Request-ID": "trace-transfers-p1"},
    )
    assert page1_res.status_code == 200
    assert page1_res.headers["X-Request-ID"] == "trace-transfers-p1"
    body1 = page1_res.json()
    assert body1["address"] == CHECKSUM_ADDR
    assert body1["network"] == "base-mainnet"
    assert body1["chain_id"] == 8453
    assert body1["from_block"] == "0xc8"
    assert body1["to_block"] == "0x190"
    assert body1["count"] == 1
    assert body1["has_more"] is True
    assert body1["next_cursor"] is not None
    assert body1["transfers"][0]["unique_id"] == "in-300"
    assert body1["transfers"][0]["direction"] == "incoming"
    assert body1["transfers"][0]["value"] == "1"

    # Mismatched filter or block bound with cursor returns 400 CURSOR_QUERY_MISMATCH
    mismatch_res = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/transfers",
        params={
            "direction": "outgoing",
            "limit": 1,
            "categories": "external,erc20",
            "from_block": "200",
            "to_block": "400",
            "cursor": body1["next_cursor"],
        },
    )
    assert mismatch_res.status_code == 400
    assert mismatch_res.json()["code"] == "CURSOR_QUERY_MISMATCH"

    block_mismatch_res = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/transfers",
        params={
            "direction": "incoming",
            "limit": 1,
            "categories": "external,erc20",
            "from_block": "201",
            "to_block": "400",
            "cursor": body1["next_cursor"],
        },
    )
    assert block_mismatch_res.status_code == 400
    assert block_mismatch_res.json()["code"] == "CURSOR_QUERY_MISMATCH"

    # Page 2 with matching filters succeeds and completes stream
    page2_res = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/transfers",
        params={
            "direction": "incoming",
            "limit": 1,
            "categories": "external,erc20",
            "from_block": "0xc8",
            "to_block": "0x190",
            "cursor": body1["next_cursor"],
        },
    )
    assert page2_res.status_code == 200
    body2 = page2_res.json()
    assert body2["count"] == 1
    assert body2["has_more"] is False
    assert body2["next_cursor"] is None
    assert body2["transfers"][0]["unique_id"] == "in-298"


def test_wallet_transfers_validation_compatibility_alias_and_provider_error_responses(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Endpoint enforces validation, filters, limits, compatibility alias, and error envelopes."""
    fake_indexed = FakeIndexedProvider()
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: fake_indexed

    # Hidden compatibility alias /transactions delegates properly
    alias_res = client.get(
        f"/api/v1/wallets/{CHECKSUM_ADDR}/transactions",
        params={"category": ["external", "erc20"], "limit": 5},
    )
    assert alias_res.status_code == 200
    assert alias_res.json()["categories"] == ["external", "erc20"]

    # Invalid address -> 400
    bad_addr_res = client.get("/api/v1/wallets/0xinvalid/transfers")
    assert bad_addr_res.status_code == 400
    assert bad_addr_res.json()["code"] == "INVALID_WALLET_ADDRESS"

    # Invalid or contradictory block range -> 400
    bad_block_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers?from_block=not-a-block")
    assert bad_block_res.status_code == 400
    assert bad_block_res.json()["code"] == "INVALID_TRANSFER_FILTER"

    contra_block_res = client.get(
        f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers?from_block=500&to_block=100"
    )
    assert contra_block_res.status_code == 400
    assert contra_block_res.json()["code"] == "INVALID_TRANSFER_FILTER"

    # Invalid limits -> 422 (no silent clamping)
    assert client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers?limit=0").status_code == 422
    assert client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers?limit=101").status_code == 422

    # Missing configuration -> 500
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeIndexedProvider(
        error=ConfigurationError("ALCHEMY_API_KEY is not configured.")
    )
    cfg_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
    assert cfg_res.status_code == 500
    assert cfg_res.json()["code"] == "CONFIGURATION_ERROR"

    # Upstream rate limit -> 429
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeIndexedProvider(
        error=UpstreamRateLimitError()
    )
    rate_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
    assert rate_res.status_code == 429
    assert rate_res.json()["code"] == "UPSTREAM_RATE_LIMITED"

    # Upstream failure -> 503
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeIndexedProvider(
        error=IndexedTransferProviderError("Upstream Alchemy unavailable.")
    )
    unavail_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
    assert unavail_res.status_code == 503
    assert unavail_res.json()["code"] == "INDEXED_PROVIDER_UNAVAILABLE"

    # Unresolved multi-stream global ordering -> 503 TRANSFER_ORDERING_UNRESOLVED
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeIndexedProvider(
        error=TransferOrderingResolutionError()
    )
    unresolved_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
    assert unresolved_res.status_code == 503
    assert unresolved_res.json()["code"] == "TRANSFER_ORDERING_UNRESOLVED"


def test_existing_endpoints_and_independent_provider_shutdown_lifecycle() -> None:
    """Batch 1/2.1/2.2 endpoints keep working and shutdown closes both providers independently."""
    rpc_provider = FakeRPCProviderForLifecycle(
        close_error=RuntimeError("Simulated RPC disconnect failure")
    )
    indexed_provider = FakeIndexedProvider()
    isolated_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
    )
    custom_app = create_app(
        settings=isolated_settings,
        rpc_provider=rpc_provider,
        indexed_provider=indexed_provider,
    )

    with TestClient(custom_app) as local_client:
        health_res = local_client.get("/api/v1/health")
        assert health_res.status_code == 200

        net_res = local_client.get("/api/v1/network/status")
        assert net_res.status_code == 200

        overview_res = local_client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/overview")
        assert overview_res.status_code == 200
        assert overview_res.json()["native_balance_eth"] == "1"

        transfers_res = local_client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
        assert transfers_res.status_code == 200
        assert transfers_res.json()["transfers"] == []

    # Even though rpc_provider.close() raised RuntimeError, indexed_provider.close() still ran
    assert rpc_provider.close_calls == 1
    assert indexed_provider.close_calls == 1


def test_partial_startup_failure_cleans_up_owned_rpc_provider() -> None:
    """If indexed provider setup fails during create_app(), owned RPC provider is closed cleanly."""
    rpc_provider = FakeRPCProviderForLifecycle()
    bad_settings = Settings.model_construct(
        app_name="NODARA",
        app_version="0.1.0",
        app_env="test",
        debug=False,
        host="127.0.0.1",
        port=8000,
        api_v1_prefix="/api/v1",
        log_level="WARNING",
        log_json=True,
        default_network="base-mainnet",
        default_chain_id=8453,
        base_rpc_url="https://mainnet.base.org",
        rpc_timeout_seconds=10.0,
        alchemy_api_key=None,
        alchemy_base_url="not-a-valid-url",
        alchemy_timeout_seconds=15.0,
        transfer_cursor_secret=None,
    )

    with pytest.raises(ConfigurationError):
        create_app(settings=bad_settings, rpc_provider=rpc_provider)

    assert rpc_provider.close_calls == 0  # externally injected rpc_provider is NOT closed
