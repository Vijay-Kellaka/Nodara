"""API integration tests for GET /api/v1/wallets/{address}/activity-summary."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.api.dependencies import get_indexed_transfer_provider
from nodara.blockchain.base import IndexedTransferProvider
from nodara.core.config import Settings, get_settings
from nodara.core.exceptions import (
    ConfigurationError,
    IndexedTransferProviderError,
    UpstreamRateLimitError,
)
from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x2222222222222222222222222222222222222222"
USDC_CONTRACT = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


class FakeActivityIndexedProvider(IndexedTransferProvider):
    """In-memory IndexedTransferProvider double for activity summary API tests."""

    def __init__(
        self,
        *,
        incoming_pages: dict[str | None, RawAssetTransferPage] | None = None,
        outgoing_pages: dict[str | None, RawAssetTransferPage] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.incoming_pages = incoming_pages or {}
        self.outgoing_pages = outgoing_pages or {}
        self.error = error

    @property
    def provider_name(self) -> str:
        return "mock-indexed-provider"

    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        if self.error is not None:
            raise self.error
        if query.to_address is not None:
            return self.incoming_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        if query.from_address is not None:
            return self.outgoing_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        return RawAssetTransferPage(transfers=[])

    async def close(self) -> None:
        return None


def test_activity_summary_endpoint_success_and_coverage_metadata(
    app: FastAPI,
    client: TestClient,
) -> None:
    """GET /api/v1/wallets/{address}/activity-summary returns structured breakdown and coverage."""
    api_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        transfer_cursor_secret="api-activity-summary-secret",
        default_activity_analysis_max_transfers=250,
        max_activity_analysis_transfers=500,
    )
    app.dependency_overrides[get_settings] = lambda: api_settings

    fake_provider = FakeActivityIndexedProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    {
                        "uniqueId": "eth-in-1",
                        "hash": "0x" + "1" * 64,
                        "blockNum": "0x100",
                        "from": COUNTERPARTY,
                        "to": CHECKSUM_ADDR,
                        "category": "external",
                        "asset": "ETH",
                        "rawContract": {"value": "0xde0b6b3a7640000", "decimal": "0x12"},
                        "metadata": {"blockTimestamp": "2026-12-12T08:00:00Z"},
                    },
                    {
                        "uniqueId": "erc20-verified-1",
                        "hash": "0x" + "2" * 64,
                        "blockNum": "0x101",
                        "from": COUNTERPARTY,
                        "to": CHECKSUM_ADDR,
                        "category": "erc20",
                        "asset": "USDC",
                        "rawContract": {
                            "value": "0x5f5e100",
                            "address": USDC_CONTRACT,
                            "decimal": "0x6",
                        },
                        "metadata": {"blockTimestamp": "2026-12-12T09:00:00Z"},
                    },
                    {
                        "uniqueId": "erc20-unaddressed-1",
                        "hash": "0x" + "3" * 64,
                        "blockNum": "0x102",
                        "from": COUNTERPARTY,
                        "to": CHECKSUM_ADDR,
                        "category": "erc20",
                        "asset": "USDC",
                        "rawContract": {
                            "value": "0x5f5e100",
                            "decimal": "0x6",
                        },
                        "metadata": {},
                    },
                ],
                page_key=None,
            )
        }
    )
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: fake_provider

    response = client.get(
        f"/api/v1/wallets/{LOWERCASE_ADDR}/activity-summary",
        params={"direction": "incoming", "max_transfers": 100},
        headers={"X-Request-ID": "trace-activity-summary-1"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-activity-summary-1"

    body: dict[str, Any] = response.json()
    assert body["address"] == CHECKSUM_ADDR
    assert body["network"] == "base-mainnet"
    assert body["chain_id"] == 8453
    assert body["provider"] == "mock-indexed-provider"

    assert body["summary"] == {
        "total_transfers": 3,
        "incoming_count": 3,
        "outgoing_count": 0,
        "self_count": 0,
    }

    flows_by_key = {f["asset_key"]: f for f in body["asset_flows"]}
    assert flows_by_key["external:ETH"]["incoming_volume"] == "1"
    assert flows_by_key[f"erc20:{USDC_CONTRACT.lower()}"]["incoming_volume"] == "100"
    assert flows_by_key[f"erc20:{USDC_CONTRACT.lower()}"]["asset_identity_status"] == "verified"

    unid_flow = flows_by_key["erc20:unidentified:erc20-unaddressed-1"]
    assert unid_flow["asset_identity_status"] == "missing_contract_address"
    assert unid_flow["incoming_volume"] == "0"
    assert unid_flow["incoming_count"] == 1

    coverage = body["coverage"]
    assert coverage["transfers_analyzed"] == 3
    assert coverage["pages_fetched"] == 1
    assert coverage["max_transfers_limit"] == 100
    assert coverage["has_more_matching_transfers"] is False
    assert coverage["is_complete"] is True
    assert coverage["is_truncated"] is False
    assert coverage["truncation_reason"] is None
    assert coverage["unidentified_asset_transfers"] == 1
    assert len(coverage["limitations"]) == 2


def test_activity_summary_validation_and_provider_error_responses(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Endpoint rejects invalid inputs and maps upstream provider errors consistently."""
    bounded_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        default_activity_analysis_max_transfers=100,
        max_activity_analysis_transfers=200,
    )
    app.dependency_overrides[get_settings] = lambda: bounded_settings
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeActivityIndexedProvider()

    # Invalid wallet address -> 400
    bad_addr = client.get("/api/v1/wallets/not-an-address/activity-summary")
    assert bad_addr.status_code == 400
    assert bad_addr.json()["code"] == "INVALID_WALLET_ADDRESS"

    # Invalid block range -> 400
    bad_range = client.get(
        f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary?from_block=500&to_block=100"
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["code"] == "INVALID_TRANSFER_FILTER"

    # Invalid category -> 400
    bad_cat = client.get(
        f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary?categories=external,invalid_cat"
    )
    assert bad_cat.status_code == 400
    assert bad_cat.json()["code"] == "INVALID_TRANSFER_FILTER"

    # Invalid max_transfers: 0 -> 422; > max_activity_analysis_transfers -> 400
    zero_limit = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary?max_transfers=0")
    assert zero_limit.status_code == 422

    over_limit = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary?max_transfers=201")
    assert over_limit.status_code == 400
    assert over_limit.json()["code"] == "INVALID_TRANSFER_FILTER"

    # Missing config -> 500
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeActivityIndexedProvider(
        error=ConfigurationError("ALCHEMY_API_KEY is not configured.")
    )
    cfg_err = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary")
    assert cfg_err.status_code == 500
    assert cfg_err.json()["code"] == "CONFIGURATION_ERROR"

    # Upstream rate limit -> 429
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeActivityIndexedProvider(
        error=UpstreamRateLimitError()
    )
    rate_err = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary")
    assert rate_err.status_code == 429
    assert rate_err.json()["code"] == "UPSTREAM_RATE_LIMITED"

    # Provider unavailable -> 503
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeActivityIndexedProvider(
        error=IndexedTransferProviderError()
    )
    prov_err = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/activity-summary")
    assert prov_err.status_code == 503
    assert prov_err.json()["code"] == "INDEXED_PROVIDER_UNAVAILABLE"

    # Existing Batch 2.3 /transfers endpoint remains compatible
    app.dependency_overrides[get_indexed_transfer_provider] = lambda: FakeActivityIndexedProvider()
    transfers_res = client.get(f"/api/v1/wallets/{CHECKSUM_ADDR}/transfers")
    assert transfers_res.status_code == 200
    assert transfers_res.json()["transfers"] == []
