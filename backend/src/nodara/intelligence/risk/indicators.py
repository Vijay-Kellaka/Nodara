"""Pure deterministic evaluators for the 7 approved Milestone 4 risk indicators."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from nodara.intelligence.activity import resolve_fungible_asset_identity
from nodara.intelligence.risk.config import RiskRulesetConfig
from nodara.intelligence.risk.evidence import (
    bound_evidence,
    build_bounded_transfer_evidence,
    build_evidence_reference,
    format_bounded_ratio,
    meets_ratio_threshold,
    normalize_utc_timestamp,
)
from nodara.schemas.risk import (
    EvidenceReference,
    RiskIndicatorCategory,
    RiskIndicatorResult,
    RiskIndicatorStatus,
)
from nodara.schemas.transfers import (
    NormalizedTransfer,
    SortOrder,
    TransferCategory,
    TransferDirection,
    TransferDirectionFilter,
)

RULE_ID_ERC20_UNID = "IND-ERC20-UNID"
RULE_ID_NULL_RECIPIENT = "IND-NULL-RECIPIENT"
RULE_ID_SELF_TX = "IND-SELF-TX"
RULE_ID_BURST = "IND-BURST"
RULE_ID_CONCENTRATION = "IND-CONCENTRATION"
RULE_ID_PASSTHROUGH = "IND-PASSTHROUGH"
RULE_ID_FLOW_IMBALANCE = "IND-FLOW-IMBALANCE"

_FUNGIBLE_CATEGORIES = frozenset(
    {
        TransferCategory.EXTERNAL,
        TransferCategory.INTERNAL,
        TransferCategory.ERC20,
    }
)


@dataclass(frozen=True)
class IndicatorContext:
    """Immutable context passed to each pure indicator evaluator."""

    transfers: tuple[NormalizedTransfer, ...]
    query_direction: TransferDirectionFilter
    order: SortOrder
    exclude_zero_value: bool
    config: RiskRulesetConfig
    coverage_is_truncated: bool = False


def _base_caveats(ctx: IndicatorContext, *extra: str) -> list[str]:
    """Attach standard context caveats so indicator limits remain explicit."""
    caveats: list[str] = list(extra)
    if ctx.coverage_is_truncated:
        caveats.append(
            "Analysis window was truncated at the configured transfer limit; "
            "additional matching transfers were not evaluated."
        )
    if ctx.exclude_zero_value:
        caveats.append(
            "Query excluded zero-value fungible and native transfers (exclude_zero_value=true)."
        )
    return caveats


def _make_result(
    *,
    rule_id: str,
    name: str,
    category: RiskIndicatorCategory,
    status: RiskIndicatorStatus,
    summary: str,
    observed_metrics: dict[str, Any],
    evidence: list[EvidenceReference],
    evidence_total_count: int,
    evidence_returned_count: int,
    evidence_truncated: bool,
    caveats: list[str],
) -> RiskIndicatorResult:
    return RiskIndicatorResult(
        rule_id=rule_id,
        name=name,
        category=category,
        status=status,
        severity=None,
        summary=summary,
        observed_metrics=observed_metrics,
        evidence=evidence,
        evidence_total_count=evidence_total_count,
        evidence_returned_count=evidence_returned_count,
        evidence_truncated=evidence_truncated,
        caveats=caveats,
    )


def evaluate_erc20_unidentified(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-ERC20-UNID: Objective count of ERC-20 transfers lacking a token contract address."""
    total_transfers = len(ctx.transfers)
    if total_transfers == 0:
        return _make_result(
            rule_id=RULE_ID_ERC20_UNID,
            name="Unidentified ERC-20 Metadata Exposure",
            category=RiskIndicatorCategory.DATA_QUALITY,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary="No transfers were available to evaluate ERC-20 contract metadata coverage.",
            observed_metrics={
                "unidentified_erc20_count": 0,
                "total_erc20_count": 0,
                "unidentified_erc20_ratio": None,
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    erc20_transfers = [tx for tx in ctx.transfers if tx.category == TransferCategory.ERC20]
    unidentified = [tx for tx in erc20_transfers if tx.token_address is None]
    total_erc20 = len(erc20_transfers)
    unidentified_count = len(unidentified)
    ratio = format_bounded_ratio(unidentified_count, total_erc20) if total_erc20 > 0 else None

    if unidentified_count >= 1:
        ev, total_ev, ret_ev, trunc_ev = build_bounded_transfer_evidence(
            unidentified,
            evidence_role="metadata_missing",
            order=ctx.order,
            max_evidence=ctx.config.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_ERC20_UNID,
            name="Unidentified ERC-20 Metadata Exposure",
            category=RiskIndicatorCategory.DATA_QUALITY,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed {unidentified_count} ERC-20 transfer(s) lacking a canonical token "
                "contract address in the analyzed dataset."
            ),
            observed_metrics={
                "unidentified_erc20_count": unidentified_count,
                "total_erc20_count": total_erc20,
                "unidentified_erc20_ratio": ratio,
            },
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                "This is a data-quality observation; missing contract metadata does not imply "
                "malicious token behavior.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_ERC20_UNID,
        name="Unidentified ERC-20 Metadata Exposure",
        category=RiskIndicatorCategory.DATA_QUALITY,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary="No ERC-20 transfers lacked a token contract address in the analyzed dataset.",
        observed_metrics={
            "unidentified_erc20_count": 0,
            "total_erc20_count": total_erc20,
            "unidentified_erc20_ratio": ratio,
        },
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx),
    )


def evaluate_null_recipient(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-NULL-RECIPIENT: Objective count of transfers where to_address is None."""
    total_transfers = len(ctx.transfers)
    if total_transfers == 0:
        return _make_result(
            rule_id=RULE_ID_NULL_RECIPIENT,
            name="Null-Recipient / Contract Creation Activity",
            category=RiskIndicatorCategory.CONTRACT_ACTIVITY,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary="No transfers were available to evaluate null-recipient activity.",
            observed_metrics={
                "null_recipient_count": 0,
                "total_transfers": 0,
                "null_recipient_ratio": None,
                "categories_observed": [],
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    null_recipient_txs = [tx for tx in ctx.transfers if tx.to_address is None]
    count = len(null_recipient_txs)
    ratio = format_bounded_ratio(count, total_transfers)
    categories_observed = sorted({tx.category.value for tx in null_recipient_txs})

    if count >= 1:
        ev, total_ev, ret_ev, trunc_ev = build_bounded_transfer_evidence(
            null_recipient_txs,
            evidence_role="null_recipient_transfer",
            order=ctx.order,
            max_evidence=ctx.config.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_NULL_RECIPIENT,
            name="Null-Recipient / Contract Creation Activity",
            category=RiskIndicatorCategory.CONTRACT_ACTIVITY,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed {count} transfer(s) with a null recipient address "
                f"out of {total_transfers} analyzed transfer(s)."
            ),
            observed_metrics={
                "null_recipient_count": count,
                "total_transfers": total_transfers,
                "null_recipient_ratio": ratio,
                "categories_observed": categories_observed,
            },
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                "Standard contract deployments on Base Mainnet produce null-recipient records; "
                "this is an observed structural pattern, not proof of malicious activity.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_NULL_RECIPIENT,
        name="Null-Recipient / Contract Creation Activity",
        category=RiskIndicatorCategory.CONTRACT_ACTIVITY,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary="No null-recipient transfers were observed in the analyzed dataset.",
        observed_metrics={
            "null_recipient_count": 0,
            "total_transfers": total_transfers,
            "null_recipient_ratio": ratio,
            "categories_observed": [],
        },
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx),
    )


def evaluate_self_transfers(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-SELF-TX: Objective count of wallet-relative self-transfers."""
    total_transfers = len(ctx.transfers)
    if total_transfers == 0:
        return _make_result(
            rule_id=RULE_ID_SELF_TX,
            name="Self-Transfer Activity",
            category=RiskIndicatorCategory.SELF_ACTIVITY,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary="No transfers were available to evaluate self-transfer activity.",
            observed_metrics={
                "self_transfer_count": 0,
                "total_transfers": 0,
                "self_transfer_ratio": None,
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    self_txs = [tx for tx in ctx.transfers if tx.direction == TransferDirection.SELF]
    count = len(self_txs)
    ratio = format_bounded_ratio(count, total_transfers)

    if count >= 1:
        ev, total_ev, ret_ev, trunc_ev = build_bounded_transfer_evidence(
            self_txs,
            evidence_role="self_transfer",
            order=ctx.order,
            max_evidence=ctx.config.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_SELF_TX,
            name="Self-Transfer Activity",
            category=RiskIndicatorCategory.SELF_ACTIVITY,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed {count} self-transfer(s) out of {total_transfers} analyzed transfer(s)."
            ),
            observed_metrics={
                "self_transfer_count": count,
                "total_transfers": total_transfers,
                "self_transfer_ratio": ratio,
            },
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                "Wallets routinely perform self-transfers for consolidation, testing, or "
                "contract interactions; this is an observed pattern, not proof of suspicious "
                "intent.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_SELF_TX,
        name="Self-Transfer Activity",
        category=RiskIndicatorCategory.SELF_ACTIVITY,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary="No self-transfers were observed in the analyzed dataset.",
        observed_metrics={
            "self_transfer_count": 0,
            "total_transfers": total_transfers,
            "self_transfer_ratio": ratio,
        },
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx),
    )


def evaluate_activity_burst(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-BURST: Sliding closed UTC time window velocity observation."""
    cfg = ctx.config
    timestamped: list[tuple[datetime, int, str, NormalizedTransfer]] = []
    missing_ts_count = 0

    for tx in ctx.transfers:
        ts_utc = normalize_utc_timestamp(tx.timestamp)
        if ts_utc is None:
            missing_ts_count += 1
        else:
            timestamped.append((ts_utc, tx.block_number, tx.unique_id, tx))

    timestamped_count = len(timestamped)
    extra_caveats: list[str] = []
    if missing_ts_count > 0:
        extra_caveats.append(
            f"{missing_ts_count} transfer(s) lacked block timestamps and were excluded "
            "from rolling window velocity evaluation."
        )

    if timestamped_count < cfg.burst_min_timestamped_sample:
        return _make_result(
            rule_id=RULE_ID_BURST,
            name="Activity Burst / High Velocity",
            category=RiskIndicatorCategory.VELOCITY,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                f"Only {timestamped_count} timestamped transfer(s) were available; "
                f"at least {cfg.burst_min_timestamped_sample} are required to evaluate "
                "the configured burst threshold."
            ),
            observed_metrics={
                "timestamped_transfers": timestamped_count,
                "excluded_missing_timestamp_count": missing_ts_count,
                "window_seconds": cfg.burst_window_seconds,
                "burst_min_transfers": cfg.burst_min_transfers,
                "min_timestamped_sample": cfg.burst_min_timestamped_sample,
                "max_transfers_in_window": None,
                "peak_window_start": None,
                "peak_window_end": None,
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx, *extra_caveats),
        )

    timestamped.sort(key=lambda item: (item[0], item[1], item[2]))
    window_delta = timedelta(seconds=cfg.burst_window_seconds)

    best_count = 0
    best_start_idx = 0
    best_end_idx = 0
    left = 0

    for right in range(timestamped_count):
        right_ts = timestamped[right][0]
        while right_ts - timestamped[left][0] > window_delta:
            left += 1
        current_count = right - left + 1
        # Strictly greater keeps the earliest window start on ties for deterministic selection.
        if current_count > best_count:
            best_count = current_count
            best_start_idx = left
            best_end_idx = right

    peak_start_ts = timestamped[best_start_idx][0]
    peak_end_ts = timestamped[best_end_idx][0]
    metrics: dict[str, Any] = {
        "timestamped_transfers": timestamped_count,
        "excluded_missing_timestamp_count": missing_ts_count,
        "window_seconds": cfg.burst_window_seconds,
        "burst_min_transfers": cfg.burst_min_transfers,
        "min_timestamped_sample": cfg.burst_min_timestamped_sample,
        "max_transfers_in_window": best_count,
        "peak_window_start": peak_start_ts.isoformat(),
        "peak_window_end": peak_end_ts.isoformat(),
    }

    if best_count >= cfg.burst_min_transfers:
        window_transfers = [item[3] for item in timestamped[best_start_idx : best_end_idx + 1]]
        ev, total_ev, ret_ev, trunc_ev = build_bounded_transfer_evidence(
            window_transfers,
            evidence_role="burst_window_transfer",
            order=ctx.order,
            max_evidence=cfg.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_BURST,
            name="Activity Burst / High Velocity",
            category=RiskIndicatorCategory.VELOCITY,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed a peak of {best_count} timestamped transfer(s) within "
                f"{cfg.burst_window_seconds} seconds "
                f"(unvalidated starter threshold: {cfg.burst_min_transfers})."
            ),
            observed_metrics=metrics,
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                *extra_caveats,
                "Active DEX traders, bots, NFT mints, airdrops, and exchange hot wallets can "
                "produce high transfer velocity legitimately; starter threshold is unvalidated.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_BURST,
        name="Activity Burst / High Velocity",
        category=RiskIndicatorCategory.VELOCITY,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary=(
            f"Peak observed transfer count within {cfg.burst_window_seconds} seconds was "
            f"{best_count}, below the unvalidated starter threshold of {cfg.burst_min_transfers}."
        ),
        observed_metrics=metrics,
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx, *extra_caveats),
    )


def _evaluate_single_direction_concentration(
    *,
    eligible_transfers: list[NormalizedTransfer],
    counterparty_getter: Any,
    direction_permitted: bool,
    min_sample: int,
    threshold_num: int,
    threshold_den: int,
) -> tuple[dict[str, Any], bool, bool, list[NormalizedTransfer]]:
    """Evaluate concentration for one direction independently.

    Returns (metrics_dict, is_evaluated, is_triggered, matching_transfers).
    """
    eligible_count = len(eligible_transfers)
    if not direction_permitted or eligible_count < min_sample:
        return (
            {
                "status": RiskIndicatorStatus.INSUFFICIENT_DATA.value,
                "eligible_transfer_count": eligible_count,
                "top_counterparty": None,
                "top_counterparty_count": None,
                "concentration_ratio": None,
                "tied_top_counterparty_count": 0,
            },
            False,
            False,
            [],
        )

    counts: Counter[str] = Counter()
    checksum_map: dict[str, str] = {}
    grouped_transfers: dict[str, list[NormalizedTransfer]] = defaultdict(list)

    for tx in eligible_transfers:
        raw_addr: str = counterparty_getter(tx)
        key = raw_addr.lower()
        counts[key] += 1
        checksum_map.setdefault(key, raw_addr)
        grouped_transfers[key].append(tx)

    # Deterministic tie-break: highest count first, then lexicographically ascending address.
    top_key, top_count = min(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    tied_count = sum(1 for val in counts.values() if val == top_count)
    ratio_str = format_bounded_ratio(top_count, eligible_count)
    triggered = meets_ratio_threshold(
        numerator=top_count,
        denominator=eligible_count,
        threshold_numerator=threshold_num,
        threshold_denominator=threshold_den,
    )

    metrics = {
        "status": (
            RiskIndicatorStatus.TRIGGERED.value
            if triggered
            else RiskIndicatorStatus.NOT_TRIGGERED.value
        ),
        "eligible_transfer_count": eligible_count,
        "top_counterparty": checksum_map[top_key],
        "top_counterparty_count": top_count,
        "concentration_ratio": ratio_str,
        "tied_top_counterparty_count": tied_count,
    }
    return (metrics, True, triggered, grouped_transfers[top_key] if triggered else [])


def evaluate_counterparty_concentration(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-CONCENTRATION: Separate incoming and outgoing single-counterparty share."""
    cfg = ctx.config
    thresh_num, thresh_den = cfg.concentration_threshold_fraction

    incoming_eligible = [
        tx
        for tx in ctx.transfers
        if tx.direction == TransferDirection.INCOMING and tx.from_address is not None
    ]
    outgoing_eligible = [
        tx
        for tx in ctx.transfers
        if tx.direction == TransferDirection.OUTGOING and tx.to_address is not None
    ]

    incoming_permitted = ctx.query_direction in (
        TransferDirectionFilter.INCOMING,
        TransferDirectionFilter.BOTH,
    )
    outgoing_permitted = ctx.query_direction in (
        TransferDirectionFilter.OUTGOING,
        TransferDirectionFilter.BOTH,
    )

    in_metrics, in_evaluated, in_triggered, in_matches = _evaluate_single_direction_concentration(
        eligible_transfers=incoming_eligible,
        counterparty_getter=lambda tx: tx.from_address,
        direction_permitted=incoming_permitted,
        min_sample=cfg.concentration_min_direction_sample,
        threshold_num=thresh_num,
        threshold_den=thresh_den,
    )
    out_metrics, out_evaluated, out_triggered, out_matches = (
        _evaluate_single_direction_concentration(
            eligible_transfers=outgoing_eligible,
            counterparty_getter=lambda tx: tx.to_address,
            direction_permitted=outgoing_permitted,
            min_sample=cfg.concentration_min_direction_sample,
            threshold_num=thresh_num,
            threshold_den=thresh_den,
        )
    )

    observed_metrics: dict[str, Any] = {
        "min_direction_sample_size": cfg.concentration_min_direction_sample,
        "concentration_threshold": str(cfg.concentration_threshold),
        "incoming": in_metrics,
        "outgoing": out_metrics,
    }

    extra_caveats: list[str] = []
    if ctx.query_direction != TransferDirectionFilter.BOTH:
        extra_caveats.append(
            f"Query filtered direction='{ctx.query_direction.value}'; only that direction "
            "was eligible for concentration evaluation."
        )

    if not in_evaluated and not out_evaluated:
        return _make_result(
            rule_id=RULE_ID_CONCENTRATION,
            name="Counterparty Concentration",
            category=RiskIndicatorCategory.CONCENTRATION,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                "Neither incoming nor outgoing eligible non-self transfers met the minimum "
                f"sample size of {cfg.concentration_min_direction_sample}."
            ),
            observed_metrics=observed_metrics,
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx, *extra_caveats),
        )

    if in_triggered or out_triggered:
        raw_evidence: list[EvidenceReference] = []
        triggered_parts: list[str] = []
        if in_triggered:
            in_ev, _, _, _ = build_bounded_transfer_evidence(
                in_matches,
                evidence_role="incoming_concentration_sample",
                order=ctx.order,
                max_evidence=len(in_matches),
            )
            raw_evidence.extend(in_ev)
            triggered_parts.append(
                f"incoming {in_metrics['top_counterparty_count']}/"
                f"{in_metrics['eligible_transfer_count']} "
                f"({in_metrics['concentration_ratio']})"
            )
        if out_triggered:
            out_ev, _, _, _ = build_bounded_transfer_evidence(
                out_matches,
                evidence_role="outgoing_concentration_sample",
                order=ctx.order,
                max_evidence=len(out_matches),
            )
            raw_evidence.extend(out_ev)
            triggered_parts.append(
                f"outgoing {out_metrics['top_counterparty_count']}/"
                f"{out_metrics['eligible_transfer_count']} "
                f"({out_metrics['concentration_ratio']})"
            )

        ev, total_ev, ret_ev, trunc_ev = bound_evidence(
            raw_evidence,
            max_evidence=cfg.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_CONCENTRATION,
            name="Counterparty Concentration",
            category=RiskIndicatorCategory.CONCENTRATION,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                "Observed single-counterparty concentration meeting or exceeding the unvalidated "
                f"starter threshold ({cfg.concentration_threshold}): "
                + "; ".join(triggered_parts)
                + "."
            ),
            observed_metrics=observed_metrics,
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                *extra_caveats,
                "Exchange deposit addresses, staking contracts, payroll wallets, and single-DEX "
                "users routinely exhibit high counterparty concentration; starter threshold is "
                "unvalidated.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_CONCENTRATION,
        name="Counterparty Concentration",
        category=RiskIndicatorCategory.CONCENTRATION,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary=(
            "Evaluated incoming/outgoing directions did not meet or exceed the unvalidated "
            f"starter concentration threshold ({cfg.concentration_threshold})."
        ),
        observed_metrics=observed_metrics,
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx, *extra_caveats),
    )


def evaluate_rapid_passthrough(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-PASSTHROUGH: FIFO 1:1 rapid in-and-out timing pattern per verified asset_key."""
    cfg = ctx.config
    base_metrics: dict[str, Any] = {
        "matching_strategy": "fifo_1_to_1",
        "window_seconds": cfg.passthrough_window_seconds,
        "min_pairs_threshold": cfg.passthrough_min_pairs,
        "total_matched_pairs": 0,
        "same_timestamp_pair_count": 0,
        "distinct_assets_with_pairs": 0,
        "excluded_missing_timestamp_count": 0,
        "excluded_unverified_asset_count": 0,
    }

    if ctx.query_direction != TransferDirectionFilter.BOTH:
        return _make_result(
            rule_id=RULE_ID_PASSTHROUGH,
            name="Rapid In-and-Out Pass-Through",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                "Pass-through timing evaluation requires direction='both' to observe both "
                "incoming and outgoing transfers."
            ),
            observed_metrics=base_metrics,
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    per_asset: dict[str, list[tuple[datetime, int, str, NormalizedTransfer]]] = defaultdict(list)
    excluded_missing_ts = 0
    excluded_unverified = 0

    for tx in ctx.transfers:
        if tx.category not in _FUNGIBLE_CATEGORIES:
            continue
        if tx.direction not in (TransferDirection.INCOMING, TransferDirection.OUTGOING):
            continue

        asset_key, identity_status, _cat, _sym, _addr, _decimals = resolve_fungible_asset_identity(
            tx
        )
        if identity_status != "verified":
            excluded_unverified += 1
            continue

        if tx.value is None or not tx.value.is_finite() or tx.value <= 0:
            continue

        ts_utc = normalize_utc_timestamp(tx.timestamp)
        if ts_utc is None:
            excluded_missing_ts += 1
            continue

        per_asset[asset_key].append((ts_utc, tx.block_number, tx.unique_id, tx))

    base_metrics["excluded_missing_timestamp_count"] = excluded_missing_ts
    base_metrics["excluded_unverified_asset_count"] = excluded_unverified

    extra_caveats: list[str] = []
    if excluded_missing_ts > 0:
        extra_caveats.append(
            f"{excluded_missing_ts} verified fungible transfer(s) lacked block timestamps "
            "and were excluded from pass-through timing evaluation."
        )
    if excluded_unverified > 0:
        extra_caveats.append(
            f"{excluded_unverified} ERC-20 transfer(s) lacked a token contract address and "
            "were excluded from pass-through pairing."
        )

    eligible_assets = [
        asset_key
        for asset_key, items in per_asset.items()
        if any(item[3].direction == TransferDirection.INCOMING for item in items)
        and any(item[3].direction == TransferDirection.OUTGOING for item in items)
    ]

    if not eligible_assets:
        return _make_result(
            rule_id=RULE_ID_PASSTHROUGH,
            name="Rapid In-and-Out Pass-Through",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                "No verified fungible asset had both timestamped incoming and outgoing "
                "positive-value transfers in the analyzed dataset."
            ),
            observed_metrics=base_metrics,
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx, *extra_caveats),
        )

    window_delta = timedelta(seconds=cfg.passthrough_window_seconds)
    matched_pairs: list[
        tuple[datetime, int, str, datetime, int, str, str, NormalizedTransfer, NormalizedTransfer]
    ] = []

    for asset_key in sorted(eligible_assets):
        items = sorted(per_asset[asset_key], key=lambda item: (item[0], item[1], item[2]))
        incoming_queue: deque[tuple[datetime, int, str, NormalizedTransfer]] = deque()
        for ts_utc, block_num, uid, tx in items:
            if tx.direction == TransferDirection.INCOMING:
                incoming_queue.append((ts_utc, block_num, uid, tx))
            else:
                while incoming_queue and (ts_utc - incoming_queue[0][0]) > window_delta:
                    incoming_queue.popleft()
                if incoming_queue:
                    in_ts, in_block, in_uid, in_tx = incoming_queue.popleft()
                    matched_pairs.append(
                        (in_ts, in_block, in_uid, ts_utc, block_num, uid, asset_key, in_tx, tx)
                    )

    matched_pairs.sort(key=lambda p: (p[0], p[1], p[2], p[3], p[4], p[5]))
    total_pairs = len(matched_pairs)
    same_ts_pairs = sum(1 for p in matched_pairs if p[0] == p[3])
    distinct_assets_paired = len({p[6] for p in matched_pairs})

    base_metrics["total_matched_pairs"] = total_pairs
    base_metrics["same_timestamp_pair_count"] = same_ts_pairs
    base_metrics["distinct_assets_with_pairs"] = distinct_assets_paired

    if same_ts_pairs > 0:
        extra_caveats.append(
            f"{same_ts_pairs} matched pair(s) occurred at identical block timestamps (delta=0s); "
            "without transaction_index/log_index, intra-block execution order is approximate "
            "and sorted by (block_number, unique_id)."
        )

    if total_pairs >= cfg.passthrough_min_pairs:
        raw_evidence: list[EvidenceReference] = []
        for idx, pair in enumerate(matched_pairs, start=1):
            in_tx = pair[7]
            out_tx = pair[8]
            raw_evidence.append(
                build_evidence_reference(in_tx, evidence_role="pass_through_in", pair_index=idx)
            )
            raw_evidence.append(
                build_evidence_reference(out_tx, evidence_role="pass_through_out", pair_index=idx)
            )
        ev, total_ev, ret_ev, trunc_ev = bound_evidence(
            raw_evidence,
            max_evidence=cfg.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_PASSTHROUGH,
            name="Rapid In-and-Out Pass-Through",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed {total_pairs} FIFO 1:1 matched incoming/outgoing transfer pair(s) "
                f"within {cfg.passthrough_window_seconds} seconds across "
                f"{distinct_assets_paired} verified asset(s) "
                f"(unvalidated starter threshold: {cfg.passthrough_min_pairs} pairs)."
            ),
            observed_metrics=base_metrics,
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                *extra_caveats,
                "Observed transaction timing pattern only, not proof of suspicious or illicit "
                "activity. DeFi swaps, arbitrage/MEV bots, and bridge activity frequently "
                "produce rapid same-asset round-trips. Pairing uses FIFO 1:1 matching without "
                "value-retention ratios; starter threshold is unvalidated.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_PASSTHROUGH,
        name="Rapid In-and-Out Pass-Through",
        category=RiskIndicatorCategory.FLOW_PATTERN,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary=(
            f"Observed {total_pairs} FIFO 1:1 matched pair(s) within "
            f"{cfg.passthrough_window_seconds} seconds, below the unvalidated starter threshold "
            f"of {cfg.passthrough_min_pairs}."
        ),
        observed_metrics=base_metrics,
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx, *extra_caveats),
    )


def evaluate_flow_imbalance(ctx: IndicatorContext) -> RiskIndicatorResult:
    """IND-FLOW-IMBALANCE: Count-only one-way directional flow asymmetry observation."""
    cfg = ctx.config
    thresh_num, thresh_den = cfg.flow_imbalance_threshold_fraction

    incoming_txs = [tx for tx in ctx.transfers if tx.direction == TransferDirection.INCOMING]
    outgoing_txs = [tx for tx in ctx.transfers if tx.direction == TransferDirection.OUTGOING]
    in_count = len(incoming_txs)
    out_count = len(outgoing_txs)
    non_self_total = in_count + out_count

    if in_count > out_count:
        dominant_direction = "incoming"
        dominant_count = in_count
        dominant_txs = incoming_txs
    elif out_count > in_count:
        dominant_direction = "outgoing"
        dominant_count = out_count
        dominant_txs = outgoing_txs
    else:
        dominant_direction = "balanced"
        dominant_count = in_count
        dominant_txs = []

    if ctx.query_direction != TransferDirectionFilter.BOTH:
        return _make_result(
            rule_id=RULE_ID_FLOW_IMBALANCE,
            name="One-Way Flow Imbalance",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                "Directional flow imbalance evaluation requires direction='both' to avoid "
                "artificial asymmetry caused by filtering."
            ),
            observed_metrics={
                "incoming_count": in_count,
                "outgoing_count": out_count,
                "non_self_total": non_self_total,
                "dominant_direction": None,
                "dominant_ratio": None,
                "min_non_self_transfers": cfg.flow_imbalance_min_non_self_transfers,
                "imbalance_ratio_threshold": str(cfg.flow_imbalance_ratio_threshold),
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    if non_self_total < cfg.flow_imbalance_min_non_self_transfers:
        return _make_result(
            rule_id=RULE_ID_FLOW_IMBALANCE,
            name="One-Way Flow Imbalance",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.INSUFFICIENT_DATA,
            summary=(
                f"Only {non_self_total} non-self transfer(s) were available; at least "
                f"{cfg.flow_imbalance_min_non_self_transfers} are required."
            ),
            observed_metrics={
                "incoming_count": in_count,
                "outgoing_count": out_count,
                "non_self_total": non_self_total,
                "dominant_direction": dominant_direction if non_self_total > 0 else None,
                "dominant_ratio": (
                    format_bounded_ratio(dominant_count, non_self_total)
                    if non_self_total > 0
                    else None
                ),
                "min_non_self_transfers": cfg.flow_imbalance_min_non_self_transfers,
                "imbalance_ratio_threshold": str(cfg.flow_imbalance_ratio_threshold),
            },
            evidence=[],
            evidence_total_count=0,
            evidence_returned_count=0,
            evidence_truncated=False,
            caveats=_base_caveats(ctx),
        )

    dominant_ratio = format_bounded_ratio(dominant_count, non_self_total)
    triggered = meets_ratio_threshold(
        numerator=dominant_count,
        denominator=non_self_total,
        threshold_numerator=thresh_num,
        threshold_denominator=thresh_den,
    )
    metrics: dict[str, Any] = {
        "incoming_count": in_count,
        "outgoing_count": out_count,
        "non_self_total": non_self_total,
        "dominant_direction": dominant_direction,
        "dominant_ratio": dominant_ratio,
        "min_non_self_transfers": cfg.flow_imbalance_min_non_self_transfers,
        "imbalance_ratio_threshold": str(cfg.flow_imbalance_ratio_threshold),
    }

    if triggered:
        ev, total_ev, ret_ev, trunc_ev = build_bounded_transfer_evidence(
            dominant_txs,
            evidence_role="dominant_direction_transfer",
            order=ctx.order,
            max_evidence=cfg.max_evidence_per_indicator,
        )
        return _make_result(
            rule_id=RULE_ID_FLOW_IMBALANCE,
            name="One-Way Flow Imbalance",
            category=RiskIndicatorCategory.FLOW_PATTERN,
            status=RiskIndicatorStatus.TRIGGERED,
            summary=(
                f"Observed {dominant_direction} transfer count dominance "
                f"({dominant_count}/{non_self_total}, ratio {dominant_ratio}), meeting or "
                "exceeding the unvalidated starter threshold "
                f"({cfg.flow_imbalance_ratio_threshold})."
            ),
            observed_metrics=metrics,
            evidence=ev,
            evidence_total_count=total_ev,
            evidence_returned_count=ret_ev,
            evidence_truncated=trunc_ev,
            caveats=_base_caveats(
                ctx,
                "Count-only observation (volume-based imbalance excluded due to no USD price "
                "feeds). Accumulation wallets, faucets, and new wallets legitimately exhibit "
                "one-sided counts; starter threshold is unvalidated.",
            ),
        )

    return _make_result(
        rule_id=RULE_ID_FLOW_IMBALANCE,
        name="One-Way Flow Imbalance",
        category=RiskIndicatorCategory.FLOW_PATTERN,
        status=RiskIndicatorStatus.NOT_TRIGGERED,
        summary=(
            f"Dominant directional share was {dominant_ratio} "
            f"({dominant_count}/{non_self_total}), below the unvalidated starter threshold "
            f"({cfg.flow_imbalance_ratio_threshold})."
        ),
        observed_metrics=metrics,
        evidence=[],
        evidence_total_count=0,
        evidence_returned_count=0,
        evidence_truncated=False,
        caveats=_base_caveats(ctx),
    )


ALL_INDICATOR_EVALUATORS = (
    evaluate_erc20_unidentified,
    evaluate_null_recipient,
    evaluate_self_transfers,
    evaluate_activity_burst,
    evaluate_counterparty_concentration,
    evaluate_rapid_passthrough,
    evaluate_flow_imbalance,
)
