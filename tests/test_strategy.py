from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sp500_bot.config import RiskConfig, StrategyConfig
from sp500_bot.models import Bar, Position, RiskState
from sp500_bot.strategy import RiskManager, TrendFollowingStrategy


def make_bar_series(start_price: float, step: float, length: int) -> list[Bar]:
    bars: list[Bar] = []
    current = start_price
    day = datetime(2024, 1, 1)
    for _ in range(length):
        current += step
        bars.append(
            Bar(
                timestamp=day,
                open=current - 0.5,
                high=current + 0.5,
                low=current - 1.0,
                close=current,
                volume=1_000_000,
            )
        )
        day += timedelta(days=1)
    return bars


class StrategyTest(unittest.TestCase):
    def test_bullish_series_produces_long_signal(self) -> None:
        strategy = TrendFollowingStrategy(
            StrategyConfig(
                fast_window=5,
                slow_window=10,
                momentum_window=5,
                volatility_window=5,
                min_trend_gap=0.001,
                min_annualized_volatility=0.0,
                max_annualized_volatility=10.0,
                allow_short=False,
            )
        )
        bars = make_bar_series(start_price=100, step=1.5, length=30)
        decision = strategy.decide(bars)
        self.assertEqual(decision.reason, "bullish_trend")
        self.assertEqual(decision.raw_target, 1.0)

    def test_bearish_series_produces_short_signal_when_enabled(self) -> None:
        strategy = TrendFollowingStrategy(
            StrategyConfig(
                fast_window=5,
                slow_window=10,
                momentum_window=5,
                volatility_window=5,
                min_trend_gap=0.001,
                min_annualized_volatility=0.0,
                max_annualized_volatility=10.0,
                allow_short=True,
            )
        )
        bars = make_bar_series(start_price=150, step=-1.2, length=30)
        decision = strategy.decide(bars)
        self.assertEqual(decision.reason, "bearish_trend")
        self.assertEqual(decision.raw_target, -1.0)

    def test_stop_loss_flattens_long_position(self) -> None:
        risk_manager = RiskManager(
            RiskConfig(
                max_allocation=0.95,
                rebalance_threshold=0.1,
                stop_loss_pct=0.05,
                trailing_stop_pct=0.1,
                max_drawdown_pct=0.2,
            )
        )
        strategy = TrendFollowingStrategy(
            StrategyConfig(
                fast_window=5,
                slow_window=10,
                momentum_window=5,
                volatility_window=5,
                min_trend_gap=0.001,
                min_annualized_volatility=0.0,
                max_annualized_volatility=10.0,
                allow_short=False,
            )
        )
        bars = make_bar_series(start_price=100, step=1.0, length=20)
        decision = strategy.decide(bars)
        managed = risk_manager.apply(
            decision=decision,
            position=Position(symbol="SPY", quantity=10, avg_price=120.0),
            current_price=110.0,
            current_equity=9_000.0,
            peak_equity=10_000.0,
        )
        self.assertEqual(managed.reason, "stop_loss_long")
        self.assertEqual(managed.target_exposure, 0.0)

    def test_volatility_filter_blocks_high_volatility_series(self) -> None:
        strategy = TrendFollowingStrategy(
            StrategyConfig(
                fast_window=3,
                slow_window=5,
                momentum_window=3,
                volatility_window=5,
                min_trend_gap=0.0,
                min_annualized_volatility=0.0,
                max_annualized_volatility=0.20,
                allow_short=False,
            )
        )
        prices = [100, 112, 96, 118, 92, 121, 89, 124, 87, 127]
        day = datetime(2024, 1, 1)
        bars = [
            Bar(
                timestamp=day + timedelta(days=index),
                open=price,
                high=price + 1,
                low=price - 1,
                close=price,
                volume=1_000_000,
            )
            for index, price in enumerate(prices)
        ]
        decision = strategy.decide(bars)
        self.assertEqual(decision.reason, "volatility_too_high")
        self.assertEqual(decision.raw_target, 0.0)

    def test_trailing_stop_flattens_long_position_after_reversal(self) -> None:
        risk_manager = RiskManager(
            RiskConfig(
                max_allocation=0.95,
                rebalance_threshold=0.1,
                stop_loss_pct=0.20,
                trailing_stop_pct=0.05,
                max_drawdown_pct=0.5,
            ),
            state=RiskState(),
        )
        decision = TrendFollowingStrategy(
            StrategyConfig(
                fast_window=3,
                slow_window=5,
                momentum_window=3,
                volatility_window=5,
                min_trend_gap=0.0,
                min_annualized_volatility=0.0,
                max_annualized_volatility=10.0,
                allow_short=False,
            )
        ).decide(make_bar_series(start_price=100, step=1.0, length=15))

        first = risk_manager.apply(
            decision=decision,
            position=Position(symbol="SPY", quantity=10, avg_price=100.0),
            current_price=110.0,
            current_equity=11_000.0,
            peak_equity=11_000.0,
        )
        self.assertEqual(first.reason, "bullish_trend")
        self.assertEqual(risk_manager.state.trailing_high_price, 110.0)

        second = risk_manager.apply(
            decision=decision,
            position=Position(symbol="SPY", quantity=10, avg_price=100.0),
            current_price=103.0,
            current_equity=10_300.0,
            peak_equity=11_000.0,
        )
        self.assertEqual(second.reason, "trailing_stop_long")
        self.assertEqual(second.target_exposure, 0.0)


if __name__ == "__main__":
    unittest.main()
