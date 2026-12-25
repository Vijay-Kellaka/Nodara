"""Bounded orchestration service for indicators-only wallet risk assessments."""

from collections.abc import Sequence
from datetime import UTC, datetime

from nodara.blockchain.transfers import WalletTransferService
from nodara.core.config import Settings
from nodara.core.logging import get_logger
from nodara.intelligence.activity import compute_wallet_activity
from nodara.intelligence.fetcher import (
    BoundedTransferBatch,
    build_analysis_coverage,
    fetch_bounded_transfers,
)
from nodara.intelligence.risk.config import RiskRulesetConfig
from nodara.intelligence.risk.engine import evaluate_wallet_risk
from nodara.schemas.risk import RiskQueryEcho, WalletRiskAssessmentResponse
from nodara.schemas.transfers import SortOrder, TransferCategory, TransferDirectionFilter

logger = get_logger(__name__)


class WalletRiskService:
    """Retrieve bounded wallet transfers and compute explainable Milestone 4 risk indicators."""

    def __init__(
        self,
        *,
        transfer_service: WalletTransferService,
        settings: Settings,
        ruleset_config: RiskRulesetConfig | None = None,
    ) -> None:
        self._transfer_service = transfer_service
        self._settings = settings
        self._ruleset_config = ruleset_config if ruleset_config is not None else RiskRulesetConfig()

    async def get_wallet_risk_assessment(
        self,
        *,
        address: str,
        direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
        categories: Sequence[TransferCategory] | None = None,
        from_block: str | int | None = None,
        to_block: str | int | None = None,
        order: SortOrder = SortOrder.DESC,
        max_transfers: int | None = None,
        exclude_zero_value: bool = True,
        batch: BoundedTransferBatch | None = None,
    ) -> WalletRiskAssessmentResponse:
        """Analyze bounded transfer history and return indicators-only risk assessment."""
        resolved_batch = batch or await fetch_bounded_transfers(
            transfer_service=self._transfer_service,
            settings=self._settings,
            address=address,
            direction=direction,
            categories=categories,
            from_block=from_block,
            to_block=to_block,
            order=order,
            max_transfers=max_transfers,
            exclude_zero_value=exclude_zero_value,
        )
        batch = resolved_batch

        activity = compute_wallet_activity(batch.transfers)
        coverage = build_analysis_coverage(
            batch=batch,
            unidentified_erc20_transfers=activity.unidentified_erc20_transfers,
            total_transfers=activity.summary.total_transfers,
            timestamped_transfers=activity.timeline.timestamped_transfers,
            missing_timestamp_transfers=activity.timeline.missing_timestamp_transfers,
        )
        risk = evaluate_wallet_risk(
            batch.transfers,
            query_direction=batch.direction,
            order=batch.order,
            exclude_zero_value=batch.exclude_zero_value,
            coverage_is_complete=coverage.is_complete,
            coverage_is_truncated=coverage.is_truncated,
            config=self._ruleset_config,
        )

        logger.info(
            "Computed Base Mainnet wallet risk assessment",
            extra={
                "network": self._settings.default_network,
                "chain_id": self._settings.default_chain_id,
                "direction": batch.direction.value,
                "ruleset_version": risk.ruleset.ruleset_version,
                "overall_status": risk.overall_assessment.status.value,
                "triggered_indicators": risk.overall_assessment.triggered_indicator_count,
                "insufficient_data_indicators": (
                    risk.overall_assessment.insufficient_data_indicator_count
                ),
                "transfers_analyzed": coverage.transfers_analyzed,
                "is_complete": coverage.is_complete,
                "is_truncated": coverage.is_truncated,
                "provider": batch.provider,
            },
        )

        return WalletRiskAssessmentResponse(
            address=batch.address,
            network=self._settings.default_network,
            chain_id=self._settings.default_chain_id,
            query=RiskQueryEcho(
                direction=batch.direction,
                categories=batch.categories,
                from_block=batch.from_block,
                to_block=batch.to_block,
                order=batch.order,
                exclude_zero_value=batch.exclude_zero_value,
            ),
            ruleset=risk.ruleset,
            overall_assessment=risk.overall_assessment,
            indicators=risk.indicators,
            activity_summary=activity.summary,
            coverage=coverage,
            provider=batch.provider,
            timestamp=datetime.now(UTC),
        )
