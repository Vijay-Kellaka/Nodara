"""Shared Pytest fixtures for NODARA backend tests."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodara.core.config import Settings, get_settings
from nodara.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Provide deterministic settings isolated from any local .env file."""
    return Settings(
        _env_file=None,
        app_name="NODARA",
        app_version="0.1.0",
        app_env="test",
        debug=False,
        log_level="WARNING",
        log_json=True,
        default_network="base-mainnet",
        default_chain_id=8453,
    )


@pytest.fixture
def app(test_settings: Settings) -> Iterator[FastAPI]:
    """Create a FastAPI app instance wired with isolated test settings."""
    application = create_app(settings=test_settings)
    application.dependency_overrides[get_settings] = lambda: test_settings
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Provide an HTTPX-backed TestClient for API integration tests."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
