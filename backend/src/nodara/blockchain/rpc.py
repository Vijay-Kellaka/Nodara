"""Web3.py-backed asynchronous JSON-RPC provider implementation."""

import asyncio
import inspect
from collections.abc import Coroutine
from typing import Any
from urllib.parse import urlparse

from web3 import AsyncHTTPProvider, AsyncWeb3
from web3.exceptions import Web3Exception

from nodara.blockchain.base import RPCProvider
from nodara.blockchain.wallet import validate_evm_address
from nodara.core.exceptions import BlockchainConnectionError
from nodara.core.logging import get_logger

logger = get_logger(__name__)


class Web3RPCProvider(RPCProvider):
    """Async Web3.py JSON-RPC provider with strict timeouts and safe lifecycle cleanup."""

    def __init__(
        self,
        rpc_url: str,
        *,
        timeout_seconds: float = 10.0,
        client: AsyncWeb3 | None = None,
    ) -> None:
        self._rpc_url = rpc_url
        self._timeout_seconds = timeout_seconds
        self._rpc_host = urlparse(rpc_url).hostname or "unknown"
        self._closed = False
        self._close_lock = asyncio.Lock()
        self._w3 = client or AsyncWeb3(
            AsyncHTTPProvider(
                rpc_url,
                request_kwargs={"timeout": timeout_seconds},
            )
        )

    @property
    def provider_name(self) -> str:
        """Return provider identifier without exposing endpoint URLs or keys."""
        return "web3-json-rpc"

    async def get_chain_id(self) -> int:
        """Fetch and validate the numeric chain ID from the RPC endpoint."""
        raw_chain_id = await self._execute_rpc_call(
            operation="eth_chainId",
            coro=self._w3.eth.chain_id,
        )
        if (
            isinstance(raw_chain_id, bool)
            or not isinstance(raw_chain_id, int)
            or raw_chain_id <= 0
        ):
            logger.warning(
                "Invalid chain ID payload received from RPC provider",
                extra={"provider": self.provider_name, "rpc_host": self._rpc_host},
            )
            raise BlockchainConnectionError(
                "Received an invalid chain ID response from the RPC provider."
            )
        return raw_chain_id

    async def get_latest_block_number(self) -> int:
        """Fetch and validate the latest block number from the RPC endpoint."""
        raw_block = await self._execute_rpc_call(
            operation="eth_blockNumber",
            coro=self._w3.eth.block_number,
        )
        if isinstance(raw_block, bool) or not isinstance(raw_block, int) or raw_block < 0:
            logger.warning(
                "Invalid block number payload received from RPC provider",
                extra={"provider": self.provider_name, "rpc_host": self._rpc_host},
            )
            raise BlockchainConnectionError(
                "Received an invalid block number response from the RPC provider."
            )
        return raw_block

    async def get_balance_wei(self, address: str) -> int:
        """Fetch and validate the native ETH balance in wei for a wallet address."""
        checksum_address = validate_evm_address(address)
        raw_balance = await self._execute_rpc_call(
            operation="eth_getBalance",
            coro=self._w3.eth.get_balance(checksum_address),
        )
        if (
            isinstance(raw_balance, bool)
            or not isinstance(raw_balance, int)
            or raw_balance < 0
        ):
            logger.warning(
                "Invalid balance payload received from RPC provider",
                extra={"provider": self.provider_name, "rpc_host": self._rpc_host},
            )
            raise BlockchainConnectionError(
                "Received an invalid balance response from the RPC provider."
            )
        return raw_balance

    async def close(self) -> None:
        """Idempotently disconnect the underlying Web3 AsyncHTTPProvider."""
        async with self._close_lock:
            if self._closed:
                return
            self._closed = True

            provider = getattr(self._w3, "provider", None)
            disconnect = getattr(provider, "disconnect", None)
            if callable(disconnect):
                result = disconnect()
                if inspect.isawaitable(result):
                    await result

    async def _execute_rpc_call(
        self,
        *,
        operation: str,
        coro: Coroutine[Any, Any, Any],
    ) -> Any:
        """Execute an async Web3 call with timeout protection and sanitized error handling."""
        if self._closed:
            if inspect.iscoroutine(coro):
                coro.close()
            raise BlockchainConnectionError(
                "Base Mainnet RPC provider is closed."
            )

        try:
            return await asyncio.wait_for(coro, timeout=self._timeout_seconds)
        except TimeoutError as exc:
            logger.warning(
                "Blockchain RPC request timed out",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._rpc_host,
                    "operation": operation,
                    "timeout_seconds": self._timeout_seconds,
                },
            )
            raise BlockchainConnectionError(
                "Base Mainnet RPC request timed out."
            ) from exc
        except Web3Exception as exc:
            logger.warning(
                "Blockchain RPC provider error",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._rpc_host,
                    "operation": operation,
                    "error_type": type(exc).__name__,
                },
            )
            raise BlockchainConnectionError(
                "Base Mainnet RPC provider returned an error."
            ) from exc
        except Exception as exc:
            logger.warning(
                "Unexpected transport error communicating with blockchain RPC",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._rpc_host,
                    "operation": operation,
                    "error_type": type(exc).__name__,
                },
            )
            raise BlockchainConnectionError(
                "Unable to connect to the Base Mainnet RPC provider."
            ) from exc
