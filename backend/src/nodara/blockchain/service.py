"""Service layer for verifying Base Mainnet connectivity and chain status."""

from datetime import UTC, datetime

from nodara.blockchain.base import RPCProvider
from nodara.core.config import Settings
from nodara.core.exceptions import ChainMismatchError
from nodara.core.logging import get_logger
from nodara.schemas.network import NetworkStatusResponse

logger = get_logger(__name__)


class NetworkStatusService:
    """Verify chain ID and retrieve latest block metadata from an RPCProvider."""

    def __init__(self, *, provider: RPCProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def get_network_status(self) -> NetworkStatusResponse:
        """Check RPC connectivity, verify chain ID 8453, and fetch latest block height."""
        chain_id = await self._provider.get_chain_id()
        expected_chain_id = self._settings.default_chain_id

        if chain_id != expected_chain_id:
            logger.warning(
                "Blockchain RPC chain ID mismatch detected",
                extra={
                    "network": self._settings.default_network,
                    "expected_chain_id": expected_chain_id,
                    "actual_chain_id": chain_id,
                    "provider": self._provider.provider_name,
                },
            )
            raise ChainMismatchError(
                f"Connected RPC reported chain ID {chain_id}; expected {expected_chain_id}."
            )

        latest_block = await self._provider.get_latest_block_number()

        logger.info(
            "Verified Base Mainnet RPC connectivity",
            extra={
                "network": self._settings.default_network,
                "chain_id": chain_id,
                "latest_block": latest_block,
                "provider": self._provider.provider_name,
            },
        )

        return NetworkStatusResponse(
            status="connected",
            network=self._settings.default_network,
            chain_id=chain_id,
            expected_chain_id=expected_chain_id,
            chain_id_valid=True,
            latest_block=latest_block,
            provider=self._provider.provider_name,
            timestamp=datetime.now(UTC),
        )
