"""Tests for GET /api/v1/health and request ID correlation handling."""

from datetime import datetime
from uuid import UUID

from fastapi.testclient import TestClient


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    """GET /api/v1/health returns expected metadata and Base Mainnet info."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    UUID(response.headers["X-Request-ID"])

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "NODARA"
    assert body["version"] == "0.1.0"
    assert body["environment"] == "test"
    assert body["network"] == {
        "name": "base-mainnet",
        "chain_id": 8453,
    }
    parsed_ts = datetime.fromisoformat(body["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_health_propagates_valid_incoming_request_id(client: TestClient) -> None:
    """Valid incoming X-Request-ID header is echoed back for end-to-end tracing."""
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "trace-nodara_001.abc"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-nodara_001.abc"


def test_health_replaces_unsafe_request_id(client: TestClient) -> None:
    """Incoming X-Request-ID values with unsafe characters are replaced with a UUID."""
    unsafe_value = "bad id/with$chars;drop"
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": unsafe_value},
    )
    assert response.status_code == 200
    returned_id = response.headers["X-Request-ID"]
    assert returned_id != unsafe_value
    UUID(returned_id)


def test_health_replaces_oversized_request_id(client: TestClient) -> None:
    """Incoming X-Request-ID values exceeding 64 characters are replaced with a UUID."""
    oversized_value = "a" * 65
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": oversized_value},
    )
    assert response.status_code == 200
    returned_id = response.headers["X-Request-ID"]
    assert returned_id != oversized_value
    UUID(returned_id)
