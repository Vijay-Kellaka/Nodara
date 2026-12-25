"""API integration tests for persistent investigations and evidence-grounded AI routes."""

import json
from typing import Any

from fastapi.testclient import TestClient

from nodara.ai.base import AIProvider, AIProviderRequest, AIProviderResponse
from nodara.ai.gemini import GeminiAIProvider
from nodara.blockchain.base import IndexedTransferProvider, RPCProvider
from nodara.core.config import Settings, get_settings
from nodara.db.sqlite import SQLiteInvestigationRepository
from nodara.main import create_app
from nodara.schemas.investigations import AIUsageMetrics
from nodara.schemas.transfers import AssetTransferQuery, RawAssetTransferPage

LOWERCASE_ADDR = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CHECKSUM_ADDR = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"


class FakeRPC(RPCProvider):
    @property
    def provider_name(self) -> str:
        return "mock-rpc"

    async def get_chain_id(self) -> int:
        return 8453

    async def get_latest_block_number(self) -> int:
        return 25000000

    async def get_balance_wei(self, address: str) -> int:
        return 1_500_000_000_000_000_000

    async def close(self) -> None:
        return None


class FakeIndexed(IndexedTransferProvider):
    @property
    def provider_name(self) -> str:
        return "mock-indexed"

    async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
        raw: list[dict[str, Any]] = [
            {
                "uniqueId": "self-1",
                "hash": "0x" + "1" * 64,
                "blockNum": "0x100",
                "from": CHECKSUM_ADDR,
                "to": CHECKSUM_ADDR,
                "value": "0.5",
                "asset": "ETH",
                "category": "external",
                "metadata": {"blockTimestamp": "2026-12-01T12:00:00Z"},
            }
        ]
        if query.to_address is not None:
            return RawAssetTransferPage(transfers=raw)
        if query.from_address is not None:
            return RawAssetTransferPage(transfers=raw)
        return RawAssetTransferPage(transfers=[])

    async def close(self) -> None:
        return None


class FakeAI(AIProvider):
    @property
    def provider_name(self) -> str:
        return "mock-gemini"

    @property
    def model_name(self) -> str:
        return "mock-flash"

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        return AIProviderResponse(
            text=json.dumps(
                {
                    "text": "Observed 1 self-transfer on Base Mainnet.",
                    "observed_evidence": ["IND-SELF-TX triggered with 1 self-transfer."],
                    "ai_interpretation": ["Pattern alone does not indicate malicious activity."],
                    "evidence_references": ["IND-SELF-TX", "0x" + "1" * 64],
                    "limitations": ["Only bounded history analyzed."],
                }
            ),
            provider=self.provider_name,
            model=self.model_name,
            usage=AIUsageMetrics(prompt_tokens=40, completion_tokens=20, total_tokens=60),
        )

    async def close(self) -> None:
        return None


def _build_client(*, ai_provider: AIProvider, max_ai_requests: int = 2) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        transfer_cursor_secret="m5-api-test-secret",
        database_path=":memory:",
        ai_max_requests_per_investigation=max_ai_requests,
    )
    repo = SQLiteInvestigationRepository(":memory:")
    repo.initialize()
    app = create_app(
        settings=settings,
        rpc_provider=FakeRPC(),
        indexed_provider=FakeIndexed(),
        ai_provider=ai_provider,
        investigation_repo=repo,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_full_investigation_lifecycle_and_ai_cost_limit() -> None:
    """Create, list, get, findings, summary, ask, and enforce AI request budget."""
    with _build_client(ai_provider=FakeAI(), max_ai_requests=2) as client:
        create_resp = client.post(
            "/api/v1/investigations",
            json={"wallet_address": LOWERCASE_ADDR, "title": "Routine Check"},
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        inv_id = created["id"]
        assert created["wallet_address"] == CHECKSUM_ADDR
        assert created["status"] == "completed"
        assert len(created["findings"]) == 7

        list_resp = client.get("/api/v1/investigations")
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] == 1

        detail_resp = client.get(f"/api/v1/investigations/{inv_id}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["id"] == inv_id

        findings_resp = client.get(f"/api/v1/investigations/{inv_id}/findings")
        assert findings_resp.status_code == 200
        assert findings_resp.json()["total"] == 7

        summary_resp = client.post(f"/api/v1/investigations/{inv_id}/summary")
        assert summary_resp.status_code == 200
        sum_body = summary_resp.json()
        assert "IND-SELF-TX" in sum_body["evidence_references"]
        assert sum_body["ai_requests_used"] == 1
        assert sum_body["usage"]["total_tokens"] == 60

        ask_resp = client.post(
            f"/api/v1/investigations/{inv_id}/ask",
            json={"question": "Were any self-transfers observed?"},
        )
        assert ask_resp.status_code == 200
        assert ask_resp.json()["ai_requests_used"] == 2

        # 3rd AI call exceeds ai_max_requests_per_investigation=2.
        limit_resp = client.post(
            f"/api/v1/investigations/{inv_id}/ask",
            json={"question": "One more question?"},
        )
        assert limit_resp.status_code == 429
        assert limit_resp.json()["code"] == "AI_REQUEST_LIMIT_EXCEEDED"


def test_investigation_error_cases_and_missing_gemini_credentials() -> None:
    """Verify 404, 400 validation errors, and 503 when Gemini credentials are unset."""
    with _build_client(ai_provider=GeminiAIProvider(api_key=None)) as client:
        assert client.get("/api/v1/health").status_code == 200

        not_found = client.get("/api/v1/investigations/nonexistent-id")
        assert not_found.status_code == 404
        assert not_found.json()["code"] == "INVESTIGATION_NOT_FOUND"

        bad_wallet = client.post(
            "/api/v1/investigations",
            json={"wallet_address": "not-an-address"},
        )
        assert bad_wallet.status_code == 400
        assert bad_wallet.json()["code"] == "INVALID_WALLET_ADDRESS"

        created = client.post(
            "/api/v1/investigations",
            json={"wallet_address": LOWERCASE_ADDR},
        ).json()
        inv_id = created["id"]

        unconfigured_sum = client.post(f"/api/v1/investigations/{inv_id}/summary")
        assert unconfigured_sum.status_code == 503
        assert unconfigured_sum.json()["code"] == "AI_PROVIDER_UNAVAILABLE"

        blank_question = client.post(
            f"/api/v1/investigations/{inv_id}/ask",
            json={"question": "   "},
        )
        assert blank_question.status_code == 400


def test_create_investigation_reuses_single_transfer_batch() -> None:
    """Investigation creation fetches bounded transfers once for both activity and risk."""

    class CountingIndexed(FakeIndexed):
        def __init__(self) -> None:
            self.call_count = 0

        async def get_asset_transfers(self, query: AssetTransferQuery) -> RawAssetTransferPage:
            self.call_count += 1
            return await super().get_asset_transfers(query)

    counting = CountingIndexed()
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_path=":memory:",
        alchemy_api_key="test-alchemy-key",
        transfer_cursor_secret="test-secret-key",
        ai_max_requests_per_investigation=2,
    )
    app = create_app(
        settings=settings,
        rpc_provider=FakeRPC(),
        indexed_provider=counting,
        ai_provider=FakeAI(),
        investigation_repo=SQLiteInvestigationRepository(":memory:"),
    )
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/investigations",
            json={"wallet_address": LOWERCASE_ADDR},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["status"] == "completed"
        assert body["activity_summary"] is not None
        assert body["risk_assessment"] is not None
        assert len(body["findings"]) == 7
        # 1 incoming + 1 outgoing call for a single bounded batch (not 4 calls).
        assert counting.call_count == 2
