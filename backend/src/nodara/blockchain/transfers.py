"""Transfer normalization, direction classification, HMAC cursor codec, and transfer service."""

import base64
import hashlib
import hmac
import json
import re
import zlib
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import MAX_PREC, Decimal, InvalidOperation, localcontext
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from nodara.blockchain.base import IndexedTransferProvider
from nodara.blockchain.wallet import validate_evm_address
from nodara.core.config import Settings
from nodara.core.exceptions import (
    ConfigurationError,
    CursorQueryMismatchError,
    IndexedTransferProviderError,
    InvalidCursorError,
    InvalidTransferFilterError,
    InvalidWalletAddressError,
    TransferOrderingResolutionError,
)
from nodara.core.logging import get_logger
from nodara.schemas.transfers import (
    DEFAULT_TRANSFER_CATEGORIES,
    AssetTransferQuery,
    Erc1155TokenTransfer,
    NormalizedTransfer,
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
    TransferMetadata,
    WalletTransfersResponse,
)
from nodara.schemas.wallet import format_eth_decimal

logger = get_logger(__name__)

_TX_HASH_PATTERN = re.compile(r"^0x[0-9a-fA-F]{64}$")
_HEX_INT_PATTERN = re.compile(r"^0x[0-9a-fA-F]+$")
_B64_URL_NO_PAD_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
_NAMED_BLOCK_TAGS = frozenset({"latest", "earliest", "pending"})
_CURSOR_VERSION = "v1"
_CURSOR_VERSION_V2 = "v2"
_DOMAIN_SEPARATOR = b"NODARA:transfer-cursor:v1:"
_DOMAIN_SEPARATOR_V2 = b"NODARA:transfer-cursor:v2:"
_MAX_DECOMPRESSED_CURSOR_BYTES = 65_536
MAX_CURSOR_LENGTH = 32_768
_MAX_CARRY_OVER_ITEMS = 24
_MAX_BOUNDARY_IDS = 50
_MAX_UNIQUE_ID_LENGTH = 256
_MAX_ERC1155_METADATA_ITEMS = 32
_MAX_PAGE_KEY_LENGTH = 2048
_MAX_BIDIRECTIONAL_STREAM_BATCH = 12
_MAX_STREAM_FETCH_ROUNDS = 25
_MAX_UINT256 = (1 << 256) - 1
_MAX_BLOCK_NUMBER = (1 << 64) - 1
_MAX_TOKEN_DECIMALS = 78
_MAX_ASSET_SYMBOL_LENGTH = 64

_BoundaryIdStr = Annotated[str, Field(min_length=1, max_length=_MAX_UNIQUE_ID_LENGTH)]

_CATEGORY_CANONICAL_ORDER: dict[TransferCategory, int] = {
    category: idx for idx, category in enumerate(DEFAULT_TRANSFER_CATEGORIES)
}


def normalize_categories(
    categories: Sequence[TransferCategory] | None,
) -> list[TransferCategory]:
    """Validate, deduplicate, and canonically order requested transfer categories."""
    if categories is None:
        return list(DEFAULT_TRANSFER_CATEGORIES)
    if len(categories) == 0:
        raise InvalidTransferFilterError("At least one transfer category must be specified.")
    unique_cats: set[TransferCategory] = set()
    for cat in categories:
        try:
            unique_cats.add(TransferCategory(cat))
        except ValueError as exc:
            raise InvalidTransferFilterError(f"Unsupported transfer category: {cat!r}.") from exc
    return sorted(unique_cats, key=lambda c: _CATEGORY_CANONICAL_ORDER[c])


def normalize_block_bound(
    block: str | int | None,
    *,
    default: str,
    field_name: str,
) -> str:
    """Validate and normalize a block filter into canonical 0x-hex or lowercase named tag."""
    if block is None:
        return default
    if isinstance(block, bool):
        raise InvalidTransferFilterError(
            f"{field_name} must be an integer, 0x-hex block number, or valid block tag."
        )
    if isinstance(block, int):
        if block < 0 or block > _MAX_BLOCK_NUMBER:
            raise InvalidTransferFilterError(
                f"{field_name} must be between 0 and {_MAX_BLOCK_NUMBER}."
            )
        return hex(block)
    if isinstance(block, str):
        cleaned = block.strip()
        lowered = cleaned.lower()
        if lowered in _NAMED_BLOCK_TAGS:
            return lowered
        if _HEX_INT_PATTERN.fullmatch(cleaned):
            parsed_hex = int(cleaned, 16)
            if parsed_hex > _MAX_BLOCK_NUMBER:
                raise InvalidTransferFilterError(
                    f"{field_name} exceeds maximum supported block height."
                )
            return hex(parsed_hex)
        if cleaned.isdigit():
            parsed_dec = int(cleaned, 10)
            if parsed_dec > _MAX_BLOCK_NUMBER:
                raise InvalidTransferFilterError(
                    f"{field_name} exceeds maximum supported block height."
                )
            return hex(parsed_dec)
    raise InvalidTransferFilterError(
        f"Invalid {field_name}. Expected 'latest', 'earliest', 'pending', "
        "a non-negative integer, or a 0x-prefixed hex block number."
    )


def validate_block_range(from_block: str, to_block: str) -> None:
    """Reject contradictory block-range bounds where from_block exceeds to_block."""
    from_is_tip = from_block in {"latest", "pending"}
    to_is_tip = to_block in {"latest", "pending"}

    if from_is_tip and not to_is_tip:
        raise InvalidTransferFilterError(
            "Contradictory block range: from_block at chain tip cannot precede an earlier to_block."
        )

    from_int = 0 if from_block == "earliest" else (None if from_is_tip else int(from_block, 16))
    to_int = 0 if to_block == "earliest" else (None if to_is_tip else int(to_block, 16))

    if from_int is not None and to_int is not None and from_int > to_int:
        raise InvalidTransferFilterError(
            "Contradictory block range: from_block cannot be greater than to_block."
        )


def _parse_int_or_hex(
    raw_value: Any,
    *,
    field_name: str,
    max_value: int | None = None,
) -> int:
    """Parse a non-negative integer from either a 0x-hex string, decimal string, or int."""
    if isinstance(raw_value, bool):
        raise IndexedTransferProviderError(f"Malformed boolean value in {field_name}.")
    parsed: int | None = None
    if isinstance(raw_value, int):
        if raw_value < 0:
            raise IndexedTransferProviderError(f"Negative integer in {field_name}.")
        parsed = raw_value
    elif isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if _HEX_INT_PATTERN.fullmatch(cleaned):
            parsed = int(cleaned, 16)
        elif cleaned.isdigit():
            parsed = int(cleaned, 10)
    if parsed is None:
        raise IndexedTransferProviderError(
            f"Malformed numeric field {field_name} in transfer record."
        )
    if max_value is not None and parsed > max_value:
        raise IndexedTransferProviderError(
            f"Numeric field {field_name} exceeds maximum allowed bound."
        )
    return parsed


def _parse_optional_timestamp(raw_metadata: Any) -> datetime | None:
    """Safely parse optional ISO-8601 blockTimestamp from Alchemy transfer metadata."""
    if raw_metadata is None:
        return None
    if not isinstance(raw_metadata, dict):
        raise IndexedTransferProviderError("Malformed metadata object in transfer record.")
    raw_ts = raw_metadata.get("blockTimestamp")
    if raw_ts is None:
        return None
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        raise IndexedTransferProviderError("Malformed blockTimestamp in transfer metadata.")
    normalized = raw_ts.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise IndexedTransferProviderError(
            "Invalid ISO-8601 blockTimestamp in transfer metadata."
        ) from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _validate_decimal_bounds(dec: Decimal) -> Decimal:
    """Validate that a parsed Decimal is finite, non-negative, and within sane EVM exponents."""
    if not dec.is_finite():
        raise IndexedTransferProviderError("Non-finite transfer value.")
    if dec < 0:
        raise IndexedTransferProviderError("Negative transfer value is not allowed.")
    if dec != 0:
        adjusted = dec.adjusted()
        if adjusted > 80 or adjusted < -_MAX_TOKEN_DECIMALS:
            raise IndexedTransferProviderError(
                "Transfer decimal exponent exceeds supported bounds."
            )
    if len(dec.as_tuple().digits) > 100:
        raise IndexedTransferProviderError("Transfer decimal precision exceeds supported bounds.")
    return dec


def _parse_exact_decimal(raw_val: Any) -> Decimal | None:
    """Convert a non-float numeric value (Decimal, int, numeric str) to exact Decimal."""
    if raw_val is None:
        return None
    if isinstance(raw_val, bool):
        raise IndexedTransferProviderError("Malformed boolean transfer value.")
    if isinstance(raw_val, Decimal):
        return _validate_decimal_bounds(raw_val)
    if isinstance(raw_val, int):
        return _validate_decimal_bounds(Decimal(raw_val))
    if isinstance(raw_val, str):
        cleaned = raw_val.strip()
        if not cleaned:
            return None
        try:
            dec = Decimal(cleaned)
        except InvalidOperation as exc:
            raise IndexedTransferProviderError("Malformed decimal transfer value.") from exc
        return _validate_decimal_bounds(dec)
    raise IndexedTransferProviderError("Unsupported transfer value type.")


def classify_transfer_direction(
    *,
    wallet_address: str,
    from_address: str,
    to_address: str | None,
) -> TransferDirection:
    """Classify transfer direction relative to the requested wallet case-insensitively."""
    wallet_lower = wallet_address.lower()
    is_sender = from_address.lower() == wallet_lower
    is_recipient = to_address is not None and to_address.lower() == wallet_lower

    if is_sender and is_recipient:
        return TransferDirection.SELF
    if is_recipient:
        return TransferDirection.INCOMING
    if is_sender:
        return TransferDirection.OUTGOING
    raise IndexedTransferProviderError(
        "Upstream transfer record does not match the requested wallet address."
    )


def normalize_raw_transfer(
    raw: dict[str, Any],
    *,
    wallet_address: str,
) -> NormalizedTransfer:
    """Validate and normalize a raw Alchemy asset transfer dict into NormalizedTransfer."""
    if not isinstance(raw, dict):
        raise IndexedTransferProviderError("Malformed transfer entry in upstream response.")

    raw_hash = raw.get("hash")
    if not isinstance(raw_hash, str) or not _TX_HASH_PATTERN.fullmatch(raw_hash.strip()):
        raise IndexedTransferProviderError("Transfer record missing valid transaction hash.")
    tx_hash = raw_hash.strip().lower()

    block_number = _parse_int_or_hex(
        raw.get("blockNum"),
        field_name="blockNum",
        max_value=_MAX_BLOCK_NUMBER,
    )

    raw_category = raw.get("category")
    if not isinstance(raw_category, str):
        raise IndexedTransferProviderError("Transfer record missing valid category.")
    try:
        category = TransferCategory(raw_category.strip().lower())
    except ValueError as exc:
        raise IndexedTransferProviderError(
            f"Unsupported transfer category {raw_category!r}."
        ) from exc

    raw_from = raw.get("from")
    if not isinstance(raw_from, str) or not raw_from.strip():
        raise IndexedTransferProviderError("Transfer record missing sender address.")
    try:
        from_address = validate_evm_address(raw_from.strip())
    except InvalidWalletAddressError as exc:
        raise IndexedTransferProviderError("Transfer record has invalid sender address.") from exc

    raw_to = raw.get("to")
    to_address: str | None = None
    if raw_to is not None:
        if not isinstance(raw_to, str):
            raise IndexedTransferProviderError("Transfer record has invalid recipient address.")
        if raw_to.strip():
            try:
                to_address = validate_evm_address(raw_to.strip())
            except InvalidWalletAddressError as exc:
                raise IndexedTransferProviderError(
                    "Transfer record has invalid recipient address."
                ) from exc

    direction = classify_transfer_direction(
        wallet_address=wallet_address,
        from_address=from_address,
        to_address=to_address,
    )

    raw_contract = raw.get("rawContract")
    if raw_contract is not None and not isinstance(raw_contract, dict):
        raise IndexedTransferProviderError("Transfer record has malformed rawContract field.")
    contract_dict: dict[str, Any] = raw_contract or {}

    token_address: str | None = None
    raw_contract_addr = contract_dict.get("address")
    if raw_contract_addr is not None:
        if not isinstance(raw_contract_addr, str):
            raise IndexedTransferProviderError("Malformed token contract address.")
        if raw_contract_addr.strip():
            try:
                token_address = validate_evm_address(raw_contract_addr.strip())
            except InvalidWalletAddressError as exc:
                raise IndexedTransferProviderError("Invalid token contract address.") from exc

    token_decimals: int | None = None
    raw_decimal = contract_dict.get("decimal")
    if raw_decimal is not None and str(raw_decimal).strip() != "":
        token_decimals = _parse_int_or_hex(
            raw_decimal,
            field_name="rawContract.decimal",
            max_value=_MAX_TOKEN_DECIMALS,
        )

    raw_value_str: str | None = None
    raw_contract_val = contract_dict.get("value")
    if raw_contract_val is not None and str(raw_contract_val).strip() != "":
        raw_int = _parse_int_or_hex(
            raw_contract_val,
            field_name="rawContract.value",
            max_value=_MAX_UINT256,
        )
        raw_value_str = str(raw_int)

    # Exact Decimal value calculation without floating-point arithmetic
    value_decimal: Decimal | None = None
    if raw_value_str is not None and token_decimals is not None:
        with localcontext() as ctx:
            ctx.prec = MAX_PREC
            computed = Decimal(int(raw_value_str)).scaleb(-token_decimals)
        value_decimal = _validate_decimal_bounds(computed)
    elif raw.get("value") is not None:
        value_decimal = _parse_exact_decimal(raw.get("value"))

    raw_asset = raw.get("asset")
    asset: str | None = None
    if raw_asset is not None:
        if not isinstance(raw_asset, str):
            raise IndexedTransferProviderError("Malformed asset symbol in transfer record.")
        cleaned_asset = raw_asset.strip()
        if cleaned_asset:
            if len(cleaned_asset) > _MAX_ASSET_SYMBOL_LENGTH or any(
                ord(ch) < 32 or ord(ch) == 127 for ch in cleaned_asset
            ):
                raise IndexedTransferProviderError("Invalid asset symbol in transfer record.")
            asset = cleaned_asset

    # NFT token ID extraction (ERC-721 / ERC-1155)
    token_id: str | None = None
    raw_token_id = (
        raw.get("tokenId") if raw.get("tokenId") is not None else raw.get("erc721TokenId")
    )
    if raw_token_id is not None and str(raw_token_id).strip() != "":
        token_id = str(
            _parse_int_or_hex(
                raw_token_id,
                field_name="tokenId",
                max_value=_MAX_UINT256,
            )
        )

    erc1155_entries: list[Erc1155TokenTransfer] | None = None
    raw_erc1155 = raw.get("erc1155Metadata")
    if raw_erc1155 is not None:
        if not isinstance(raw_erc1155, list):
            raise IndexedTransferProviderError("Malformed erc1155Metadata in transfer record.")
        if len(raw_erc1155) > _MAX_ERC1155_METADATA_ITEMS:
            raise IndexedTransferProviderError(
                "erc1155Metadata exceeds maximum supported entry count."
            )
        parsed_entries: list[Erc1155TokenTransfer] = []
        for entry in raw_erc1155:
            if not isinstance(entry, dict):
                raise IndexedTransferProviderError("Malformed entry in erc1155Metadata.")
            entry_token_id = str(
                _parse_int_or_hex(
                    entry.get("tokenId"),
                    field_name="tokenId",
                    max_value=_MAX_UINT256,
                )
            )
            entry_val = str(
                _parse_int_or_hex(
                    entry.get("value"),
                    field_name="value",
                    max_value=_MAX_UINT256,
                )
            )
            parsed_entries.append(Erc1155TokenTransfer(token_id=entry_token_id, value=entry_val))
        if not parsed_entries and category == TransferCategory.ERC1155 and token_id is None:
            raise IndexedTransferProviderError("Empty erc1155Metadata in ERC-1155 transfer record.")
        if parsed_entries:
            erc1155_entries = parsed_entries
            if token_id is None and len(parsed_entries) == 1:
                token_id = parsed_entries[0].token_id

    block_timestamp = _parse_optional_timestamp(raw.get("metadata"))

    raw_unique_id = raw.get("uniqueId")
    if raw_unique_id is not None and not isinstance(raw_unique_id, str):
        raise IndexedTransferProviderError("Malformed uniqueId in transfer record.")
    if isinstance(raw_unique_id, str) and raw_unique_id.strip():
        cleaned_uid = raw_unique_id.strip()
        if len(cleaned_uid) > _MAX_UNIQUE_ID_LENGTH or any(
            ord(ch) < 32 or ord(ch) == 127 for ch in cleaned_uid
        ):
            raise IndexedTransferProviderError("Invalid uniqueId in transfer record.")
        unique_id = cleaned_uid
    else:
        erc1155_part = (
            ",".join(f"{e.token_id}={e.value}" for e in erc1155_entries)
            if erc1155_entries
            else "none"
        )
        val_part = (
            raw_value_str
            if raw_value_str is not None
            else (format_eth_decimal(value_decimal) if value_decimal is not None else "none")
        )
        unique_id = (
            f"{tx_hash}:{category.value}:{(token_address or 'native').lower()}:"
            f"{from_address.lower()}:{(to_address or 'none').lower()}:"
            f"{val_part}:{token_id or 'none'}:{erc1155_part}"
        )
        if len(unique_id) > _MAX_UNIQUE_ID_LENGTH:
            digest = hashlib.sha256(unique_id.encode("utf-8")).hexdigest()
            unique_id = f"{tx_hash}:{category.value}:sha256:{digest}"

    return NormalizedTransfer(
        unique_id=unique_id,
        hash=tx_hash,
        block_number=block_number,
        timestamp=block_timestamp,
        from_address=from_address,
        to_address=to_address,
        direction=direction,
        category=category,
        value=value_decimal,
        raw_value=raw_value_str,
        asset=asset,
        token_address=token_address,
        token_decimals=token_decimals,
        token_id=token_id,
        erc1155_metadata=erc1155_entries,
        metadata=TransferMetadata(block_timestamp=block_timestamp),
    )


class CursorPayload(BaseModel):
    """Strict schema for stateless HMAC-SHA256 signed pagination cursor payloads."""

    model_config = ConfigDict(extra="forbid", strict=True)

    v: Literal[1] = 1
    network: str = Field(..., min_length=1, max_length=64)
    chain_id: int = Field(..., gt=0, le=_MAX_BLOCK_NUMBER)
    wallet: str = Field(..., min_length=42, max_length=42)
    direction: TransferDirectionFilter
    categories: list[TransferCategory] = Field(..., min_length=1, max_length=5)
    from_block: str = Field(default="0x0", min_length=1, max_length=66)
    to_block: str = Field(default="latest", min_length=1, max_length=66)
    order: SortOrder
    exclude_zero_value: bool
    in_page_key: str | None = Field(default=None, max_length=_MAX_PAGE_KEY_LENGTH)
    in_exhausted: bool
    in_frontier_block: int | None = Field(default=None, ge=0, le=_MAX_BLOCK_NUMBER)
    out_page_key: str | None = Field(default=None, max_length=_MAX_PAGE_KEY_LENGTH)
    out_exhausted: bool
    out_frontier_block: int | None = Field(default=None, ge=0, le=_MAX_BLOCK_NUMBER)
    last_emitted_block: int | None = Field(default=None, ge=0, le=_MAX_BLOCK_NUMBER)
    boundary_ids: list[_BoundaryIdStr] = Field(default_factory=list, max_length=_MAX_BOUNDARY_IDS)
    carry_over: list[dict[str, Any]] = Field(default_factory=list, max_length=_MAX_CARRY_OVER_ITEMS)

    @field_validator("direction", mode="before")
    @classmethod
    def _parse_strict_direction(cls, value: Any) -> TransferDirectionFilter:
        if isinstance(value, TransferDirectionFilter):
            return value
        if isinstance(value, str):
            return TransferDirectionFilter(value)
        raise ValueError("direction must be a valid TransferDirectionFilter string")

    @field_validator("order", mode="before")
    @classmethod
    def _parse_strict_order(cls, value: Any) -> SortOrder:
        if isinstance(value, SortOrder):
            return value
        if isinstance(value, str):
            return SortOrder(value)
        raise ValueError("order must be a valid SortOrder string")

    @field_validator("categories", mode="before")
    @classmethod
    def _parse_strict_categories(cls, value: Any) -> list[TransferCategory]:
        if not isinstance(value, list):
            raise ValueError("categories must be a list of TransferCategory strings")
        parsed: list[TransferCategory] = []
        for item in value:
            if isinstance(item, TransferCategory):
                parsed.append(item)
            elif isinstance(item, str):
                parsed.append(TransferCategory(item))
            else:
                raise ValueError("Each category must be a valid TransferCategory string")
        return parsed


class DecodedCursorState(BaseModel):
    """Validated runtime cursor state with parsed carry-over NormalizedTransfer records."""

    model_config = ConfigDict(extra="forbid")

    in_page_key: str | None
    in_exhausted: bool
    in_frontier_block: int | None = None
    out_page_key: str | None
    out_exhausted: bool
    out_frontier_block: int | None = None
    last_emitted_block: int | None = None
    boundary_ids: list[str] = Field(default_factory=list)
    carry_over: list[NormalizedTransfer]


def _validate_cursor_page_key(page_key: str | None) -> None:
    """Validate optional pageKey stored inside a pagination cursor."""
    if page_key is None:
        return
    if not page_key.strip() or len(page_key) > _MAX_PAGE_KEY_LENGTH:
        raise InvalidCursorError("Invalid page key in pagination cursor.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in page_key):
        raise InvalidCursorError("Invalid control characters in cursor page key.")


def _validate_carry_over_record(
    raw_item: dict[str, Any],
    *,
    wallet: str,
    direction_filter: TransferDirectionFilter,
    canonical_cats: Sequence[TransferCategory],
    exclude_zero_value: bool,
) -> NormalizedTransfer:
    """Strictly validate a deserialized carry-over record against wallet and query constraints."""
    try:
        item = NormalizedTransfer.model_validate(raw_item)
    except ValidationError as exc:
        raise InvalidCursorError(
            "Invalid carry-over transfer record in pagination cursor."
        ) from exc

    if not item.unique_id or len(item.unique_id) > _MAX_UNIQUE_ID_LENGTH:
        raise InvalidCursorError("Invalid unique_id length in cursor carry-over record.")

    if item.erc1155_metadata is not None and len(item.erc1155_metadata) > _MAX_ERC1155_METADATA_ITEMS:
        raise InvalidCursorError("Excessive erc1155_metadata entries in cursor carry-over record.")

    if not _TX_HASH_PATTERN.fullmatch(item.hash):
        raise InvalidCursorError("Invalid transaction hash in cursor carry-over record.")

    try:
        checksum_from = validate_evm_address(item.from_address)
    except InvalidWalletAddressError as exc:
        raise InvalidCursorError("Invalid sender address in cursor carry-over record.") from exc
    if checksum_from != item.from_address:
        raise InvalidCursorError("Non-checksummed sender address in cursor carry-over record.")

    if item.to_address is not None:
        try:
            checksum_to = validate_evm_address(item.to_address)
        except InvalidWalletAddressError as exc:
            raise InvalidCursorError(
                "Invalid recipient address in cursor carry-over record."
            ) from exc
        if checksum_to != item.to_address:
            raise InvalidCursorError(
                "Non-checksummed recipient address in cursor carry-over record."
            )

    if item.token_address is not None:
        try:
            checksum_token = validate_evm_address(item.token_address)
        except InvalidWalletAddressError as exc:
            raise InvalidCursorError("Invalid token address in cursor carry-over record.") from exc
        if checksum_token != item.token_address:
            raise InvalidCursorError("Non-checksummed token address in cursor carry-over record.")

    if item.raw_value is not None:
        if not item.raw_value.isdigit() or int(item.raw_value) > _MAX_UINT256:
            raise InvalidCursorError("Invalid raw_value in cursor carry-over record.")

    if item.value is not None:
        try:
            _validate_decimal_bounds(item.value)
        except IndexedTransferProviderError as exc:
            raise InvalidCursorError("Invalid decimal value in cursor carry-over record.") from exc

    if item.category not in canonical_cats:
        raise CursorQueryMismatchError()

    try:
        actual_direction = classify_transfer_direction(
            wallet_address=wallet,
            from_address=item.from_address,
            to_address=item.to_address,
        )
    except IndexedTransferProviderError as exc:
        raise InvalidCursorError(
            "Carry-over transfer record does not belong to the requested wallet."
        ) from exc

    if actual_direction != item.direction:
        raise InvalidCursorError(
            "Carry-over transfer direction does not match sender and recipient addresses."
        )

    if not _should_keep_transfer(
        item,
        direction=direction_filter,
        categories=canonical_cats,
        exclude_zero_value=exclude_zero_value,
    ):
        raise InvalidCursorError("Carry-over transfer record violates active query filters.")

    return item


class TransferCursorCodec:
    """Stateless HMAC-SHA256 cursor encoder and verifier."""

    def __init__(self, *, secret: str | None, max_length: int = MAX_CURSOR_LENGTH) -> None:
        cleaned = secret.strip() if isinstance(secret, str) else None
        self._secret = cleaned or None
        self._max_length = max_length

    def require_secret(self) -> bytes:
        """Ensure TRANSFER_CURSOR_SECRET is configured and return UTF-8 secret bytes."""
        return self._require_secret()

    def _require_secret(self) -> bytes:
        if not self._secret:
            raise ConfigurationError(
                "TRANSFER_CURSOR_SECRET is required to issue or verify pagination cursors."
            )
        return self._secret.encode("utf-8")

    @staticmethod
    def _compute_signature(
        secret_bytes: bytes,
        payload_b64: str,
        *,
        domain_separator: bytes = _DOMAIN_SEPARATOR,
    ) -> str:
        digest = hmac.new(
            secret_bytes,
            domain_separator + payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

    @staticmethod
    def _urlsafe_b64decode_no_pad(segment: str) -> bytes:
        if not segment or len(segment) % 4 == 1 or not _B64_URL_NO_PAD_PATTERN.fullmatch(segment):
            raise InvalidCursorError("Malformed pagination cursor encoding.")
        padding = "=" * (-len(segment) % 4)
        try:
            decoded = base64.urlsafe_b64decode(segment + padding)
        except Exception as exc:
            raise InvalidCursorError("Malformed pagination cursor encoding.") from exc
        canonical_reencoded = base64.urlsafe_b64encode(decoded).rstrip(b"=").decode("ascii")
        if canonical_reencoded != segment:
            raise InvalidCursorError("Non-canonical pagination cursor Base64 encoding.")
        return decoded

    def encode(
        self,
        *,
        network: str,
        chain_id: int,
        wallet: str,
        direction: TransferDirectionFilter,
        categories: Sequence[TransferCategory],
        order: SortOrder,
        exclude_zero_value: bool,
        in_page_key: str | None,
        in_exhausted: bool,
        out_page_key: str | None,
        out_exhausted: bool,
        carry_over: Sequence[NormalizedTransfer],
        from_block: str = "0x0",
        to_block: str = "latest",
        in_frontier_block: int | None = None,
        out_frontier_block: int | None = None,
        last_emitted_block: int | None = None,
        boundary_ids: Sequence[str] = (),
        seen_ids: Sequence[str] = (),
    ) -> str:
        """Serialize, bind, and HMAC-SHA256 sign pagination state into a URL-safe cursor."""
        secret_bytes = self._require_secret()
        canonical_cats = normalize_categories(categories)
        canonical_from = normalize_block_bound(from_block, default="0x0", field_name="from_block")
        canonical_to = normalize_block_bound(to_block, default="latest", field_name="to_block")
        effective_boundary = list(boundary_ids) if boundary_ids else list(seen_ids)

        try:
            payload_model = CursorPayload(
                v=1,
                network=network,
                chain_id=chain_id,
                wallet=wallet,
                direction=direction,
                categories=canonical_cats,
                from_block=canonical_from,
                to_block=canonical_to,
                order=order,
                exclude_zero_value=exclude_zero_value,
                in_page_key=in_page_key,
                in_exhausted=in_exhausted,
                in_frontier_block=in_frontier_block,
                out_page_key=out_page_key,
                out_exhausted=out_exhausted,
                out_frontier_block=out_frontier_block,
                last_emitted_block=last_emitted_block,
                boundary_ids=effective_boundary[-_MAX_BOUNDARY_IDS:],
                carry_over=[item.model_dump(mode="json") for item in carry_over],
            )
        except ValidationError as exc:
            raise TransferOrderingResolutionError(
                "Pagination carry-over buffer exceeded safe continuation bounds."
            ) from exc

        canonical_json = json.dumps(
            payload_model.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        compressed_payload = zlib.compress(canonical_json, level=9)
        payload_b64 = base64.urlsafe_b64encode(compressed_payload).rstrip(b"=").decode("ascii")
        sig_b64 = self._compute_signature(
            secret_bytes,
            payload_b64,
            domain_separator=_DOMAIN_SEPARATOR_V2,
        )
        token = f"{_CURSOR_VERSION_V2}.{payload_b64}.{sig_b64}"
        if len(token) > self._max_length:
            raise TransferOrderingResolutionError(
                "Generated pagination cursor exceeded maximum continuation size."
            )
        return token

    def decode_and_verify(
        self,
        cursor: str,
        *,
        network: str,
        chain_id: int,
        wallet: str,
        direction: TransferDirectionFilter,
        categories: Sequence[TransferCategory],
        order: SortOrder,
        exclude_zero_value: bool,
        from_block: str = "0x0",
        to_block: str = "latest",
    ) -> DecodedCursorState:
        """Verify HMAC signature first, validate schema, and enforce query parameter binding."""
        if not isinstance(cursor, str) or not cursor:
            raise InvalidCursorError("Pagination cursor must be a non-empty string.")
        if len(cursor) > self._max_length:
            raise InvalidCursorError("Pagination cursor exceeds maximum allowed length.")

        secret_bytes = self._require_secret()

        parts = cursor.split(".")
        if (
            len(parts) != 3
            or parts[0] not in {_CURSOR_VERSION, _CURSOR_VERSION_V2}
            or not parts[1]
            or not parts[2]
        ):
            raise InvalidCursorError("Malformed pagination cursor structure.")

        cursor_version, payload_b64, actual_sig = parts
        if not _B64_URL_NO_PAD_PATTERN.fullmatch(actual_sig):
            raise InvalidCursorError("Invalid pagination cursor signature.")

        domain_separator = (
            _DOMAIN_SEPARATOR_V2 if cursor_version == _CURSOR_VERSION_V2 else _DOMAIN_SEPARATOR
        )
        expected_sig = self._compute_signature(
            secret_bytes,
            payload_b64,
            domain_separator=domain_separator,
        )

        try:
            actual_sig_bytes = actual_sig.encode("ascii")
            expected_sig_bytes = expected_sig.encode("ascii")
        except UnicodeEncodeError as exc:
            raise InvalidCursorError("Invalid pagination cursor signature.") from exc

        # Constant-time signature verification BEFORE trusting, decompressing, or parsing payload
        if not hmac.compare_digest(actual_sig_bytes, expected_sig_bytes):
            raise InvalidCursorError("Invalid pagination cursor signature.")

        decoded_bytes = self._urlsafe_b64decode_no_pad(payload_b64)
        if cursor_version == _CURSOR_VERSION_V2:
            try:
                decompressor = zlib.decompressobj()
                raw_bytes = decompressor.decompress(
                    decoded_bytes,
                    _MAX_DECOMPRESSED_CURSOR_BYTES + 1,
                )
                if (
                    not decompressor.eof
                    or decompressor.unconsumed_tail
                    or len(raw_bytes) > _MAX_DECOMPRESSED_CURSOR_BYTES
                ):
                    raise InvalidCursorError(
                        "Decompressed pagination cursor exceeded safe bounds."
                    )
            except InvalidCursorError:
                raise
            except zlib.error as exc:
                raise InvalidCursorError("Malformed compressed pagination cursor.") from exc
        else:
            raw_bytes = decoded_bytes

        try:
            raw_obj = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise InvalidCursorError("Malformed pagination cursor payload.") from exc

        if not isinstance(raw_obj, dict):
            raise InvalidCursorError("Malformed pagination cursor payload.")

        try:
            payload = CursorPayload.model_validate(raw_obj)
        except ValidationError as exc:
            raise InvalidCursorError("Pagination cursor payload failed validation.") from exc

        canonical_cats = normalize_categories(categories)
        canonical_from = normalize_block_bound(from_block, default="0x0", field_name="from_block")
        canonical_to = normalize_block_bound(to_block, default="latest", field_name="to_block")
        if (
            payload.network != network
            or payload.chain_id != chain_id
            or payload.wallet != wallet
            or payload.direction != direction
            or payload.categories != canonical_cats
            or payload.from_block != canonical_from
            or payload.to_block != canonical_to
            or payload.order != order
            or payload.exclude_zero_value != exclude_zero_value
        ):
            raise CursorQueryMismatchError()

        _validate_cursor_page_key(payload.in_page_key)
        _validate_cursor_page_key(payload.out_page_key)

        if payload.in_exhausted and payload.in_page_key is not None:
            raise InvalidCursorError("Inconsistent incoming stream state in cursor.")
        if payload.out_exhausted and payload.out_page_key is not None:
            raise InvalidCursorError("Inconsistent outgoing stream state in cursor.")
        if direction == TransferDirectionFilter.INCOMING and (
            not payload.out_exhausted
            or payload.out_page_key is not None
            or payload.out_frontier_block is not None
        ):
            raise InvalidCursorError("Inconsistent outgoing stream state for incoming query.")
        if direction == TransferDirectionFilter.OUTGOING and (
            not payload.in_exhausted
            or payload.in_page_key is not None
            or payload.in_frontier_block is not None
        ):
            raise InvalidCursorError("Inconsistent incoming stream state for outgoing query.")

        validated_carry_over: list[NormalizedTransfer] = []
        for raw_item in payload.carry_over:
            validated_carry_over.append(
                _validate_carry_over_record(
                    raw_item,
                    wallet=wallet,
                    direction_filter=direction,
                    canonical_cats=canonical_cats,
                    exclude_zero_value=exclude_zero_value,
                )
            )

        return DecodedCursorState(
            in_page_key=payload.in_page_key,
            in_exhausted=payload.in_exhausted,
            in_frontier_block=payload.in_frontier_block,
            out_page_key=payload.out_page_key,
            out_exhausted=payload.out_exhausted,
            out_frontier_block=payload.out_frontier_block,
            last_emitted_block=payload.last_emitted_block,
            boundary_ids=list(payload.boundary_ids),
            carry_over=validated_carry_over,
        )


def _sort_transfers(
    transfers: list[NormalizedTransfer],
    *,
    order: SortOrder,
) -> list[NormalizedTransfer]:
    """Deterministically sort normalized transfers by block height and tie-breaker identity.

    Note: Alchemy's alchemy_getAssetTransfers payload does not expose transactionIndex
    or logIndex, so exact intra-block EVM execution chronology cannot be inferred from
    upstream fields. Within the same block_number, transfers are ordered deterministically
    by (hash, unique_id) so dual-stream merging and cursor pagination remain stable.
    """
    if order == SortOrder.DESC:
        return sorted(
            transfers,
            key=lambda t: (-t.block_number, t.hash, t.unique_id),
        )
    return sorted(
        transfers,
        key=lambda t: (t.block_number, t.hash, t.unique_id),
    )


def _should_keep_transfer(
    transfer: NormalizedTransfer,
    *,
    direction: TransferDirectionFilter,
    categories: Sequence[TransferCategory],
    exclude_zero_value: bool,
) -> bool:
    """Apply direction, category, and zero-value filters defensively."""
    if transfer.category not in categories:
        return False
    if direction == TransferDirectionFilter.INCOMING and transfer.direction not in {
        TransferDirection.INCOMING,
        TransferDirection.SELF,
    }:
        return False
    if direction == TransferDirectionFilter.OUTGOING and transfer.direction not in {
        TransferDirection.OUTGOING,
        TransferDirection.SELF,
    }:
        return False
    if (
        exclude_zero_value
        and transfer.category not in {TransferCategory.ERC721, TransferCategory.ERC1155}
        and transfer.value is not None
        and transfer.value == 0
    ):
        return False
    return True

def _is_already_emitted_by_frontier(
    *,
    block_number: int,
    unique_id: str,
    last_emitted_block: int | None,
    boundary_ids: set[str],
    order: SortOrder,
) -> bool:
    """Return True if the transfer has already been emitted in a previous page."""
    return unique_id in boundary_ids

def _is_stream_frontier_resolved(
    *,
    exhausted: bool,
    frontier_block: int | None,
    cutoff_block: int,
    order: SortOrder,
) -> bool:
    """Return True when no unfetched record from this stream can precede cutoff_block."""
    if exhausted:
        return True
    if frontier_block is None:
        return False
    if order == SortOrder.DESC:
        return frontier_block < cutoff_block
    return frontier_block > cutoff_block


def _evaluate_pagination_readiness(
    *,
    buffer: list[NormalizedTransfer],
    limit: int,
    order: SortOrder,
    in_exhausted: bool,
    in_frontier_block: int | None,
    out_exhausted: bool,
    out_frontier_block: int | None,
    single_stream: bool = False,
) -> tuple[bool, bool, bool]:
    """Return (is_page_ready, in_stream_resolved, out_stream_resolved)."""
    if len(buffer) < limit and (not in_exhausted or not out_exhausted):
        return False, in_exhausted, out_exhausted

    if not buffer:
        return True, True, True

    if single_stream:
        return True, True, True

    sorted_preview = _sort_transfers(buffer, order=order)
    cutoff_block = sorted_preview[min(len(sorted_preview), limit) - 1].block_number
    in_resolved = _is_stream_frontier_resolved(
        exhausted=in_exhausted,
        frontier_block=in_frontier_block,
        cutoff_block=cutoff_block,
        order=order,
    )
    out_resolved = _is_stream_frontier_resolved(
        exhausted=out_exhausted,
        frontier_block=out_frontier_block,
        cutoff_block=cutoff_block,
        order=order,
    )
    return (in_resolved and out_resolved), in_resolved, out_resolved


class WalletTransferService:
    """Orchestrate indexed wallet transfer retrieval, normalization, filtering, and pagination."""

    def __init__(
        self,
        *,
        provider: IndexedTransferProvider,
        settings: Settings,
        max_fetch_rounds: int = _MAX_STREAM_FETCH_ROUNDS,
    ) -> None:
        if isinstance(max_fetch_rounds, bool) or max_fetch_rounds < 1:
            raise ValueError("max_fetch_rounds must be a positive integer.")
        self._provider = provider
        self._settings = settings
        self._max_fetch_rounds = max_fetch_rounds
        self._cursor_codec = TransferCursorCodec(secret=settings.transfer_cursor_secret)

    async def get_wallet_transfers(
        self,
        *,
        address: str,
        direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
        categories: Sequence[TransferCategory] | None = None,
        from_block: str | int | None = None,
        to_block: str | int | None = None,
        order: SortOrder = SortOrder.DESC,
        limit: int = 25,
        cursor: str | None = None,
        exclude_zero_value: bool = True,
    ) -> WalletTransfersResponse:
        """Validate query inputs, retrieve indexed transfers, and return paginated response."""
        checksum_address = validate_evm_address(address)

        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 100:
            raise InvalidTransferFilterError("limit must be an integer between 1 and 100.")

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

        include_incoming = direction_filter in {
            TransferDirectionFilter.INCOMING,
            TransferDirectionFilter.BOTH,
        }
        include_outgoing = direction_filter in {
            TransferDirectionFilter.OUTGOING,
            TransferDirectionFilter.BOTH,
        }

        if cursor is not None:
            state = self._cursor_codec.decode_and_verify(
                cursor,
                network=self._settings.default_network,
                chain_id=self._settings.default_chain_id,
                wallet=checksum_address,
                direction=direction_filter,
                categories=canonical_categories,
                from_block=canonical_from_block,
                to_block=canonical_to_block,
                order=order_filter,
                exclude_zero_value=exclude_zero_value,
            )
            in_page_key = state.in_page_key if include_incoming else None
            in_exhausted = state.in_exhausted if include_incoming else True
            in_frontier_block = state.in_frontier_block if include_incoming else None
            out_page_key = state.out_page_key if include_outgoing else None
            out_exhausted = state.out_exhausted if include_outgoing else True
            out_frontier_block = state.out_frontier_block if include_outgoing else None
            last_emitted_block = state.last_emitted_block
            boundary_id_set: set[str] = set(state.boundary_ids)
            buffer: list[NormalizedTransfer] = []
            seen_in_request: set[str] = set(boundary_id_set)
            for carried in state.carry_over:
                if carried.unique_id not in seen_in_request:
                    seen_in_request.add(carried.unique_id)
                    buffer.append(carried)
        else:
            in_page_key = None
            in_exhausted = not include_incoming
            in_frontier_block = None
            out_page_key = None
            out_exhausted = not include_outgoing
            out_frontier_block = None
            last_emitted_block = None
            boundary_id_set = set()
            buffer = []
            seen_in_request = set()

        fetch_rounds = 0
        single_stream = include_incoming != include_outgoing

        while fetch_rounds < self._max_fetch_rounds:
            is_ready, in_resolved, out_resolved = _evaluate_pagination_readiness(
                buffer=buffer,
                limit=limit,
                order=order_filter,
                in_exhausted=in_exhausted,
                in_frontier_block=in_frontier_block,
                out_exhausted=out_exhausted,
                out_frontier_block=out_frontier_block,
                single_stream=single_stream,
            )
            if is_ready:
                break

            fetch_rounds += 1
            if single_stream:
                fetch_in = not in_exhausted
                fetch_out = not out_exhausted
                upstream_batch_size = limit
            else:
                if len(buffer) < limit:
                    if (
                        not in_exhausted
                        and not out_exhausted
                        and in_frontier_block is not None
                        and out_frontier_block is not None
                        and in_frontier_block != out_frontier_block
                    ):
                        # Only advance the stream whose frontier is further ahead so a
                        # slower/sparser opposite stream does not accumulate stale items
                        # into the carry-over buffer.
                        if order_filter == SortOrder.DESC:
                            fetch_in = in_frontier_block > out_frontier_block
                            fetch_out = out_frontier_block > in_frontier_block
                        else:
                            fetch_in = in_frontier_block < out_frontier_block
                            fetch_out = out_frontier_block < in_frontier_block
                    else:
                        fetch_in = not in_exhausted
                        fetch_out = not out_exhausted
                    remaining_needed = limit - len(buffer)
                    active_streams = int(fetch_in) + int(fetch_out)
                    per_stream_target = (
                        (remaining_needed + active_streams - 1) // active_streams
                        if active_streams > 0
                        else 1
                    )
                    upstream_batch_size = max(
                        1,
                        min(_MAX_BIDIRECTIONAL_STREAM_BATCH, per_stream_target),
                    )
                else:
                    fetch_in = (not in_exhausted) and (not in_resolved)
                    fetch_out = (not out_exhausted) and (not out_resolved)
                    carry_headroom = _MAX_CARRY_OVER_ITEMS - (len(buffer) - limit)
                    if carry_headroom <= 0:
                        # Cannot buffer additional carry-over items without exceeding
                        # _MAX_CARRY_OVER_ITEMS; stop fetching and fail explicitly if
                        # the frontier remains unresolved.
                        break
                    # When both streams are unresolved, advance the one further ahead
                    # so we don't overshoot carry-over headroom with both streams at once.
                    if (
                        fetch_in
                        and fetch_out
                        and in_frontier_block is not None
                        and out_frontier_block is not None
                        and in_frontier_block != out_frontier_block
                    ):
                        if order_filter == SortOrder.DESC:
                            fetch_in = in_frontier_block > out_frontier_block
                            fetch_out = out_frontier_block > in_frontier_block
                        else:
                            fetch_in = in_frontier_block < out_frontier_block
                            fetch_out = out_frontier_block < in_frontier_block
                    active_streams = int(fetch_in) + int(fetch_out)
                    if active_streams > 0:
                        upstream_batch_size = max(
                            1,
                            min(
                                _MAX_BIDIRECTIONAL_STREAM_BATCH,
                                carry_headroom // active_streams,
                            ),
                        )
                    else:
                        upstream_batch_size = 1

            if fetch_in:
                in_page = await self._provider.get_asset_transfers(
                    AssetTransferQuery(
                        to_address=checksum_address,
                        categories=tuple(canonical_categories),
                        from_block=canonical_from_block,
                        to_block=canonical_to_block,
                        order=order_filter,
                        exclude_zero_value=exclude_zero_value,
                        with_metadata=True,
                        max_count=upstream_batch_size,
                        page_key=in_page_key,
                    )
                )
                for raw_item in in_page.transfers:
                    normalized = normalize_raw_transfer(
                        raw_item,
                        wallet_address=checksum_address,
                    )
                    if in_frontier_block is None:
                        in_frontier_block = normalized.block_number
                    elif order_filter == SortOrder.DESC:
                        in_frontier_block = min(in_frontier_block, normalized.block_number)
                    else:
                        in_frontier_block = max(in_frontier_block, normalized.block_number)

                    if (
                        normalized.unique_id not in seen_in_request
                        and not _is_already_emitted_by_frontier(
                            block_number=normalized.block_number,
                            unique_id=normalized.unique_id,
                            last_emitted_block=last_emitted_block,
                            boundary_ids=boundary_id_set,
                            order=order_filter,
                        )
                        and _should_keep_transfer(
                            normalized,
                            direction=direction_filter,
                            categories=canonical_categories,
                            exclude_zero_value=exclude_zero_value,
                        )
                    ):
                        seen_in_request.add(normalized.unique_id)
                        buffer.append(normalized)

                in_page_key = in_page.page_key
                if in_page_key is None:
                    in_exhausted = True

            if fetch_out:
                out_page = await self._provider.get_asset_transfers(
                    AssetTransferQuery(
                        from_address=checksum_address,
                        categories=tuple(canonical_categories),
                        from_block=canonical_from_block,
                        to_block=canonical_to_block,
                        order=order_filter,
                        exclude_zero_value=exclude_zero_value,
                        with_metadata=True,
                        max_count=upstream_batch_size,
                        page_key=out_page_key,
                    )
                )
                for raw_item in out_page.transfers:
                    normalized = normalize_raw_transfer(
                        raw_item,
                        wallet_address=checksum_address,
                    )
                    if out_frontier_block is None:
                        out_frontier_block = normalized.block_number
                    elif order_filter == SortOrder.DESC:
                        out_frontier_block = min(out_frontier_block, normalized.block_number)
                    else:
                        out_frontier_block = max(out_frontier_block, normalized.block_number)

                    if (
                        normalized.unique_id not in seen_in_request
                        and not _is_already_emitted_by_frontier(
                            block_number=normalized.block_number,
                            unique_id=normalized.unique_id,
                            last_emitted_block=last_emitted_block,
                            boundary_ids=boundary_id_set,
                            order=order_filter,
                        )
                        and _should_keep_transfer(
                            normalized,
                            direction=direction_filter,
                            categories=canonical_categories,
                            exclude_zero_value=exclude_zero_value,
                        )
                    ):
                        seen_in_request.add(normalized.unique_id)
                        buffer.append(normalized)

                out_page_key = out_page.page_key
                if out_page_key is None:
                    out_exhausted = True

        is_ready, _, _ = _evaluate_pagination_readiness(
            buffer=buffer,
            limit=limit,
            order=order_filter,
            in_exhausted=in_exhausted,
            in_frontier_block=in_frontier_block,
            out_exhausted=out_exhausted,
            out_frontier_block=out_frontier_block,
            single_stream=single_stream,
        )
        if not is_ready:
            logger.warning(
                "Unable to establish globally ordered wallet transfers within fetch bounds",
                extra={
                    "network": self._settings.default_network,
                    "chain_id": self._settings.default_chain_id,
                    "direction": direction_filter.value,
                    "order": order_filter.value,
                    "fetch_rounds": fetch_rounds,
                    "buffer_size": len(buffer),
                    "in_exhausted": in_exhausted,
                    "out_exhausted": out_exhausted,
                },
            )
            raise TransferOrderingResolutionError()

        ordered_transfers = _sort_transfers(buffer, order=order_filter)
        page_items = ordered_transfers[:limit]
        carry_over = ordered_transfers[limit:]
        has_more = bool(carry_over) or (not in_exhausted) or (not out_exhausted)

        next_cursor: str | None = None
        if has_more:
            if not self._settings.has_transfer_cursor_secret:
                self._cursor_codec.require_secret()
            next_last_block = page_items[-1].block_number if page_items else last_emitted_block
            next_boundary_ids: list[str] = []
            if next_last_block is not None:
                prior_same_block = (
                    list(boundary_id_set)
                    if last_emitted_block == next_last_block
                    else []
                )
                emitted_same_block = [
                    item.unique_id for item in page_items if item.block_number == next_last_block
                ]
                next_boundary_ids = list(dict.fromkeys([*prior_same_block, *emitted_same_block]))[
                    -_MAX_BOUNDARY_IDS:
                ]

            next_cursor = self._cursor_codec.encode(
                network=self._settings.default_network,
                chain_id=self._settings.default_chain_id,
                wallet=checksum_address,
                direction=direction_filter,
                categories=canonical_categories,
                from_block=canonical_from_block,
                to_block=canonical_to_block,
                order=order_filter,
                exclude_zero_value=exclude_zero_value,
                in_page_key=in_page_key if not in_exhausted else None,
                in_exhausted=in_exhausted,
                in_frontier_block=in_frontier_block,
                out_page_key=out_page_key if not out_exhausted else None,
                out_exhausted=out_exhausted,
                out_frontier_block=out_frontier_block,
                last_emitted_block=next_last_block,
                boundary_ids=next_boundary_ids,
                carry_over=carry_over,
            )

        logger.info(
            "Retrieved indexed Base Mainnet wallet transfers",
            extra={
                "network": self._settings.default_network,
                "chain_id": self._settings.default_chain_id,
                "direction": direction_filter.value,
                "category_count": len(canonical_categories),
                "returned_count": len(page_items),
                "has_more": has_more,
                "provider": self._provider.provider_name,
            },
        )

        return WalletTransfersResponse(
            address=checksum_address,
            network=self._settings.default_network,
            chain_id=self._settings.default_chain_id,
            direction=direction_filter,
            categories=canonical_categories,
            from_block=canonical_from_block,
            to_block=canonical_to_block,
            order=order_filter,
            exclude_zero_value=exclude_zero_value,
            limit=limit,
            count=len(page_items),
            has_more=has_more,
            next_cursor=next_cursor,
            transfers=page_items,
            provider=self._provider.provider_name,
            timestamp=datetime.now(UTC),
        )