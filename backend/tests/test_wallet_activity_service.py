"""Unit tests for WalletActivityService pagination, limits, coverage, and error handling."""

from typing import Any

import pytest

from nodara.blockchain.base import IndexedTransferProvider
from nodara.blockchain.transfers import WalletTransferService
from nodara.core.config import Settings
from nodara.core.exceptions import (
    ConfigurationError,
    IndexedTransferProviderError,
    InvalidTransferFilterError,
    UpstreamRateLimitError,
)
from nodara.intelligence.service import WalletActivityService
from nodara.schemas.transfers import (
    AssetTransferQuery,
    NormalizedTransfer,
    RawAssetTransferPage,
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
    WalletTransfersResponse,
)

LOWERCASE_WALLET = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x2222222222222222222222222222222222222222"


class MockIndexedProvider(IndexedTransferProvider):
    """Deterministic IndexedTransferProvider test double."""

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
        return None


def _raw_eth_transfer(uid: str, block_num: int, *, incoming: bool = True) -> dict[str, Any]:
    return {
        "uniqueId": uid,
        "hash": "0x" + "b" * 64,
        "blockNum": hex(block_num),
        "from": COUNTERPARTY if incoming else CHECKSUM_WALLET,
        "to": CHECKSUM_WALLET if incoming else COUNTERPARTY,
        "category": "external",
        "asset": "ETH",
        "rawContract": {"value": "0xde0b6b3a7640000", "decimal": "0x12"},
        "metadata": {"blockTimestamp": "2026-12-12T10:00:00Z"},
    }


def _build_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "log_level": "WARNING",
        "transfer_cursor_secret": "test-activity-cursor-secret-key",
        "default_activity_analysis_max_transfers": 250,
        "max_activity_analysis_transfers": 1000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.asyncio
async def test_service_single_page_complete_analysis() -> None:
    """Single-page dataset completes cleanly with is_complete=True and is_truncated=False."""
    settings = _build_settings()
    provider = MockIndexedProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[_raw_eth_transfer("in-1", 500), _raw_eth_transfer("in-2", 499)],
                page_key=None,
            )
        }
    )
    service = WalletActivityService(
        transfer_service=WalletTransferService(provider=provider, settings=settings),
        settings=settings,
    )

    result = await service.get_wallet_activity_summary(
        address=LOWERCASE_WALLET,
        direction=TransferDirectionFilter.INCOMING,
        categories=[TransferCategory.EXTERNAL],
        from_block=100,
        to_block=600,
        order=SortOrder.DESC,
    )

    assert result.address == CHECKSUM_WALLET
    assert result.summary.total_transfers == 2
    assert result.coverage.transfers_analyzed == 2
    assert result.coverage.pages_fetched == 1
    assert result.coverage.has_more_matching_transfers is False
    assert result.coverage.is_complete is True
    assert result.coverage.is_truncated is False
    assert result.coverage.truncation_reason is None
    assert result.coverage.limitations == []


@pytest.mark.asyncio
async def test_service_multi_page_consistent_filters_and_truncation_at_limit() -> None:
    """Multi-page traversal preserves filters across pages and stops cleanly at max_transfers."""
    settings = _build_settings()
    # 105 incoming transfers across 2 pages (100 + 5) forces 2 cursor-paginated service pages
    page1_transfers = [_raw_eth_transfer(f"in-{i}", 1000 + i) for i in range(100)]
    page2_transfers = [_raw_eth_transfer(f"in-{100 + i}", 1100 + i) for i in range(5)]
    provider = MockIndexedProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=page1_transfers,
                page_key="cursor-p2",
            ),
            "cursor-p2": RawAssetTransferPage(
                transfers=page2_transfers,
                page_key=None,
            ),
        }
    )
    service = WalletActivityService(
        transfer_service=WalletTransferService(provider=provider, settings=settings),
        settings=settings,
    )

    # First verify multi-page complete run when max_transfers=105
    full_result = await service.get_wallet_activity_summary(
        address=CHECKSUM_WALLET,
        direction=TransferDirectionFilter.INCOMING,
        categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
        from_block="200",
        to_block="400",
        order=SortOrder.ASC,
        max_transfers=105,
        exclude_zero_value=False,
    )

    assert full_result.summary.total_transfers == 105
    assert full_result.coverage.pages_fetched == 2
    assert full_result.coverage.is_complete is True
    assert full_result.coverage.is_truncated is False
    assert len(provider.queries) == 2
    for q in provider.queries:
        assert q.to_address == CHECKSUM_WALLET
        assert q.categories == (TransferCategory.EXTERNAL, TransferCategory.ERC20)
        assert q.from_block == "0xc8"
        assert q.to_block == "0x190"
        assert q.order == SortOrder.ASC
        assert q.exclude_zero_value is False

    # Now verify truncation when max_transfers=2
    truncated_result = await service.get_wallet_activity_summary(
        address=CHECKSUM_WALLET,
        direction=TransferDirectionFilter.INCOMING,
        categories=[TransferCategory.EXTERNAL],
        max_transfers=2,
    )
    assert truncated_result.summary.total_transfers == 2
    assert truncated_result.coverage.transfers_analyzed == 2
    assert truncated_result.coverage.max_transfers_limit == 2
    assert truncated_result.coverage.has_more_matching_transfers is True
    assert truncated_result.coverage.is_complete is False
    assert truncated_result.coverage.is_truncated is True
    assert truncated_result.coverage.truncation_reason == "max_transfers_reached"
    assert any("maximum transfer limit" in msg for msg in truncated_result.coverage.limitations)


@pytest.mark.asyncio
async def test_service_missing_next_cursor_with_has_more_raises_error() -> None:
    """Missing next_cursor with has_more=True must not report max-limit truncation."""
    settings = _build_settings()

    class BrokenCursorTransferService:
        async def get_wallet_transfers(self, **_: Any) -> WalletTransfersResponse:
            from datetime import UTC, datetime
            from decimal import Decimal

            return WalletTransfersResponse(
                address=CHECKSUM_WALLET,
                network="base-mainnet",
                chain_id=8453,
                direction=TransferDirectionFilter.INCOMING,
                categories=[TransferCategory.EXTERNAL],
                from_block="0x0",
                to_block="latest",
                order=SortOrder.DESC,
                exclude_zero_value=True,
                limit=10,
                count=1,
                has_more=True,
                next_cursor=None,  # Broken pagination contract!
                transfers=[
                    NormalizedTransfer(
                        unique_id="only-1",
                        hash="0x" + "c" * 64,
                        block_number=100,
                        from_address=COUNTERPARTY,
                        to_address=CHECKSUM_WALLET,
                        direction=TransferDirection.INCOMING,
                        category=TransferCategory.EXTERNAL,
                        value=Decimal("1"),
                        asset="ETH",
                    )
                ],
                provider="broken-mock",
                timestamp=datetime.now(UTC),
            )

    service = WalletActivityService(
        transfer_service=BrokenCursorTransferService(),  # type: ignore[arg-type]
        settings=settings,
    )

    with pytest.raises(IndexedTransferProviderError, match="without a continuation cursor"):
        await service.get_wallet_activity_summary(
            address=CHECKSUM_WALLET,
            max_transfers=10,
        )


@pytest.mark.asyncio
async def test_service_missing_cursor_secret_on_multipage_raises_configuration_error() -> None:
    """Multi-page analysis without TRANSFER_CURSOR_SECRET raises ConfigurationError."""
    settings = _build_settings(transfer_cursor_secret=None)
    page1_transfers = [_raw_eth_transfer(f"in-{i}", 500 - i) for i in range(100)]
    provider = MockIndexedProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=page1_transfers,
                page_key="next-token",
            )
        }
    )
    service = WalletActivityService(
        transfer_service=WalletTransferService(provider=provider, settings=settings),
        settings=settings,
    )

    with pytest.raises(ConfigurationError):
        await service.get_wallet_activity_summary(
            address=CHECKSUM_WALLET,
            direction=TransferDirectionFilter.INCOMING,
            max_transfers=105,
        )


@pytest.mark.asyncio
async def test_service_empty_activity_provider_errors_and_limit_validation() -> None:
    """Service handles empty activity, propagates provider errors, and validates max_transfers."""
    settings = _build_settings(
        default_activity_analysis_max_transfers=25,
        max_activity_analysis_transfers=50,
    )
    empty_provider = MockIndexedProvider()
    service = WalletActivityService(
        transfer_service=WalletTransferService(provider=empty_provider, settings=settings),
        settings=settings,
    )

    # Empty activity
    empty_res = await service.get_wallet_activity_summary(address=CHECKSUM_WALLET)
    assert empty_res.summary.total_transfers == 0
    assert empty_res.coverage.is_complete is True
    assert empty_res.coverage.is_truncated is False

    # Invalid max_transfers values
    for bad_limit in (0, -5, 51, True):
        with pytest.raises(InvalidTransferFilterError):
            await service.get_wallet_activity_summary(
                address=CHECKSUM_WALLET,
                max_transfers=bad_limit,  # type: ignore[arg-type]
            )

    # Upstream rate limit propagation
    rate_service = WalletActivityService(
        transfer_service=WalletTransferService(
            provider=MockIndexedProvider(error=UpstreamRateLimitError()),
            settings=settings,
        ),
        settings=settings,
    )
    with pytest.raises(UpstreamRateLimitError):
        await rate_service.get_wallet_activity_summary(address=CHECKSUM_WALLET)
