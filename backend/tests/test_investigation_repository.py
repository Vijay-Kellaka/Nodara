"""Unit tests for SQLiteInvestigationRepository and versioned migrations."""

from datetime import UTC, datetime
from pathlib import Path

from nodara.db.sqlite import SQLiteInvestigationRepository
from nodara.schemas.investigations import (
    AIUsageMetrics,
    InvestigationFindingRecord,
    InvestigationStatus,
)

WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"


def test_sqlite_migrations_idempotent_and_full_lifecycle(tmp_path: Path) -> None:
    """Migrations apply idempotently and all investigation entities persist across restarts."""
    db_path = str(tmp_path / "nodara_test.db")
    repo = SQLiteInvestigationRepository(db_path)
    repo.initialize()
    # Calling initialize again must be a clean no-op.
    repo.initialize()

    now = datetime(2026, 12, 20, 18, 0, 0, tzinfo=UTC)
    repo.create_investigation(
        investigation_id="inv-1",
        wallet_address=WALLET,
        network="base-mainnet",
        chain_id=8453,
        status=InvestigationStatus.IN_PROGRESS,
        title="Test Investigation",
        notes="Initial notes",
        created_at=now,
    )

    finding = InvestigationFindingRecord(
        id="find-1",
        investigation_id="inv-1",
        rule_id="IND-SELF-TX",
        finding_type="self_activity",
        status="triggered",
        severity=None,
        summary="Observed 1 self-transfer.",
        explanation="Observed 1 self-transfer.",
        observed_metrics={"self_transfer_count": 1},
        evidence_references=[{"unique_id": "self-1", "tx_hash": "0x" + "1" * 64}],
        caveats=["Observed pattern only."],
        created_at=now,
    )
    repo.save_findings(investigation_id="inv-1", findings=[finding])
    repo.update_investigation(
        investigation_id="inv-1",
        status=InvestigationStatus.COMPLETED,
        wallet_overview={"address": WALLET, "native_balance_eth": "1.25"},
        activity_summary={"summary": {"total_transfers": 1}},
        risk_assessment={"ruleset": {"ruleset_version": "m4-indicators-1.0.0"}},
        coverage={"is_complete": True, "is_truncated": False},
        updated_at=now,
        completed_at=now,
    )
    repo.save_summary(
        summary_id="sum-1",
        investigation_id="inv-1",
        summary="Wallet had 1 self-transfer.",
        observed_evidence=["1 self-transfer observed."],
        ai_interpretation=["Consistent with self-consolidation."],
        evidence_references=["IND-SELF-TX"],
        limitations=["Small sample."],
        provider="mock",
        model="mock-model",
        usage=AIUsageMetrics(prompt_tokens=100, completion_tokens=50, total_tokens=150),
        created_at=now,
        ai_requests_limit=10,
    )
    repo.save_qa_entry(
        qa_id="qa-1",
        investigation_id="inv-1",
        question="Any self transfers?",
        answer="Yes, 1 self-transfer.",
        observed_evidence=["1 self-transfer observed."],
        ai_interpretation=[],
        evidence_references=["IND-SELF-TX"],
        limitations=[],
        tool_calls_used=0,
        provider="mock",
        model="mock-model",
        usage=AIUsageMetrics(prompt_tokens=80, completion_tokens=20, total_tokens=100),
        created_at=now,
    )
    repo.close()

    # Reopen from disk to prove durability.
    reopened = SQLiteInvestigationRepository(db_path)
    reopened.initialize()
    detail = reopened.get_investigation("inv-1", ai_requests_limit=10)
    assert detail is not None
    assert detail.status == InvestigationStatus.COMPLETED
    assert detail.title == "Test Investigation"
    assert len(detail.findings) == 1
    assert detail.findings[0].rule_id == "IND-SELF-TX"
    assert detail.latest_summary is not None
    assert detail.latest_summary.usage.total_tokens == 150
    assert detail.qa_count == 1
    assert detail.ai_requests_used == 2

    items, total = reopened.list_investigations(limit=10, offset=0, wallet_address=WALLET)
    assert total == 1
    assert items[0].finding_count == 1
    assert items[0].ai_requests_used == 2

    qa_entries = reopened.list_qa_entries("inv-1")
    assert len(qa_entries) == 1
    assert qa_entries[0]["question"] == "Any self transfers?"
    reopened.close()
