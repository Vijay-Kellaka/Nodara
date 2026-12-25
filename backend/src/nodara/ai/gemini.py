"""Gemini REST API implementation of AIProvider with backend-only credentials."""

import asyncio
import random
import time

import httpx

from nodara.ai.base import AIProvider, AIProviderRequest, AIProviderResponse
from nodara.core.exceptions import AIProviderUnavailableError, AIRateLimitError
from nodara.core.logging import get_logger
from nodara.schemas.investigations import AIUsageMetrics

logger = get_logger(__name__)


_MAX_503_RETRIES = 2
_RETRY_BASE_DELAY_SECONDS = 0.5
_RETRY_MAX_JITTER_SECONDS = 0.25


class GeminiAIProvider(AIProvider):
    """Calls Gemini generateContent via HTTPX with strict timeouts and secret redaction."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        model: str = "gemini-3.8-flash",
        timeout_seconds: float = 60.0,
        max_503_retries: int = _MAX_503_RETRIES,
        retry_base_delay_seconds: float = _RETRY_BASE_DELAY_SECONDS,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_503_retries = max(0, max_503_retries)
        self._retry_base_delay_seconds = max(0.0, retry_base_delay_seconds)
        self._owns_client = client is None
        self._client = client

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout_seconds)
        return self._client

    async def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        """Send a bounded generateContent request without ever exposing GEMINI_API_KEY."""
        if not self._api_key:
            raise AIProviderUnavailableError(
                "Gemini API credentials are not configured on the backend."
            )

        url = f"{self._base_url}/models/{self._model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            # Send API key in header rather than query string to keep it out of URL logs.
            "x-goog-api-key": self._api_key,
        }
        generation_config: dict[str, object] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
            "responseMimeType": request.response_mime_type,
        }
        if request.response_mime_type == "application/json":
            generation_config["responseSchema"] = {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "observed_evidence": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "ai_interpretation": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "evidence_references": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "limitations": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": [
                    "text",
                    "observed_evidence",
                    "ai_interpretation",
                    "evidence_references",
                    "limitations",
                ],
            }

        payload = {
            "system_instruction": {"parts": [{"text": request.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_prompt}]}],
            "generationConfig": generation_config,
        }

        deadline = time.monotonic() + self._timeout_seconds
        response: httpx.Response | None = None
        for attempt in range(self._max_503_retries + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning("Gemini request timed out", extra={"model": self._model})
                raise AIProviderUnavailableError("AI provider request timed out.")
            try:
                response = await self._get_client().post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=remaining,
                )
            except httpx.TimeoutException as exc:
                logger.warning("Gemini request timed out", extra={"model": self._model})
                raise AIProviderUnavailableError("AI provider request timed out.") from exc
            except httpx.HTTPError as exc:
                logger.warning("Gemini transport error", extra={"model": self._model})
                raise AIProviderUnavailableError("Unable to reach the AI provider.") from exc

            if response.status_code != 503 or attempt >= self._max_503_retries:
                break

            delay = (self._retry_base_delay_seconds * (2**attempt)) + random.uniform(
                0.0,
                _RETRY_MAX_JITTER_SECONDS if self._retry_base_delay_seconds > 0 else 0.0,
            )
            if time.monotonic() + delay >= deadline:
                break
            logger.warning(
                "Gemini returned transient 503; retrying",
                extra={
                    "model": self._model,
                    "attempt": attempt + 1,
                    "max_attempts": self._max_503_retries + 1,
                },
            )
            await asyncio.sleep(delay)

        assert response is not None
        if response.status_code == 429:
            logger.warning("Gemini rate limit encountered", extra={"model": self._model})
            raise AIRateLimitError()
        if response.status_code >= 400:
            logger.warning(
                "Gemini returned error status",
                extra={"model": self._model, "status_code": response.status_code},
            )
            raise AIProviderUnavailableError("AI provider rejected the generation request.")

        try:
            body = response.json()
        except ValueError as exc:
            raise AIProviderUnavailableError("AI provider returned malformed JSON.") from exc

        candidates = body.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            logger.warning(
                "Gemini returned no completion candidates",
                extra={"model": self._model, "body_keys": sorted(body.keys())},
            )
            raise AIProviderUnavailableError("AI provider returned no completion candidates.")

        first_candidate = candidates[0] if isinstance(candidates[0], dict) else {}
        finish_reason = first_candidate.get("finishReason")
        parts = first_candidate.get("content", {}).get("parts")
        if not isinstance(parts, list) or not parts:
            logger.warning(
                "Gemini returned empty candidate parts",
                extra={"model": self._model, "finish_reason": finish_reason},
            )
            raise AIProviderUnavailableError("AI provider returned an empty response body.")

        # Exclude internal reasoning/thought parts emitted by thinking-enabled Gemini models.
        text_parts: list[str] = []
        thought_parts_skipped = 0
        for part in parts:
            if not isinstance(part, dict):
                continue
            if part.get("thought") is True:
                thought_parts_skipped += 1
                continue
            part_text = part.get("text")
            if isinstance(part_text, str):
                text_parts.append(part_text)

        text = "".join(text_parts).strip()
        usage_raw = body.get("usageMetadata") or {}
        if not text:
            logger.warning(
                "Gemini returned empty text output",
                extra={
                    "model": self._model,
                    "finish_reason": finish_reason,
                    "parts_count": len(parts),
                    "thought_parts_skipped": thought_parts_skipped,
                },
            )
            raise AIProviderUnavailableError("AI provider returned empty text output.")

        usage = AIUsageMetrics(
            prompt_tokens=max(int(usage_raw.get("promptTokenCount", 0) or 0), 0),
            completion_tokens=max(int(usage_raw.get("candidatesTokenCount", 0) or 0), 0),
            total_tokens=max(int(usage_raw.get("totalTokenCount", 0) or 0), 0),
        )
        if finish_reason == "MAX_TOKENS":
            logger.warning(
                "Gemini output truncated at maxOutputTokens",
                extra={
                    "model": self._model,
                    "finish_reason": finish_reason,
                    "completion_tokens": usage.completion_tokens,
                    "thought_tokens": int(usage_raw.get("thoughtsTokenCount", 0) or 0),
                    "text_length": len(text),
                },
            )
            raise AIProviderUnavailableError(
                "AI provider output was truncated before completing the structured report."
            )

        return AIProviderResponse(
            text=text,
            provider=self.provider_name,
            model=self._model,
            usage=usage,
        )

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None
