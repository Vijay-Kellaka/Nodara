"""Pure orchestration engine for Milestone 4 indicators-only wallet risk assessment."""

from collections.abc import Sequence
from dataclasses import dataclass

from nodara.intelligence.risk.config import RISK_DISCLAIMER, RiskRulesetConfig
from nodara.intelligence.risk.indicators import ALL_INDICATOR_EVALUATORS, IndicatorContext
from nodara.schemas.risk import (
    OverallAssessmentStatus,
    OverallRiskAssessment,
    RiskIndicatorResult,
    RiskIndicatorStatus,
    RiskRulesetMetadata,
)
from nodara.schemas.transfers import NormalizedTransfer, SortOrder, TransferDirectionFilter


@dataclass(frozen=True)
class WalletRiskComputation:
    """Deterministic risk indicator outputs and aggregate assessment summary."""

    ruleset: RiskRulesetMetadata
    overall_assessment: OverallRiskAssessment
    indicators: list[RiskIndicatorResult]


def _deduplicate_transfers(
    transfers: Sequence[NormalizedTransfer],
) -> tuple[NormalizedTransfer, ...]:
    """Deduplicate transfer records by unique_id preserving first-seen order."""
    seen: set[str] = set()
    result: list[NormalizedTransfer] = []
    for item in transfers:
        if item.unique_id not in seen:
            seen.add(item.unique_id)
            result.append(item)
    return tuple(result)


def resolve_overall_status(
    *,
    transfers_analyzed: int,
    coverage_is_complete: bool,
    evaluated_indicator_count: int,
) -> OverallAssessmentStatus:
    """Determine overall_assessment.status using approved precedence:

    1. limited_data when coverage is incomplete/truncated (even if transfers_analyzed == 0),
       or when transfers_analyzed > 0 and zero indicators could be evaluated.
    2. no_transfers only when transfers_analyzed == 0 and coverage is complete.
    3. evaluated when transfers_analyzed > 0, coverage is complete, and >= 1 indicator ran.
    """
    if not coverage_is_complete:
        return OverallAssessmentStatus.LIMITED_DATA
    if transfers_analyzed == 0:
        return OverallAssessmentStatus.NO_TRANSFERS
    if evaluated_indicator_count == 0:
        return OverallAssessmentStatus.LIMITED_DATA
    return OverallAssessmentStatus.EVALUATED


def evaluate_wallet_risk(
    transfers: Sequence[NormalizedTransfer],
    *,
    query_direction: TransferDirectionFilter = TransferDirectionFilter.BOTH,
    order: SortOrder = SortOrder.DESC,
    exclude_zero_value: bool = True,
    coverage_is_complete: bool = True,
    coverage_is_truncated: bool = False,
    config: RiskRulesetConfig | None = None,
) -> WalletRiskComputation:
    """Evaluate all 7 approved Milestone 4 indicators deterministically with zero I/O."""
    active_config = config if config is not None else RiskRulesetConfig()
    deduplicated = _deduplicate_transfers(transfers)

    ctx = IndicatorContext(
        transfers=deduplicated,
        query_direction=TransferDirectionFilter(query_direction),
        order=SortOrder(order),
        exclude_zero_value=exclude_zero_value,
        config=active_config,
        coverage_is_truncated=coverage_is_truncated,
    )

    results = [evaluator(ctx) for evaluator in ALL_INDICATOR_EVALUATORS]

    triggered_count = sum(1 for r in results if r.status == RiskIndicatorStatus.TRIGGERED)
    not_triggered_count = sum(1 for r in results if r.status == RiskIndicatorStatus.NOT_TRIGGERED)
    insufficient_count = sum(
        1 for r in results if r.status == RiskIndicatorStatus.INSUFFICIENT_DATA
    )

    if triggered_count + not_triggered_count + insufficient_count != len(results):
        raise AssertionError("Indicator status counts must sum to total number of indicators.")

    overall_status = resolve_overall_status(
        transfers_analyzed=len(deduplicated),
        coverage_is_complete=coverage_is_complete and not coverage_is_truncated,
        evaluated_indicator_count=triggered_count + not_triggered_count,
    )

    return WalletRiskComputation(
        ruleset=RiskRulesetMetadata(
            ruleset_version=active_config.ruleset_version,
            evaluation_mode="indicators_only",
        ),
        overall_assessment=OverallRiskAssessment(
            status=overall_status,
            triggered_indicator_count=triggered_count,
            not_triggered_indicator_count=not_triggered_count,
            insufficient_data_indicator_count=insufficient_count,
            score=None,
            risk_level=None,
            disclaimer=RISK_DISCLAIMER,
        ),
        indicators=results,
    )
