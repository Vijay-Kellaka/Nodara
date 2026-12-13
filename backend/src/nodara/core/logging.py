"""Structured logging configuration with request correlation and secret redaction."""

import json
import logging
import re
import sys
from collections.abc import Iterable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, quote_plus

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

_REDACTED_VALUE = "***REDACTED***"

_SENSITIVE_KEY_FRAGMENTS = (
    "secret",
    "token",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "authorization",
    "private_key",
    "credential",
    "cursor",
)

_URL_SECRET_PATTERNS = (
    re.compile(r"""(https?://)([^/@\s"']+@)"""),
    re.compile(r"""(/v2/)([^/?#\s"']+)"""),
    re.compile(
        r"""([?&](?:api[_-]?key|apikey|token|secret|access_token)=)([^&#\s"']+)""",
        re.IGNORECASE,
    ),
    re.compile(r"""\bv1\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\b"""),
)

_STANDARD_LOG_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Scrub known secrets, URL-encoded variants, cursors, and RPC credentials from text."""
    sanitized = text
    for secret in secrets:
        if not secret:
            continue
        variants = {
            secret,
            quote(secret, safe=""),
            quote_plus(secret),
        }
        for variant in sorted(variants, key=len, reverse=True):
            if variant:
                sanitized = sanitized.replace(variant, _REDACTED_VALUE)

    for idx, pattern in enumerate(_URL_SECRET_PATTERNS):
        if idx == 0:
            sanitized = pattern.sub(rf"\1{_REDACTED_VALUE}@", sanitized)
        elif idx == 3:
            sanitized = pattern.sub(_REDACTED_VALUE, sanitized)
        else:
            sanitized = pattern.sub(rf"\1{_REDACTED_VALUE}", sanitized)
    return sanitized


def _is_sensitive_key(key: str) -> bool:
    """Return True if a structured log field name indicates sensitive material."""
    normalized = key.lower()
    return any(fragment in normalized for fragment in _SENSITIVE_KEY_FRAGMENTS)


def _sanitize_value(key: str, value: Any) -> Any:
    """Recursively redact values associated with sensitive field names or secret URLs."""
    if _is_sensitive_key(key):
        return _REDACTED_VALUE
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_sanitize_value(key, item) for item in value]
    return value


class JsonLogFormatter(logging.Formatter):
    """Render log records as single-line JSON objects with sensitive-key redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }

        request_id = request_id_ctx.get()
        if request_id:
            payload["request_id"] = request_id

        for key, value in record.__dict__.items():
            if key not in _STANDARD_LOG_ATTRS and not key.startswith("_"):
                payload[key] = _sanitize_value(key, value)

        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


class PlainLogFormatter(logging.Formatter):
    """Human-readable log formatter for local debugging when LOG_JSON=false."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC).isoformat()
        request_id = request_id_ctx.get() or "-"
        msg = redact_secrets(record.getMessage())
        base = f"{timestamp} | {record.levelname:<8} | req={request_id} | {record.name} | {msg}"
        if record.exc_info:
            exc_text = redact_secrets(self.formatException(record.exc_info))
            return f"{base}\n{exc_text}"
        return base


def configure_logging(log_level: str = "INFO", json_logs: bool = True) -> None:
    """Configure root and Uvicorn loggers consistently."""
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(log_level)
    handler.setFormatter(JsonLogFormatter() if json_logs else PlainLogFormatter())

    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger."""
    return logging.getLogger(name)
