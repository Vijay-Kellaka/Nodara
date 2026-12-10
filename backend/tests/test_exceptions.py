"""Tests for centralized exception handling, error envelopes, and log redaction."""

import json
import logging

from fastapi import FastAPI, HTTPException, status
from fastapi.testclient import TestClient
from pydantic import BaseModel

from nodara.core.exceptions import BadRequestError, NotFoundError
from nodara.core.logging import JsonLogFormatter


def test_domain_bad_request_error_envelope(app: FastAPI, client: TestClient) -> None:
    """NodaraError subclasses serialize into the standard ErrorResponse envelope."""

    @app.get("/api/v1/_test/bad-request")
    async def trigger_bad_request() -> None:
        raise BadRequestError("Invalid address format.", code="INVALID_ADDRESS")

    response = client.get("/api/v1/_test/bad-request")
    assert response.status_code == 400
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "INVALID_ADDRESS"
    assert body["message"] == "Invalid address format."
    assert body["request_id"]


def test_domain_not_found_error_envelope(app: FastAPI, client: TestClient) -> None:
    """NotFoundError returns HTTP 404 with standardized JSON structure."""

    @app.get("/api/v1/_test/missing")
    async def trigger_not_found() -> None:
        raise NotFoundError("Investigation not found.")

    response = client.get("/api/v1/_test/missing")
    assert response.status_code == 404
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "NOT_FOUND"
    assert body["message"] == "Investigation not found."


def test_http_exception_preserves_headers(app: FastAPI, client: TestClient) -> None:
    """HTTPException preserves custom headers such as WWW-Authenticate."""

    @app.get("/api/v1/_test/unauthorized")
    async def trigger_unauthorized() -> None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    response = client.get("/api/v1/_test/unauthorized")
    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "HTTP_401"
    assert body["message"] == "Authentication required."


def test_validation_error_envelope(app: FastAPI, client: TestClient) -> None:
    """RequestValidationError returns HTTP 422 with structured field details."""

    class SamplePayload(BaseModel):
        chain_id: int

    @app.post("/api/v1/_test/validate")
    async def trigger_validation(payload: SamplePayload) -> dict[str, int]:
        return {"chain_id": payload.chain_id}

    response = client.post("/api/v1/_test/validate", json={"chain_id": "not-an-int"})
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "VALIDATION_ERROR"
    assert len(body["details"]) == 1
    assert body["details"][0]["field"] == "body.chain_id"


def test_unhandled_exception_masked(app: FastAPI, client: TestClient) -> None:
    """Unhandled exceptions return HTTP 500 without leaking internal tracebacks."""

    @app.get("/api/v1/_test/crash")
    async def trigger_crash() -> None:
        raise RuntimeError("Sensitive internal database connection string")

    response = client.get("/api/v1/_test/crash")
    assert response.status_code == 500
    body = response.json()
    assert body["status"] == "error"
    assert body["code"] == "INTERNAL_SERVER_ERROR"
    assert "Sensitive internal" not in body["message"]


def test_json_log_formatter_redacts_sensitive_keys() -> None:
    """Structured JSON logs redact sensitive keys in extra fields."""
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="nodara.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Provider initialized",
        args=(),
        exc_info=None,
    )
    record.api_key = "super-secret-key"
    record.nested = {"auth_token": "secret-token", "network": "base-mainnet"}

    parsed = json.loads(formatter.format(record))
    assert parsed["api_key"] == "***REDACTED***"
    assert parsed["nested"]["auth_token"] == "***REDACTED***"
    assert parsed["nested"]["network"] == "base-mainnet"
