"""API integration tests for GET /api/v1/wallets/{address}/risk-assessment."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.api.dependencies import get_indexed_transfer_provider
from nodara.blockchain.base import IndexedTransferProvider
from nodara.core.config import Settings, get_settings
from nodara.core.exceptions import IndexedTransferProviderError, UpstreamRateLimitError
from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x2222222222222222222222222222222222222222"


class FakeRiskIndexedProvider(IndexedTransferProvider):
    """In-memory IndexedTransferProvider double for risk assessment API tests."""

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


def _configure_app(app: FastAPI, provider: IndexedTransferProvider) -> None:
    api_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        transfer_cursor_secret="api-risk-assessment-secret",
        default_activity_analysis_max_transfers=250,
        max_activity_analysis_transfers=500,
    )
    app.dependency_overrides[get_settings] = lambda: api_settings

    async def _override_provider():
        yield provider

    app.dependency_overrides[get_indexed_transfer_provider] = _override_provider


def test_risk_assessment_endpoint_returns_indicators_only_payload(
    app: FastAPI,
    client: TestClient,
) -> None:
    """GET /api/v1/wallets/{address}/risk-assessment returns valid indicators_only response."""
    raw_txs: list[dict[str, Any]] = [
        {
            "uniqueId": "self-tx-1",
            "hash": "0x" + "1" * 64,
            "blockNum": "0x100",
            "from": CHECKSUM_ADDR,
            "to": CHECKSUM_ADDR,
            "value": "0.25",
            "asset": "ETH",
            "category": "external",
            "metadata": {"blockTimestamp": "2026-12-01T12:00:00Z"},
        },
        {
            "uniqueId": "in-tx-1",
            "hash": "0x" + "2" * 64,
            "blockNum": "0x101",
            "from": COUNTERPARTY,
            "to": CHECKSUM_ADDR,
            "value": "1.5",
            "asset": "ETH",
            "category": "external",
            "metadata": {"blockTimestamp": "2026-12-01T12:01:00Z"},
        },
    ]
    _configure_app(
        app,
        FakeRiskIndexedProvider(
            incoming_pages={None: RawAssetTransferPage(transfers=raw_txs)},
            outgoing_pages={None: RawAssetTransferPage(transfers=[raw_txs[0]])},
        ),
    )

    resp = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment")
    assert resp.status_code == 200
    body = resp.json()

    assert body["address"] == CHECKSUM_ADDR
    assert body["network"] == "base-mainnet"
    assert body["chain_id"] == 8453
    assert body["ruleset"] == {
        "ruleset_version": "m4-indicators-1.0.0",
        "evaluation_mode": "indicators_only",
    }
    overall = body["overall_assessment"]
    assert overall["status"] == "evaluated"
    assert overall["score"] is None
    assert overall["risk_level"] is None
    assert overall["triggered_indicator_count"] == 1
    assert (
        overall["triggered_indicator_count"]
        + overall["not_triggered_indicator_count"]
        + overall["insufficient_data_indicator_count"]
        == 7
    )
    assert len(body["indicators"]) == 7
    assert all(ind["severity"] is None for ind in body["indicators"])

    by_id = {ind["rule_id"]: ind for ind in body["indicators"]}
    assert by_id["IND-SELF-TX"]["status"] == "triggered"
    assert by_id["IND-SELF-TX"]["evidence"][0]["unique_id"] == "self-tx-1"
    assert body["coverage"]["is_complete"] is True
    assert body["activity_summary"]["total_transfers"] == 2
    assert body["activity_summary"]["self_count"] == 1


def test_risk_assessment_validation_and_error_envelopes(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Validation and upstream provider errors follow existing NodaraError envelopes."""
    _configure_app(app, FakeRiskIndexedProvider())

    bad_addr = client.get("/api/v1/wallets/invalid-address/risk-assessment")
    assert bad_addr.status_code == 400
    assert bad_addr.json()["code"] == "INVALID_WALLET_ADDRESS"

    bad_limit = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment?max_transfers=0")
    assert bad_limit.status_code == 422
    assert bad_limit.json()["code"] == "VALIDATION_ERROR"

    over_limit = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment?max_transfers=999")
    assert over_limit.status_code == 400
    assert over_limit.json()["code"] == "INVALID_TRANSFER_FILTER"

    _configure_app(app, FakeRiskIndexedProvider(error=UpstreamRateLimitError()))
    rate_resp = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment")
    assert rate_resp.status_code == 429
    assert rate_resp.json()["code"] == "UPSTREAM_RATE_LIMITED"

    _configure_app(app, FakeRiskIndexedProvider(error=IndexedTransferProviderError()))
    unavail_resp = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment")
    assert unavail_resp.status_code == 503
    assert unavail_resp.json()["code"] == "INDEXED_PROVIDER_UNAVAILABLE"


def test_risk_assessment_empty_complete_endpoint_and_existing_activity_compat(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Empty wallet returns no_transfers and /activity-summary remains backward compatible."""
    _configure_app(app, FakeRiskIndexedProvider())

    risk_resp = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/risk-assessment")
    assert risk_resp.status_code == 200
    assert risk_resp.json()["overall_assessment"]["status"] == "no_transfers"

    activity_resp = client.get(f"/api/v1/wallets/{LOWERCASE_ADDR}/activity-summary")
    assert activity_resp.status_code == 200
    assert activity_resp.json()["summary"]["total_transfers"] == 0
    assert activity_resp.json()["coverage"]["is_complete"] is True
