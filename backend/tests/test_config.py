"""Tests for centralized configuration and startup validation."""

import pytest
from pydantic import ValidationError

from nodara.core.config import Settings


def test_default_settings_valid() -> None:
    """Default configuration values initialize cleanly for Base Mainnet."""
    settings = Settings(_env_file=None)
    assert settings.app_name == "NODARA"
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.default_network == "base-mainnet"
    assert settings.default_chain_id == 8453
    assert settings.base_rpc_url == "https://mainnet.base.org"
    assert settings.rpc_timeout_seconds == 10.0
    assert settings.is_production is False


def test_base_rpc_url_configurable_and_validated() -> None:
    """BASE_RPC_URL accepts valid HTTP(S) URLs and extracts safe hostnames."""
    custom_url = "https://user:pass@base-mainnet.g.alchemy.com/v2/secret-api-key-123?token=abc"
    settings = Settings(_env_file=None, base_rpc_url=custom_url)
    assert settings.base_rpc_url == custom_url
    assert settings.base_rpc_host == "base-mainnet.g.alchemy.com"
    assert "secret-api-key-123" not in settings.base_rpc_host
    assert "user" not in settings.base_rpc_host
    assert "pass" not in settings.base_rpc_host

    with pytest.raises(ValidationError):
        Settings(_env_file=None, base_rpc_url="wss://mainnet.base.org")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, base_rpc_url="https://")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, base_rpc_url="not-a-url")


def test_rpc_timeout_validation() -> None:
    """RPC timeout must be positive and within upper bounds."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, rpc_timeout_seconds=0)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, rpc_timeout_seconds=300)


def test_api_prefix_validation() -> None:
    """API prefix must start with '/' and strips trailing slashes."""
    settings = Settings(_env_file=None, api_v1_prefix="/api/v1/")
    assert settings.api_v1_prefix == "/api/v1"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, api_v1_prefix="api/v1")


def test_invalid_port_rejected() -> None:
    """Out-of-range TCP ports fail validation at startup."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, port=70000)


def test_production_flag() -> None:
    """is_production reflects app_env='production' accurately."""
    settings = Settings(_env_file=None, app_env="production")
    assert settings.is_production is True
