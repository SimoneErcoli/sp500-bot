from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class StrategyConfig:
    fast_window: int = 20
    slow_window: int = 50
    momentum_window: int = 20
    volatility_window: int = 20
    min_trend_gap: float = 0.002
    min_annualized_volatility: float = 0.08
    max_annualized_volatility: float = 0.35
    allow_short: bool = False


@dataclass
class RiskConfig:
    max_allocation: float = 0.95
    rebalance_threshold: float = 0.10
    stop_loss_pct: float = 0.07
    trailing_stop_pct: float = 0.08
    max_drawdown_pct: float = 0.20


@dataclass
class BotConfig:
    symbol: str = "SPY"
    initial_cash: float = 100_000.0
    broker: str = "paper"
    data_source: str = "synthetic"
    data_path: str | None = None
    state_path: str = "state/paper_account.json"
    dashboard_path: str = "state/dashboard.html"
    snapshot_history_limit: int = 750
    fee_bps: float = 1.0
    alpha_vantage_outputsize: str = "compact"
    alpha_vantage_api_key_env: str = "ALPHAVANTAGE_API_KEY"
    alpaca_api_key_env: str = "ALPACA_API_KEY"
    alpaca_api_secret_env: str = "ALPACA_API_SECRET"
    allow_live_trading: bool = False
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)

    @classmethod
    def from_file(cls, path: str | Path) -> "BotConfig":
        config = cls()
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        config.apply_overrides(payload)
        return config

    def apply_overrides(self, payload: dict[str, object]) -> None:
        for key, value in payload.items():
            if key == "strategy" and isinstance(value, dict):
                self._apply_nested(self.strategy, value)
                continue
            if key == "risk" and isinstance(value, dict):
                self._apply_nested(self.risk, value)
                continue
            if hasattr(self, key):
                setattr(self, key, value)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def dump(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), indent=2, sort_keys=True),
            encoding="utf-8",
        )

    @staticmethod
    def _apply_nested(target: object, payload: dict[str, object]) -> None:
        for key, value in payload.items():
            if hasattr(target, key):
                setattr(target, key, value)
