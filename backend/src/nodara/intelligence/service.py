"""Bounded pagination orchestration service for wallet activity intelligence."""

from collections.abc import Sequence
from datetime import UTC, datetime

from nodara.blockchain.transfers import (
    WalletTransferService,
    normalize_block_bound,
    normalize_categories,
    validate_block_range,
)
from nodara.blockchain.wallet import validate_evm_address
from nodara.core.config import Settings
from nodara.core.exceptions import IndexedTransferProviderError, InvalidTransferFilterError
from nodara.core.logging import get_logger
from nodara.intelligence.activity import compute_wallet_activity
from nodara.schemas.intelligence import AnalysisCoverage, WalletActivitySummaryResponse
from nodara.schemas.transfers import (
    NormalizedTransfer,
    SortOrder,
    TransferCategory,
    TransferDirectionFilter,
)

logger = get_logger(__name__)

_MAX_TRANSFER_PAGE_SIZE = 100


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
        if max_transfers is None:
            return self._settings.default_activity_analysis_max_transfers
        if isinstance(max_transfers, bool) or not isinstance(max_transfers, int):
            raise InvalidTransferFilterError("max_transfers must be a positive integer.")
        hard_limit = self._settings.max_activity_analysis_transfers
        if max_transfers < 1 or max_transfers > hard_limit:
            raise InvalidTransferFilterError(f"max_transfers must be between 1 and {hard_limit}.")
        return max_transfers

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
    ) -> WalletActivitySummaryResponse:
        """Analyze bounded transfer history for a wallet and return deterministic intelligence."""
        checksum_address = validate_evm_address(address)
        effective_max_transfers = self._resolve_max_transfers(max_transfers)

        direction_filter = TransferDirectionFilter(direction)
        order_filter = SortOrder(order)
        canonical_categories = normalize_categories(categories)
        canonical_from_block = normalize_block_bound(
            from_block,
            default="0x0",
            field_name="from_block",
        )
        canonical_to_block = normalize_block_bound(
            to_block,
            default="latest",
            field_name="to_block",
        )
        validate_block_range(canonical_from_block, canonical_to_block)

        collected: list[NormalizedTransfer] = []
        seen_ids: set[str] = set()
        cursor: str | None = None
        pages_fetched = 0
        has_more_matching = False
        provider_name = ""

        while len(collected) < effective_max_transfers:
            page = await self._transfer_service.get_wallet_transfers(
                address=checksum_address,
                direction=direction_filter,
                categories=canonical_categories,
                from_block=canonical_from_block,
                to_block=canonical_to_block,
                order=order_filter,
                limit=_MAX_TRANSFER_PAGE_SIZE,
                cursor=cursor,
                exclude_zero_value=exclude_zero_value,
            )
            pages_fetched += 1
            provider_name = page.provider

            skipped_due_to_limit = False
            for item in page.transfers:
                if item.unique_id not in seen_ids:
                    if len(collected) >= effective_max_transfers:
                        skipped_due_to_limit = True
                        break
                    seen_ids.add(item.unique_id)
                    collected.append(item)

            has_more_matching = page.has_more or skipped_due_to_limit
            if not has_more_matching:
                break
            if len(collected) >= effective_max_transfers:
                break
            if page.next_cursor is None:
                raise IndexedTransferProviderError(
                    "Indexed transfer pagination reported additional matching transfers "
                    "without a continuation cursor."
                )
            cursor = page.next_cursor

        computation = compute_wallet_activity(collected)
        is_truncated = has_more_matching and len(collected) >= effective_max_transfers
        is_complete = not has_more_matching

        limitations: list[str] = []
        if is_truncated:
            limitations.append(
                f"Analysis reached the maximum transfer limit ({effective_max_transfers}); "
                "additional matching transfers exist and were not included."
            )
        if computation.unidentified_erc20_transfers > 0:
            limitations.append(
                f"{computation.unidentified_erc20_transfers} ERC-20 transfer(s) lacked a token "
                "contract address and were isolated with monetary volumes excluded from "
                "aggregation."
            )
        if computation.timeline.missing_timestamp_transfers > 0:
            if computation.timeline.timestamped_transfers == 0:
                limitations.append(
                    "None of the analyzed transfers included block timestamps; "
                    "timeline bounds, distinct active days, and daily activity breakdown "
                    "are unavailable."
                )
            else:
                limitations.append(
                    f"{computation.timeline.missing_timestamp_transfers} of "
                    f"{computation.summary.total_transfers} analyzed transfers lacked block "
                    "timestamps and were excluded from timeline bounds and daily activity buckets."
                )

        coverage = AnalysisCoverage(
            transfers_analyzed=len(collected),
            pages_fetched=pages_fetched,
            max_transfers_limit=effective_max_transfers,
            has_more_matching_transfers=has_more_matching,
            is_complete=is_complete,
            is_truncated=is_truncated,
            truncation_reason="max_transfers_reached" if is_truncated else None,
            unidentified_asset_transfers=computation.unidentified_erc20_transfers,
            from_block=canonical_from_block,
            to_block=canonical_to_block,
            limitations=limitations,
        )

        logger.info(
            "Computed Base Mainnet wallet activity summary",
            extra={
                "network": self._settings.default_network,
                "chain_id": self._settings.default_chain_id,
                "direction": direction_filter.value,
                "transfers_analyzed": coverage.transfers_analyzed,
                "pages_fetched": coverage.pages_fetched,
                "is_complete": coverage.is_complete,
                "is_truncated": coverage.is_truncated,
                "provider": provider_name,
            },
        )

        return WalletActivitySummaryResponse(
            address=checksum_address,
            network=self._settings.default_network,
            chain_id=self._settings.default_chain_id,
            direction=direction_filter,
            categories=canonical_categories,
            from_block=canonical_from_block,
            to_block=canonical_to_block,
            order=order_filter,
            exclude_zero_value=exclude_zero_value,
            summary=computation.summary,
            category_breakdown=computation.category_breakdown,
            asset_flows=computation.asset_flows,
            nft_activity=computation.nft_activity,
            timeline=computation.timeline,
            coverage=coverage,
            provider=provider_name,
            timestamp=datetime.now(UTC),
        )
