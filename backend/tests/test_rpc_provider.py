"""Unit tests for Web3RPCProvider using mocked AsyncWeb3 calls."""

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest
from web3.exceptions import Web3Exception

from nodara.blockchain.rpc import Web3RPCProvider
from nodara.core.exceptions import BlockchainConnectionError


class _MockEthModule:
    """Mock AsyncWeb3.eth namespace exposing awaitable chain_id and block_number."""

    def __init__(
        self,
        *,
        chain_id_result: Any = 8453,
        block_number_result: Any = 24_000_000,
        raise_error: Exception | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self._chain_id_result = chain_id_result
        self._block_number_result = block_number_result
        self._raise_error = raise_error
        self._delay_seconds = delay_seconds

    @property
    async def chain_id(self) -> Any:
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        return self._chain_id_result

    @property
    async def block_number(self) -> Any:
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        return self._block_number_result


class _MockProvider:
    """Mock AsyncHTTPProvider tracking official async disconnect() calls."""

    def __init__(self) -> None:
        self.disconnect_calls = 0

    async def disconnect(self) -> None:
        self.disconnect_calls += 1


def _build_mock_web3(**kwargs: Any) -> Any:
    return SimpleNamespace(eth=_MockEthModule(**kwargs), provider=_MockProvider())


@pytest.mark.anyio
async def test_web3_provider_fetches_chain_id_and_block_number() -> None:
    """Web3RPCProvider returns integer chain ID and latest block height."""
    mock_w3 = _build_mock_web3(chain_id_result=8453, block_number_result=25_123_456)
    async with Web3RPCProvider(
        "https://mainnet.base.org",
        timeout_seconds=5.0,
        client=mock_w3,
    ) as provider:
        assert provider.provider_name == "web3-json-rpc"
        assert await provider.get_chain_id() == 8453
        assert await provider.get_latest_block_number() == 25_123_456

    assert mock_w3.provider.disconnect_calls == 1


@pytest.mark.anyio
async def test_web3_provider_accepts_genesis_block_zero() -> None:
    """Latest block number 0 is valid and not treated as an error."""
    mock_w3 = _build_mock_web3(chain_id_result=8453, block_number_result=0)
    async with Web3RPCProvider("https://mainnet.base.org", client=mock_w3) as provider:
        assert await provider.get_latest_block_number() == 0


@pytest.mark.anyio
async def test_web3_provider_handles_timeout_without_leaking_secret_url(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Timeouts raise BlockchainConnectionError and never expose RPC URL API keys."""
    secret_url = "https://base-mainnet.g.alchemy.com/v2/TOP_SECRET_KEY_999"
    mock_w3 = _build_mock_web3(delay_seconds=0.2)
    async with Web3RPCProvider(
        secret_url,
        timeout_seconds=0.01,
        client=mock_w3,
    ) as provider:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(BlockchainConnectionError) as exc_info:
                await provider.get_chain_id()

    assert exc_info.value.code == "BLOCKCHAIN_UNAVAILABLE"
    assert "TOP_SECRET_KEY_999" not in exc_info.value.message
    assert "TOP_SECRET_KEY_999" not in caplog.text


@pytest.mark.anyio
async def test_web3_provider_masks_internal_web3_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Internal Web3Exception details and provider keys are never exposed."""
    secret_url = "https://base-mainnet.g.alchemy.com/v2/ANOTHER_SECRET_KEY"
    internal_error = Web3Exception(f"HTTP 429 from {secret_url}")
    mock_w3 = _build_mock_web3(raise_error=internal_error)
    async with Web3RPCProvider(
        secret_url,
        timeout_seconds=5.0,
        client=mock_w3,
    ) as provider:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(BlockchainConnectionError) as exc_info:
                await provider.get_latest_block_number()

    assert "ANOTHER_SECRET_KEY" not in exc_info.value.message
    assert "HTTP 429" not in exc_info.value.message
    assert "ANOTHER_SECRET_KEY" not in caplog.text


@pytest.mark.anyio
async def test_web3_provider_masks_transport_connection_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Low-level OSError/ConnectionError transport failures map to BlockchainConnectionError."""
    mock_w3 = _build_mock_web3(raise_error=ConnectionError("DNS resolution failed"))
    async with Web3RPCProvider("https://mainnet.base.org", client=mock_w3) as provider:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(BlockchainConnectionError) as exc_info:
                await provider.get_chain_id()

    assert exc_info.value.code == "BLOCKCHAIN_UNAVAILABLE"
    assert "DNS resolution failed" not in exc_info.value.message


@pytest.mark.anyio
async def test_web3_provider_rejects_malformed_numeric_responses() -> None:
    """Boolean, None, string, or negative RPC payloads raise BlockchainConnectionError."""
    for invalid_chain in (True, False, None, "0x2105", 0, -8453):
        bad_chain_w3 = _build_mock_web3(chain_id_result=invalid_chain)
        async with Web3RPCProvider("https://mainnet.base.org", client=bad_chain_w3) as provider:
            with pytest.raises(BlockchainConnectionError):
                await provider.get_chain_id()

    for invalid_block in (True, False, None, "0x10", -1):
        bad_block_w3 = _build_mock_web3(block_number_result=invalid_block)
        async with Web3RPCProvider("https://mainnet.base.org", client=bad_block_w3) as provider:
            with pytest.raises(BlockchainConnectionError):
                await provider.get_latest_block_number()


@pytest.mark.anyio
async def test_web3_provider_close_is_idempotent_and_blocks_subsequent_calls() -> None:
    """Repeated or concurrent close() calls disconnect once and block further RPC calls."""
    mock_w3 = _build_mock_web3()
    provider = Web3RPCProvider("https://mainnet.base.org", client=mock_w3)

    await asyncio.gather(provider.close(), provider.close())
    await provider.close()

    assert mock_w3.provider.disconnect_calls == 1

    with pytest.raises(BlockchainConnectionError):
        await provider.get_chain_id()
