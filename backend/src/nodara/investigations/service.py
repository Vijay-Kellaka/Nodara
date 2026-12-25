"""Service layer orchestrating persistent investigations and grounded AI analysis."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from nodara.ai.base import AIProvider
from nodara.ai.engine import EvidenceGroundedAIEngine
from nodara.ai.tools import ReadOnlyToolRegistry
from nodara.blockchain.wallet import WalletService, validate_evm_address
from nodara.core.config import Settings
from nodara.core.exceptions import (
    AIRequestLimitExceededError,
    BadRequestError,
    NotFoundError,
)
from nodara.core.logging import get_logger
from nodara.db.repository import InvestigationRepository
from nodara.intelligence.risk_service import WalletRiskService
from nodara.intelligence.service import WalletActivityService
from nodara.schemas.investigations import (
    CreateInvestigationRequest,
    InvestigationAnswerResponse,
    InvestigationDetailResponse,
    InvestigationFindingRecord,
    InvestigationFindingsResponse,
    InvestigationListResponse,
    InvestigationStatus,
    InvestigationSummaryResponse,
)

logger = get_logger(__name__)


class InvestigationService:
    """Manages investigation lifecycle, persistence, findings, and evidence-grounded AI."""

    def __init__(
        self,
        *,
        repository: InvestigationRepository,
        wallet_service: WalletService,
        activity_service: WalletActivityService,
        risk_service: WalletRiskService,
        ai_provider: AIProvider,
        settings: Settings,
    ) -> None:
        self._repo = repository
        self._wallet_service = wallet_service
        self._activity_service = activity_service
        self._risk_service = risk_service
        self._ai_engine = EvidenceGroundedAIEngine(provider=ai_provider, settings=settings)
        self._settings = settings

    def _build_evidence_bundle(self, detail: InvestigationDetailResponse) -> dict[str, Any]:
        return {
            "investigation_id": detail.id,
            "wallet_address": detail.wallet_address,
            "network": detail.network,
            "chain_id": detail.chain_id,
            "wallet_overview": detail.wallet_overview,
            "activity_summary": detail.activity_summary,
            "risk_assessment": detail.risk_assessment,
            "coverage": detail.coverage,
            "findings": [f.model_dump(mode="json") for f in detail.findings],
        }

    def _ensure_ai_budget(self, investigation_id: str) -> None:
        used = self._repo.count_ai_requests(investigation_id)
        if used >= self._settings.ai_max_requests_per_investigation:
            raise AIRequestLimitExceededError(
                f"AI request limit ({self._settings.ai_max_requests_per_investigation}) "
                "reached for this investigation."
            )

    def _require_detail(self, investigation_id: str) -> InvestigationDetailResponse:
        detail = self._repo.get_investigation(
            investigation_id,
            ai_requests_limit=self._settings.ai_max_requests_per_investigation,
        )
        if detail is None:
            raise NotFoundError(
                f"Investigation {investigation_id!r} was not found.",
                code="INVESTIGATION_NOT_FOUND",
            )
        return detail

    def create_tool_registry(self, target_wallet_address: str) -> ReadOnlyToolRegistry:
        """Create a wallet-scoped, budget-enforced read-only tool registry."""
        return ReadOnlyToolRegistry(
            target_wallet_address=target_wallet_address,
            wallet_service=self._wallet_service,
            activity_service=self._activity_service,
            risk_service=self._risk_service,
            settings=self._settings,
        )

    async def create_investigation(
        self,
        request: CreateInvestigationRequest,
    ) -> InvestigationDetailResponse:
        """Create and persist a wallet investigation with M1-M4 snapshots and findings."""
        checksum_address = validate_evm_address(request.wallet_address)
        investigation_id = str(uuid4())
        now = datetime.now(UTC)

        self._repo.create_investigation(
            investigation_id=investigation_id,
            wallet_address=checksum_address,
            network=self._settings.default_network,
            chain_id=self._settings.default_chain_id,
            status=InvestigationStatus.IN_PROGRESS,
            title=request.title.strip() if request.title else None,
            notes=request.notes.strip() if request.notes else None,
            created_at=now,
        )

        try:
            overview = await self._wallet_service.get_wallet_overview(checksum_address)
            # Fetch bounded transfers once so activity, risk, coverage, and findings share
            # the exact same on-chain snapshot and stay well within proxy timeouts.
            batch = await self._activity_service.fetch_transfer_batch(
                address=checksum_address,
                direction=request.direction,
                categories=request.categories,
                from_block=request.from_block,
                to_block=request.to_block,
                order=request.order,
                max_transfers=request.max_transfers,
                exclude_zero_value=request.exclude_zero_value,
            )
            activity = await self._activity_service.get_wallet_activity_summary(
                address=checksum_address,
                direction=request.direction,
                categories=request.categories,
                from_block=request.from_block,
                to_block=request.to_block,
                order=request.order,
                max_transfers=request.max_transfers,
                exclude_zero_value=request.exclude_zero_value,
                batch=batch,
            )
            risk = await self._risk_service.get_wallet_risk_assessment(
                address=checksum_address,
                direction=request.direction,
                categories=request.categories,
                from_block=request.from_block,
                to_block=request.to_block,
                order=request.order,
                max_transfers=request.max_transfers,
                exclude_zero_value=request.exclude_zero_value,
                batch=batch,
            )
        except Exception:
            self._repo.update_investigation(
                investigation_id=investigation_id,
                status=InvestigationStatus.FAILED,
                updated_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
            )
            raise

        completed_at = datetime.now(UTC)
        findings = [
            InvestigationFindingRecord(
                id=str(uuid4()),
                investigation_id=investigation_id,
                rule_id=ind.rule_id,
                finding_type=ind.category.value,
                status=ind.status.value,
                severity=None,
                summary=ind.summary,
                explanation=ind.summary,
                observed_metrics=ind.observed_metrics,
                evidence_references=[ev.model_dump(mode="json") for ev in ind.evidence],
                caveats=ind.caveats,
                created_at=completed_at,
            )
            for ind in risk.indicators
        ]

        self._repo.save_findings(investigation_id=investigation_id, findings=findings)
        self._repo.update_investigation(
            investigation_id=investigation_id,
            status=InvestigationStatus.COMPLETED,
            wallet_overview=overview.model_dump(mode="json"),
            activity_summary=activity.model_dump(mode="json"),
            risk_assessment=risk.model_dump(mode="json"),
            coverage=risk.coverage.model_dump(mode="json"),
            updated_at=completed_at,
            completed_at=completed_at,
        )

        logger.info(
            "Completed persistent wallet investigation",
            extra={
                "investigation_id": investigation_id,
                "network": self._settings.default_network,
                "chain_id": self._settings.default_chain_id,
                "finding_count": len(findings),
                "overall_risk_status": risk.overall_assessment.status.value,
            },
        )
        return self._require_detail(investigation_id)

    def list_investigations(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        wallet_address: str | None = None,
        status: InvestigationStatus | None = None,
    ) -> InvestigationListResponse:
        """Return paginated persisted investigation history."""
        normalized_wallet = (
            validate_evm_address(wallet_address) if wallet_address is not None else None
        )
        items, total = self._repo.list_investigations(
            limit=limit,
            offset=offset,
            wallet_address=normalized_wallet,
            status=status,
        )
        return InvestigationListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_investigation(self, investigation_id: str) -> InvestigationDetailResponse:
        """Return full persisted details for a single investigation."""
        return self._require_detail(investigation_id)

    def get_findings(self, investigation_id: str) -> InvestigationFindingsResponse:
        """Return persisted deterministic findings for a single investigation."""
        detail = self._require_detail(investigation_id)
        return InvestigationFindingsResponse(
            investigation_id=detail.id,
            wallet_address=detail.wallet_address,
            findings=detail.findings,
            total=len(detail.findings),
        )

    async def generate_summary(self, investigation_id: str) -> InvestigationSummaryResponse:
        """Generate and persist an evidence-grounded AI summary for an investigation."""
        detail = self._require_detail(investigation_id)
        if detail.status == InvestigationStatus.FAILED and detail.risk_assessment is None:
            raise BadRequestError(
                "Cannot generate an AI summary for a failed investigation with no snapshots."
            )
        self._ensure_ai_budget(investigation_id)

        output = await self._ai_engine.summarize_investigation(
            evidence_bundle=self._build_evidence_bundle(detail)
        )
        return self._repo.save_summary(
            summary_id=str(uuid4()),
            investigation_id=investigation_id,
            summary=output.text,
            observed_evidence=output.observed_evidence,
            ai_interpretation=output.ai_interpretation,
            evidence_references=output.evidence_references,
            limitations=output.limitations,
            provider=output.provider,
            model=output.model,
            usage=output.usage,
            created_at=datetime.now(UTC),
            ai_requests_limit=self._settings.ai_max_requests_per_investigation,
        )

    async def ask_question(
        self,
        *,
        investigation_id: str,
        question: str,
    ) -> InvestigationAnswerResponse:
        """Answer and persist a natural-language question grounded in investigation evidence."""
        cleaned = question.strip()
        if not cleaned:
            raise BadRequestError("Question must not be empty.")
        if len(cleaned) > self._settings.ai_max_question_length:
            raise BadRequestError(
                f"Question exceeds maximum length of {self._settings.ai_max_question_length} "
                "characters."
            )

        detail = self._require_detail(investigation_id)
        if detail.status == InvestigationStatus.FAILED and detail.risk_assessment is None:
            raise BadRequestError(
                "Cannot answer AI questions for a failed investigation with no snapshots."
            )
        self._ensure_ai_budget(investigation_id)

        # Controlled read-only tool registry prepared and scoped to the target wallet.
        tool_registry = self.create_tool_registry(detail.wallet_address)
        recent_qa = self._repo.list_qa_entries(investigation_id, limit=3)

        output = await self._ai_engine.answer_question(
            question=cleaned,
            evidence_bundle=self._build_evidence_bundle(detail),
            recent_qa=recent_qa,
        )

        qa_id = str(uuid4())
        now = datetime.now(UTC)
        self._repo.save_qa_entry(
            qa_id=qa_id,
            investigation_id=investigation_id,
            question=cleaned,
            answer=output.text,
            observed_evidence=output.observed_evidence,
            ai_interpretation=output.ai_interpretation,
            evidence_references=output.evidence_references,
            limitations=output.limitations,
            tool_calls_used=tool_registry.calls_used,
            provider=output.provider,
            model=output.model,
            usage=output.usage,
            created_at=now,
        )
        ai_used = self._repo.count_ai_requests(investigation_id)

        return InvestigationAnswerResponse(
            id=qa_id,
            investigation_id=investigation_id,
            question=cleaned,
            answer=output.text,
            observed_evidence=output.observed_evidence,
            ai_interpretation=output.ai_interpretation,
            evidence_references=output.evidence_references,
            limitations=output.limitations,
            tool_calls_used=tool_registry.calls_used,
            provider=output.provider,
            model=output.model,
            usage=output.usage,
            ai_requests_used=ai_used,
            ai_requests_limit=self._settings.ai_max_requests_per_investigation,
            created_at=now,
        )
