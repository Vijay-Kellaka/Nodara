"""Pure deterministic wallet activity calculations over normalized transfer records."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import MAX_PREC, Decimal, localcontext
from typing import Literal

from nodara.schemas.intelligence import (
    ActivityTotals,
    AssetVolumeSummary,
    CategoryActivitySummary,
    DailyActivityBucket,
    NftActivitySummary,
    TimelineSummary,
)
from nodara.schemas.transfers import (
    DEFAULT_TRANSFER_CATEGORIES,
    NormalizedTransfer,
    TransferCategory,
    TransferDirection,
)

_CATEGORY_ORDER: dict[TransferCategory, int] = {
    category: idx for idx, category in enumerate(DEFAULT_TRANSFER_CATEGORIES)
}

_FUNGIBLE_CATEGORIES = frozenset(
    {
        TransferCategory.EXTERNAL,
        TransferCategory.INTERNAL,
        TransferCategory.ERC20,
    }
)


@dataclass(frozen=True)
class _DirectionCounter:
    incoming: int = 0
    outgoing: int = 0
    self_tx: int = 0

    @property
    def total(self) -> int:
        return self.incoming + self.outgoing + self.self_tx

    def record(self, direction: TransferDirection) -> "_DirectionCounter":
        if direction == TransferDirection.INCOMING:
            return _DirectionCounter(
                incoming=self.incoming + 1,
                outgoing=self.outgoing,
                self_tx=self.self_tx,
            )
        if direction == TransferDirection.OUTGOING:
            return _DirectionCounter(
                incoming=self.incoming,
                outgoing=self.outgoing + 1,
                self_tx=self.self_tx,
            )
        return _DirectionCounter(
            incoming=self.incoming,
            outgoing=self.outgoing,
            self_tx=self.self_tx + 1,
        )


@dataclass
class _AssetAccumulator:
    asset_key: str
    asset_identity_status: Literal["verified", "missing_contract_address"]
    category: Literal[
        TransferCategory.EXTERNAL,
        TransferCategory.INTERNAL,
        TransferCategory.ERC20,
    ]
    symbol: str | None
    token_address: str | None
    token_decimals: int | None
    incoming_count: int = 0
    outgoing_count: int = 0
    self_count: int = 0
    valued_transfer_count: int = 0
    unvalued_transfer_count: int = 0
    incoming_volume: Decimal = Decimal("0")
    outgoing_volume: Decimal = Decimal("0")
    self_volume: Decimal = Decimal("0")


@dataclass
class _NftAccumulator:
    category: Literal[
        TransferCategory.ERC721,
        TransferCategory.ERC1155,
    ]
    collection_name: str | None
    token_address: str | None
    incoming_count: int = 0
    outgoing_count: int = 0
    self_count: int = 0


@dataclass(frozen=True)
class WalletActivityComputation:
    """Deterministic analytical breakdown produced from normalized transfers."""

    summary: ActivityTotals
    category_breakdown: list[CategoryActivitySummary]
    asset_flows: list[AssetVolumeSummary]
    nft_activity: list[NftActivitySummary]
    timeline: TimelineSummary
    unidentified_erc20_transfers: int = 0


def _resolve_fungible_asset_identity(
    transfer: NormalizedTransfer,
) -> tuple[
    str,
    Literal["verified", "missing_contract_address"],
    Literal[TransferCategory.EXTERNAL, TransferCategory.INTERNAL, TransferCategory.ERC20],
    str | None,
    str | None,
    int | None,
]:
    """Build a collision-free asset identity so distinct or unverified tokens are never merged."""
    if transfer.category == TransferCategory.EXTERNAL:
        symbol = transfer.asset or "ETH"
        decimals = transfer.token_decimals if transfer.token_decimals is not None else 18
        return ("external:ETH", "verified", TransferCategory.EXTERNAL, symbol, None, decimals)

    if transfer.category == TransferCategory.INTERNAL:
        symbol = transfer.asset or "ETH"
        decimals = transfer.token_decimals if transfer.token_decimals is not None else 18
        return ("internal:ETH", "verified", TransferCategory.INTERNAL, symbol, None, decimals)

    if transfer.token_address is not None:
        return (
            f"erc20:{transfer.token_address.lower()}",
            "verified",
            TransferCategory.ERC20,
            transfer.asset,
            transfer.token_address,
            transfer.token_decimals,
        )

    # Never aggregate ERC-20 tokens by symbol when contract identity is missing.
    # Isolate each unaddressed transfer record by unique_id and exclude monetary volume.
    return (
        f"erc20:unidentified:{transfer.unique_id}",
        "missing_contract_address",
        TransferCategory.ERC20,
        transfer.asset,
        None,
        transfer.token_decimals,
    )


def _resolve_nft_identity(
    transfer: NormalizedTransfer,
) -> tuple[
    str,
    Literal[TransferCategory.ERC721, TransferCategory.ERC1155],
    str | None,
    str | None,
]:
    """Build a collection-level NFT key separate from fungible monetary flows."""
    nft_category: Literal[TransferCategory.ERC721, TransferCategory.ERC1155] = (
        TransferCategory.ERC721
        if transfer.category == TransferCategory.ERC721
        else TransferCategory.ERC1155
    )
    if transfer.token_address is not None:
        return (
            f"{nft_category.value}:{transfer.token_address.lower()}",
            nft_category,
            transfer.asset,
            transfer.token_address,
        )
    return (
        f"{nft_category.value}:unidentified:{transfer.unique_id}",
        nft_category,
        transfer.asset,
        None,
    )


def compute_wallet_activity(
    transfers: Sequence[NormalizedTransfer],
) -> WalletActivityComputation:
    """Compute deterministic wallet activity summaries and breakdowns from normalized transfers."""
    seen_ids: set[str] = set()
    deduplicated: list[NormalizedTransfer] = []
    for item in transfers:
        if item.unique_id not in seen_ids:
            seen_ids.add(item.unique_id)
            deduplicated.append(item)

    overall = _DirectionCounter()
    category_counts: dict[TransferCategory, _DirectionCounter] = {}
    asset_accumulators: dict[str, _AssetAccumulator] = {}
    nft_accumulators: dict[str, _NftAccumulator] = {}
    daily_counts: dict[str, _DirectionCounter] = {}
    utc_timestamps: list[datetime] = []
    missing_timestamp_count = 0
    unidentified_erc20_count = 0

    with localcontext() as ctx:
        ctx.prec = MAX_PREC
        for transfer in deduplicated:
            overall = overall.record(transfer.direction)

            cat_counter = category_counts.get(transfer.category, _DirectionCounter())
            category_counts[transfer.category] = cat_counter.record(transfer.direction)

            if transfer.category in _FUNGIBLE_CATEGORIES:
                (
                    asset_key,
                    identity_status,
                    fungible_cat,
                    symbol,
                    token_addr,
                    token_decimals,
                ) = _resolve_fungible_asset_identity(transfer)
                if identity_status == "missing_contract_address":
                    unidentified_erc20_count += 1

                acc = asset_accumulators.get(asset_key)
                if acc is None:
                    acc = _AssetAccumulator(
                        asset_key=asset_key,
                        asset_identity_status=identity_status,
                        category=fungible_cat,
                        symbol=symbol,
                        token_address=token_addr,
                        token_decimals=token_decimals,
                    )
                    asset_accumulators[asset_key] = acc
                else:
                    if acc.symbol is None and symbol is not None:
                        acc.symbol = symbol
                    if acc.token_decimals is None and token_decimals is not None:
                        acc.token_decimals = token_decimals

                if transfer.direction == TransferDirection.INCOMING:
                    acc.incoming_count += 1
                elif transfer.direction == TransferDirection.OUTGOING:
                    acc.outgoing_count += 1
                else:
                    acc.self_count += 1

                if (
                    identity_status == "verified"
                    and transfer.value is not None
                    and transfer.value.is_finite()
                ):
                    acc.valued_transfer_count += 1
                    if transfer.direction == TransferDirection.INCOMING:
                        acc.incoming_volume += transfer.value
                    elif transfer.direction == TransferDirection.OUTGOING:
                        acc.outgoing_volume += transfer.value
                    else:
                        acc.self_volume += transfer.value
                else:
                    acc.unvalued_transfer_count += 1
            else:
                nft_key, nft_cat, collection_name, nft_addr = _resolve_nft_identity(transfer)
                nft_acc = nft_accumulators.get(nft_key)
                if nft_acc is None:
                    nft_acc = _NftAccumulator(
                        category=nft_cat,
                        collection_name=collection_name,
                        token_address=nft_addr,
                    )
                    nft_accumulators[nft_key] = nft_acc
                elif nft_acc.collection_name is None and collection_name is not None:
                    nft_acc.collection_name = collection_name

                if transfer.direction == TransferDirection.INCOMING:
                    nft_acc.incoming_count += 1
                elif transfer.direction == TransferDirection.OUTGOING:
                    nft_acc.outgoing_count += 1
                else:
                    nft_acc.self_count += 1

            if transfer.timestamp is not None:
                ts_utc = (
                    transfer.timestamp.replace(tzinfo=UTC)
                    if transfer.timestamp.tzinfo is None
                    else transfer.timestamp.astimezone(UTC)
                )
                utc_timestamps.append(ts_utc)
                day_key = ts_utc.date().isoformat()
                day_counter = daily_counts.get(day_key, _DirectionCounter())
                daily_counts[day_key] = day_counter.record(transfer.direction)
            else:
                missing_timestamp_count += 1

        asset_flows: list[AssetVolumeSummary] = []
        for acc in sorted(
            asset_accumulators.values(),
            key=lambda item: (
                0 if item.asset_identity_status == "verified" else 1,
                -(item.incoming_count + item.outgoing_count + item.self_count),
                item.asset_key,
            ),
        ):
            net_flow = acc.incoming_volume - acc.outgoing_volume
            asset_flows.append(
                AssetVolumeSummary(
                    asset_key=acc.asset_key,
                    asset_identity_status=acc.asset_identity_status,
                    category=acc.category,
                    symbol=acc.symbol,
                    token_address=acc.token_address,
                    token_decimals=acc.token_decimals,
                    incoming_count=acc.incoming_count,
                    outgoing_count=acc.outgoing_count,
                    self_count=acc.self_count,
                    valued_transfer_count=acc.valued_transfer_count,
                    unvalued_transfer_count=acc.unvalued_transfer_count,
                    incoming_volume=acc.incoming_volume,
                    outgoing_volume=acc.outgoing_volume,
                    self_volume=acc.self_volume,
                    net_flow=net_flow,
                )
            )

    category_breakdown = [
        CategoryActivitySummary(
            category=category,
            total_count=counter.total,
            incoming_count=counter.incoming,
            outgoing_count=counter.outgoing,
            self_count=counter.self_tx,
        )
        for category, counter in sorted(
            category_counts.items(),
            key=lambda pair: _CATEGORY_ORDER[pair[0]],
        )
    ]

    nft_activity = [
        NftActivitySummary(
            category=item.category,
            collection_name=item.collection_name,
            token_address=item.token_address,
            incoming_count=item.incoming_count,
            outgoing_count=item.outgoing_count,
            self_count=item.self_count,
            total_count=item.incoming_count + item.outgoing_count + item.self_count,
        )
        for item in sorted(
            nft_accumulators.values(),
            key=lambda nft: (
                -(nft.incoming_count + nft.outgoing_count + nft.self_count),
                nft.category.value,
                nft.token_address or "",
                nft.collection_name or "",
            ),
        )
    ]

    daily_activity = [
        DailyActivityBucket(
            date=day_str,
            total_count=counter.total,
            incoming_count=counter.incoming,
            outgoing_count=counter.outgoing,
            self_count=counter.self_tx,
        )
        for day_str, counter in sorted(daily_counts.items(), key=lambda pair: pair[0])
    ]

    timestamped_count = len(utc_timestamps)
    if overall.total == 0:
        first_ts: datetime | None = None
        last_ts: datetime | None = None
        distinct_days: int | None = 0
    elif timestamped_count == 0:
        first_ts = None
        last_ts = None
        distinct_days = None
    else:
        first_ts = min(utc_timestamps)
        last_ts = max(utc_timestamps)
        distinct_days = len(daily_activity)

    timeline = TimelineSummary(
        first_activity_at=first_ts,
        last_activity_at=last_ts,
        distinct_active_days=distinct_days,
        timestamped_transfers=timestamped_count,
        missing_timestamp_transfers=missing_timestamp_count,
        daily_activity=daily_activity,
    )

    summary = ActivityTotals(
        total_transfers=overall.total,
        incoming_count=overall.incoming,
        outgoing_count=overall.outgoing,
        self_count=overall.self_tx,
    )

    return WalletActivityComputation(
        summary=summary,
        category_breakdown=category_breakdown,
        asset_flows=asset_flows,
        nft_activity=nft_activity,
        timeline=timeline,
        unidentified_erc20_transfers=unidentified_erc20_count,
    )
