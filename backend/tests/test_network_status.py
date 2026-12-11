"""Unit tests for GET /api/v1/network/status with mocked RPC responses."""

from datetime import datetime
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.api.dependencies import get_rpc_provider
from nodara.blockchain.base import RPCProvider
from nodara.core.config import Settings
from nodara.core.exceptions import BlockchainConnectionError
from nodara.main import create_app


class FakeRPCProvider(RPCProvider):
    """Deterministic in-memory RPCProvider double for offline endpoint tests."""

    def __init__(
        self,
        *,
        chain_id: int = 8453,
        latest_block: int = 24_890_123,
        balance_wei: int = 0,
        error: Exception | None = None,
    ) -> None:
        self._chain_id = chain_id
        self._latest_block = latest_block
        self._balance_wei = balance_wei
        self._error = error
        self.close_calls = 0

    @property
    def provider_name(self) -> str:
        return "mock-rpc-provider"

    async def get_chain_id(self) -> int:
        if self._error is not None:
            raise self._error
        return self._chain_id

    async def get_latest_block_number(self) -> int:
        if self._error is not None:
            raise self._error
        return self._latest_block

    async def get_balance_wei(self, address: str) -> int:
        if self._error is not None:
            raise self._error
        return self._balance_wei

    async def close(self) -> None:
        self.close_calls += 1


def test_network_status_returns_connected_base_mainnet(
    app: FastAPI,
    client: TestClient,
) -> None:
    """GET /api/v1/network/status returns verified Base Mainnet status and block number."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeRPCProvider(
        chain_id=8453,
        latest_block=24_950_001,
    )

    response = client.get("/api/v1/network/status")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    UUID(response.headers["X-Request-ID"])

    body = response.json()
    assert body["status"] == "connected"
    assert body["network"] == "base-mainnet"
    assert body["chain_id"] == 8453
    assert body["expected_chain_id"] == 8453
    assert body["chain_id_valid"] is True
    assert body["latest_block"] == 24_950_001
    assert body["provider"] == "mock-rpc-provider"
    parsed_ts = datetime.fromisoformat(body["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_network_status_preserves_request_id_on_success_and_error(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Incoming X-Request-ID is echoed in headers and error envelopes."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeRPCProvider(
        chain_id=8453,
        latest_block=24_950_002,
    )
    ok_res = client.get(
        "/api/v1/network/status",
        headers={"X-Request-ID": "trace-base-rpc.200"},
    )
    assert ok_res.status_code == 200
    assert ok_res.headers["X-Request-ID"] == "trace-base-rpc.200"

    app.dependency_overrides[get_rpc_provider] = lambda: FakeRPCProvider(
        error=BlockchainConnectionError("Unable to reach the Base Mainnet RPC provider."),
    )
    err_res = client.get(
        "/api/v1/network/status",
        headers={"X-Request-ID": "trace-base-rpc.503"},
    )
    assert err_res.status_code == 503
    assert err_res.headers["X-Request-ID"] == "trace-base-rpc.503"
    assert err_res.json()["request_id"] == "trace-base-rpc.503"


def test_network_status_rejects_wrong_chain_id(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Non-Base chain ID (e.g. Base Sepolia 84532) returns HTTP 502 CHAIN_ID_MISMATCH."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeRPCProvider(
        chain_id=84532,
        latest_block=10_000,
    )

    response = client.get("/api/v1/network/status")

    assert response.status_code == 502
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "CHAIN_ID_MISMATCH"
    assert "84532" in body["message"]
    assert "8453" in body["message"]
    assert body["request_id"]


def test_network_status_handles_rpc_unavailability(
    app: FastAPI,
    client: TestClient,
) -> None:
    """RPC connectivity failure returns HTTP 503 with standardized error envelope."""
    app.dependency_overrides[get_rpc_provider] = lambda: FakeRPCProvider(
        error=BlockchainConnectionError("Unable to reach the Base Mainnet RPC provider."),
    )

    response = client.get("/api/v1/network/status")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "BLOCKCHAIN_UNAVAILABLE"
    assert body["message"] == "Unable to reach the Base Mainnet RPC provider."
    assert body["request_id"]


def test_lifespan_closes_rpc_provider_on_shutdown() -> None:
    """Application shutdown cleanly closes the application-scoped RPCProvider."""
    fake_provider = FakeRPCProvider(chain_id=8453, latest_block=12345)
    isolated_settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
    )
    custom_app = create_app(settings=isolated_settings, rpc_provider=fake_provider)

    assert fake_provider.close_calls == 0
    with TestClient(custom_app) as local_client:
        res = local_client.get("/api/v1/network/status")
        assert res.status_code == 200
        assert res.json()["latest_block"] == 12345

    assert fake_provider.close_calls == 1
