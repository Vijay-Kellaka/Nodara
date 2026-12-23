"""Deterministic evidence reference construction, bounding, and ratio formatting helpers."""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext

from nodara.intelligence.activity import resolve_fungible_asset_identity
from nodara.schemas.intelligence import format_exact_decimal
from nodara.schemas.risk import EvidenceReference
from nodara.schemas.transfers import NormalizedTransfer, SortOrder, TransferCategory

_FUNGIBLE_CATEGORIES = frozenset(
    {
        TransferCategory.EXTERNAL,
        TransferCategory.INTERNAL,
        TransferCategory.ERC20,
    }
)

# Bounded precision for human-readable ratio display only.
# Threshold decisions MUST use exact integer cross-multiplication, never formatted ratios.
RATIO_DISPLAY_PRECISION = 28
RATIO_QUANTIZE_UNIT = Decimal("0.000001")


def normalize_utc_timestamp(ts: datetime | None) -> datetime | None:
    """Normalize a naive or timezone-aware datetime to UTC, preserving None."""
    if ts is None:
        return None
    if ts.tzinfo is None:
        return ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC)


def format_bounded_ratio(numerator: int, denominator: int) -> str:
    """Format numerator/denominator as a bounded 6-decimal-place non-scientific string.

    Uses standard 28-digit Decimal precision strictly for display serialization.
    Never use the returned string for threshold comparisons.
    """
    if denominator <= 0:
        raise ValueError("denominator must be positive.")
    with localcontext() as ctx:
        ctx.prec = RATIO_DISPLAY_PRECISION
        ratio = (Decimal(numerator) / Decimal(denominator)).quantize(
            RATIO_QUANTIZE_UNIT,
            rounding=ROUND_HALF_UP,
        )
    text = format(ratio, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text if text and text != "-0" else "0"


def meets_ratio_threshold(
    *,
    numerator: int,
    denominator: int,
    threshold_numerator: int,
    threshold_denominator: int,
) -> bool:
    """Check numerator/denominator >= threshold_numerator/threshold_denominator exactly.

    Uses arbitrary-precision integer cross-multiplication to eliminate floating-point
    and Decimal division rounding errors.
    """
    if denominator <= 0 or threshold_denominator <= 0:
        raise ValueError("denominators must be positive.")
    return numerator * threshold_denominator >= denominator * threshold_numerator


def build_evidence_reference(
    transfer: NormalizedTransfer,
    *,
    evidence_role: str,
    pair_index: int | None = None,
) -> EvidenceReference:
    """Build a verifiable EvidenceReference from a NormalizedTransfer record."""
    asset_key: str | None = None
    symbol: str | None = transfer.asset
    token_address: str | None = transfer.token_address

    if transfer.category in _FUNGIBLE_CATEGORIES:
        asset_key, _status, _cat, resolved_symbol, resolved_addr, _decimals = (
            resolve_fungible_asset_identity(transfer)
        )
        symbol = resolved_symbol
        token_address = resolved_addr

    formatted_value = (
        format_exact_decimal(transfer.value)
        if transfer.value is not None and transfer.value.is_finite()
        else None
    )

    return EvidenceReference(
        unique_id=transfer.unique_id,
        tx_hash=transfer.hash,
        block_number=transfer.block_number,
        timestamp=normalize_utc_timestamp(transfer.timestamp),
        from_address=transfer.from_address,
        to_address=transfer.to_address,
        direction=transfer.direction,
        category=transfer.category,
        asset_key=asset_key,
        symbol=symbol,
        token_address=token_address,
        value=formatted_value,
        evidence_role=evidence_role,
        pair_index=pair_index,
    )


def sort_transfers_for_evidence(
    transfers: Sequence[NormalizedTransfer],
    *,
    order: SortOrder,
) -> list[NormalizedTransfer]:
    """Deterministically sort transfers matching query order with unique_id tie-break."""
    if order == SortOrder.DESC:
        return sorted(transfers, key=lambda tx: (-tx.block_number, tx.unique_id))
    return sorted(transfers, key=lambda tx: (tx.block_number, tx.unique_id))


def bound_evidence(
    references: Sequence[EvidenceReference],
    *,
    max_evidence: int,
) -> tuple[list[EvidenceReference], int, int, bool]:
    """Apply deterministic cap to evidence references and return truncation counts."""
    total_count = len(references)
    limited = list(references[:max_evidence])
    returned_count = len(limited)
    truncated = returned_count < total_count
    return limited, total_count, returned_count, truncated


def build_bounded_transfer_evidence(
    transfers: Sequence[NormalizedTransfer],
    *,
    evidence_role: str,
    order: SortOrder,
    max_evidence: int,
) -> tuple[list[EvidenceReference], int, int, bool]:
    """Sort, convert, and cap transfer evidence records deterministically."""
    ordered = sort_transfers_for_evidence(transfers, order=order)
    refs = [build_evidence_reference(tx, evidence_role=evidence_role) for tx in ordered]
    return bound_evidence(refs, max_evidence=max_evidence)
