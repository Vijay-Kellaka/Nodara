"""Shared bounded transfer pagination and coverage assembly for intelligence services."""

from collections.abc import Sequence
from dataclasses import dataclass

from nodara.blockchain.transfers import (
    WalletTransferService,
    normalize_block_bound,
    normalize_categories,
    validate_block_range,
)
from nodara.blockchain.wallet import validate_evm_address
from nodara.core.config import Settings
from nodara.core.exceptions import IndexedTransferProviderError, InvalidTransferFilterError
from nodara.schemas.intelligence import AnalysisCoverage
from nodara.schemas.transfers import (
    NormalizedTransfer,
    SortOrder,
    TransferCategory,
    TransferDirectionFilter,
)

MAX_TRANSFER_PAGE_SIZE = 100


@dataclass(frozen=True)
class BoundedTransferBatch:
    """Validated query parameters, deduplicated transfers, and pagination coverage facts."""

    address: str
    direction: TransferDirectionFilter
    categories: list[TransferCategory]
    from_block: str
    to_block: str
    order: SortOrder
    exclude_zero_value: bool
    max_transfers_limit: int
    transfers: list[NormalizedTransfer]
    pages_fetched: int
    has_more_matching_transfers: bool
    is_complete: bool
    is_truncated: bool
    provider: str


def resolve_max_transfers(max_transfers: int | None, settings: Settings) -> int:
    """Validate requested transfer analysis cap against configured server bounds."""
    if max_transfers is None:
        return settings.default_activity_analysis_max_transfers
    if isinstance(max_transfers, bool) or not isinstance(max_transfers, int):
        raise InvalidTransferFilterError("max_transfers must be a positive integer.")
    hard_limit = settings.max_activity_analysis_transfers
    if max_transfers < 1 or max_transfers > hard_limit:
        raise InvalidTransferFilterError(f"max_transfers must be between 1 and {hard_limit}.")
    return max_transfers


async def fetch_bounded_transfers(
    *,
    transfer_service: WalletTransferService,
    settings: Settings,
    address: str,
    direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
    categories: Sequence[TransferCategory] | None = None,
    from_block: str | int | None = None,
    to_block: str | int | None = None,
    order: SortOrder = SortOrder.DESC,
    max_transfers: int | None = None,
    exclude_zero_value: bool = True,
) -> BoundedTransferBatch:
    """Retrieve bounded, deduplicated transfers via WalletTransferService with full metadata."""
    checksum_address = validate_evm_address(address)
    effective_max_transfers = resolve_max_transfers(max_transfers, settings)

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
        page = await transfer_service.get_wallet_transfers(
            address=checksum_address,
            direction=direction_filter,
            categories=canonical_categories,
            from_block=canonical_from_block,
            to_block=canonical_to_block,
            order=order_filter,
            limit=MAX_TRANSFER_PAGE_SIZE,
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

    is_truncated = has_more_matching and len(collected) >= effective_max_transfers
    is_complete = not has_more_matching

    return BoundedTransferBatch(
        address=checksum_address,
        direction=direction_filter,
        categories=canonical_categories,
        from_block=canonical_from_block,
        to_block=canonical_to_block,
        order=order_filter,
        exclude_zero_value=exclude_zero_value,
        max_transfers_limit=effective_max_transfers,
        transfers=collected,
        pages_fetched=pages_fetched,
        has_more_matching_transfers=has_more_matching,
        is_complete=is_complete,
        is_truncated=is_truncated,
        provider=provider_name,
    )


def build_analysis_coverage(
    *,
    batch: BoundedTransferBatch,
    unidentified_erc20_transfers: int,
    total_transfers: int,
    timestamped_transfers: int,
    missing_timestamp_transfers: int,
) -> AnalysisCoverage:
    """Build deterministic AnalysisCoverage and limitations matching Batch 2.4 semantics."""
    limitations: list[str] = []
    if batch.is_truncated:
        limitations.append(
            f"Analysis reached the maximum transfer limit ({batch.max_transfers_limit}); "
            "additional matching transfers exist and were not included."
        )
    if unidentified_erc20_transfers > 0:
        limitations.append(
            f"{unidentified_erc20_transfers} ERC-20 transfer(s) lacked a token "
            "contract address and were isolated with monetary volumes excluded from "
            "aggregation."
        )
    if missing_timestamp_transfers > 0:
        if timestamped_transfers == 0:
            limitations.append(
                "None of the analyzed transfers included block timestamps; "
                "timeline bounds, distinct active days, and daily activity breakdown "
                "are unavailable."
            )
        else:
            limitations.append(
                f"{missing_timestamp_transfers} of "
                f"{total_transfers} analyzed transfers lacked block "
                "timestamps and were excluded from timeline bounds and daily activity buckets."
            )

    return AnalysisCoverage(
        transfers_analyzed=len(batch.transfers),
        pages_fetched=batch.pages_fetched,
        max_transfers_limit=batch.max_transfers_limit,
        has_more_matching_transfers=batch.has_more_matching_transfers,
        is_complete=batch.is_complete,
        is_truncated=batch.is_truncated,
        truncation_reason="max_transfers_reached" if batch.is_truncated else None,
        unidentified_asset_transfers=unidentified_erc20_transfers,
        from_block=batch.from_block,
        to_block=batch.to_block,
        limitations=limitations,
    )
