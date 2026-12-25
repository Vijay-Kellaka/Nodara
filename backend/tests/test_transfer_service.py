"""Unit tests for transfer normalization, direction classification, cursor codec, and service."""

import base64
import hashlib
import hmac
import json
from decimal import Decimal
from typing import Any

import pytest

from nodara.blockchain.base import IndexedTransferProvider
from nodara.blockchain.transfers import (
    MAX_CURSOR_LENGTH,
    TransferCursorCodec,
    WalletTransferService,
    classify_transfer_direction,
    normalize_raw_transfer,
)
from nodara.core.config import Settings
from nodara.core.exceptions import (
    ConfigurationError,
    CursorQueryMismatchError,
    IndexedTransferProviderError,
    InvalidCursorError,
    InvalidTransferFilterError,
    TransferOrderingResolutionError,
)
from nodara.schemas.transfers import (
    AssetTransferQuery,
    RawAssetTransferPage,
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
)

WALLET_LOWER = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
WALLET_CHECKSUM = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
COUNTERPARTY = "0x1111111111111111111111111111111111111111"
TOKEN_CONTRACT = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
TOKEN_CONTRACT_CHECKSUM = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
SECOND_TOKEN_CONTRACT = "0xfde4c96c8593536e31f229ea8f37b2ada2699bb2"


class StubIndexedTransferProvider(IndexedTransferProvider):
    """Deterministic stub provider simulating multi-page incoming and outgoing streams."""

    def __init__(
        self,
        *,
        incoming_pages: dict[str | None, RawAssetTransferPage] | None = None,
        outgoing_pages: dict[str | None, RawAssetTransferPage] | None = None,
    ) -> None:
        self.incoming_pages = incoming_pages or {}
        self.outgoing_pages = outgoing_pages or {}
        self.queries: list[AssetTransferQuery] = []

    @property
    def provider_name(self) -> str:
        return "stub-indexed-provider"

    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        self.queries.append(query)
        if query.to_address is not None:
            return self.incoming_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        if query.from_address is not None:
            return self.outgoing_pages.get(query.page_key, RawAssetTransferPage(transfers=[]))
        return RawAssetTransferPage(transfers=[])


def _make_raw_tx(
    *,
    tx_hash: str,
    block_num: int,
    from_addr: str,
    to_addr: str | None,
    category: str = "external",
    raw_value_hex: str | None = "0xde0b6b3a7640000",
    raw_decimal_hex: str | None = "0x12",
    asset: str | None = "ETH",
    token_addr: str | None = None,
    token_id: str | None = None,
    erc1155_metadata: list[dict[str, str]] | None = None,
    timestamp: str | None = "2026-12-10T12:00:00Z",
    unique_id: str | None = None,
) -> dict[str, Any]:
    raw_contract: dict[str, Any] = {}
    if raw_value_hex is not None:
        raw_contract["value"] = raw_value_hex
    if raw_decimal_hex is not None:
        raw_contract["decimal"] = raw_decimal_hex
    if token_addr is not None:
        raw_contract["address"] = token_addr

    entry: dict[str, Any] = {
        "hash": tx_hash,
        "blockNum": hex(block_num),
        "from": from_addr,
        "to": to_addr,
        "category": category,
        "asset": asset,
        "rawContract": raw_contract,
    }
    if unique_id is not None:
        entry["uniqueId"] = unique_id
    if token_id is not None:
        entry["tokenId"] = token_id
    if erc1155_metadata is not None:
        entry["erc1155Metadata"] = erc1155_metadata
    if timestamp is not None:
        entry["metadata"] = {"blockTimestamp": timestamp}
    return entry


def _sign_raw_cursor_obj(secret: str, obj: dict[str, Any]) -> str:
    canonical_json = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(canonical_json).rstrip(b"=").decode("ascii")
    digest = hmac.new(
        secret.encode("utf-8"),
        b"NODARA:transfer-cursor:v1:" + payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    sig_b64 = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"v1.{payload_b64}.{sig_b64}"


def test_direction_classification_handles_incoming_outgoing_and_self() -> None:
    """Direction classification compares addresses case-insensitively and detects self-transfers."""
    assert (
        classify_transfer_direction(
            wallet_address=WALLET_CHECKSUM,
            from_address=COUNTERPARTY,
            to_address=WALLET_LOWER,
        )
        == TransferDirection.INCOMING
    )
    assert (
        classify_transfer_direction(
            wallet_address=WALLET_LOWER,
            from_address=WALLET_CHECKSUM,
            to_address=COUNTERPARTY,
        )
        == TransferDirection.OUTGOING
    )
    assert (
        classify_transfer_direction(
            wallet_address=WALLET_LOWER,
            from_address=WALLET_CHECKSUM,
            to_address=WALLET_LOWER,
        )
        == TransferDirection.SELF
    )


def test_normalize_raw_transfer_precision_and_asset_types() -> None:
    """Normalization preserves exact Decimal precision across token types and missing metadata."""
    erc20_raw = _make_raw_tx(
        tx_hash="0x" + "1" * 64,
        block_num=25_000_001,
        from_addr=COUNTERPARTY,
        to_addr=WALLET_LOWER,
        category="erc20",
        raw_value_hex=hex(123_456_789_012_345_678_901_234_567),
        raw_decimal_hex="0x6",
        asset="USDC",
        token_addr=TOKEN_CONTRACT,
        timestamp=None,
    )
    norm_erc20 = normalize_raw_transfer(erc20_raw, wallet_address=WALLET_CHECKSUM)
    assert norm_erc20.direction == TransferDirection.INCOMING
    assert norm_erc20.category == TransferCategory.ERC20
    assert norm_erc20.token_address == TOKEN_CONTRACT_CHECKSUM
    assert norm_erc20.token_decimals == 6
    assert norm_erc20.value == Decimal("123456789012345678901.234567")
    assert norm_erc20.timestamp is None
    assert norm_erc20.metadata.block_timestamp is None

    erc721_raw = _make_raw_tx(
        tx_hash="0x" + "2" * 64,
        block_num=25_000_002,
        from_addr=WALLET_LOWER,
        to_addr=COUNTERPARTY,
        category="erc721",
        raw_value_hex=None,
        raw_decimal_hex=None,
        asset="BASEPUNK",
        token_addr=TOKEN_CONTRACT,
        token_id="0x2a",
    )
    norm_erc721 = normalize_raw_transfer(erc721_raw, wallet_address=WALLET_CHECKSUM)
    assert norm_erc721.direction == TransferDirection.OUTGOING
    assert norm_erc721.token_id == "42"
    assert norm_erc721.value is None

    erc1155_raw = _make_raw_tx(
        tx_hash="0x" + "3" * 64,
        block_num=25_000_003,
        from_addr=WALLET_LOWER,
        to_addr=WALLET_CHECKSUM,
        category="erc1155",
        raw_value_hex=None,
        raw_decimal_hex=None,
        asset="ITEM",
        token_addr=TOKEN_CONTRACT,
        erc1155_metadata=[
            {"tokenId": "0x1", "value": "0x5"},
            {"tokenId": "0x2", "value": "0xa"},
        ],
    )
    norm_erc1155 = normalize_raw_transfer(erc1155_raw, wallet_address=WALLET_CHECKSUM)
    assert norm_erc1155.direction == TransferDirection.SELF
    assert norm_erc1155.erc1155_metadata is not None
    assert len(norm_erc1155.erc1155_metadata) == 2
    assert norm_erc1155.erc1155_metadata[1].token_id == "2"
    assert norm_erc1155.erc1155_metadata[1].value == "10"


def test_normalize_raw_transfer_fallback_unique_id_avoids_token_collisions() -> None:
    """Distinct token contracts or ERC-1155 batches in one tx produce distinct unique_ids."""
    shared_hash = "0x" + "7" * 64
    tx_usdc = normalize_raw_transfer(
        _make_raw_tx(
            tx_hash=shared_hash,
            block_num=25_000_100,
            from_addr=COUNTERPARTY,
            to_addr=WALLET_CHECKSUM,
            category="erc20",
            raw_value_hex="0x64",
            raw_decimal_hex="0x6",
            asset="USDC",
            token_addr=TOKEN_CONTRACT,
            unique_id=None,
        ),
        wallet_address=WALLET_CHECKSUM,
    )
    tx_usdt = normalize_raw_transfer(
        _make_raw_tx(
            tx_hash=shared_hash,
            block_num=25_000_100,
            from_addr=COUNTERPARTY,
            to_addr=WALLET_CHECKSUM,
            category="erc20",
            raw_value_hex="0x64",
            raw_decimal_hex="0x6",
            asset="USDT",
            token_addr=SECOND_TOKEN_CONTRACT,
            unique_id=None,
        ),
        wallet_address=WALLET_CHECKSUM,
    )
    assert tx_usdc.unique_id != tx_usdt.unique_id


def test_normalize_raw_transfer_rejects_malformed_and_boundary_records() -> None:
    """Invalid hashes, decimals, exponents, negative values, token IDs, and symbols are rejected."""
    with pytest.raises(IndexedTransferProviderError):
        normalize_raw_transfer({"hash": "0x123"}, wallet_address=WALLET_CHECKSUM)

    with pytest.raises(IndexedTransferProviderError):
        normalize_raw_transfer(
            {
                "hash": "0x" + "a" * 64,
                "blockNum": "not-hex",
                "from": WALLET_CHECKSUM,
                "to": COUNTERPARTY,
                "category": "external",
            },
            wallet_address=WALLET_CHECKSUM,
        )

    # Excessively large rawContract.decimal (> 78) rejected
    with pytest.raises(IndexedTransferProviderError):
        normalize_raw_transfer(
            _make_raw_tx(
                tx_hash="0x" + "b" * 64,
                block_num=100,
                from_addr=COUNTERPARTY,
                to_addr=WALLET_CHECKSUM,
                category="erc20",
                raw_value_hex="0x1",
                raw_decimal_hex=hex(100),
            ),
            wallet_address=WALLET_CHECKSUM,
        )

    # Negative value or huge exponent rejected
    for bad_val in ("-1.5", "1e500", "NaN", "Infinity"):
        with pytest.raises(IndexedTransferProviderError):
            normalize_raw_transfer(
                {
                    "hash": "0x" + "c" * 64,
                    "blockNum": "0x10",
                    "from": COUNTERPARTY,
                    "to": WALLET_CHECKSUM,
                    "category": "external",
                    "value": bad_val,
                },
                wallet_address=WALLET_CHECKSUM,
            )

    # Token ID exceeding uint256 max rejected
    with pytest.raises(IndexedTransferProviderError):
        normalize_raw_transfer(
            _make_raw_tx(
                tx_hash="0x" + "d" * 64,
                block_num=100,
                from_addr=COUNTERPARTY,
                to_addr=WALLET_CHECKSUM,
                category="erc721",
                raw_value_hex=None,
                raw_decimal_hex=None,
                token_id=hex(1 << 256),
            ),
            wallet_address=WALLET_CHECKSUM,
        )

    # Control characters in asset symbol rejected
    with pytest.raises(IndexedTransferProviderError):
        normalize_raw_transfer(
            _make_raw_tx(
                tx_hash="0x" + "e" * 64,
                block_num=100,
                from_addr=COUNTERPARTY,
                to_addr=WALLET_CHECKSUM,
                asset="ETH\nEVIL",
            ),
            wallet_address=WALLET_CHECKSUM,
        )


def test_cursor_codec_security_tampering_binding_and_carry_over() -> None:
    """HMAC cursor codec validates signatures, lengths, query bindings, and carry-over items."""
    secret = "super-secret-hmac-signing-key"
    codec = TransferCursorCodec(secret=secret)
    sample_transfer = normalize_raw_transfer(
        _make_raw_tx(
            tx_hash="0x" + "4" * 64,
            block_num=25_000_010,
            from_addr=COUNTERPARTY,
            to_addr=WALLET_CHECKSUM,
            unique_id="tx-carry-4",
        ),
        wallet_address=WALLET_CHECKSUM,
    )

    cursor = codec.encode(
        network="base-mainnet",
        chain_id=8453,
        wallet=WALLET_CHECKSUM,
        direction=TransferDirectionFilter.BOTH,
        categories=[TransferCategory.ERC20, TransferCategory.EXTERNAL],
        from_block="0x10",
        to_block="0x2000000",
        order=SortOrder.DESC,
        exclude_zero_value=True,
        in_page_key="in-k2",
        in_exhausted=False,
        in_frontier_block=25_000_005,
        out_page_key=None,
        out_exhausted=True,
        out_frontier_block=None,
        last_emitted_block=25_000_012,
        boundary_ids=["tx-prev-1"],
        carry_over=[sample_transfer],
    )

    decoded = codec.decode_and_verify(
        cursor,
        network="base-mainnet",
        chain_id=8453,
        wallet=WALLET_CHECKSUM,
        direction=TransferDirectionFilter.BOTH,
        categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
        from_block="0x10",
        to_block="0x2000000",
        order=SortOrder.DESC,
        exclude_zero_value=True,
    )
    assert decoded.in_page_key == "in-k2"
    assert decoded.out_exhausted is True
    assert decoded.last_emitted_block == 25_000_012
    assert decoded.boundary_ids == ["tx-prev-1"]
    assert len(decoded.carry_over) == 1
    assert decoded.carry_over[0].unique_id == sample_transfer.unique_id

    # Tampered signature rejected
    tampered_sig = cursor[:-1] + ("A" if cursor[-1] != "A" else "B")
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            tampered_sig,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
            from_block="0x10",
            to_block="0x2000000",
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Non-ASCII signature raises controlled InvalidCursorError (never UnicodeEncodeError)
    parts = cursor.split(".")
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            f"{parts[0]}.{parts[1]}.éééé",
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
            from_block="0x10",
            to_block="0x2000000",
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Malformed Base64 rejected
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            f"{parts[0]}.not*valid*b64.{parts[2]}",
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
            from_block="0x10",
            to_block="0x2000000",
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Oversized cursor rejected before decoding
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            "v1." + ("a" * (MAX_CURSOR_LENGTH + 10)) + ".sig",
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
            from_block="0x10",
            to_block="0x2000000",
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Query mismatches (wallet, chain_id, direction, categories, order, bounds, zero-value)
    for override_kwargs in (
        {"wallet": COUNTERPARTY},
        {"network": "base-sepolia"},
        {"chain_id": 84532},
        {"direction": TransferDirectionFilter.INCOMING},
        {"categories": [TransferCategory.EXTERNAL]},
        {"order": SortOrder.ASC},
        {"from_block": "0x20"},
        {"to_block": "latest"},
        {"exclude_zero_value": False},
    ):
        call_kwargs: dict[str, Any] = {
            "network": "base-mainnet",
            "chain_id": 8453,
            "wallet": WALLET_CHECKSUM,
            "direction": TransferDirectionFilter.BOTH,
            "categories": [TransferCategory.EXTERNAL, TransferCategory.ERC20],
            "from_block": "0x10",
            "to_block": "0x2000000",
            "order": SortOrder.DESC,
            "exclude_zero_value": True,
        }
        call_kwargs.update(override_kwargs)
        with pytest.raises(CursorQueryMismatchError):
            codec.decode_and_verify(cursor, **call_kwargs)

    # Signed payloads with extra keys, wrong types, inconsistent state, or invalid carry-over
    base_signed_obj: dict[str, Any] = {
        "v": 1,
        "network": "base-mainnet",
        "chain_id": 8453,
        "wallet": WALLET_CHECKSUM,
        "direction": "both",
        "categories": ["external"],
        "from_block": "0x0",
        "to_block": "latest",
        "order": "desc",
        "exclude_zero_value": True,
        "in_page_key": None,
        "in_exhausted": True,
        "in_frontier_block": None,
        "out_page_key": None,
        "out_exhausted": True,
        "out_frontier_block": None,
        "last_emitted_block": None,
        "boundary_ids": [],
        "carry_over": [],
    }

    # Extra key rejected
    extra_key_cursor = _sign_raw_cursor_obj(secret, {**base_signed_obj, "unexpected": 1})
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            extra_key_cursor,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL],
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Wrong field type (bool for chain_id or int for direction) rejected strictly
    wrong_type_cursor = _sign_raw_cursor_obj(secret, {**base_signed_obj, "chain_id": True})
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            wrong_type_cursor,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL],
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Inconsistent stream state (exhausted=True with non-null page_key) rejected
    inconsistent_cursor = _sign_raw_cursor_obj(
        secret,
        {**base_signed_obj, "in_exhausted": True, "in_page_key": "stale-key"},
    )
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            inconsistent_cursor,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL],
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Carry-over with tampered direction rejected
    tampered_carry = sample_transfer.model_dump(mode="json")
    tampered_carry["direction"] = "outgoing"  # actual is incoming
    bad_carry_cursor = _sign_raw_cursor_obj(
        secret,
        {**base_signed_obj, "categories": ["external"], "carry_over": [tampered_carry]},
    )
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            bad_carry_cursor,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL],
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Missing secret raises ConfigurationError
    no_secret_codec = TransferCursorCodec(secret=None)
    with pytest.raises(ConfigurationError):
        no_secret_codec.decode_and_verify(
            cursor,
            network="base-mainnet",
            chain_id=8453,
            wallet=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            categories=[TransferCategory.EXTERNAL, TransferCategory.ERC20],
            from_block="0x10",
            to_block="0x2000000",
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )


@pytest.mark.anyio
async def test_transfer_service_combines_and_paginates_both_streams_cleanly() -> None:
    """Combined-stream pagination merges incoming/outgoing streams cleanly across multiple pages."""
    self_tx = _make_raw_tx(
        tx_hash="0x" + "9" * 64,
        block_num=105,
        from_addr=WALLET_CHECKSUM,
        to_addr=WALLET_CHECKSUM,
        unique_id="tx-105-self",
    )
    in_pages = {
        None: RawAssetTransferPage(
            transfers=[
                self_tx,
                _make_raw_tx(
                    tx_hash="0x" + "8" * 64,
                    block_num=103,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="tx-103-in",
                ),
            ],
            page_key="in-p2",
        ),
        "in-p2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "6" * 64,
                    block_num=101,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="tx-101-in",
                ),
            ],
            page_key=None,
        ),
    }
    out_pages = {
        None: RawAssetTransferPage(
            transfers=[
                self_tx,
                _make_raw_tx(
                    tx_hash="0x" + "7" * 64,
                    block_num=104,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="tx-104-out",
                ),
            ],
            page_key="out-p2",
        ),
        "out-p2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "5" * 64,
                    block_num=102,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="tx-102-out",
                ),
            ],
            page_key=None,
        ),
    }

    settings = Settings(
        _env_file=None,
        transfer_cursor_secret="unit-test-cursor-secret-key",
    )
    provider = StubIndexedTransferProvider(incoming_pages=in_pages, outgoing_pages=out_pages)
    service = WalletTransferService(provider=provider, settings=settings)

    collected_ids: list[str] = []
    cursor: str | None = None
    while True:
        page = await service.get_wallet_transfers(
            address=WALLET_LOWER,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=2,
            cursor=cursor,
        )
        collected_ids.extend(item.unique_id for item in page.transfers)
        if not page.has_more:
            assert page.next_cursor is None
            break
        assert page.next_cursor is not None
        cursor = page.next_cursor

    assert collected_ids == [
        "tx-105-self",
        "tx-104-out",
        "tx-103-in",
        "tx-102-out",
        "tx-101-in",
    ]


@pytest.mark.anyio
async def test_transfer_service_secret_requirements_and_filter_validation() -> None:
    """First page without next_cursor works without secret; issuing cursor requires secret."""
    provider = StubIndexedTransferProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "a" * 64,
                        block_num=200,
                        from_addr=COUNTERPARTY,
                        to_addr=WALLET_CHECKSUM,
                        unique_id="tx-200-in",
                    )
                ],
                page_key=None,
            )
        }
    )
    no_secret_settings = Settings(_env_file=None, transfer_cursor_secret=None)
    service_no_secret = WalletTransferService(provider=provider, settings=no_secret_settings)

    res = await service_no_secret.get_wallet_transfers(
        address=WALLET_CHECKSUM,
        direction=TransferDirectionFilter.INCOMING,
        from_block="100",
        to_block="300",
        limit=10,
    )
    assert res.count == 1
    assert res.has_more is False
    assert res.next_cursor is None
    assert res.from_block == "0x64"
    assert res.to_block == "0x12c"
    assert provider.queries[0].from_block == "0x64"
    assert provider.queries[0].to_block == "0x12c"

    # Invalid limits or contradictory block ranges raise InvalidTransferFilterError
    for bad_limit in (0, -5, 101, True):
        with pytest.raises(InvalidTransferFilterError):
            await service_no_secret.get_wallet_transfers(
                address=WALLET_CHECKSUM,
                limit=bad_limit,  # type: ignore[arg-type]
            )

    with pytest.raises(InvalidTransferFilterError):
        await service_no_secret.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            from_block=500,
            to_block=100,
        )

    # When has_more=True without secret, issuing cursor raises ConfigurationError
    provider_more = StubIndexedTransferProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "b" * 64,
                        block_num=201,
                        from_addr=COUNTERPARTY,
                        to_addr=WALLET_CHECKSUM,
                        unique_id="tx-201-in",
                    )
                ],
                page_key="more-upstream",
            )
        }
    )
    service_more_no_secret = WalletTransferService(
        provider=provider_more,
        settings=no_secret_settings,
    )
    with pytest.raises(ConfigurationError):
        await service_more_no_secret.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.INCOMING,
            limit=1,
        )


@pytest.mark.anyio
async def test_transfer_service_multi_page_over_five_rounds_desc_and_asc_with_overlap() -> None:
    """Resolves global ordering across >5 upstream pages with overlapping records in DESC/ASC."""
    in_pages_desc = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "1" * 64,
                    block_num=700,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-700",
                )
            ],
            page_key="in-2",
        ),
        "in-2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "2" * 64,
                    block_num=600,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-600",
                )
            ],
            page_key="in-3",
        ),
        "in-3": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "3" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500",
                )
            ],
            page_key="in-4",
        ),
        "in-4": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "4" * 64,
                    block_num=400,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-400",
                )
            ],
            page_key="in-5",
        ),
        "in-5": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "5" * 64,
                    block_num=300,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-300",
                )
            ],
            page_key="in-6",
        ),
        "in-6": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "6" * 64,
                    block_num=200,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-200",
                )
            ],
            page_key="in-7",
        ),
        "in-7": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "7" * 64,
                    block_num=100,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-100",
                )
            ],
            page_key=None,
        ),
    }
    out_pages_desc = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "a" * 64,
                    block_num=650,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-650",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "b" * 64,
                    block_num=450,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-450",
                ),
            ],
            page_key="out-2",
        ),
        "out-2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "c" * 64,
                    block_num=250,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-250",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "d" * 64,
                    block_num=50,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-50",
                ),
            ],
            page_key=None,
        ),
    }

    settings = Settings(_env_file=None, transfer_cursor_secret="multi-page-secret-key")
    desc_service = WalletTransferService(
        provider=StubIndexedTransferProvider(
            incoming_pages=in_pages_desc,
            outgoing_pages=out_pages_desc,
        ),
        settings=settings,
    )

    desc_ids: list[str] = []
    cursor: str | None = None
    while True:
        page = await desc_service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=2,
            cursor=cursor,
        )
        desc_ids.extend(item.unique_id for item in page.transfers)
        if not page.has_more:
            assert page.next_cursor is None
            break
        assert page.next_cursor is not None
        cursor = page.next_cursor

    expected_desc = [
        "in-700",
        "out-650",
        "in-600",
        "in-500",
        "out-450",
        "in-400",
        "in-300",
        "out-250",
        "in-200",
        "in-100",
        "out-50",
    ]
    assert desc_ids == expected_desc

    in_pages_asc = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "7" * 64,
                    block_num=100,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-100",
                )
            ],
            page_key="in-2",
        ),
        "in-2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "6" * 64,
                    block_num=200,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-200",
                )
            ],
            page_key="in-3",
        ),
        "in-3": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "5" * 64,
                    block_num=300,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-300",
                )
            ],
            page_key="in-4",
        ),
        "in-4": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "4" * 64,
                    block_num=400,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-400",
                )
            ],
            page_key="in-5",
        ),
        "in-5": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "3" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500",
                )
            ],
            page_key="in-6",
        ),
        "in-6": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "2" * 64,
                    block_num=600,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-600",
                )
            ],
            page_key="in-7",
        ),
        "in-7": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "1" * 64,
                    block_num=700,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-700",
                )
            ],
            page_key=None,
        ),
    }
    out_pages_asc = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "d" * 64,
                    block_num=50,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-50",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "c" * 64,
                    block_num=250,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-250",
                ),
            ],
            page_key="out-2",
        ),
        "out-2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "b" * 64,
                    block_num=450,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-450",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "a" * 64,
                    block_num=650,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-650",
                ),
            ],
            page_key=None,
        ),
    }

    asc_service = WalletTransferService(
        provider=StubIndexedTransferProvider(
            incoming_pages=in_pages_asc,
            outgoing_pages=out_pages_asc,
        ),
        settings=settings,
    )
    asc_ids: list[str] = []
    cursor = None
    while True:
        page = await asc_service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.ASC,
            limit=2,
            cursor=cursor,
        )
        asc_ids.extend(item.unique_id for item in page.transfers)
        if not page.has_more:
            assert page.next_cursor is None
            break
        assert page.next_cursor is not None
        cursor = page.next_cursor

    assert asc_ids == list(reversed(expected_desc))


@pytest.mark.anyio
async def test_transfer_service_handles_empty_upstream_pages_and_same_block_splits() -> None:
    """Empty upstream pages with continuation keys and same-block transfers paginate cleanly."""
    in_pages = {
        None: RawAssetTransferPage(transfers=[], page_key="in-empty-2"),
        "in-empty-2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "2" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="same-block-b",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "4" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="same-block-d",
                ),
            ],
            page_key=None,
        ),
    }
    out_pages = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "1" * 64,
                    block_num=500,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="same-block-a",
                ),
                _make_raw_tx(
                    tx_hash="0x" + "3" * 64,
                    block_num=500,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="same-block-c",
                ),
            ],
            page_key="out-empty-tail",
        ),
        "out-empty-tail": RawAssetTransferPage(transfers=[], page_key=None),
    }

    settings = Settings(_env_file=None, transfer_cursor_secret="same-block-empty-secret")
    service = WalletTransferService(
        provider=StubIndexedTransferProvider(incoming_pages=in_pages, outgoing_pages=out_pages),
        settings=settings,
    )

    collected: list[str] = []
    cursor: str | None = None
    while True:
        page = await service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=2,
            cursor=cursor,
        )
        collected.extend(item.unique_id for item in page.transfers)
        if not page.has_more:
            assert page.next_cursor is None
            break
        cursor = page.next_cursor

    assert collected == [
        "same-block-a",
        "same-block-b",
        "same-block-c",
        "same-block-d",
    ]


@pytest.mark.anyio
async def test_transfer_service_deduplicates_shared_transfer_across_streams_and_pages() -> None:
    """A transfer appearing in both incoming and outgoing streams is emitted once."""
    shared_self_tx = _make_raw_tx(
        tx_hash="0x" + "e" * 64,
        block_num=500,
        from_addr=WALLET_CHECKSUM,
        to_addr=WALLET_CHECKSUM,
        unique_id="shared-self-500",
    )
    in_pages = {
        None: RawAssetTransferPage(
            transfers=[
                shared_self_tx,
                _make_raw_tx(
                    tx_hash="0x" + "f" * 64,
                    block_num=400,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-400",
                ),
            ],
            page_key=None,
        )
    }
    out_pages = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "1" * 64,
                    block_num=600,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-600",
                )
            ],
            page_key="out-p2",
        ),
        "out-p2": RawAssetTransferPage(
            transfers=[
                shared_self_tx,
                _make_raw_tx(
                    tx_hash="0x" + "2" * 64,
                    block_num=300,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-300",
                ),
            ],
            page_key=None,
        ),
    }

    settings = Settings(_env_file=None, transfer_cursor_secret="dedup-cross-page-secret")
    service = WalletTransferService(
        provider=StubIndexedTransferProvider(incoming_pages=in_pages, outgoing_pages=out_pages),
        settings=settings,
    )

    emitted: list[str] = []
    cursor: str | None = None
    while True:
        page = await service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=1,
            cursor=cursor,
        )
        emitted.extend(item.unique_id for item in page.transfers)
        if not page.has_more:
            break
        cursor = page.next_cursor

    assert emitted == ["out-600", "shared-self-500", "in-400", "out-300"]


@pytest.mark.anyio
async def test_transfer_service_raises_controlled_error_when_global_ordering_unresolved() -> None:
    """When fetch-round limit is reached without resolving frontier, raise controlled error."""
    in_pages = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "1" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-1",
                )
            ],
            page_key="p2",
        ),
        "p2": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "2" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-2",
                )
            ],
            page_key="p3",
        ),
        "p3": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "3" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-3",
                )
            ],
            page_key="p4",
        ),
        "p4": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "4" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-4",
                )
            ],
            page_key="p5",
        ),
        "p5": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "5" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-5",
                )
            ],
            page_key="p6",
        ),
        "p6": RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "6" * 64,
                    block_num=500,
                    from_addr=COUNTERPARTY,
                    to_addr=WALLET_CHECKSUM,
                    unique_id="in-500-6",
                )
            ],
            page_key="p7",
        ),
    }
    out_pages = {
        None: RawAssetTransferPage(
            transfers=[
                _make_raw_tx(
                    tx_hash="0x" + "9" * 64,
                    block_num=100,
                    from_addr=WALLET_CHECKSUM,
                    to_addr=COUNTERPARTY,
                    unique_id="out-100",
                )
            ],
            page_key=None,
        )
    }

    settings = Settings(_env_file=None, transfer_cursor_secret="bounded-rounds-secret")
    bounded_service = WalletTransferService(
        provider=StubIndexedTransferProvider(incoming_pages=in_pages, outgoing_pages=out_pages),
        settings=settings,
        max_fetch_rounds=6,
    )

    with pytest.raises(TransferOrderingResolutionError) as exc_info:
        await bounded_service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=10,
        )
    assert exc_info.value.code == "TRANSFER_ORDERING_UNRESOLVED"
    assert exc_info.value.status_code == 503


@pytest.mark.anyio
async def test_transfer_service_allows_first_page_without_secret_when_has_more_is_false() -> None:
    """First page without continuation cursor succeeds when TRANSFER_CURSOR_SECRET is unset."""
    provider = StubIndexedTransferProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "c" * 64,
                        block_num=300,
                        from_addr=COUNTERPARTY,
                        to_addr=WALLET_CHECKSUM,
                        unique_id="tx-300-in",
                    )
                ],
                page_key=None,
            )
        },
        outgoing_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "d" * 64,
                        block_num=299,
                        from_addr=WALLET_CHECKSUM,
                        to_addr=COUNTERPARTY,
                        unique_id="tx-299-out",
                    )
                ],
                page_key=None,
            )
        },
    )
    service = WalletTransferService(
        provider=provider,
        settings=Settings(_env_file=None, transfer_cursor_secret=None),
    )

    response = await service.get_wallet_transfers(
        address=WALLET_CHECKSUM,
        direction=TransferDirectionFilter.BOTH,
        limit=5,
    )
    assert response.count == 2
    assert response.has_more is False
    assert response.next_cursor is None


@pytest.mark.anyio
async def test_transfer_service_requires_secret_whenever_next_cursor_is_issued() -> None:
    """Missing TRANSFER_CURSOR_SECRET raises ConfigurationError whenever has_more=True."""
    no_secret = Settings(_env_file=None, transfer_cursor_secret=None)

    # Case 1: has_more=True due to an unconsumed upstream page_key
    page_key_provider = StubIndexedTransferProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "e" * 64,
                        block_num=400,
                        from_addr=COUNTERPARTY,
                        to_addr=WALLET_CHECKSUM,
                        unique_id="tx-400-in",
                    )
                ],
                page_key="next-upstream-page",
            )
        }
    )
    svc_page_key = WalletTransferService(provider=page_key_provider, settings=no_secret)
    with pytest.raises(ConfigurationError):
        await svc_page_key.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.INCOMING,
            limit=1,
        )

    # Case 2: has_more=True due to carry-over buffer items even when upstream page_keys are None
    carry_over_provider = StubIndexedTransferProvider(
        incoming_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "f" * 64,
                        block_num=402,
                        from_addr=COUNTERPARTY,
                        to_addr=WALLET_CHECKSUM,
                        unique_id="tx-402-in",
                    )
                ],
                page_key=None,
            )
        },
        outgoing_pages={
            None: RawAssetTransferPage(
                transfers=[
                    _make_raw_tx(
                        tx_hash="0x" + "1" * 64,
                        block_num=401,
                        from_addr=WALLET_CHECKSUM,
                        to_addr=COUNTERPARTY,
                        unique_id="tx-401-out",
                    )
                ],
                page_key=None,
            )
        },
    )
    svc_carry_over = WalletTransferService(provider=carry_over_provider, settings=no_secret)
    with pytest.raises(ConfigurationError):
        await svc_carry_over.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            limit=1,
        )


@pytest.mark.anyio
async def test_bidirectional_pagination_prevents_carry_over_overflow_on_divergent_streams() -> None:
    """Regression test: high-volume divergent streams (like Base WETH) must stay within bounds.

    Previously, fetching both streams with a fixed batch size of 12 while len(buffer) < limit
    pulled stale far-behind items from the slower stream and overshot remaining items needed,
    causing carry_over to exceed _MAX_CARRY_OVER_ITEMS (24) with TRANSFER_ORDERING_UNRESOLVED.
    """

    class SlicingStreamProvider(IndexedTransferProvider):
        def __init__(
            self,
            *,
            incoming: list[dict[str, Any]],
            outgoing: list[dict[str, Any]],
        ) -> None:
            self._incoming = incoming
            self._outgoing = outgoing

        @property
        def provider_name(self) -> str:
            return "slicing-stream-provider"

        async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
            source = self._incoming if query.to_address is not None else self._outgoing
            start = int(query.page_key) if query.page_key is not None else 0
            end = start + query.max_count
            chunk = source[start:end]
            next_key = str(end) if end < len(source) else None
            return RawAssetTransferPage(transfers=chunk, page_key=next_key)

    weth_like = "0x4200000000000000000000000000000000000006"
    # Dense incoming stream: 1 transfer every 2 blocks descending from 74_293_204
    incoming = [
        _make_raw_tx(
            tx_hash=f"0x{i:064x}",
            block_num=74_293_204 - i * 2,
            from_addr=COUNTERPARTY,
            to_addr=weth_like,
            unique_id=f"in-{i}",
        )
        for i in range(1, 81)
    ]
    # Sparser outgoing stream: 1 transfer every 6 blocks descending from 74_293_203
    outgoing = [
        _make_raw_tx(
            tx_hash=f"0x{(10_000 + i):064x}",
            block_num=74_293_203 - i * 6,
            from_addr=weth_like,
            to_addr=COUNTERPARTY,
            unique_id=f"out-{i}",
        )
        for i in range(1, 61)
    ]

    settings = Settings(_env_file=None, transfer_cursor_secret="weth-regression-secret")
    service = WalletTransferService(
        provider=SlicingStreamProvider(incoming=incoming, outgoing=outgoing),
        settings=settings,
    )

    # Walk two consecutive pages of limit=50 without hitting TRANSFER_ORDERING_UNRESOLVED
    page1 = await service.get_wallet_transfers(
        address=weth_like,
        direction=TransferDirectionFilter.BOTH,
        order=SortOrder.DESC,
        limit=50,
    )
    assert page1.count == 50
    assert page1.has_more is True
    assert page1.next_cursor is not None
    assert page1.next_cursor.startswith("v2.")
    assert len(page1.next_cursor) < 8_192

    page2 = await service.get_wallet_transfers(
        address=weth_like,
        direction=TransferDirectionFilter.BOTH,
        order=SortOrder.DESC,
        limit=50,
        cursor=page1.next_cursor,
    )
    assert page2.count == 50
    assert page2.has_more is True

    combined = [*page1.transfers, *page2.transfers]
    assert len({t.unique_id for t in combined}) == 100
    assert [t.block_number for t in combined] == sorted(
        [t.block_number for t in combined], reverse=True
    )


def test_cursor_codec_v2_compresses_full_carry_over_and_keeps_v1_compat() -> None:
    """v2 cursors compress 24 carry-over items well under HTTP 431 header limits."""
    secret = "v2-compression-test-secret"
    codec = TransferCursorCodec(secret=secret)
    weth_like = "0x4200000000000000000000000000000000000006"

    carry_over = [
        normalize_raw_transfer(
            _make_raw_tx(
                tx_hash=f"0x{i:064x}",
                block_num=74_293_200 - i,
                from_addr=COUNTERPARTY,
                to_addr=weth_like,
                category="erc20",
                raw_value_hex=hex(10**18 + i * 12345),
                raw_decimal_hex="0x12",
                asset="WETH",
                token_addr=weth_like,
                unique_id=f"0x{i:064x}:log:{i}",
            ),
            wallet_address=weth_like,
        )
        for i in range(1, 25)
    ]

    v2_cursor = codec.encode(
        network="base-mainnet",
        chain_id=8453,
        wallet=weth_like,
        direction=TransferDirectionFilter.BOTH,
        categories=list(TransferCategory),
        order=SortOrder.DESC,
        exclude_zero_value=True,
        in_page_key="in-page-key-sample",
        in_exhausted=False,
        in_frontier_block=74_293_170,
        out_page_key="out-page-key-sample",
        out_exhausted=False,
        out_frontier_block=74_293_150,
        last_emitted_block=74_293_200,
        boundary_ids=[f"0x{1:064x}:log:1"],
        carry_over=carry_over,
    )

    assert v2_cursor.startswith("v2.")
    # Well under Node.js/Next.js 16 KiB header limit and typical 8 KiB proxy URL limits
    assert len(v2_cursor) < 8_192

    decoded = codec.decode_and_verify(
        v2_cursor,
        network="base-mainnet",
        chain_id=8453,
        wallet=weth_like,
        direction=TransferDirectionFilter.BOTH,
        categories=list(TransferCategory),
        order=SortOrder.DESC,
        exclude_zero_value=True,
    )
    assert len(decoded.carry_over) == 24
    assert decoded.carry_over[0].unique_id == carry_over[0].unique_id
    assert decoded.carry_over[-1].unique_id == carry_over[-1].unique_id

    # Cross-version label swap (v2 -> v1) must fail HMAC verification due to domain separation
    _, payload_b64, sig_b64 = v2_cursor.split(".")
    downgraded = f"v1.{payload_b64}.{sig_b64}"
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            downgraded,
            network="base-mainnet",
            chain_id=8453,
            wallet=weth_like,
            direction=TransferDirectionFilter.BOTH,
            categories=list(TransferCategory),
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )

    # Signed v2 cursor containing invalid zlib bytes must be rejected cleanly
    bad_zlib_b64 = base64.urlsafe_b64encode(b"not-valid-zlib").rstrip(b"=").decode("ascii")
    bad_zlib_sig = base64.urlsafe_b64encode(
        hmac.new(
            secret.encode("utf-8"),
            b"NODARA:transfer-cursor:v2:" + bad_zlib_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
    ).rstrip(b"=").decode("ascii")
    with pytest.raises(InvalidCursorError):
        codec.decode_and_verify(
            f"v2.{bad_zlib_b64}.{bad_zlib_sig}",
            network="base-mainnet",
            chain_id=8453,
            wallet=weth_like,
            direction=TransferDirectionFilter.BOTH,
            categories=list(TransferCategory),
            order=SortOrder.DESC,
            exclude_zero_value=True,
        )


@pytest.mark.anyio
async def test_bidirectional_pagination_stops_fetching_when_carry_headroom_exhausted() -> None:
    """When carry-over headroom hits 0 before frontier resolves, stop fetching instead of overflowing."""

    class DenseSameBlockProvider(IndexedTransferProvider):
        def __init__(self) -> None:
            self.calls = 0

        @property
        def provider_name(self) -> str:
            return "dense-same-block-provider"

        async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
            self.calls += 1
            side = "in" if query.to_address is not None else "out"
            start = int(query.page_key) if query.page_key is not None else 0
            # Keep every transfer on the exact same block so frontier never resolves.
            items = [
                _make_raw_tx(
                    tx_hash=f"0x{(start + i + (1000 if side == 'out' else 1)):064x}",
                    block_num=74_300_000,
                    from_addr=COUNTERPARTY if side == "in" else WALLET_CHECKSUM,
                    to_addr=WALLET_CHECKSUM if side == "in" else COUNTERPARTY,
                    unique_id=f"{side}-{start + i}",
                )
                for i in range(query.max_count)
            ]
            return RawAssetTransferPage(transfers=items, page_key=str(start + query.max_count))

    provider = DenseSameBlockProvider()
    service = WalletTransferService(
        provider=provider,
        settings=Settings(_env_file=None, transfer_cursor_secret="headroom-test-secret"),
        max_fetch_rounds=25,
    )

    with pytest.raises(TransferOrderingResolutionError) as exc_info:
        await service.get_wallet_transfers(
            address=WALLET_CHECKSUM,
            direction=TransferDirectionFilter.BOTH,
            order=SortOrder.DESC,
            limit=10,
        )
    assert exc_info.value.code == "TRANSFER_ORDERING_UNRESOLVED"
    # Stops as soon as carry-over headroom (24) is exhausted, rather than burning all 25 rounds.
    assert provider.calls < 25
