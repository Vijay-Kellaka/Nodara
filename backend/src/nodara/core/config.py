"""Centralized application configuration and startup validation."""

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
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

    # Indexed transfer provider settings (Alchemy)
    alchemy_api_key: str | None = Field(default=None, repr=False)
    alchemy_base_url: str = Field(
        default="https://base-mainnet.g.alchemy.com/v2",
        min_length=1,
    )
    alchemy_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)

    # Stateless HMAC-SHA256 cursor signing secret
    transfer_cursor_secret: str | None = Field(default=None, repr=False)

    # Bounded transaction intelligence analysis limits
    default_activity_analysis_max_transfers: int = Field(default=250, ge=1, le=5000)
    max_activity_analysis_transfers: int = Field(default=1000, ge=1, le=5000)

    # Investigation persistence (local SQLite by default; zero-cost MVP storage)
    database_path: str = Field(default="./data/nodara.db", min_length=1, max_length=512)

    # Gemini AI integration and cost controls (backend-only credentials)
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta",
        min_length=1,
    )
    gemini_model: str = Field(default="gemini-3.8-flash", min_length=1, max_length=128)
    gemini_timeout_seconds: float = Field(default=60.0, gt=0.0, le=120.0)
    gemini_max_output_tokens: int = Field(default=4096, ge=64, le=8192)
    ai_max_requests_per_investigation: int = Field(default=10, ge=1, le=100)
    ai_max_tool_calls_per_request: int = Field(default=4, ge=0, le=20)
    ai_max_question_length: int = Field(default=1000, ge=10, le=4000)
    ai_max_prompt_chars: int = Field(default=24000, ge=2000, le=100000)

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

    @field_validator("alchemy_base_url")
    @classmethod
    def validate_alchemy_base_url(cls, value: str) -> str:
        """Validate that ALCHEMY_BASE_URL is a well-formed HTTP(S) URL without trailing slash."""
        cleaned = value.strip().rstrip("/")
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
            raise ValueError("alchemy_base_url must be a valid http:// or https:// URL")
        return cleaned

    @field_validator("alchemy_api_key", mode="before")
    @classmethod
    def normalize_alchemy_api_key(cls, value: str | None) -> str | None:
        """Normalize blank ALCHEMY_API_KEY values to None and reject embedded whitespace."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("alchemy_api_key must be a string")
        cleaned = value.strip()
        if not cleaned:
            return None
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("alchemy_api_key must not contain whitespace")
        return cleaned

    @field_validator("transfer_cursor_secret", mode="before")
    @classmethod
    def normalize_transfer_cursor_secret(cls, value: str | None) -> str | None:
        """Normalize blank TRANSFER_CURSOR_SECRET values to None."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("transfer_cursor_secret must be a string")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def normalize_gemini_api_key(cls, value: str | None) -> str | None:
        """Normalize blank GEMINI_API_KEY values to None and reject embedded whitespace."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("gemini_api_key must be a string")
        cleaned = value.strip()
        if not cleaned:
            return None
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("gemini_api_key must not contain whitespace")
        return cleaned

    @field_validator("gemini_base_url")
    @classmethod
    def validate_gemini_base_url(cls, value: str) -> str:
        """Validate that GEMINI_BASE_URL is a well-formed HTTP(S) URL without trailing slash."""
        cleaned = value.strip().rstrip("/")
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
            raise ValueError("gemini_base_url must be a valid http:// or https:// URL")
        return cleaned

    @model_validator(mode="after")
    def validate_activity_analysis_bounds(self) -> Self:
        """Ensure default activity analysis limit does not exceed the hard maximum."""
        if self.default_activity_analysis_max_transfers > self.max_activity_analysis_transfers:
            raise ValueError(
                "default_activity_analysis_max_transfers must be less than or equal to "
                "max_activity_analysis_transfers"
            )
        return self

    @property
    def base_rpc_host(self) -> str:
        """Return only the hostname of BASE_RPC_URL without credentials, path, or query."""
        return urlparse(self.base_rpc_url).hostname or "unknown"

    @property
    def alchemy_host(self) -> str:
        """Return only the hostname of ALCHEMY_BASE_URL without credentials, path, or query."""
        return urlparse(self.alchemy_base_url).hostname or "unknown"

    @property
    def has_alchemy_api_key(self) -> bool:
        """Return True when ALCHEMY_API_KEY is configured."""
        return bool(self.alchemy_api_key)

    @property
    def has_transfer_cursor_secret(self) -> bool:
        """Return True when TRANSFER_CURSOR_SECRET is configured."""
        return bool(self.transfer_cursor_secret)

    @property
    def gemini_host(self) -> str:
        """Return only the hostname of GEMINI_BASE_URL without credentials, path, or query."""
        return urlparse(self.gemini_base_url).hostname or "unknown"

    @property
    def has_gemini_api_key(self) -> bool:
        """Return True when GEMINI_API_KEY is configured."""
        return bool(self.gemini_api_key)

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
