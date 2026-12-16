"""Unit tests for deterministic wallet activity calculations and asset identity rules."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from nodara.intelligence.activity import compute_wallet_activity
from nodara.schemas.transfers import (
    NormalizedTransfer,
    TransferCategory,
    TransferDirection,
    TransferMetadata,
)

WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
OTHER_A = "0x1111111111111111111111111111111111111111"
OTHER_B = "0x2222222222222222222222222222222222222222"
USDC_CANONICAL = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
USDC_FAKE = "0x9999999999999999999999999999999999999999"
NFT_CONTRACT = "0x3333333333333333333333333333333333333333"


def _make_transfer(
    *,
    unique_id: str,
    direction: TransferDirection = TransferDirection.INCOMING,
    category: TransferCategory = TransferCategory.EXTERNAL,
    value: Decimal | None = Decimal("1"),
    asset: str | None = "ETH",
    token_address: str | None = None,
    token_decimals: int | None = 18,
    token_id: str | None = None,
    timestamp: datetime | None = datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
    block_number: int = 100,
) -> NormalizedTransfer:
    from_addr = OTHER_A if direction == TransferDirection.INCOMING else WALLET
    to_addr = (
        WALLET if direction in {TransferDirection.INCOMING, TransferDirection.SELF} else OTHER_B
    )
    return NormalizedTransfer(
        unique_id=unique_id,
        hash="0x" + "a" * 64,
        block_number=block_number,
        timestamp=timestamp,
        from_address=from_addr,
        to_address=to_addr,
        direction=direction,
        category=category,
        value=value,
        asset=asset,
        token_address=token_address,
        token_decimals=token_decimals,
        token_id=token_id,
        metadata=TransferMetadata(block_timestamp=timestamp),
    )


def test_compute_wallet_activity_empty_dataset() -> None:
    """Empty transfer sequence produces zeroed counters and empty breakdowns."""
    result = compute_wallet_activity([])

    assert result.summary.total_transfers == 0
    assert result.summary.incoming_count == 0
    assert result.summary.outgoing_count == 0
    assert result.summary.self_count == 0
    assert result.category_breakdown == []
    assert result.asset_flows == []
    assert result.nft_activity == []
    assert result.timeline.first_activity_at is None
    assert result.timeline.last_activity_at is None
    assert result.timeline.distinct_active_days == 0
    assert result.timeline.timestamped_transfers == 0
    assert result.timeline.missing_timestamp_transfers == 0
    assert result.timeline.daily_activity == []
    assert result.unidentified_erc20_transfers == 0


def test_compute_wallet_activity_directions_categories_and_exact_decimals() -> None:
    """Incoming, outgoing, self counts, categories, and exact Decimal volumes are preserved."""
    transfers = [
        _make_transfer(
            unique_id="tx-1",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.EXTERNAL,
            value=Decimal("1.000000000000000001"),
            asset="ETH",
            timestamp=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
        ),
        _make_transfer(
            unique_id="tx-2",
            direction=TransferDirection.OUTGOING,
            category=TransferCategory.EXTERNAL,
            value=Decimal("0.000000000000000002"),
            asset="ETH",
            timestamp=datetime(2026, 12, 11, 14, 0, tzinfo=UTC),
        ),
        _make_transfer(
            unique_id="tx-3",
            direction=TransferDirection.SELF,
            category=TransferCategory.INTERNAL,
            value=Decimal("0.5"),
            asset="ETH",
            timestamp=datetime(2026, 12, 11, 16, 0, tzinfo=UTC),
        ),
    ]

    result = compute_wallet_activity(transfers)

    assert result.summary.total_transfers == 3
    assert result.summary.incoming_count == 1
    assert result.summary.outgoing_count == 1
    assert result.summary.self_count == 1

    cat_map = {c.category: c for c in result.category_breakdown}
    assert set(cat_map.keys()) == {TransferCategory.EXTERNAL, TransferCategory.INTERNAL}
    assert cat_map[TransferCategory.EXTERNAL].total_count == 2
    assert cat_map[TransferCategory.EXTERNAL].incoming_count == 1
    assert cat_map[TransferCategory.EXTERNAL].outgoing_count == 1
    assert cat_map[TransferCategory.INTERNAL].self_count == 1

    flow_map = {f.asset_key: f for f in result.asset_flows}
    ext_flow = flow_map["external:ETH"]
    assert ext_flow.incoming_volume == Decimal("1.000000000000000001")
    assert ext_flow.outgoing_volume == Decimal("0.000000000000000002")
    assert ext_flow.net_flow == Decimal("0.999999999999999999")
    assert ext_flow.model_dump()["net_flow"] == "0.999999999999999999"

    int_flow = flow_map["internal:ETH"]
    assert int_flow.self_volume == Decimal("0.5")
    assert int_flow.net_flow == Decimal("0")


def test_compute_wallet_activity_isolates_same_symbol_different_erc20_contracts() -> None:
    """Two distinct ERC-20 contract addresses sharing the symbol USDC are never combined."""
    transfers = [
        _make_transfer(
            unique_id="usdc-real-1",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.ERC20,
            value=Decimal("100.25"),
            asset="USDC",
            token_address=USDC_CANONICAL,
            token_decimals=6,
        ),
        _make_transfer(
            unique_id="usdc-fake-1",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.ERC20,
            value=Decimal("999999.99"),
            asset="USDC",
            token_address=USDC_FAKE,
            token_decimals=6,
        ),
    ]

    result = compute_wallet_activity(transfers)

    assert len(result.asset_flows) == 2
    by_addr = {flow.token_address: flow for flow in result.asset_flows}
    assert set(by_addr.keys()) == {USDC_CANONICAL, USDC_FAKE}
    assert by_addr[USDC_CANONICAL].incoming_volume == Decimal("100.25")
    assert by_addr[USDC_CANONICAL].asset_identity_status == "verified"
    assert by_addr[USDC_FAKE].incoming_volume == Decimal("999999.99")
    assert by_addr[USDC_FAKE].asset_identity_status == "verified"


def test_compute_wallet_activity_isolates_missing_erc20_contract_addresses() -> None:
    """ERC-20 transfers without a contract address are never merged by symbol and exclude volume."""
    transfers = [
        _make_transfer(
            unique_id="unaddressed-1",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.ERC20,
            value=Decimal("500"),
            asset="USDC",
            token_address=None,
            token_decimals=6,
        ),
        _make_transfer(
            unique_id="unaddressed-2",
            direction=TransferDirection.OUTGOING,
            category=TransferCategory.ERC20,
            value=Decimal("250"),
            asset="USDC",
            token_address=None,
            token_decimals=6,
        ),
    ]

    result = compute_wallet_activity(transfers)

    assert result.summary.total_transfers == 2
    assert result.summary.incoming_count == 1
    assert result.summary.outgoing_count == 1
    assert result.unidentified_erc20_transfers == 2
    assert len(result.asset_flows) == 2

    for flow in result.asset_flows:
        assert flow.token_address is None
        assert flow.asset_identity_status == "missing_contract_address"
        assert flow.incoming_volume == Decimal("0")
        assert flow.outgoing_volume == Decimal("0")
        assert flow.self_volume == Decimal("0")
        assert flow.net_flow == Decimal("0")
        assert flow.valued_transfer_count == 0
        assert flow.unvalued_transfer_count == 1
        assert (flow.incoming_count + flow.outgoing_count + flow.self_count) == 1


def test_compute_wallet_activity_separates_nft_from_fungible_flows() -> None:
    """ERC-721 and ERC-1155 transfers appear in nft_activity and are excluded from asset_flows."""
    transfers = [
        _make_transfer(
            unique_id="nft-721-in",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.ERC721,
            value=None,
            asset="BasePunks",
            token_address=NFT_CONTRACT,
            token_decimals=None,
            token_id="42",
        ),
        _make_transfer(
            unique_id="nft-1155-out",
            direction=TransferDirection.OUTGOING,
            category=TransferCategory.ERC1155,
            value=None,
            asset="BaseItems",
            token_address=NFT_CONTRACT,
            token_decimals=None,
            token_id="7",
        ),
    ]

    result = compute_wallet_activity(transfers)

    assert result.summary.total_transfers == 2
    assert result.asset_flows == []
    assert len(result.nft_activity) == 2
    by_cat = {item.category: item for item in result.nft_activity}
    assert by_cat[TransferCategory.ERC721].incoming_count == 1
    assert by_cat[TransferCategory.ERC721].total_count == 1
    assert by_cat[TransferCategory.ERC1155].outgoing_count == 1
    assert by_cat[TransferCategory.ERC1155].total_count == 1


def test_compute_wallet_activity_timestamps_utc_normalization_and_deduplication() -> None:
    """Timestamps normalize to UTC days, missing timestamps are handled, and duplicates ignored."""
    ist_tz = timezone(timedelta(hours=5, minutes=30))
    # 2026-12-12 02:00 +05:30 == 2026-12-11 20:30 UTC
    ts_utc_dec11 = datetime(2026, 12, 12, 2, 0, tzinfo=ist_tz)
    ts_utc_dec12 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)

    dup_transfer = _make_transfer(
        unique_id="dup-tx",
        direction=TransferDirection.INCOMING,
        category=TransferCategory.EXTERNAL,
        value=Decimal("2"),
        timestamp=ts_utc_dec11,
    )
    transfers = [
        dup_transfer,
        dup_transfer,  # exact duplicate unique_id must not double count
        _make_transfer(
            unique_id="tx-dec12",
            direction=TransferDirection.OUTGOING,
            category=TransferCategory.EXTERNAL,
            value=Decimal("1"),
            timestamp=ts_utc_dec12,
        ),
        _make_transfer(
            unique_id="tx-no-ts",
            direction=TransferDirection.INCOMING,
            category=TransferCategory.EXTERNAL,
            value=Decimal("3"),
            timestamp=None,
        ),
    ]

    result = compute_wallet_activity(transfers)

    assert result.summary.total_transfers == 3
    assert result.summary.incoming_count == 2
    assert result.summary.outgoing_count == 1
    assert result.timeline.timestamped_transfers == 2
    assert result.timeline.missing_timestamp_transfers == 1
    assert result.timeline.distinct_active_days == 2
    assert result.timeline.first_activity_at == datetime(2026, 12, 11, 20, 30, tzinfo=UTC)
    assert result.timeline.last_activity_at == datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    assert [b.date for b in result.timeline.daily_activity] == ["2026-12-11", "2026-12-12"]


def test_compute_wallet_activity_all_missing_timestamps() -> None:
    """When all transfers lack timestamps, distinct_active_days is None."""
    transfers = [
        _make_transfer(unique_id="no-ts-1", timestamp=None),
        _make_transfer(unique_id="no-ts-2", timestamp=None),
    ]

    result = compute_wallet_activity(transfers)

    assert result.summary.total_transfers == 2
    assert result.timeline.timestamped_transfers == 0
    assert result.timeline.missing_timestamp_transfers == 2
    assert result.timeline.first_activity_at is None
    assert result.timeline.last_activity_at is None
    assert result.timeline.distinct_active_days is None
    assert result.timeline.daily_activity == []
