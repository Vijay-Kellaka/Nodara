"""Immutable ruleset configuration for Milestone 4 indicators-only risk assessment."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

RULESET_VERSION_M4_INDICATORS = "m4-indicators-1.0.0"

RISK_DISCLAIMER = (
    "Risk indicators are deterministic analytical signals based on bounded on-chain "
    "transfer observations, not proof of malicious activity."
)


def decimal_to_exact_ratio(value: Decimal) -> tuple[int, int]:
    """Convert a finite positive Decimal threshold into an exact reduced (num, den) fraction."""
    if not value.is_finite() or value <= 0 or value > 1:
        raise ValueError("Ratio threshold must be a finite Decimal in (0, 1].")
    frac = Fraction(value)
    return (frac.numerator, frac.denominator)


@dataclass(frozen=True)
class RiskRulesetConfig:
    """Approved unvalidated starter parameters for ruleset m4-indicators-1.0.0.

    All numeric thresholds are initial proposals requiring future empirical benchmarking
    against real Base Mainnet wallets before calibration.
    """

    ruleset_version: str = RULESET_VERSION_M4_INDICATORS
    burst_window_seconds: int = 3600
    burst_min_transfers: int = 20
    burst_min_timestamped_sample: int = 20
    concentration_min_direction_sample: int = 10
    concentration_threshold: Decimal = Decimal("0.70")
    passthrough_window_seconds: int = 3600
    passthrough_min_pairs: int = 3
    flow_imbalance_min_non_self_transfers: int = 10
    flow_imbalance_ratio_threshold: Decimal = Decimal("0.90")
    max_evidence_per_indicator: int = 25

    def __post_init__(self) -> None:
        if not self.ruleset_version.strip():
            raise ValueError("ruleset_version must be non-empty.")
        if self.burst_window_seconds < 0:
            raise ValueError("burst_window_seconds must be non-negative.")
        if self.burst_min_transfers < 1:
            raise ValueError("burst_min_transfers must be at least 1.")
        if self.burst_min_timestamped_sample < self.burst_min_transfers:
            raise ValueError(
                "burst_min_timestamped_sample must be greater than or equal to "
                "burst_min_transfers so insufficient samples cannot report not_triggered."
            )
        if self.concentration_min_direction_sample < 1:
            raise ValueError("concentration_min_direction_sample must be at least 1.")
        decimal_to_exact_ratio(self.concentration_threshold)
        if self.passthrough_window_seconds < 0:
            raise ValueError("passthrough_window_seconds must be non-negative.")
        if self.passthrough_min_pairs < 1:
            raise ValueError("passthrough_min_pairs must be at least 1.")
        if self.flow_imbalance_min_non_self_transfers < 1:
            raise ValueError("flow_imbalance_min_non_self_transfers must be at least 1.")
        decimal_to_exact_ratio(self.flow_imbalance_ratio_threshold)
        if self.max_evidence_per_indicator < 1:
            raise ValueError("max_evidence_per_indicator must be at least 1.")

    @property
    def concentration_threshold_fraction(self) -> tuple[int, int]:
        """Exact reduced integer fraction (numerator, denominator) for IND-CONCENTRATION."""
        return decimal_to_exact_ratio(self.concentration_threshold)

    @property
    def flow_imbalance_threshold_fraction(self) -> tuple[int, int]:
        """Exact reduced integer fraction (numerator, denominator) for IND-FLOW-IMBALANCE."""
        return decimal_to_exact_ratio(self.flow_imbalance_ratio_threshold)
