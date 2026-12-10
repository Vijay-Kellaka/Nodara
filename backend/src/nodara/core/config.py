"""Centralized application configuration and startup validation."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from nodara import __version__


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata
    app_name: str = Field(default="NODARA", min_length=1, max_length=64)
    app_version: str = Field(default=__version__, min_length=1, max_length=32)
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False

    # Server configuration
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)

    # API routing
    api_v1_prefix: str = Field(default="/api/v1", min_length=1)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True

    # Target blockchain metadata and RPC settings (Base Mainnet)
    default_network: str = Field(default="base-mainnet", min_length=1)
    default_chain_id: int = Field(default=8453, gt=0)
    base_rpc_url: str = Field(default="https://mainnet.base.org", min_length=1)
    rpc_timeout_seconds: float = Field(default=10.0, gt=0.0, le=120.0)

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with '/' and has no trailing slash."""
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("api_v1_prefix must start with '/'")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            cleaned = cleaned.rstrip("/")
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Accept lowercase log levels in environment variables."""
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("default_network")
    @classmethod
    def normalize_network(cls, value: str) -> str:
        """Normalize network identifier to lowercase."""
        return value.strip().lower()

    @field_validator("base_rpc_url")
    @classmethod
    def validate_base_rpc_url(cls, value: str) -> str:
        """Validate that BASE_RPC_URL is a well-formed HTTP(S) endpoint URL."""
        cleaned = value.strip()
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
            raise ValueError("base_rpc_url must be a valid http:// or https:// URL")
        return cleaned

    @property
    def base_rpc_host(self) -> str:
        """Return only the hostname of BASE_RPC_URL without credentials, path, or query."""
        return urlparse(self.base_rpc_url).hostname or "unknown"

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
