"""Unit tests for AlchemyTransferProvider using mocked HTTPX transports."""

import asyncio
import json
import logging
from decimal import Decimal
from typing import Any

import httpx
import pytest

from nodara.blockchain.alchemy import AlchemyTransferProvider
from nodara.core.exceptions import (
    ConfigurationError,
    IndexedTransferProviderError,
    InvalidTransferFilterError,
    InvalidWalletAddressError,
    UpstreamRateLimitError,
)
from nodara.schemas.transfers import AssetTransferQuery, SortOrder, TransferCategory

LOWERCASE_WALLET = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"


def _build_mock_client(
    handler: Any,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.anyio
async def test_alchemy_provider_constructs_valid_rpc_request_and_parses_page() -> None:
    """Provider sends alchemy_getAssetTransfers with normalized params and parses pageKey."""
    captured_requests: list[httpx.Request] = []
    captured_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        captured_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "transfers": [
                        {
                            "uniqueId": "0xabc:external:0",
                            "blockNum": "0x17c2a10",
                            "hash": "0x" + "a" * 64,
                            "from": LOWERCASE_WALLET,
                            "to": "0x0000000000000000000000000000000000000001",
                            "value": 1.123456789012345678,
                            "asset": "ETH",
                            "category": "external",
                        }
                    ],
                    "pageKey": "next-alchemy-cursor-token",
                },
            },
        )

    client = _build_mock_client(handler)
    provider = AlchemyTransferProvider(
        api_key="test-alchemy-secret-key",
        base_url="https://base-mainnet.g.alchemy.com/v2",
        timeout_seconds=12.0,
        client=client,
    )

    query = AssetTransferQuery(
        from_address=LOWERCASE_WALLET,
        categories=(TransferCategory.EXTERNAL, TransferCategory.ERC20),
        order=SortOrder.ASC,
        from_block=100,
        to_block="latest",
        exclude_zero_value=False,
        with_metadata=True,
        max_count=50,
        page_key="prev-page-key",
    )
    page = await provider.get_asset_transfers(query)

    assert provider.provider_name == "alchemy-asset-transfers"
    assert len(captured_requests) == 1
    assert (
        str(captured_requests[0].url)
        == "https://base-mainnet.g.alchemy.com/v2/test-alchemy-secret-key"
    )
    rpc_body = captured_bodies[0]
    assert rpc_body["jsonrpc"] == "2.0"
    assert rpc_body["method"] == "alchemy_getAssetTransfers"
    params = rpc_body["params"][0]
    assert params["fromAddress"] == CHECKSUM_WALLET
    assert "toAddress" not in params
    assert params["category"] == ["external", "erc20"]
    assert params["order"] == "asc"
    assert params["fromBlock"] == "0x64"
    assert params["toBlock"] == "latest"
    assert params["excludeZeroValue"] is False
    assert params["withMetadata"] is True
    assert params["maxCount"] == "0x32"
    assert params["pageKey"] == "prev-page-key"

    assert page.page_key == "next-alchemy-cursor-token"
    assert len(page.transfers) == 1
    assert isinstance(page.transfers[0]["value"], Decimal)
    await client.aclose()


@pytest.mark.anyio
async def test_alchemy_provider_requires_api_key() -> None:
    """Missing ALCHEMY_API_KEY raises ConfigurationError without making HTTP requests."""
    provider = AlchemyTransferProvider(api_key=None)
    with pytest.raises(ConfigurationError):
        await provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))


@pytest.mark.anyio
async def test_alchemy_provider_validates_query_parameters() -> None:
    """Invalid addresses, block tags, empty categories, or bad page keys fail before HTTP."""
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}})

    client = _build_mock_client(handler)
    provider = AlchemyTransferProvider(api_key="dummy-key", client=client)

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(AssetTransferQuery())

    with pytest.raises(InvalidWalletAddressError):
        await provider.get_asset_transfers(AssetTransferQuery(to_address="0xbad"))

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET, categories=())
        )

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET, from_block="not-a-block")
        )

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET, page_key="   ")
        )

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET, page_key="bad\x00key")
        )

    with pytest.raises(InvalidTransferFilterError):
        await provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET, page_key="x" * 2049)
        )

    assert called is False
    await client.aclose()


@pytest.mark.anyio
async def test_alchemy_provider_handles_timeout_transport_rate_limit_and_http_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Network timeouts, transport errors, HTTP 429, and HTTP 5xx map safely without key leaks."""
    secret = "ULTRA_SECRET_ALCHEMY_TOKEN_777"

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"Timed out calling {request.url}", request=request)

    timeout_client = _build_mock_client(timeout_handler)
    timeout_provider = AlchemyTransferProvider(api_key=secret, client=timeout_client)
    with caplog.at_level(logging.WARNING):
        with pytest.raises(IndexedTransferProviderError) as exc_info:
            await timeout_provider.get_asset_transfers(
                AssetTransferQuery(to_address=CHECKSUM_WALLET)
            )
    assert secret not in exc_info.value.message
    assert secret not in caplog.text
    await timeout_client.aclose()

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"Failed connecting to {request.url}", request=request)

    connect_client = _build_mock_client(connect_handler)
    connect_provider = AlchemyTransferProvider(api_key=secret, client=connect_client)
    with pytest.raises(IndexedTransferProviderError) as exc_info:
        await connect_provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))
    assert secret not in exc_info.value.message
    await connect_client.aclose()

    rate_client = _build_mock_client(lambda req: httpx.Response(429, json={"error": "rate limit"}))
    rate_provider = AlchemyTransferProvider(api_key=secret, client=rate_client)
    with pytest.raises(UpstreamRateLimitError) as rate_exc:
        await rate_provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))
    assert rate_exc.value.status_code == 429
    assert rate_exc.value.code == "UPSTREAM_RATE_LIMITED"
    assert secret not in rate_exc.value.message
    await rate_client.aclose()

    server_err_client = _build_mock_client(lambda req: httpx.Response(502, text="Bad Gateway"))
    server_err_provider = AlchemyTransferProvider(api_key=secret, client=server_err_client)
    with pytest.raises(IndexedTransferProviderError) as err_exc:
        await server_err_provider.get_asset_transfers(
            AssetTransferQuery(to_address=CHECKSUM_WALLET)
        )
    assert err_exc.value.status_code == 503
    assert secret not in err_exc.value.message
    await server_err_client.aclose()


@pytest.mark.anyio
async def test_alchemy_provider_handles_invalid_json_rpc_error_and_malformed_payload() -> None:
    """Invalid JSON, JSON-RPC error objects, and malformed result shapes raise provider errors."""
    bad_json_client = _build_mock_client(lambda req: httpx.Response(200, text="{not-valid-json"))
    bad_json_provider = AlchemyTransferProvider(api_key="key", client=bad_json_client)
    with pytest.raises(IndexedTransferProviderError):
        await bad_json_provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))
    await bad_json_client.aclose()

    nan_body = '{"jsonrpc":"2.0","id":1,"result":{"transfers":[{"value":NaN}]}}'
    nan_json_client = _build_mock_client(lambda req: httpx.Response(200, text=nan_body))
    nan_json_provider = AlchemyTransferProvider(api_key="key", client=nan_json_client)
    with pytest.raises(IndexedTransferProviderError):
        await nan_json_provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))
    await nan_json_client.aclose()

    for error_payload in (
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid params"}},
        {"jsonrpc": "2.0", "id": 1, "error": "string-error-object"},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": "not-int", "message": "Bad code"}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": True, "message": "Bool code"}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000}},
    ):
        rpc_err_client = _build_mock_client(
            lambda req, ep=error_payload: httpx.Response(200, json=ep)
        )
        rpc_err_provider = AlchemyTransferProvider(api_key="key", client=rpc_err_client)
        with pytest.raises(IndexedTransferProviderError):
            await rpc_err_provider.get_asset_transfers(
                AssetTransferQuery(to_address=CHECKSUM_WALLET)
            )
        await rpc_err_client.aclose()

    for bad_body in (
        ["not-a-dict"],
        {"jsonrpc": "2.0", "id": 1},
        {"jsonrpc": "2.0", "id": 1, "result": "not-a-dict"},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": "not-a-list"}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": ["not-a-dict"]}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": 12345}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": ""}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": "   "}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": "bad\nkey"}},
        {"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": "k" * 2049}},
    ):
        malformed_client = _build_mock_client(lambda req, b=bad_body: httpx.Response(200, json=b))
        malformed_provider = AlchemyTransferProvider(api_key="key", client=malformed_client)
        with pytest.raises(IndexedTransferProviderError):
            await malformed_provider.get_asset_transfers(
                AssetTransferQuery(to_address=CHECKSUM_WALLET)
            )
        await malformed_client.aclose()


@pytest.mark.anyio
async def test_alchemy_provider_repr_and_client_lifecycle_ownership() -> None:
    """Repr hides API key; close() is idempotent and never closes externally injected clients."""
    secret = "DO_NOT_LEAK_ME"
    empty_rpc_result = {"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}}
    external_client = _build_mock_client(lambda req: httpx.Response(200, json=empty_rpc_result))
    provider_with_external = AlchemyTransferProvider(api_key=secret, client=external_client)
    assert secret not in repr(provider_with_external)

    await asyncio.gather(provider_with_external.close(), provider_with_external.close())
    assert external_client.is_closed is False
    await external_client.aclose()

    # Owned client is created lazily and closed cleanly at most once
    owned_provider = AlchemyTransferProvider(api_key=secret)
    internal_client = owned_provider._get_or_create_client()
    assert internal_client.is_closed is False
    await asyncio.gather(owned_provider.close(), owned_provider.close())
    assert internal_client.is_closed is True

    with pytest.raises(IndexedTransferProviderError):
        await owned_provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))


@pytest.mark.anyio
async def test_alchemy_provider_validates_jsonrpc_envelope_version_and_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Missing/wrong jsonrpc version or missing/mismatched id raises error without leaking key."""
    secret = "ENVELOPE_SECRET_KEY_999"
    invalid_envelopes: list[dict[str, Any]] = [
        # Missing jsonrpc version
        {"id": 1, "result": {"transfers": []}},
        # Incorrect jsonrpc versions
        {"jsonrpc": "1.0", "id": 1, "result": {"transfers": []}},
        {"jsonrpc": 2.0, "id": 1, "result": {"transfers": []}},
        {"jsonrpc": None, "id": 1, "result": {"transfers": []}},
        # Missing id
        {"jsonrpc": "2.0", "result": {"transfers": []}},
        # Mismatched / invalid id types (including bool True == 1)
        {"jsonrpc": "2.0", "id": 2, "result": {"transfers": []}},
        {"jsonrpc": "2.0", "id": "1", "result": {"transfers": []}},
        {"jsonrpc": "2.0", "id": None, "result": {"transfers": []}},
        {"jsonrpc": "2.0", "id": True, "result": {"transfers": []}},
    ]

    with caplog.at_level(logging.WARNING):
        for bad_envelope in invalid_envelopes:
            client = _build_mock_client(lambda req, env=bad_envelope: httpx.Response(200, json=env))
            provider = AlchemyTransferProvider(api_key=secret, client=client)
            with pytest.raises(IndexedTransferProviderError) as exc_info:
                await provider.get_asset_transfers(AssetTransferQuery(to_address=CHECKSUM_WALLET))
            assert secret not in exc_info.value.message
            assert secret not in caplog.text
            await client.aclose()

    # Valid JSON-RPC 2.0 envelope with matching id=1 succeeds
    valid_client = _build_mock_client(
        lambda req: httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": [], "pageKey": None}},
        )
    )
    valid_provider = AlchemyTransferProvider(api_key=secret, client=valid_client)
    valid_page = await valid_provider.get_asset_transfers(
        AssetTransferQuery(to_address=CHECKSUM_WALLET)
    )
    assert valid_page.transfers == []
    assert valid_page.page_key is None
    await valid_client.aclose()
