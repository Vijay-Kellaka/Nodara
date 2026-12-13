"""Alchemy JSON-RPC indexed asset transfer provider for Base Mainnet."""

import asyncio
import json
import re
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

import httpx

from nodara.blockchain.base import IndexedTransferProvider
from nodara.blockchain.wallet import validate_evm_address
from nodara.core.exceptions import (
    ConfigurationError,
    IndexedTransferProviderError,
    InvalidTransferFilterError,
    UpstreamRateLimitError,
)
from nodara.core.logging import get_logger
from nodara.schemas.transfers import (
    AssetTransferQuery,
    RawAssetTransferPage,
    TransferCategory,
)

logger = get_logger(__name__)

_NAMED_BLOCK_TAGS = frozenset({"latest", "earliest", "pending"})
_HEX_BLOCK_PATTERN = re.compile(r"^0x[0-9a-fA-F]+$")
_MAX_UPSTREAM_COUNT = 100
_MAX_PAGE_KEY_LENGTH = 2048
_JSONRPC_VERSION = "2.0"
_DEFAULT_JSONRPC_ID = 1


def _validate_page_key(
    page_key: Any,
    *,
    error_cls: type[Exception],
    context: str,
) -> str:
    """Validate an Alchemy pagination pageKey against emptiness, length, and control chars."""
    if not isinstance(page_key, str) or not page_key.strip():
        raise error_cls(f"{context} must be a non-empty string.")
    if len(page_key) > _MAX_PAGE_KEY_LENGTH:
        raise error_cls(f"{context} exceeds maximum allowed length.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in page_key):
        raise error_cls(f"{context} contains invalid control characters.")
    return page_key


def _reject_non_finite_json_constant(value: str) -> Any:
    """Reject non-standard JSON constants such as NaN, Infinity, or -Infinity."""
    raise IndexedTransferProviderError(
        f"Alchemy indexed transfer provider returned non-finite JSON token {value!r}."
    )


def _normalize_block_param(block: str | int) -> str:
    """Validate and normalize a block number or tag for Alchemy JSON-RPC."""
    if isinstance(block, bool):
        raise InvalidTransferFilterError("Block bound must be an integer or valid block tag.")
    if isinstance(block, int):
        if block < 0:
            raise InvalidTransferFilterError("Block number must be non-negative.")
        return hex(block)
    if isinstance(block, str):
        cleaned = block.strip()
        lowered = cleaned.lower()
        if lowered in _NAMED_BLOCK_TAGS:
            return lowered
        if _HEX_BLOCK_PATTERN.fullmatch(cleaned):
            return hex(int(cleaned, 16))
        if cleaned.isdigit():
            return hex(int(cleaned, 10))
    raise InvalidTransferFilterError(
        "Invalid block bound. Expected 'latest', 'earliest', 'pending', "
        "a non-negative integer, or a 0x-prefixed hex block number."
    )


class AlchemyTransferProvider(IndexedTransferProvider):
    """Asynchronous Alchemy client using alchemy_getAssetTransfers on Base Mainnet."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = "https://base-mainnet.g.alchemy.com/v2",
        timeout_seconds: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        cleaned_key = api_key.strip() if isinstance(api_key, str) else None
        self._api_key = cleaned_key or None
        cleaned_url = base_url.strip().rstrip("/")
        parsed = urlparse(cleaned_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
            raise ConfigurationError("Alchemy base URL must be a valid http:// or https:// URL.")
        self._base_url = cleaned_url
        self._timeout_seconds = timeout_seconds
        self._host = parsed.hostname or "unknown"
        self._client = client
        self._owns_client = client is None
        self._closed = False
        self._close_lock = asyncio.Lock()

    def __repr__(self) -> str:
        """Return safe representation without exposing the Alchemy API key."""
        return (
            f"AlchemyTransferProvider(host={self._host!r}, configured={self._api_key is not None})"
        )

    @property
    def provider_name(self) -> str:
        """Return non-secret provider identifier."""
        return "alchemy-asset-transfers"

    def _get_or_create_client(self) -> httpx.AsyncClient:
        """Return injected or lazily created AsyncClient without duplicating instances."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout_seconds),
            )
        return self._client

    def _build_rpc_params(self, query: AssetTransferQuery) -> dict[str, Any]:
        """Validate and translate an AssetTransferQuery into Alchemy JSON-RPC params."""
        if query.from_address is None and query.to_address is None:
            raise InvalidTransferFilterError("Either from_address or to_address must be specified.")
        if not query.categories:
            raise InvalidTransferFilterError("At least one transfer category is required.")
        if (
            isinstance(query.max_count, bool)
            or query.max_count < 1
            or query.max_count > _MAX_UPSTREAM_COUNT
        ):
            raise InvalidTransferFilterError(
                f"max_count must be between 1 and {_MAX_UPSTREAM_COUNT}."
            )

        params: dict[str, Any] = {
            "fromBlock": _normalize_block_param(query.from_block),
            "toBlock": _normalize_block_param(query.to_block),
            "category": [TransferCategory(cat).value for cat in query.categories],
            "order": query.order.value,
            "withMetadata": bool(query.with_metadata),
            "excludeZeroValue": bool(query.exclude_zero_value),
            "maxCount": hex(query.max_count),
        }

        if query.from_address is not None:
            params["fromAddress"] = validate_evm_address(query.from_address)
        if query.to_address is not None:
            params["toAddress"] = validate_evm_address(query.to_address)

        if query.page_key is not None:
            params["pageKey"] = _validate_page_key(
                query.page_key,
                error_cls=InvalidTransferFilterError,
                context="page_key",
            )

        return params

    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        """Fetch one page of raw asset transfers via Alchemy alchemy_getAssetTransfers."""
        if self._closed:
            raise IndexedTransferProviderError("Alchemy indexed transfer provider is closed.")

        if not self._api_key:
            raise ConfigurationError(
                "ALCHEMY_API_KEY is not configured for indexed wallet transfer lookups."
            )

        rpc_params = self._build_rpc_params(query)
        request_id = _DEFAULT_JSONRPC_ID
        payload = {
            "jsonrpc": _JSONRPC_VERSION,
            "id": request_id,
            "method": "alchemy_getAssetTransfers",
            "params": [rpc_params],
        }
        endpoint_url = f"{self._base_url}/{self._api_key}"
        client = self._get_or_create_client()

        try:
            response = await client.post(
                endpoint_url,
                json=payload,
                headers={"Accept": "application/json"},
            )
        except httpx.TimeoutException:
            logger.warning(
                "Alchemy indexed transfer request timed out",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                    "timeout_seconds": self._timeout_seconds,
                },
            )
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer request timed out."
            ) from None
        except httpx.HTTPError as exc:
            logger.warning(
                "Transport error communicating with Alchemy indexed transfer provider",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                    "error_type": type(exc).__name__,
                },
            )
            raise IndexedTransferProviderError(
                "Unable to connect to Alchemy indexed transfer provider."
            ) from None

        if response.status_code == 429:
            logger.warning(
                "Alchemy indexed transfer provider rate limit exceeded",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                    "status_code": 429,
                },
            )
            raise UpstreamRateLimitError("Alchemy indexed transfer provider rate limit exceeded.")

        if response.status_code >= 400:
            logger.warning(
                "Alchemy indexed transfer provider returned HTTP error",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                    "status_code": response.status_code,
                },
            )
            raise IndexedTransferProviderError(
                f"Alchemy indexed transfer provider returned HTTP {response.status_code}."
            )

        try:
            body = json.loads(
                response.text,
                parse_float=Decimal,
                parse_constant=_reject_non_finite_json_constant,
            )
        except IndexedTransferProviderError:
            raise
        except json.JSONDecodeError:
            logger.warning(
                "Alchemy indexed transfer provider returned invalid JSON",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                },
            )
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer provider returned invalid JSON."
            ) from None

        if not isinstance(body, dict):
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer provider returned a malformed response."
            )

        jsonrpc_version = body.get("jsonrpc")
        if not isinstance(jsonrpc_version, str) or jsonrpc_version != _JSONRPC_VERSION:
            logger.warning(
                "Alchemy indexed transfer provider returned invalid JSON-RPC version",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                },
            )
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer provider returned an invalid JSON-RPC version."
            )

        if "id" not in body:
            logger.warning(
                "Alchemy indexed transfer provider response missing JSON-RPC id",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                },
            )
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer provider response missing JSON-RPC ID."
            )

        response_id = body["id"]
        if (
            isinstance(response_id, bool)
            or not isinstance(response_id, int)
            or response_id != request_id
        ):
            logger.warning(
                "Alchemy indexed transfer provider returned mismatched JSON-RPC id",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                },
            )
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer provider returned a mismatched JSON-RPC response ID."
            )

        if "error" in body and body["error"] is not None:
            err_obj = body["error"]
            if (
                not isinstance(err_obj, dict)
                or isinstance(err_obj.get("code"), bool)
                or not isinstance(err_obj.get("code"), int)
                or not isinstance(err_obj.get("message"), str)
            ):
                logger.warning(
                    "Alchemy JSON-RPC response contained malformed error object",
                    extra={
                        "provider": self.provider_name,
                        "rpc_host": self._host,
                    },
                )
                raise IndexedTransferProviderError(
                    "Alchemy indexed transfer RPC returned a malformed error object."
                )
            logger.warning(
                "Alchemy JSON-RPC error response received",
                extra={
                    "provider": self.provider_name,
                    "rpc_host": self._host,
                    "rpc_error_code": err_obj["code"],
                },
            )
            raise IndexedTransferProviderError("Alchemy indexed transfer RPC returned an error.")

        result = body.get("result")
        if not isinstance(result, dict):
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer response missing valid result object."
            )

        raw_transfers = result.get("transfers")
        if not isinstance(raw_transfers, list) or not all(
            isinstance(item, dict) for item in raw_transfers
        ):
            raise IndexedTransferProviderError(
                "Alchemy indexed transfer response contained malformed transfers list."
            )

        raw_page_key = result.get("pageKey")
        page_key: str | None = None
        if raw_page_key is not None:
            page_key = _validate_page_key(
                raw_page_key,
                error_cls=IndexedTransferProviderError,
                context="Alchemy response pageKey",
            )

        return RawAssetTransferPage(
            transfers=raw_transfers,
            page_key=page_key,
        )

    async def close(self) -> None:
        """Idempotently close the owned HTTP client without closing injected external clients."""
        async with self._close_lock:
            if self._closed:
                return
            self._closed = True
            if self._owns_client and self._client is not None:
                await self._client.aclose()
