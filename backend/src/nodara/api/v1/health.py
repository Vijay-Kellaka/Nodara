"""Health check endpoint for NODARA API v1."""

from datetime import UTC, datetime

from fastapi import APIRouter, status

from nodara.api.dependencies import SettingsDep
from nodara.schemas.health import HealthResponse, NetworkInfo

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Service health check",
    description="Verify that the NODARA API service is running and configuration is valid.",
)
async def get_health(settings: SettingsDep) -> HealthResponse:
    """Return service health, version, environment, and target network metadata."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        network=NetworkInfo(
            name=settings.default_network,
            chain_id=settings.default_chain_id,
        ),
        timestamp=datetime.now(UTC),
    )
