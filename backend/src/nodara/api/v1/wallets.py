"""Wallet overview, transfers, activity summary, and indicators-only risk endpoints."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from nodara.api.dependencies import (
    WalletActivityServiceDep,
    WalletRiskServiceDep,
    WalletServiceDep,
    WalletTransferServiceDep,
)
from nodara.core.exceptions import InvalidTransferFilterError
from nodara.schemas.intelligence import WalletActivitySummaryResponse
from nodara.schemas.risk import WalletRiskAssessmentResponse
from nodara.schemas.transfers import (
    SortOrder,
    TransferCategory,
    TransferDirectionFilter,
    WalletTransfersResponse,
)
from nodara.schemas.wallet import WalletOverviewResponse

router = APIRouter(prefix="/wallets", tags=["Wallets"])


def _resolve_requested_categories(
    category: list[TransferCategory] | None,
    categories: str | None,
) -> list[TransferCategory] | None:
    """Merge repeated ?category=... and comma-separated ?categories=... parameters safely."""
    if category is None and categories is None:
        return None

    collected: list[TransferCategory] = []
    if category is not None:
        collected.extend(category)

    if categories is not None:
        raw_parts = [part.strip().lower() for part in categories.split(",")]
        if not raw_parts or any(not part for part in raw_parts):
            raise InvalidTransferFilterError(
                "categories must be a comma-separated list of valid transfer categories."
            )
        for part in raw_parts:
            try:
                collected.append(TransferCategory(part))
            except ValueError as exc:
                raise InvalidTransferFilterError(
                    f"Unsupported transfer category: {part!r}."
                ) from exc

    if not collected:
        raise InvalidTransferFilterError("At least one transfer category must be specified.")
    return collected


@router.get(
    "/{address}/overview",
    response_model=WalletOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet wallet overview",
    description=(
        "Validate an EVM wallet address, normalize it to EIP-55 checksum format, "
        "and retrieve its native ETH balance on Base Mainnet."
    ),
)
async def get_wallet_overview(
    address: str,
    service: WalletServiceDep,
) -> WalletOverviewResponse:
    """Return checksum address, network metadata, and native ETH balance."""
    return await service.get_wallet_overview(address)


@router.get(
    "/{address}/transfers",
    response_model=WalletTransfersResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet indexed wallet transfers",
    description=(
        "Retrieve normalized incoming and outgoing asset transfers for an EVM wallet "
        "on Base Mainnet with category, block-range, and HMAC-SHA256 cursor pagination."
    ),
)
async def get_wallet_transfers(
    address: str,
    service: WalletTransferServiceDep,
    direction: Annotated[
        TransferDirectionFilter,
        Query(description="Filter by wallet-relative direction: incoming, outgoing, or both."),
    ] = TransferDirectionFilter.BOTH,
    category: Annotated[
        list[TransferCategory] | None,
        Query(description="Repeatable asset transfer category filter."),
    ] = None,
    categories: Annotated[
        str | None,
        Query(description="Comma-separated asset transfer categories."),
    ] = None,
    from_block: Annotated[
        str | None,
        Query(description="Inclusive lower block bound (integer, 0x-hex, or tag; default 0x0)."),
    ] = None,
    to_block: Annotated[
        str | None,
        Query(description="Inclusive upper block bound (integer, 0x-hex, or tag; default latest)."),
    ] = None,
    order: Annotated[
        SortOrder,
        Query(description="Block sort order: asc or desc."),
    ] = SortOrder.DESC,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Number of transfers per page (1 to 100)."),
    ] = 25,
    cursor: Annotated[
        str | None,
        Query(description="Opaque HMAC-SHA256 signed pagination cursor."),
    ] = None,
    exclude_zero_value: Annotated[
        bool,
        Query(description="Exclude zero-value fungible/native transfers."),
    ] = True,
) -> WalletTransfersResponse:
    """Return normalized, direction-classified, paginated indexed transfers."""
    resolved_categories = _resolve_requested_categories(category, categories)
    return await service.get_wallet_transfers(
        address=address,
        direction=direction,
        categories=resolved_categories,
        from_block=from_block,
        to_block=to_block,
        order=order,
        limit=limit,
        cursor=cursor,
        exclude_zero_value=exclude_zero_value,
    )


@router.get(
    "/{address}/activity-summary",
    response_model=WalletActivitySummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet deterministic wallet activity summary",
    description=(
        "Compute deterministic activity totals, category breakdowns, per-asset volume flows, "
        "NFT collection counts, timeline bounds, and explicit completeness coverage across "
        "bounded paginated transfers on Base Mainnet."
    ),
)
async def get_wallet_activity_summary(
    address: str,
    service: WalletActivityServiceDep,
    direction: Annotated[
        TransferDirectionFilter,
        Query(description="Filter by wallet-relative direction: incoming, outgoing, or both."),
    ] = TransferDirectionFilter.BOTH,
    category: Annotated[
        list[TransferCategory] | None,
        Query(description="Repeatable asset transfer category filter."),
    ] = None,
    categories: Annotated[
        str | None,
        Query(description="Comma-separated asset transfer categories."),
    ] = None,
    from_block: Annotated[
        str | None,
        Query(description="Inclusive lower block bound (integer, 0x-hex, or tag; default 0x0)."),
    ] = None,
    to_block: Annotated[
        str | None,
        Query(description="Inclusive upper block bound (integer, 0x-hex, or tag; default latest)."),
    ] = None,
    order: Annotated[
        SortOrder,
        Query(description="Traversal order for bounded analysis: asc or desc."),
    ] = SortOrder.DESC,
    max_transfers: Annotated[
        int | None,
        Query(
            ge=1,
            description="Maximum number of transfers to analyze in this bounded request.",
        ),
    ] = None,
    exclude_zero_value: Annotated[
        bool,
        Query(description="Exclude zero-value fungible/native transfers."),
    ] = True,
) -> WalletActivitySummaryResponse:
    """Return deterministic wallet activity intelligence with explicit coverage reporting."""
    resolved_categories = _resolve_requested_categories(category, categories)
    return await service.get_wallet_activity_summary(
        address=address,
        direction=direction,
        categories=resolved_categories,
        from_block=from_block,
        to_block=to_block,
        order=order,
        max_transfers=max_transfers,
        exclude_zero_value=exclude_zero_value,
    )


@router.get(
    "/{address}/risk-assessment",
    response_model=WalletRiskAssessmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet indicators-only wallet risk assessment",
    description=(
        "Evaluate 7 approved deterministic, evidence-backed risk indicators "
        "(ruleset m4-indicators-1.0.0) over bounded wallet transfers on Base Mainnet. "
        "Indicators-only mode returns no composite score, risk level, or severity labels."
    ),
)
async def get_wallet_risk_assessment(
    address: str,
    service: WalletRiskServiceDep,
    direction: Annotated[
        TransferDirectionFilter,
        Query(description="Filter by wallet-relative direction: incoming, outgoing, or both."),
    ] = TransferDirectionFilter.BOTH,
    category: Annotated[
        list[TransferCategory] | None,
        Query(description="Repeatable asset transfer category filter."),
    ] = None,
    categories: Annotated[
        str | None,
        Query(description="Comma-separated asset transfer categories."),
    ] = None,
    from_block: Annotated[
        str | None,
        Query(description="Inclusive lower block bound (integer, 0x-hex, or tag; default 0x0)."),
    ] = None,
    to_block: Annotated[
        str | None,
        Query(description="Inclusive upper block bound (integer, 0x-hex, or tag; default latest)."),
    ] = None,
    order: Annotated[
        SortOrder,
        Query(description="Traversal order for bounded analysis: asc or desc."),
    ] = SortOrder.DESC,
    max_transfers: Annotated[
        int | None,
        Query(
            ge=1,
            description="Maximum number of transfers to analyze in this bounded request.",
        ),
    ] = None,
    exclude_zero_value: Annotated[
        bool,
        Query(description="Exclude zero-value fungible/native transfers."),
    ] = True,
) -> WalletRiskAssessmentResponse:
    """Return indicators-only risk assessment with verifiable transfer evidence."""
    resolved_categories = _resolve_requested_categories(category, categories)
    return await service.get_wallet_risk_assessment(
        address=address,
        direction=direction,
        categories=resolved_categories,
        from_block=from_block,
        to_block=to_block,
        order=order,
        max_transfers=max_transfers,
        exclude_zero_value=exclude_zero_value,
    )


@router.get(
    "/{address}/transactions",
    response_model=WalletTransfersResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def get_wallet_transactions_alias(
    address: str,
    service: WalletTransferServiceDep,
    direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
    category: Annotated[list[TransferCategory] | None, Query()] = None,
    categories: str | None = None,
    from_block: str | None = None,
    to_block: str | None = None,
    order: SortOrder = SortOrder.DESC,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
    exclude_zero_value: bool = True,
) -> WalletTransfersResponse:
    """Compatibility alias delegating to the canonical wallet transfers endpoint."""
    return await get_wallet_transfers(
        address=address,
        service=service,
        direction=direction,
        category=category,
        categories=categories,
        from_block=from_block,
        to_block=to_block,
        order=order,
        limit=limit,
        cursor=cursor,
        exclude_zero_value=exclude_zero_value,
    )
