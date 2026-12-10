"""Network status endpoints for Base Mainnet RPC verification."""

from fastapi import APIRouter, status

from nodara.api.dependencies import NetworkStatusServiceDep
from nodara.schemas.network import NetworkStatusResponse

router = APIRouter(prefix="/network", tags=["Network"])


@router.get(
    "/status",
    response_model=NetworkStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Base Mainnet RPC connectivity status",
    description=(
        "Verify connectivity to the configured Base Mainnet RPC endpoint, "
        "confirm chain ID 8453, and retrieve the latest block number."
    ),
)
async def get_network_status(
    service: NetworkStatusServiceDep,
) -> NetworkStatusResponse:
    """Return live Base Mainnet RPC connection status and latest block height."""
    return await service.get_network_status()
