"""Unit tests for pure Milestone 4 indicators, evidence bounding, and status precedence."""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from nodara.intelligence.risk import (
    RULESET_VERSION_M4_INDICATORS,
    RiskRulesetConfig,
    evaluate_wallet_risk,
    resolve_overall_status,
)
from nodara.intelligence.risk.evidence import (
    format_bounded_ratio,
    meets_ratio_threshold,
)
from nodara.intelligence.risk.indicators import (
    RULE_ID_BURST,
    RULE_ID_CONCENTRATION,
    RULE_ID_ERC20_UNID,
    RULE_ID_FLOW_IMBALANCE,
    RULE_ID_NULL_RECIPIENT,
    RULE_ID_PASSTHROUGH,
    RULE_ID_SELF_TX,
)
from nodara.schemas.risk import OverallAssessmentStatus, RiskIndicatorStatus
from nodara.schemas.transfers import (
    NormalizedTransfer,
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
)

WALLET = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
CP_A = "0x1111111111111111111111111111111111111111"
CP_B = "0x2222222222222222222222222222222222222222"
TOKEN_1 = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
TOKEN_2 = "0x4200000000000000000000000000000000000006"
BASE_TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)


def _tx(
    uid: str,
    *,
    block_number: int = 100,
    timestamp: datetime | None = BASE_TS,
    from_address: str = CP_A,
    to_address: str | None = WALLET,
    direction: TransferDirection = TransferDirection.INCOMING,
    category: TransferCategory = TransferCategory.EXTERNAL,
    value: Decimal | None = Decimal("1.0"),
    asset: str | None = "ETH",
    token_address: str | None = None,
) -> NormalizedTransfer:
    return NormalizedTransfer(
        unique_id=uid,
        hash="0x" + f"{abs(hash(uid)) % (16**16):016x}" * 4,
        block_number=block_number,
        timestamp=timestamp,
        from_address=from_address,
        to_address=to_address,
        direction=direction,
        category=category,
        value=value,
        asset=asset,
        token_address=token_address,
    )


def _by_id(result):
    return {item.rule_id: item for item in result.indicators}


def test_config_invariants_reject_invalid_parameters() -> None:
    """Ruleset config enforces mathematical consistency invariants."""
    with pytest.raises(ValueError, match="burst_min_timestamped_sample"):
        RiskRulesetConfig(burst_min_transfers=20, burst_min_timestamped_sample=10)
    with pytest.raises(ValueError, match="Ratio threshold"):
        RiskRulesetConfig(concentration_threshold=Decimal("0"))
    with pytest.raises(ValueError, match="Ratio threshold"):
        RiskRulesetConfig(flow_imbalance_ratio_threshold=Decimal("1.1"))
    with pytest.raises(ValueError, match="max_evidence_per_indicator"):
        RiskRulesetConfig(max_evidence_per_indicator=0)


def test_exact_integer_ratio_comparison_and_bounded_formatting() -> None:
    """Threshold checks use exact integer cross-multiplication; display ratios are bounded."""
    assert meets_ratio_threshold(
        numerator=7, denominator=10, threshold_numerator=7, threshold_denominator=10
    )
    assert not meets_ratio_threshold(
        numerator=699, denominator=1000, threshold_numerator=7, threshold_denominator=10
    )
    assert meets_ratio_threshold(
        numerator=9, denominator=10, threshold_numerator=9, threshold_denominator=10
    )
    assert format_bounded_ratio(1, 3) == "0.333333"
    assert format_bounded_ratio(7, 10) == "0.7"
    assert format_bounded_ratio(0, 10) == "0"


def test_empty_complete_dataset_returns_no_transfers_and_all_insufficient() -> None:
    """Empty complete dataset returns no_transfers with zero score/risk/severity."""
    res = evaluate_wallet_risk([], coverage_is_complete=True, coverage_is_truncated=False)
    assert res.ruleset.ruleset_version == RULESET_VERSION_M4_INDICATORS
    assert res.ruleset.evaluation_mode == "indicators_only"
    assert res.overall_assessment.status == OverallAssessmentStatus.NO_TRANSFERS
    assert res.overall_assessment.score is None
    assert res.overall_assessment.risk_level is None
    assert res.overall_assessment.triggered_indicator_count == 0
    assert res.overall_assessment.not_triggered_indicator_count == 0
    assert res.overall_assessment.insufficient_data_indicator_count == 7
    assert len(res.indicators) == 7
    for ind in res.indicators:
        assert ind.status == RiskIndicatorStatus.INSUFFICIENT_DATA
        assert ind.severity is None


def test_overall_status_precedence_truth_table() -> None:
    """Verify every row of the approved overall_assessment.status precedence table."""
    assert (
        resolve_overall_status(
            transfers_analyzed=0,
            coverage_is_complete=False,
            evaluated_indicator_count=0,
        )
        == OverallAssessmentStatus.LIMITED_DATA
    )
    assert (
        resolve_overall_status(
            transfers_analyzed=0,
            coverage_is_complete=True,
            evaluated_indicator_count=0,
        )
        == OverallAssessmentStatus.NO_TRANSFERS
    )
    assert (
        resolve_overall_status(
            transfers_analyzed=5,
            coverage_is_complete=False,
            evaluated_indicator_count=3,
        )
        == OverallAssessmentStatus.LIMITED_DATA
    )
    assert (
        resolve_overall_status(
            transfers_analyzed=5,
            coverage_is_complete=True,
            evaluated_indicator_count=0,
        )
        == OverallAssessmentStatus.LIMITED_DATA
    )
    assert (
        resolve_overall_status(
            transfers_analyzed=5,
            coverage_is_complete=True,
            evaluated_indicator_count=3,
        )
        == OverallAssessmentStatus.EVALUATED
    )


def test_engine_incomplete_zero_transfers_never_returns_no_transfers() -> None:
    """Defensive edge case: 0 transfers with incomplete coverage returns limited_data."""
    res = evaluate_wallet_risk([], coverage_is_complete=False, coverage_is_truncated=False)
    assert res.overall_assessment.status == OverallAssessmentStatus.LIMITED_DATA


def test_engine_partial_insufficient_data_on_complete_dataset_returns_evaluated() -> None:
    """Subset of insufficient_data indicators on complete data stays evaluated."""
    txs = [_tx("u1", block_number=10), _tx("u2", block_number=11)]
    res = evaluate_wallet_risk(txs, coverage_is_complete=True, coverage_is_truncated=False)
    assert res.overall_assessment.status == OverallAssessmentStatus.EVALUATED
    assert res.overall_assessment.insufficient_data_indicator_count > 0
    assert (
        res.overall_assessment.triggered_indicator_count
        + res.overall_assessment.not_triggered_indicator_count
        + res.overall_assessment.insufficient_data_indicator_count
        == len(res.indicators)
    )


def test_objective_indicators_erc20_unid_null_recipient_and_self_tx() -> None:
    """Objective indicators trigger strictly on count >= 1 with verifiable evidence."""
    txs = [
        _tx(
            "erc20-missing",
            category=TransferCategory.ERC20,
            token_address=None,
            asset="SCAM",
            block_number=10,
        ),
        _tx(
            "erc20-ok",
            category=TransferCategory.ERC20,
            token_address=TOKEN_1,
            asset="USDC",
            block_number=11,
        ),
        _tx(
            "contract-deploy",
            from_address=WALLET,
            to_address=None,
            direction=TransferDirection.OUTGOING,
            block_number=12,
        ),
        _tx(
            "self-1",
            from_address=WALLET,
            to_address=WALLET,
            direction=TransferDirection.SELF,
            block_number=13,
        ),
    ]
    indicators = _by_id(evaluate_wallet_risk(txs))

    unid = indicators[RULE_ID_ERC20_UNID]
    assert unid.status == RiskIndicatorStatus.TRIGGERED
    assert unid.observed_metrics["unidentified_erc20_count"] == 1
    assert unid.observed_metrics["total_erc20_count"] == 2
    assert unid.observed_metrics["unidentified_erc20_ratio"] == "0.5"
    assert unid.evidence[0].unique_id == "erc20-missing"
    assert unid.evidence[0].evidence_role == "metadata_missing"

    null_rec = indicators[RULE_ID_NULL_RECIPIENT]
    assert null_rec.status == RiskIndicatorStatus.TRIGGERED
    assert null_rec.observed_metrics["null_recipient_count"] == 1
    assert null_rec.evidence[0].unique_id == "contract-deploy"

    self_tx = indicators[RULE_ID_SELF_TX]
    assert self_tx.status == RiskIndicatorStatus.TRIGGERED
    assert self_tx.observed_metrics["self_transfer_count"] == 1
    assert self_tx.observed_metrics["self_transfer_ratio"] == "0.25"
    assert self_tx.evidence[0].unique_id == "self-1"


def test_burst_indicator_min_sample_boundary_and_closed_window() -> None:
    """19 timestamped transfers -> insufficient_data; 20 within 3600s -> triggered."""
    txs_19 = [
        _tx(f"b-{i}", block_number=100 + i, timestamp=BASE_TS + timedelta(seconds=i * 10))
        for i in range(19)
    ]
    ind_19 = _by_id(evaluate_wallet_risk(txs_19))[RULE_ID_BURST]
    assert ind_19.status == RiskIndicatorStatus.INSUFFICIENT_DATA
    assert ind_19.observed_metrics["timestamped_transfers"] == 19

    # Exact closed interval boundary: 19 transfers at t=0..180, 20th at t=3600s => triggers.
    txs_20_exact = [
        _tx(f"e-{i}", block_number=200 + i, timestamp=BASE_TS + timedelta(seconds=i * 10))
        for i in range(19)
    ]
    txs_20_exact.append(_tx("e-19", block_number=219, timestamp=BASE_TS + timedelta(seconds=3600)))
    ind_exact = _by_id(evaluate_wallet_risk(txs_20_exact))[RULE_ID_BURST]
    assert ind_exact.status == RiskIndicatorStatus.TRIGGERED
    assert ind_exact.observed_metrics["max_transfers_in_window"] == 20

    # 20th at t=3601s => max in 3600s window is 19 => not_triggered.
    txs_20_outside = list(txs_20_exact[:-1])
    txs_20_outside.append(
        _tx("e-19-late", block_number=219, timestamp=BASE_TS + timedelta(seconds=3601))
    )
    ind_outside = _by_id(evaluate_wallet_risk(txs_20_outside))[RULE_ID_BURST]
    assert ind_outside.status == RiskIndicatorStatus.NOT_TRIGGERED
    assert ind_outside.observed_metrics["max_transfers_in_window"] == 19


def test_burst_indicator_partial_missing_timestamps_caveat() -> None:
    """Missing timestamps are excluded and disclosed via metrics and caveats."""
    txs = [
        _tx(f"m-{i}", block_number=300 + i, timestamp=BASE_TS + timedelta(seconds=i))
        for i in range(20)
    ]
    txs.append(_tx("missing-ts", block_number=350, timestamp=None))
    ind = _by_id(evaluate_wallet_risk(txs))[RULE_ID_BURST]
    assert ind.status == RiskIndicatorStatus.TRIGGERED
    assert ind.observed_metrics["excluded_missing_timestamp_count"] == 1
    assert any("lacked block timestamps" in c for c in ind.caveats)


def test_concentration_separate_directions_tie_breaking_and_filtering() -> None:
    """Incoming and outgoing are evaluated independently with deterministic tie-breaking."""
    # Incoming: 7 from CP_A, 3 from CP_B => 7/10 = 0.70 => triggered.
    # Outgoing: 5 to CP_A, 5 to CP_B => tie broken lexicographically to CP_A, 5/10 = 0.50.
    txs = [
        _tx(f"in-a-{i}", from_address=CP_A, to_address=WALLET, direction=TransferDirection.INCOMING)
        for i in range(7)
    ]
    txs += [
        _tx(f"in-b-{i}", from_address=CP_B, to_address=WALLET, direction=TransferDirection.INCOMING)
        for i in range(3)
    ]
    txs += [
        _tx(
            f"out-b-{i}", from_address=WALLET, to_address=CP_B, direction=TransferDirection.OUTGOING
        )
        for i in range(5)
    ]
    txs += [
        _tx(
            f"out-a-{i}", from_address=WALLET, to_address=CP_A, direction=TransferDirection.OUTGOING
        )
        for i in range(5)
    ]
    # Add self and null-recipient transfers; must be excluded from denominators.
    txs.append(
        _tx("self-x", from_address=WALLET, to_address=WALLET, direction=TransferDirection.SELF)
    )
    txs.append(
        _tx("null-x", from_address=WALLET, to_address=None, direction=TransferDirection.OUTGOING)
    )

    ind = _by_id(evaluate_wallet_risk(txs))[RULE_ID_CONCENTRATION]
    assert ind.status == RiskIndicatorStatus.TRIGGERED
    assert ind.observed_metrics["incoming"]["status"] == "triggered"
    assert ind.observed_metrics["incoming"]["eligible_transfer_count"] == 10
    assert ind.observed_metrics["incoming"]["top_counterparty_count"] == 7
    assert ind.observed_metrics["incoming"]["concentration_ratio"] == "0.7"
    assert ind.observed_metrics["outgoing"]["status"] == "not_triggered"
    assert ind.observed_metrics["outgoing"]["eligible_transfer_count"] == 10
    assert ind.observed_metrics["outgoing"]["top_counterparty"] == CP_A
    assert ind.observed_metrics["outgoing"]["tied_top_counterparty_count"] == 2
    assert len(ind.evidence) == 7
    assert all(ev.evidence_role == "incoming_concentration_sample" for ev in ind.evidence)

    # Filtered outgoing-only suppresses incoming even though incoming transfers exist.
    ind_out_only = _by_id(
        evaluate_wallet_risk(txs, query_direction=TransferDirectionFilter.OUTGOING)
    )[RULE_ID_CONCENTRATION]
    assert ind_out_only.status == RiskIndicatorStatus.NOT_TRIGGERED
    assert ind_out_only.observed_metrics["incoming"]["status"] == "insufficient_data"


def test_passthrough_fifo_asset_isolation_and_same_timestamp_caveat() -> None:
    """FIFO 1:1 pairing isolates contracts, excludes unidentified ERC-20s, discloses delta=0."""
    txs = [
        # Pair 1: external ETH, same timestamp (delta = 0s) => caveat triggered.
        _tx("ext-in-1", block_number=10, timestamp=BASE_TS, direction=TransferDirection.INCOMING),
        _tx(
            "ext-out-1",
            block_number=10,
            timestamp=BASE_TS,
            from_address=WALLET,
            to_address=CP_B,
            direction=TransferDirection.OUTGOING,
        ),
        # Internal ETH must NOT pair with external ETH alone; pair separately.
        _tx(
            "int-in-1",
            block_number=11,
            timestamp=BASE_TS + timedelta(seconds=100),
            category=TransferCategory.INTERNAL,
            direction=TransferDirection.INCOMING,
        ),
        _tx(
            "int-out-1",
            block_number=12,
            timestamp=BASE_TS + timedelta(seconds=200),
            category=TransferCategory.INTERNAL,
            from_address=WALLET,
            to_address=CP_B,
            direction=TransferDirection.OUTGOING,
        ),
        # Pair 3: verified ERC-20 TOKEN_1.
        _tx(
            "erc-in-1",
            block_number=13,
            timestamp=BASE_TS + timedelta(seconds=300),
            category=TransferCategory.ERC20,
            token_address=TOKEN_1,
            asset="SAME",
            direction=TransferDirection.INCOMING,
        ),
        _tx(
            "erc-out-1",
            block_number=14,
            timestamp=BASE_TS + timedelta(seconds=400),
            category=TransferCategory.ERC20,
            token_address=TOKEN_1,
            asset="SAME",
            from_address=WALLET,
            to_address=CP_B,
            direction=TransferDirection.OUTGOING,
        ),
        # Same symbol "SAME" but different contract TOKEN_2 => no matching out, must NOT pair.
        _tx(
            "erc-diff-in",
            block_number=15,
            timestamp=BASE_TS + timedelta(seconds=410),
            category=TransferCategory.ERC20,
            token_address=TOKEN_2,
            asset="SAME",
            direction=TransferDirection.INCOMING,
        ),
        # Unidentified ERC-20 excluded.
        _tx(
            "erc-unid-in",
            block_number=16,
            timestamp=BASE_TS + timedelta(seconds=420),
            category=TransferCategory.ERC20,
            token_address=None,
            asset="SAME",
            direction=TransferDirection.INCOMING,
        ),
        # NFT excluded.
        _tx(
            "nft-in",
            block_number=17,
            timestamp=BASE_TS + timedelta(seconds=430),
            category=TransferCategory.ERC721,
            token_address=TOKEN_2,
            value=None,
            direction=TransferDirection.INCOMING,
        ),
    ]

    ind = _by_id(evaluate_wallet_risk(txs))[RULE_ID_PASSTHROUGH]
    assert ind.status == RiskIndicatorStatus.TRIGGERED
    assert ind.observed_metrics["total_matched_pairs"] == 3
    assert ind.observed_metrics["same_timestamp_pair_count"] == 1
    assert ind.observed_metrics["excluded_unverified_asset_count"] == 1
    assert ind.observed_metrics["distinct_assets_with_pairs"] == 3
    assert len(ind.evidence) == 6
    assert [ev.pair_index for ev in ind.evidence] == [1, 1, 2, 2, 3, 3]
    assert any("delta=0s" in c for c in ind.caveats)
    assert any("not proof of suspicious" in c for c in ind.caveats)

    # Filtered direction suppresses pass-through.
    ind_filtered = _by_id(
        evaluate_wallet_risk(txs, query_direction=TransferDirectionFilter.INCOMING)
    )[RULE_ID_PASSTHROUGH]
    assert ind_filtered.status == RiskIndicatorStatus.INSUFFICIENT_DATA


def test_flow_imbalance_count_only_and_direction_guard() -> None:
    """Count-only imbalance triggers at exact 0.90 and suppresses when filtered."""
    txs = [
        _tx(f"in-{i}", direction=TransferDirection.INCOMING, value=Decimal("1")) for i in range(9)
    ]
    txs.append(
        _tx(
            "out-0",
            from_address=WALLET,
            to_address=CP_B,
            direction=TransferDirection.OUTGOING,
            value=Decimal("999999"),  # Large value must not affect count-only ratio.
        )
    )
    ind = _by_id(evaluate_wallet_risk(txs))[RULE_ID_FLOW_IMBALANCE]
    assert ind.status == RiskIndicatorStatus.TRIGGERED
    assert ind.observed_metrics["dominant_direction"] == "incoming"
    assert ind.observed_metrics["dominant_ratio"] == "0.9"
    assert len(ind.evidence) == 9

    ind_filtered = _by_id(
        evaluate_wallet_risk(txs, query_direction=TransferDirectionFilter.INCOMING)
    )[RULE_ID_FLOW_IMBALANCE]
    assert ind_filtered.status == RiskIndicatorStatus.INSUFFICIENT_DATA


def test_evidence_bounding_and_input_order_determinism() -> None:
    """Shuffled inputs yield identical results and evidence truncation counts match."""
    txs = [
        _tx(
            f"burst-{i:02d}",
            block_number=500 + i,
            timestamp=BASE_TS + timedelta(seconds=i * 5),
        )
        for i in range(30)
    ]
    shuffled = list(txs)
    random.Random(42).shuffle(shuffled)

    res_a = evaluate_wallet_risk(txs, order=SortOrder.DESC)
    res_b = evaluate_wallet_risk(shuffled, order=SortOrder.DESC)

    assert [ind.model_dump() for ind in res_a.indicators] == [
        ind.model_dump() for ind in res_b.indicators
    ]
    burst = _by_id(res_a)[RULE_ID_BURST]
    assert burst.evidence_total_count == 30
    assert burst.evidence_returned_count == 25
    assert burst.evidence_truncated is True
    assert len(burst.evidence) == 25
    assert burst.evidence[0].block_number == 529
