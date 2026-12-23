"""Abstract repository contract for persistent wallet investigations."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from nodara.schemas.investigations import (
    AIUsageMetrics,
    InvestigationDetailResponse,
    InvestigationFindingRecord,
    InvestigationRecord,
    InvestigationStatus,
    InvestigationSummaryResponse,
)


class InvestigationRepository(ABC):
    """Storage interface decoupling investigation logic from the database backend."""

    @abstractmethod
    def initialize(self) -> None:
        """Ensure database schema and migrations are applied."""

    @abstractmethod
    def close(self) -> None:
        """Release underlying database resources cleanly."""

    @abstractmethod
    def create_investigation(
        self,
        *,
        investigation_id: str,
        wallet_address: str,
        network: str,
        chain_id: int,
        status: InvestigationStatus,
        title: str | None,
        notes: str | None,
        created_at: datetime,
    ) -> None:
        """Persist a new investigation record."""

    @abstractmethod
    def update_investigation(
        self,
        *,
        investigation_id: str,
        status: InvestigationStatus,
        wallet_overview: dict[str, Any] | None = None,
        activity_summary: dict[str, Any] | None = None,
        risk_assessment: dict[str, Any] | None = None,
        coverage: dict[str, Any] | None = None,
        updated_at: datetime,
        completed_at: datetime | None = None,
    ) -> None:
        """Update lifecycle status and persisted blockchain evidence snapshots."""

    @abstractmethod
    def save_findings(
        self,
        *,
        investigation_id: str,
        findings: list[InvestigationFindingRecord],
    ) -> None:
        """Replace or persist deterministic findings for an investigation."""

    @abstractmethod
    def list_findings(self, investigation_id: str) -> list[InvestigationFindingRecord]:
        """Return ordered findings for an investigation."""

    @abstractmethod
    def list_investigations(
        self,
        *,
        limit: int,
        offset: int,
        wallet_address: str | None = None,
        status: InvestigationStatus | None = None,
    ) -> tuple[list[InvestigationRecord], int]:
        """Return paginated investigation metadata records and total matching count."""

    @abstractmethod
    def get_investigation(
        self,
        investigation_id: str,
        *,
        ai_requests_limit: int,
    ) -> InvestigationDetailResponse | None:
        """Return full investigation detail including snapshots, findings, and latest summary."""

    @abstractmethod
    def investigation_exists(self, investigation_id: str) -> bool:
        """Return True when an investigation record with the given ID exists."""

    @abstractmethod
    def count_ai_requests(self, investigation_id: str) -> int:
        """Return total persisted AI requests (summaries + Q&A) for an investigation."""

    @abstractmethod
    def save_summary(
        self,
        *,
        summary_id: str,
        investigation_id: str,
        summary: str,
        observed_evidence: list[str],
        ai_interpretation: list[str],
        evidence_references: list[str],
        limitations: list[str],
        provider: str,
        model: str,
        usage: AIUsageMetrics,
        created_at: datetime,
        ai_requests_limit: int,
    ) -> InvestigationSummaryResponse:
        """Persist a generated evidence-grounded summary and return its schema."""

    @abstractmethod
    def save_qa_entry(
        self,
        *,
        qa_id: str,
        investigation_id: str,
        question: str,
        answer: str,
        observed_evidence: list[str],
        ai_interpretation: list[str],
        evidence_references: list[str],
        limitations: list[str],
        tool_calls_used: int,
        provider: str,
        model: str,
        usage: AIUsageMetrics,
        created_at: datetime,
    ) -> None:
        """Persist an evidence-grounded Q&A turn for cost tracking and auditability."""

    @abstractmethod
    def list_qa_entries(
        self,
        investigation_id: str,
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Return recent Q&A entries ordered chronologically for investigation context."""
