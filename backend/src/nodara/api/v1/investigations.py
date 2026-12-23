"""Wallet investigation lifecycle, findings, and evidence-grounded AI endpoints."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from nodara.api.dependencies import InvestigationServiceDep
from nodara.schemas.investigations import (
    AskInvestigationRequest,
    CreateInvestigationRequest,
    InvestigationAnswerResponse,
    InvestigationDetailResponse,
    InvestigationFindingsResponse,
    InvestigationListResponse,
    InvestigationStatus,
    InvestigationSummaryResponse,
)

router = APIRouter(prefix="/investigations", tags=["Investigations"])


@router.post(
    "",
    response_model=InvestigationDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create and run a persistent Base Mainnet wallet investigation",
    description=(
        "Validate the target wallet, collect overview/activity/risk snapshots, "
        "persist deterministic Milestone 4 findings, and return the investigation record."
    ),
)
async def create_investigation(
    payload: CreateInvestigationRequest,
    service: InvestigationServiceDep,
) -> InvestigationDetailResponse:
    """Create a persistent wallet investigation and execute M1-M4 data collection."""
    return await service.create_investigation(payload)


@router.get(
    "",
    response_model=InvestigationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List persisted wallet investigation history",
)
async def list_investigations(
    service: InvestigationServiceDep,
    wallet_address: Annotated[
        str | None,
        Query(description="Optional EVM wallet address filter."),
    ] = None,
    status_filter: Annotated[
        InvestigationStatus | None,
        Query(alias="status", description="Optional investigation status filter."),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Maximum number of investigations to return."),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0, description="Zero-based pagination offset."),
    ] = 0,
) -> InvestigationListResponse:
    """Return paginated investigation metadata ordered newest first."""
    return service.list_investigations(
        limit=limit,
        offset=offset,
        wallet_address=wallet_address,
        status=status_filter,
    )


@router.get(
    "/{investigation_id}",
    response_model=InvestigationDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full details for a single investigation",
)
async def get_investigation(
    investigation_id: str,
    service: InvestigationServiceDep,
) -> InvestigationDetailResponse:
    """Return persisted snapshots, findings, and latest AI summary for an investigation."""
    return service.get_investigation(investigation_id)


@router.get(
    "/{investigation_id}/findings",
    response_model=InvestigationFindingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve persisted findings for an investigation",
)
async def get_investigation_findings(
    investigation_id: str,
    service: InvestigationServiceDep,
) -> InvestigationFindingsResponse:
    """Return deterministic findings linked to a persisted investigation."""
    return service.get_findings(investigation_id)


@router.post(
    "/{investigation_id}/summary",
    response_model=InvestigationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate an evidence-grounded AI summary for an investigation",
)
async def generate_investigation_summary(
    investigation_id: str,
    service: InvestigationServiceDep,
) -> InvestigationSummaryResponse:
    """Generate and persist a citation-checked wallet behavior and risk summary."""
    return await service.generate_summary(investigation_id)


@router.post(
    "/{investigation_id}/ask",
    response_model=InvestigationAnswerResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask an evidence-grounded question within an investigation",
)
async def ask_investigation_question(
    investigation_id: str,
    payload: AskInvestigationRequest,
    service: InvestigationServiceDep,
) -> InvestigationAnswerResponse:
    """Answer a natural-language analyst question grounded strictly in stored evidence."""
    return await service.ask_question(
        investigation_id=investigation_id,
        question=payload.question,
    )
