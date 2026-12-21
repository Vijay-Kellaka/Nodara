"""Gemini REST API implementation of AIProvider with backend-only credentials."""

import httpx

from nodara.ai.base import AIProvider, AIProviderRequest, AIProviderResponse
from nodara.core.exceptions import AIProviderUnavailableError, AIRateLimitError
from nodara.core.logging import get_logger
from nodara.schemas.investigations import AIUsageMetrics

logger = get_logger(__name__)


class GeminiAIProvider(AIProvider):
    """Calls Gemini generateContent via HTTPX with strict timeouts and secret redaction."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        model: str = "gemini-2.0-flash",
        timeout_seconds: float = 20.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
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
        payload = {
            "system_instruction": {"parts": [{"text": request.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_prompt}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_output_tokens,
                "responseMimeType": request.response_mime_type,
            },
        }

        try:
            response = await self._get_client().post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            logger.warning("Gemini request timed out", extra={"model": self._model})
            raise AIProviderUnavailableError("AI provider request timed out.") from exc
        except httpx.HTTPError as exc:
            logger.warning("Gemini transport error", extra={"model": self._model})
            raise AIProviderUnavailableError("Unable to reach the AI provider.") from exc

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
            raise AIProviderUnavailableError("AI provider returned no completion candidates.")

        parts = candidates[0].get("content", {}).get("parts")
        if not isinstance(parts, list) or not parts:
            raise AIProviderUnavailableError("AI provider returned an empty response body.")

        text = "".join(
            str(part.get("text", "")) for part in parts if isinstance(part, dict)
        ).strip()
        if not text:
            raise AIProviderUnavailableError("AI provider returned empty text output.")

        usage_raw = body.get("usageMetadata") or {}
        usage = AIUsageMetrics(
            prompt_tokens=max(int(usage_raw.get("promptTokenCount", 0) or 0), 0),
            completion_tokens=max(int(usage_raw.get("candidatesTokenCount", 0) or 0), 0),
            total_tokens=max(int(usage_raw.get("totalTokenCount", 0) or 0), 0),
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
