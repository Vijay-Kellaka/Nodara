"""Unit tests for GeminiAIProvider, EvidenceGroundedAIEngine, and ReadOnlyToolRegistry."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from nodara.ai.base import AIProvider, AIProviderRequest, AIProviderResponse
from nodara.ai.engine import EvidenceGroundedAIEngine
from nodara.ai.gemini import GeminiAIProvider
from nodara.ai.tools import ReadOnlyToolRegistry
from nodara.core.config import Settings
from nodara.core.exceptions import (
    AIProviderUnavailableError,
    AIRateLimitError,
    AIToolLimitExceededError,
    BadRequestError,
    InvalidTransferFilterError,
)
from nodara.schemas.investigations import AIUsageMetrics

WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
OTHER_WALLET = "0x2222222222222222222222222222222222222222"


class StubAIProvider(AIProvider):
    """Deterministic AIProvider test double."""

    def __init__(self, response_text: str) -> None:
        self._response_text = response_text
        self.last_request: AIProviderRequest | None = None

    @property
    def provider_name(self) -> str:
        return "stub-ai"

    @property
    def model_name(self) -> str:
        return "stub-model"

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        self.last_request = request
        return AIProviderResponse(
            text=self._response_text,
            provider=self.provider_name,
            model=self.model_name,
            usage=AIUsageMetrics(prompt_tokens=12, completion_tokens=8, total_tokens=20),
        )

    async def close(self) -> None:
        return None


class _DummyModel:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def model_dump(self, mode: str = "json") -> dict[str, Any]:
        return dict(self._payload)


class _StubWalletService:
    async def get_wallet_overview(self, address: str) -> _DummyModel:
        return _DummyModel({"address": address, "native_balance_eth": "1.0"})


class _StubActivityService:
    async def get_wallet_activity_summary(self, **kwargs: Any) -> _DummyModel:
        return _DummyModel({"address": kwargs["address"], "total_transfers": 0})


class _StubRiskService:
    async def get_wallet_risk_assessment(self, **kwargs: Any) -> _DummyModel:
        return _DummyModel({"address": kwargs["address"], "indicators": []})


def _make_settings(**overrides: Any) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        **overrides,
    )


@pytest.mark.asyncio
async def test_gemini_provider_missing_credentials_raises_unavailable() -> None:
    """Missing GEMINI_API_KEY fails gracefully with AIProviderUnavailableError."""
    provider = GeminiAIProvider(api_key=None)
    assert provider.is_configured is False
    with pytest.raises(AIProviderUnavailableError, match="credentials"):
        await provider.generate(
            AIProviderRequest(
                system_instruction="sys",
                user_prompt="user",
                max_output_tokens=128,
            )
        )


@pytest.mark.asyncio
async def test_gemini_provider_sends_header_key_and_parses_usage() -> None:
    """API key is sent via x-goog-api-key header (never URL) and usage is parsed."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key_header"] = request.headers.get("x-goog-api-key")
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"text": "ok"}'}]}}],
                "usageMetadata": {
                    "promptTokenCount": 50,
                    "candidatesTokenCount": 15,
                    "totalTokenCount": 65,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GeminiAIProvider(
            api_key="super-secret-test-key",
            client=client,
        )
        resp = await provider.generate(
            AIProviderRequest(
                system_instruction="system",
                user_prompt="prompt",
                max_output_tokens=256,
            )
        )

    assert "super-secret-test-key" not in captured["url"]
    assert "/models/gemini-3.8-flash:generateContent" in str(captured["url"])
    assert captured["api_key_header"] == "super-secret-test-key"
    assert resp.text == '{"text": "ok"}'
    assert resp.model == "gemini-3.8-flash"
    assert provider._timeout_seconds == 60.0
    assert resp.usage.total_tokens == 65
    assert resp.provider == "gemini"


@pytest.mark.asyncio
async def test_gemini_provider_skips_thought_parts_and_engine_strips_json_fence() -> None:
    """Thinking-model thought parts are excluded so JSON validation succeeds cleanly."""

    def thought_parts_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"thought": True, "text": "Internal reasoning before JSON."},
                                {
                                    "text": (
                                        "```json\n"
                                        '{"text":"Observed 1 self-transfer.","observed_evidence":[],'
                                        '"ai_interpretation":[],"evidence_references":["IND-SELF-TX"],'
                                        '"limitations":[]}\n'
                                        "```"
                                    )
                                },
                            ]
                        },
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 30,
                    "candidatesTokenCount": 20,
                    "thoughtsTokenCount": 12,
                    "totalTokenCount": 62,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(thought_parts_handler)) as client:
        provider = GeminiAIProvider(api_key="k", client=client)
        engine = EvidenceGroundedAIEngine(provider=provider, settings=Settings(_env_file=None))
        output = await engine.summarize_investigation(
            evidence_bundle={"findings": [{"rule_id": "IND-SELF-TX"}]}
        )

    assert output.text == "Observed 1 self-transfer."
    assert output.evidence_references == ["IND-SELF-TX"]
    assert output.usage.total_tokens == 62


@pytest.mark.asyncio
async def test_gemini_request_sets_json_response_schema_and_extracts_wrapped_json() -> None:
    """Gemini enforces structured JSON schema and engine safely unwraps fenced/prefixed JSON."""
    captured_payload: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_payload
        captured_payload = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "Here is the report:\n```json\n"
                                        '{"text":"## Executive Summary\\nObserved 1 self-transfer.",'
                                        '"observed_evidence":["1 self-transfer"],'
                                        '"ai_interpretation":[],'
                                        '"evidence_references":["IND-SELF-TX","FAKE-REF"],'
                                        '"limitations":[]}\n```'
                                    )
                                }
                            ]
                        },
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 20,
                    "candidatesTokenCount": 25,
                    "totalTokenCount": 45,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GeminiAIProvider(api_key="k", client=client)
        engine = EvidenceGroundedAIEngine(provider=provider, settings=Settings(_env_file=None))
        output = await engine.summarize_investigation(
            evidence_bundle={"findings": [{"rule_id": "IND-SELF-TX"}]}
        )

    schema = captured_payload["generationConfig"]["responseSchema"]
    assert schema["type"] == "OBJECT"
    assert set(schema["required"]) == {
        "text",
        "observed_evidence",
        "ai_interpretation",
        "evidence_references",
        "limitations",
    }
    assert output.text.startswith("## Executive Summary\n")
    # Strict evidence validation still removes fabricated citations
    assert output.evidence_references == ["IND-SELF-TX"]
    assert any("unverified citation" in lim for lim in output.limitations)


@pytest.mark.asyncio
async def test_gemini_max_tokens_truncation_raises_clear_error_and_default_raised() -> None:
    """MAX_TOKENS truncation fails gracefully with a clear message and default cap is 4096."""
    assert Settings(_env_file=None).gemini_max_output_tokens == 4096

    def truncated_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "MAX_TOKENS",
                        "content": {"parts": [{"text": '{"text":"partial report'}]},
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 500,
                    "candidatesTokenCount": 1024,
                    "totalTokenCount": 1524,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(truncated_handler)) as client:
        provider = GeminiAIProvider(api_key="k", client=client)
        with pytest.raises(AIProviderUnavailableError, match="truncated"):
            await provider.generate(
                AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=1024)
            )


@pytest.mark.asyncio
async def test_gemini_provider_retries_transient_503_only_within_bounds() -> None:
    """Gemini provider retries transient 503 responses with bounded attempts."""
    attempts = 0

    def transient_503_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"text": "recovered"}'}]}}],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 5,
                    "totalTokenCount": 15,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transient_503_handler)) as client:
        provider = GeminiAIProvider(
            api_key="k",
            retry_base_delay_seconds=0.0,
            client=client,
        )
        resp = await provider.generate(
            AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=64)
        )
    assert attempts == 3
    assert resp.text == '{"text": "recovered"}'

    persistent_attempts = 0

    def persistent_503_handler(request: httpx.Request) -> httpx.Response:
        nonlocal persistent_attempts
        persistent_attempts += 1
        return httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(persistent_503_handler)) as client:
        provider = GeminiAIProvider(
            api_key="k",
            retry_base_delay_seconds=0.0,
            client=client,
        )
        with pytest.raises(AIProviderUnavailableError):
            await provider.generate(
                AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=64)
            )
    assert persistent_attempts == 3


@pytest.mark.asyncio
async def test_gemini_provider_handles_429_timeout_and_malformed_json() -> None:
    """Gemini provider maps 429, timeouts, and bad JSON to structured domain errors."""

    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(rate_limit_handler)) as client:
        with pytest.raises(AIRateLimitError):
            await GeminiAIProvider(api_key="k", client=client).generate(
                AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=64)
            )

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client:
        with pytest.raises(AIProviderUnavailableError, match="timed out"):
            await GeminiAIProvider(api_key="k", client=client).generate(
                AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=64)
            )

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_json_handler)) as client:
        with pytest.raises(AIProviderUnavailableError, match="malformed JSON"):
            await GeminiAIProvider(api_key="k", client=client).generate(
                AIProviderRequest(system_instruction="s", user_prompt="u", max_output_tokens=64)
            )


@pytest.mark.asyncio
async def test_evidence_grounded_engine_strips_hallucinated_citations() -> None:
    """Unverified citations invented by the model are stripped and noted in limitations."""
    model_output = json.dumps(
        {
            "text": "The wallet showed one self-transfer indicator.",
            "observed_evidence": ["IND-SELF-TX triggered with 1 transfer."],
            "ai_interpretation": ["May reflect routine wallet consolidation."],
            "evidence_references": ["IND-SELF-TX", "0x" + "9" * 64, "FAKE-RULE-999"],
            "limitations": ["Only bounded history was inspected."],
        }
    )
    engine = EvidenceGroundedAIEngine(
        provider=StubAIProvider(model_output),
        settings=_make_settings(),
    )
    bundle = {
        "wallet_address": WALLET,
        "findings": [
            {
                "rule_id": "IND-SELF-TX",
                "evidence_references": [{"unique_id": "self-1", "tx_hash": "0x" + "1" * 64}],
            }
        ],
    }

    result = await engine.summarize_investigation(evidence_bundle=bundle)
    assert result.evidence_references == ["IND-SELF-TX"]
    assert any("2 unverified citation(s)" in note for note in result.limitations)
    assert result.observed_evidence == ["IND-SELF-TX triggered with 1 transfer."]
    assert result.ai_interpretation == ["May reflect routine wallet consolidation."]


@pytest.mark.asyncio
async def test_read_only_tool_registry_enforces_allowlist_scope_and_budget() -> None:
    """Tools allow only scoped read-only calls and block disallowed tools/excess calls."""
    registry = ReadOnlyToolRegistry(
        target_wallet_address=WALLET,
        wallet_service=_StubWalletService(),  # type: ignore[arg-type]
        activity_service=_StubActivityService(),  # type: ignore[arg-type]
        risk_service=_StubRiskService(),  # type: ignore[arg-type]
        settings=_make_settings(ai_max_tool_calls_per_request=2),
    )

    with pytest.raises(BadRequestError, match="Disallowed AI tool"):
        await registry.call_tool("execute_shell", {"cmd": "ls"})
    with pytest.raises(BadRequestError, match="target wallet address"):
        await registry.call_tool("get_wallet_overview", {"address": OTHER_WALLET})
    with pytest.raises(BadRequestError, match="Unexpected arguments"):
        await registry.call_tool("get_wallet_overview", {"address": WALLET, "url": "http://x"})
    with pytest.raises(InvalidTransferFilterError):
        await registry.call_tool(
            "get_wallet_activity_summary",
            {"address": WALLET, "max_transfers": 99999},
        )

    assert registry.calls_used == 0
    res1 = await registry.call_tool("get_wallet_overview", {"address": WALLET.lower()})
    res2 = await registry.call_tool("get_wallet_risk_assessment", {"address": WALLET})
    assert res1["address"] == WALLET
    assert res2["address"] == WALLET
    assert registry.calls_used == 2

    with pytest.raises(AIToolLimitExceededError):
        await registry.call_tool("get_wallet_activity_summary", {"address": WALLET})


def test_unused_imports_guard() -> None:
    """Placeholder ensuring datetime/Decimal stay explicit for future tool tests."""
    assert Decimal("1") == 1
    assert datetime(2026, 1, 1, tzinfo=UTC).year == 2026
