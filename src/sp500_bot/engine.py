from __future__ import annotations

from collections.abc import Sequence

from sp500_bot.broker import PaperBroker
from sp500_bot.config import BotConfig
from sp500_bot.models import BacktestReport, Bar, PortfolioSnapshot, Position, RiskDecision, RiskState, StrategyDecision
from sp500_bot.strategy import RiskManager, TrendFollowingStrategy


def compute_max_drawdown(snapshots: Sequence[PortfolioSnapshot]) -> float:
    peak_equity = 0.0
    max_drawdown = 0.0
    for snapshot in snapshots:
        peak_equity = max(peak_equity, snapshot.equity)
        if peak_equity == 0:
            continue
        drawdown = 1 - (snapshot.equity / peak_equity)
        max_drawdown = max(max_drawdown, drawdown)
    return max_drawdown


class BacktestEngine:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.strategy = TrendFollowingStrategy(config.strategy)
        self.risk_manager = RiskManager(config.risk)

    def run(self, bars: Sequence[Bar]) -> BacktestReport:
        if not bars:
            raise RuntimeError("Nessun dato disponibile per il backtest.")

        broker = PaperBroker(
            symbol=self.config.symbol,
            cash=self.config.initial_cash,
            fee_bps=self.config.fee_bps,
        )
        pending_target = 0.0
        snapshots: list[PortfolioSnapshot] = []

        for index, bar in enumerate(bars):
            if index > 0:
                trade = broker.rebalance_to_target(
                    target_exposure=pending_target,
                    price=bar.open,
                    timestamp=bar.timestamp,
                    rebalance_threshold=self.config.risk.rebalance_threshold,
                )
                if trade:
                    self.risk_manager.sync_position(broker.position, trade.price)

            snapshot = broker.snapshot(timestamp=bar.timestamp, last_price=bar.close)
            snapshots.append(snapshot)

            decision = self.strategy.decide(bars[: index + 1])
            managed_decision = self.risk_manager.apply(
                decision=decision,
                position=broker.position,
                current_price=bar.close,
                current_equity=snapshot.equity,
                peak_equity=broker.peak_equity,
            )
            pending_target = managed_decision.target_exposure

        ending_equity = snapshots[-1].equity
        total_return_pct = ((ending_equity / self.config.initial_cash) - 1) * 100
        return BacktestReport(
            symbol=self.config.symbol,
            starting_cash=self.config.initial_cash,
            ending_equity=ending_equity,
            total_return_pct=total_return_pct,
            max_drawdown_pct=compute_max_drawdown(snapshots) * 100,
            trade_count=len(broker.trades),
            trades=broker.trades,
            snapshots=snapshots,
        )


def evaluate_last_signal(
    config: BotConfig,
    bars: Sequence[Bar],
    position: Position | None = None,
    current_equity: float | None = None,
    peak_equity: float | None = None,
    risk_state: RiskState | None = None,
) -> tuple[StrategyDecision, RiskDecision, RiskManager]:
    if not bars:
        raise RuntimeError("Nessun dato disponibile per valutare il segnale.")

    strategy = TrendFollowingStrategy(config.strategy)
    risk_manager = RiskManager(config.risk, state=risk_state)
    last_bar = bars[-1]
    decision = strategy.decide(bars)
    position = position or Position(symbol=config.symbol)
    equity = config.initial_cash if current_equity is None else current_equity
    peak = equity if peak_equity is None else peak_equity

    managed = risk_manager.apply(
        decision=decision,
        position=position,
        current_price=last_bar.close,
        current_equity=equity,
        peak_equity=peak,
    )
    return decision, managed, risk_manager
