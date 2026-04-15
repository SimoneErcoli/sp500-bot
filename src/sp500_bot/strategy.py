from __future__ import annotations

from collections.abc import Sequence
import math
import statistics

from sp500_bot.config import RiskConfig, StrategyConfig
from sp500_bot.models import Bar, Position, RiskDecision, RiskState, StrategyDecision


def _sma(values: Sequence[float], window: int) -> float | None:
    if len(values) < window or window <= 0:
        return None
    return sum(values[-window:]) / window


def _annualized_volatility(values: Sequence[float], window: int) -> float | None:
    if len(values) < window + 1 or window <= 1:
        return None
    returns = [(values[index] / values[index - 1]) - 1 for index in range(len(values) - window, len(values))]
    if len(returns) < 2:
        return None
    return statistics.pstdev(returns) * math.sqrt(252)


class TrendFollowingStrategy:
    def __init__(self, config: StrategyConfig) -> None:
        self.config = config

    def decide(self, bars: Sequence[Bar]) -> StrategyDecision:
        closes = [bar.close for bar in bars]
        current_bar = bars[-1]
        required = max(
            self.config.fast_window,
            self.config.slow_window,
            self.config.momentum_window + 1,
            self.config.volatility_window + 1,
        )
        if len(closes) < required:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=0.0,
                fast_sma=None,
                slow_sma=None,
                momentum=None,
                annualized_volatility=None,
                reason="insufficient_history",
            )

        fast_sma = _sma(closes, self.config.fast_window)
        slow_sma = _sma(closes, self.config.slow_window)
        annualized_volatility = _annualized_volatility(closes, self.config.volatility_window)
        reference_close = closes[-1 - self.config.momentum_window]
        momentum = (closes[-1] / reference_close) - 1
        trend_gap = (fast_sma - slow_sma) / slow_sma if slow_sma else 0.0

        if annualized_volatility is None:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=0.0,
                fast_sma=fast_sma,
                slow_sma=slow_sma,
                momentum=momentum,
                annualized_volatility=None,
                reason="insufficient_history",
            )

        if annualized_volatility < self.config.min_annualized_volatility:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=0.0,
                fast_sma=fast_sma,
                slow_sma=slow_sma,
                momentum=momentum,
                annualized_volatility=annualized_volatility,
                reason="volatility_too_low",
            )

        if annualized_volatility > self.config.max_annualized_volatility:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=0.0,
                fast_sma=fast_sma,
                slow_sma=slow_sma,
                momentum=momentum,
                annualized_volatility=annualized_volatility,
                reason="volatility_too_high",
            )

        if trend_gap >= self.config.min_trend_gap and momentum > 0:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=1.0,
                fast_sma=fast_sma,
                slow_sma=slow_sma,
                momentum=momentum,
                annualized_volatility=annualized_volatility,
                reason="bullish_trend",
            )

        if self.config.allow_short and trend_gap <= -self.config.min_trend_gap and momentum < 0:
            return StrategyDecision(
                timestamp=current_bar.timestamp,
                raw_target=-1.0,
                fast_sma=fast_sma,
                slow_sma=slow_sma,
                momentum=momentum,
                annualized_volatility=annualized_volatility,
                reason="bearish_trend",
            )

        return StrategyDecision(
            timestamp=current_bar.timestamp,
            raw_target=0.0,
            fast_sma=fast_sma,
            slow_sma=slow_sma,
            momentum=momentum,
            annualized_volatility=annualized_volatility,
            reason="no_edge",
        )


class RiskManager:
    def __init__(self, config: RiskConfig, state: RiskState | None = None) -> None:
        self.config = config
        self.state = state or RiskState()

    def sync_position(self, position: Position, current_price: float) -> None:
        if position.quantity == 0:
            self.state.trailing_high_price = None
            self.state.trailing_low_price = None
            return

        if position.quantity > 0:
            self.state.trailing_low_price = None
            if self.state.trailing_high_price is None:
                self.state.trailing_high_price = current_price
            else:
                self.state.trailing_high_price = max(self.state.trailing_high_price, current_price)
            return

        self.state.trailing_high_price = None
        if self.state.trailing_low_price is None:
            self.state.trailing_low_price = current_price
        else:
            self.state.trailing_low_price = min(self.state.trailing_low_price, current_price)

    def apply(
        self,
        decision: StrategyDecision,
        position: Position,
        current_price: float,
        current_equity: float,
        peak_equity: float,
    ) -> RiskDecision:
        if self.state.kill_switch_active:
            return RiskDecision(
                timestamp=decision.timestamp,
                target_exposure=0.0,
                reason="kill_switch_active",
            )

        if peak_equity > 0:
            drawdown = 1 - (current_equity / peak_equity)
            if drawdown >= self.config.max_drawdown_pct:
                self.state.kill_switch_active = True
                return RiskDecision(
                    timestamp=decision.timestamp,
                    target_exposure=0.0,
                    reason="max_drawdown_exceeded",
                )

        self.sync_position(position, current_price)

        if position.quantity > 0 and position.avg_price > 0:
            if (current_price / position.avg_price) - 1 <= -self.config.stop_loss_pct:
                return RiskDecision(
                    timestamp=decision.timestamp,
                    target_exposure=0.0,
                    reason="stop_loss_long",
                )
            if (
                self.config.trailing_stop_pct > 0
                and self.state.trailing_high_price is not None
                and current_price <= self.state.trailing_high_price * (1 - self.config.trailing_stop_pct)
            ):
                return RiskDecision(
                    timestamp=decision.timestamp,
                    target_exposure=0.0,
                    reason="trailing_stop_long",
                )

        if position.quantity < 0 and position.avg_price > 0:
            if (position.avg_price / current_price) - 1 <= -self.config.stop_loss_pct:
                return RiskDecision(
                    timestamp=decision.timestamp,
                    target_exposure=0.0,
                    reason="stop_loss_short",
                )
            if (
                self.config.trailing_stop_pct > 0
                and self.state.trailing_low_price is not None
                and current_price >= self.state.trailing_low_price * (1 + self.config.trailing_stop_pct)
            ):
                return RiskDecision(
                    timestamp=decision.timestamp,
                    target_exposure=0.0,
                    reason="trailing_stop_short",
                )

        return RiskDecision(
            timestamp=decision.timestamp,
            target_exposure=decision.raw_target * self.config.max_allocation,
            reason=decision.reason,
        )
