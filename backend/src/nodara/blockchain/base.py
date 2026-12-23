"""Provider-agnostic interfaces for EVM JSON-RPC and indexed transfer providers."""

from abc import ABC, abstractmethod
from types import TracebackType
from typing import Self

from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage


class RPCProvider(ABC):
    """Abstract base class for replaceable direct blockchain RPC providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return a safe, non-secret identifier for this RPC provider."""

    @abstractmethod
    async def get_chain_id(self) -> int:
        """Retrieve the EVM chain ID reported by the connected RPC node."""

    @abstractmethod
    async def get_latest_block_number(self) -> int:
        """Retrieve the latest block height from the connected RPC node."""

    @abstractmethod
    async def get_balance_wei(self, address: str) -> int:
        """Retrieve the native asset balance in wei for an EVM wallet address."""

    async def close(self) -> None:
        """Release any underlying HTTP sessions or network resources."""
        return None

    async def __aenter__(self) -> Self:
        """Enter async context manager."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Ensure underlying RPC resources are closed when exiting context."""
        await self.close()


class IndexedTransferProvider(ABC):
    """Abstract base class for indexed blockchain asset-transfer providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return a safe, non-secret identifier for this indexed provider."""

    @abstractmethod
    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        """Retrieve a page of raw indexed asset transfers matching the query."""

    async def close(self) -> None:
        """Release any underlying HTTP sessions or network resources."""
        return None

    async def __aenter__(self) -> Self:
        """Enter async context manager."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Ensure underlying provider resources are closed when exiting context."""
        await self.close()
