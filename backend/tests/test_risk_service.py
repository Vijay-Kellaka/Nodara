"""Async unit tests for WalletRiskService pagination, coverage, and error propagation."""

from typing import Any

import pytest

from nodara.blockchain.base import IndexedTransferProvider
from nodara.blockchain.transfers import WalletTransferService
from nodara.core.config import Settings
from nodara.core.exceptions import (
    IndexedTransferProviderError,
    InvalidTransferFilterError,
    InvalidWalletAddressError,
    UpstreamRateLimitError,
)
from nodara.intelligence.risk_service import WalletRiskService
from nodara.schemas.risk import OverallAssessmentStatus
from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage

LOWERCASE_WALLET = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x2222222222222222222222222222222222222222"


class MockRiskIndexedProvider(IndexedTransferProvider):
    """In-memory IndexedTransferProvider double for WalletRiskService tests."""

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


def _raw_eth(uid: str, block_num: int, *, incoming: bool = True) -> dict[str, Any]:
    return {
        "uniqueId": uid,
        "hash": "0x" + "a" * 64,
        "blockNum": hex(block_num),
        "from": COUNTERPARTY if incoming else CHECKSUM_WALLET,
        "to": CHECKSUM_WALLET if incoming else COUNTERPARTY,
        "value": "0.5",
        "asset": "ETH",
        "category": "external",
        "metadata": {"blockTimestamp": "2026-12-01T12:00:00Z"},
    }


def _make_service(provider: IndexedTransferProvider) -> WalletRiskService:
    settings = Settings(
        _env_file=None,
        app_env="test",
        transfer_cursor_secret="risk-service-test-secret",
        default_activity_analysis_max_transfers=10,
        max_activity_analysis_transfers=250,
    )
    transfer_service = WalletTransferService(provider=provider, settings=settings)
    return WalletRiskService(transfer_service=transfer_service, settings=settings)


@pytest.mark.asyncio
async def test_risk_service_empty_complete_returns_no_transfers() -> None:
    """Empty complete wallet query yields no_transfers with zero activity totals."""
    service = _make_service(MockRiskIndexedProvider())
    result = await service.get_wallet_risk_assessment(address=LOWERCASE_WALLET)
    assert result.address == CHECKSUM_WALLET
    assert result.overall_assessment.status == OverallAssessmentStatus.NO_TRANSFERS
    assert result.overall_assessment.score is None
    assert result.overall_assessment.risk_level is None
    assert result.activity_summary.total_transfers == 0
    assert result.coverage.is_complete is True
    assert result.coverage.is_truncated is False


@pytest.mark.asyncio
async def test_risk_service_truncation_forces_limited_data_and_caveats() -> None:
    """Truncated pagination propagates into coverage and forces overall limited_data."""
    raw_items = [_raw_eth(f"tx-{i}", 1000 - i) for i in range(12)]
    provider = MockRiskIndexedProvider(
        incoming_pages={None: RawAssetTransferPage(transfers=raw_items, page_key=None)}
    )
    service = _make_service(provider)

    result = await service.get_wallet_risk_assessment(
        address=LOWERCASE_WALLET,
        max_transfers=5,
        exclude_zero_value=True,
    )
    assert result.coverage.transfers_analyzed == 5
    assert result.coverage.is_truncated is True
    assert result.coverage.is_complete is False
    assert result.overall_assessment.status == OverallAssessmentStatus.LIMITED_DATA
    assert result.activity_summary.total_transfers == 5
    assert all(any("truncated" in c for c in ind.caveats) for ind in result.indicators)
    assert all(
        any("exclude_zero_value=true" in c for c in ind.caveats) for ind in result.indicators
    )


@pytest.mark.asyncio
async def test_risk_service_propagates_validation_and_provider_errors() -> None:
    """Service propagates invalid address, filter, rate-limit, and provider errors cleanly."""
    service = _make_service(MockRiskIndexedProvider())
    with pytest.raises(InvalidWalletAddressError):
        await service.get_wallet_risk_assessment(address="not-an-address")
    with pytest.raises(InvalidTransferFilterError):
        await service.get_wallet_risk_assessment(address=LOWERCASE_WALLET, max_transfers=999)

    rate_limited = _make_service(MockRiskIndexedProvider(error=UpstreamRateLimitError()))
    with pytest.raises(UpstreamRateLimitError):
        await rate_limited.get_wallet_risk_assessment(address=LOWERCASE_WALLET)

    unavailable = _make_service(MockRiskIndexedProvider(error=IndexedTransferProviderError()))
    with pytest.raises(IndexedTransferProviderError):
        await unavailable.get_wallet_risk_assessment(address=LOWERCASE_WALLET)
