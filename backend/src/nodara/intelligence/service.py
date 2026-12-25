"""Bounded pagination orchestration service for wallet activity intelligence."""

from collections.abc import Sequence
from datetime import UTC, datetime

from nodara.blockchain.transfers import WalletTransferService
from nodara.core.config import Settings
from nodara.core.logging import get_logger
from nodara.intelligence.activity import compute_wallet_activity
from nodara.intelligence.fetcher import (
    BoundedTransferBatch,
    build_analysis_coverage,
    fetch_bounded_transfers,
    resolve_max_transfers,
)
from nodara.schemas.intelligence import WalletActivitySummaryResponse
from nodara.schemas.transfers import (
    SortOrder,
    TransferCategory,
    TransferDirectionFilter,
)

logger = get_logger(__name__)


class WalletActivityService:
    """Retrieve bounded wallet transfers via WalletTransferService and compute activity metrics."""

    def __init__(
        self,
        *,
        transfer_service: WalletTransferService,
        settings: Settings,
    ) -> None:
        self._transfer_service = transfer_service
        self._settings = settings

    def _resolve_max_transfers(self, max_transfers: int | None) -> int:
        """Validate requested transfer analysis cap against configured server bounds."""
        return resolve_max_transfers(max_transfers, self._settings)

    async def fetch_transfer_batch(
        self,
        *,
        address: str,
        direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
        categories: Sequence[TransferCategory] | None = None,
        from_block: str | int | None = None,
        to_block: str | int | None = None,
        order: SortOrder = SortOrder.DESC,
        max_transfers: int | None = None,
        exclude_zero_value: bool = True,
    ) -> BoundedTransferBatch:
        """Retrieve a single bounded, deduplicated transfer batch for reuse across analyzers."""
        return await fetch_bounded_transfers(
            transfer_service=self._transfer_service,
            settings=self._settings,
            address=address,
            direction=direction,
            categories=categories,
            from_block=from_block,
            to_block=to_block,
            order=order,
            max_transfers=max_transfers,
            exclude_zero_value=exclude_zero_value,
        )

    async def get_wallet_activity_summary(
        self,
        *,
        address: str,
        direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
        categories: Sequence[TransferCategory] | None = None,
        from_block: str | int | None = None,
        to_block: str | int | None = None,
        order: SortOrder = SortOrder.DESC,
        max_transfers: int | None = None,
        exclude_zero_value: bool = True,
        batch: BoundedTransferBatch | None = None,
    ) -> WalletActivitySummaryResponse:
        """Analyze bounded transfer history for a wallet and return deterministic intelligence."""
        resolved_batch = batch or await self.fetch_transfer_batch(
            address=address,
            direction=direction,
            categories=categories,
            from_block=from_block,
            to_block=to_block,
            order=order,
            max_transfers=max_transfers,
            exclude_zero_value=exclude_zero_value,
        )
        batch = resolved_batch

        computation = compute_wallet_activity(batch.transfers)
        coverage = build_analysis_coverage(
            batch=batch,
            unidentified_erc20_transfers=computation.unidentified_erc20_transfers,
            total_transfers=computation.summary.total_transfers,
            timestamped_transfers=computation.timeline.timestamped_transfers,
            missing_timestamp_transfers=computation.timeline.missing_timestamp_transfers,
        )

        logger.info(
            "Computed Base Mainnet wallet activity summary",
            extra={
                "network": self._settings.default_network,
                "chain_id": self._settings.default_chain_id,
                "direction": batch.direction.value,
                "transfers_analyzed": coverage.transfers_analyzed,
                "pages_fetched": coverage.pages_fetched,
                "is_complete": coverage.is_complete,
                "is_truncated": coverage.is_truncated,
                "provider": batch.provider,
            },
        )

        return WalletActivitySummaryResponse(
            address=batch.address,
            network=self._settings.default_network,
            chain_id=self._settings.default_chain_id,
            direction=batch.direction,
            categories=batch.categories,
            from_block=batch.from_block,
            to_block=batch.to_block,
            order=batch.order,
            exclude_zero_value=batch.exclude_zero_value,
            summary=computation.summary,
            category_breakdown=computation.category_breakdown,
            asset_flows=computation.asset_flows,
            nft_activity=computation.nft_activity,
            timeline=computation.timeline,
            coverage=coverage,
            provider=batch.provider,
            timestamp=datetime.now(UTC),
        )
