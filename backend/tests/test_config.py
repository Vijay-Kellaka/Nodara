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
    assert settings.is_production is False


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
