from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True)
class Bar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class Position:
    symbol: str
    quantity: int = 0
    avg_price: float = 0.0

    @property
    def is_flat(self) -> bool:
        return self.quantity == 0

    @property
    def direction(self) -> int:
        if self.quantity > 0:
            return 1
        if self.quantity < 0:
            return -1
        return 0

    def market_value(self, last_price: float) -> float:
        return self.quantity * last_price

    def to_dict(self) -> dict[str, str | int | float]:
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
            "avg_price": self.avg_price,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, str | int | float] | None, symbol: str) -> "Position":
        if not payload:
            return cls(symbol=symbol)
        return cls(
            symbol=str(payload.get("symbol", symbol)),
            quantity=int(payload.get("quantity", 0)),
            avg_price=float(payload.get("avg_price", 0.0)),
        )


@dataclass(frozen=True)
class StrategyDecision:
    timestamp: datetime
    raw_target: float
    fast_sma: float | None
    slow_sma: float | None
    momentum: float | None
    annualized_volatility: float | None
    reason: str


@dataclass(frozen=True)
class RiskDecision:
    timestamp: datetime
    target_exposure: float
    reason: str


@dataclass(frozen=True)
class TradeFill:
    timestamp: datetime
    symbol: str
    side: Side
    quantity: int
    price: float
    fees: float

    def to_dict(self) -> dict[str, str | int | float]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "price": self.price,
            "fees": self.fees,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, str | int | float]) -> "TradeFill":
        return cls(
            timestamp=datetime.fromisoformat(str(payload["timestamp"])),
            symbol=str(payload["symbol"]),
            side=Side(str(payload["side"])),
            quantity=int(payload["quantity"]),
            price=float(payload["price"]),
            fees=float(payload["fees"]),
        )


@dataclass(frozen=True)
class PortfolioSnapshot:
    timestamp: datetime
    cash: float
    equity: float
    position_qty: int
    avg_price: float
    last_price: float
    exposure: float

    def to_dict(self) -> dict[str, str | int | float]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "cash": self.cash,
            "equity": self.equity,
            "position_qty": self.position_qty,
            "avg_price": self.avg_price,
            "last_price": self.last_price,
            "exposure": self.exposure,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, str | int | float]) -> "PortfolioSnapshot":
        return cls(
            timestamp=datetime.fromisoformat(str(payload["timestamp"])),
            cash=float(payload["cash"]),
            equity=float(payload["equity"]),
            position_qty=int(payload["position_qty"]),
            avg_price=float(payload["avg_price"]),
            last_price=float(payload["last_price"]),
            exposure=float(payload["exposure"]),
        )


@dataclass
class RiskState:
    kill_switch_active: bool = False
    trailing_high_price: float | None = None
    trailing_low_price: float | None = None

    def to_dict(self) -> dict[str, bool | float | None]:
        return {
            "kill_switch_active": self.kill_switch_active,
            "trailing_high_price": self.trailing_high_price,
            "trailing_low_price": self.trailing_low_price,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, bool | float | None] | None) -> "RiskState":
        if not payload:
            return cls()
        return cls(
            kill_switch_active=bool(payload.get("kill_switch_active", False)),
            trailing_high_price=(
                None
                if payload.get("trailing_high_price") is None
                else float(payload["trailing_high_price"])
            ),
            trailing_low_price=(
                None
                if payload.get("trailing_low_price") is None
                else float(payload["trailing_low_price"])
            ),
        )


@dataclass(frozen=True)
class AccountState:
    cash: float
    equity: float
    position: Position


@dataclass
class BacktestReport:
    symbol: str
    starting_cash: float
    ending_equity: float
    total_return_pct: float
    max_drawdown_pct: float
    trade_count: int
    trades: list[TradeFill] = field(default_factory=list)
    snapshots: list[PortfolioSnapshot] = field(default_factory=list)
