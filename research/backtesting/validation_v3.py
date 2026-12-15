"""Bounded synthetic validation. Manifest seals are process-local research controls."""

import json
import random
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from hashlib import sha256

from research_factory import return_ratios


@dataclass(frozen=True)
class HoldoutManifest:
    dataset_digest: str
    strategy_digest: str
    start: datetime
    end: datetime

    def __post_init__(self):
        if any(
            len(v) != 64 or any(c not in "0123456789abcdef" for c in v)
            for v in (self.dataset_digest, self.strategy_digest)
        ):
            raise ValueError("SHA-256 digests required")
        if self.start.utcoffset() != self.end.utcoffset() or self.start >= self.end:
            raise ValueError("invalid interval")


class HoldoutGate:
    """One-shot process-local final evaluator. Not an access-control boundary."""

    def __init__(self, manifest: HoldoutManifest):
        self.manifest = manifest
        self.consumed = False

    def evaluate(self, dataset_digest: str, strategy_digest: str, evaluator):
        if self.consumed or (dataset_digest, strategy_digest) != (
            self.manifest.dataset_digest,
            self.manifest.strategy_digest,
        ):
            raise PermissionError("sealed holdout mismatch or already consumed")
        self.consumed = True
        return evaluator()


def leakage(samples, boundary: datetime):
    """Flag a feature becoming available after its decision or label crossing boundary."""
    issues = []
    for index, (feature_available, decision_at, label_end) in enumerate(samples):
        if feature_available > decision_at:
            issues.append((index, "future_feature"))
        if decision_at < boundary < label_end:
            issues.append((index, "label_overlaps_boundary"))
    return tuple(issues)


def trade_sequence(profits: tuple[Decimal, ...], *, seed: int, samples: int):
    if len(profits) > 10000 or not 1 <= samples <= 100:
        raise ValueError("synthetic bounds exceeded")
    rng = random.Random(seed)
    paths = []
    for _ in range(samples):
        sequence = list(profits)
        rng.shuffle(sequence)
        paths.append(tuple(sequence))
    return tuple(paths)


def execution_stress(
    profits: tuple[Decimal, ...], *, seed: int, samples: int, max_extra_cost: Decimal
):
    if not max_extra_cost.is_finite() or max_extra_cost < 0:
        raise ValueError("nonnegative cost required")
    paths = trade_sequence(profits, seed=seed, samples=samples)
    rng = random.Random(seed + 1)
    return tuple(
        tuple(value - max_extra_cost * Decimal(rng.randrange(101)) / 100 for value in path)
        for path in paths
    )


def robustness(results: tuple[Decimal, ...]):
    if not results:
        return {"status": "insufficient", "positive_fraction": None}
    return {
        "status": "descriptive",
        "positive_fraction": Decimal(sum(value > 0 for value in results)) / len(results),
    }


def reproducible_report(
    strategy_digest: str, dataset_digest: str, *, seed: int, metrics: dict, attempts: int
):
    if attempts < 1:
        raise ValueError("attempt count required")
    data = {
        "strategy": strategy_digest,
        "dataset": dataset_digest,
        "seed": seed,
        "attempts": attempts,
        "metrics": metrics,
    }
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return payload, sha256(payload.encode()).hexdigest()


def analytics(
    profits: tuple[Decimal, ...],
    equity: tuple[Decimal, ...],
    *,
    periods_per_year: int,
    costs: Decimal = Decimal(0),
    balance: tuple[Decimal, ...] | None = None,
    durations_seconds: tuple[Decimal, ...] = (),
    exposed_seconds: Decimal | None = None,
    observed_seconds: Decimal | None = None,
):
    from research_factory import trade_metrics

    if not equity or equity[0] <= 0:
        raise ValueError("positive initial equity required")
    with localcontext() as context:
        context.prec = 80
        result = trade_metrics(profits)
        net = equity[-1] - equity[0]
        peak = equity[0]
        drawdown = Decimal(0)
        for value in equity:
            peak = max(peak, value)
            drawdown = max(drawdown, peak - value)
        returns = tuple(
            equity[i] / equity[i - 1] - 1 for i in range(1, len(equity)) if equity[i - 1] > 0
        )
        if len(returns) != len(equity) - 1:
            raise ValueError("return denominator must be positive")
        streak_win = streak_loss = max_win = max_loss = 0
        for p in profits:
            streak_win = streak_win + 1 if p > 0 else 0
            streak_loss = streak_loss + 1 if p < 0 else 0
            max_win = max(max_win, streak_win)
            max_loss = max(max_loss, streak_loss)
        result.update(
            net_profit=net,
            max_equity_drawdown=drawdown,
            recovery_factor=net / drawdown if drawdown else None,
            consecutive_wins=max_win,
            consecutive_losses=max_loss,
            execution_costs=costs,
        )
        if balance is not None:
            if not balance:
                raise ValueError("balance path cannot be empty")
            balance_peak = balance[0]
            balance_drawdown = Decimal(0)
            for value in balance:
                balance_peak = max(balance_peak, value)
                balance_drawdown = max(balance_drawdown, balance_peak - value)
            result["max_balance_drawdown"] = balance_drawdown
        else:
            result["max_balance_drawdown"] = None
        result["mean_trade_duration_seconds"] = (
            sum(durations_seconds, Decimal(0)) / len(durations_seconds)
            if durations_seconds
            else None
        )
        if exposed_seconds is not None and observed_seconds is not None:
            if not 0 <= exposed_seconds <= observed_seconds or observed_seconds <= 0:
                raise ValueError("invalid exposure interval")
            result["market_exposure"] = exposed_seconds / observed_seconds
        else:
            result["market_exposure"] = None
        result.update(return_ratios(returns, periods_per_year=periods_per_year))
        return result
