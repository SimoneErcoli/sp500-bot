from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sp500_bot.models import AccountState, PortfolioSnapshot, Position, RiskState, Side, TradeFill


@dataclass
class PaperBroker:
    symbol: str
    cash: float
    fee_bps: float = 1.0
    position: Position = field(default_factory=lambda: Position(symbol="SPY"))
    trades: list[TradeFill] = field(default_factory=list)
    snapshots: list[PortfolioSnapshot] = field(default_factory=list)
    risk_state: RiskState = field(default_factory=RiskState)
    peak_equity: float = 0.0

    def __post_init__(self) -> None:
        if self.position.symbol != self.symbol:
            self.position.symbol = self.symbol
        if self.peak_equity <= 0:
            self.peak_equity = self.cash

    def total_equity(self, last_price: float) -> float:
        return self.cash + self.position.market_value(last_price)

    def current_exposure(self, last_price: float) -> float:
        equity = self.total_equity(last_price)
        if equity == 0:
            return 0.0
        return self.position.market_value(last_price) / equity

    def account_state(self, last_price: float) -> AccountState:
        equity = self.total_equity(last_price)
        self.peak_equity = max(self.peak_equity, equity)
        return AccountState(cash=self.cash, equity=equity, position=self.position)

    def snapshot(self, timestamp: datetime, last_price: float) -> PortfolioSnapshot:
        equity = self.total_equity(last_price)
        self.peak_equity = max(self.peak_equity, equity)
        exposure = self.current_exposure(last_price)
        return PortfolioSnapshot(
            timestamp=timestamp,
            cash=self.cash,
            equity=equity,
            position_qty=self.position.quantity,
            avg_price=self.position.avg_price,
            last_price=last_price,
            exposure=exposure,
        )

    def capture_snapshot(
        self,
        timestamp: datetime,
        last_price: float,
        history_limit: int | None = None,
    ) -> PortfolioSnapshot:
        snapshot = self.snapshot(timestamp=timestamp, last_price=last_price)
        self.snapshots.append(snapshot)
        if history_limit and history_limit > 0 and len(self.snapshots) > history_limit:
            self.snapshots = self.snapshots[-history_limit:]
        return snapshot

    def rebalance_to_target(
        self,
        target_exposure: float,
        price: float,
        timestamp: datetime,
        rebalance_threshold: float,
    ) -> TradeFill | None:
        current_exposure = self.current_exposure(price)
        if abs(target_exposure - current_exposure) < rebalance_threshold:
            return None

        equity = self.total_equity(price)
        target_quantity = math.floor(abs(equity * target_exposure) / price)
        if target_exposure < 0:
            target_quantity *= -1

        quantity_delta = target_quantity - self.position.quantity
        if quantity_delta == 0:
            return None

        fees = abs(quantity_delta) * price * (self.fee_bps / 10_000)
        self.cash -= (quantity_delta * price) + fees
        self._update_position(quantity_delta, price)

        trade = TradeFill(
            timestamp=timestamp,
            symbol=self.symbol,
            side=Side.BUY if quantity_delta > 0 else Side.SELL,
            quantity=abs(quantity_delta),
            price=price,
            fees=fees,
        )
        self.trades.append(trade)
        self.peak_equity = max(self.peak_equity, self.total_equity(price))
        return trade

    def _update_position(self, quantity_delta: int, price: float) -> None:
        current_qty = self.position.quantity
        new_qty = current_qty + quantity_delta

        if current_qty == 0:
            self.position.avg_price = price if new_qty != 0 else 0.0
            self.position.quantity = new_qty
            return

        if current_qty > 0 and quantity_delta > 0:
            total_cost = (current_qty * self.position.avg_price) + (quantity_delta * price)
            self.position.quantity = new_qty
            self.position.avg_price = total_cost / new_qty
            return

        if current_qty < 0 and quantity_delta < 0:
            total_cost = (abs(current_qty) * self.position.avg_price) + (abs(quantity_delta) * price)
            self.position.quantity = new_qty
            self.position.avg_price = total_cost / abs(new_qty)
            return

        self.position.quantity = new_qty
        if new_qty == 0:
            self.position.avg_price = 0.0
        elif (current_qty > 0 and new_qty > 0) or (current_qty < 0 and new_qty < 0):
            pass
        else:
            self.position.avg_price = price

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "cash": self.cash,
            "fee_bps": self.fee_bps,
            "peak_equity": self.peak_equity,
            "position": self.position.to_dict(),
            "risk_state": self.risk_state.to_dict(),
            "trades": [trade.to_dict() for trade in self.trades[-200:]],
            "snapshots": [snapshot.to_dict() for snapshot in self.snapshots],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object] | None, symbol: str, initial_cash: float, fee_bps: float) -> "PaperBroker":
        if not payload:
            return cls(symbol=symbol, cash=initial_cash, fee_bps=fee_bps, position=Position(symbol=symbol))

        trades: list[TradeFill] = []
        for raw_trade in payload.get("trades", []):
            if not isinstance(raw_trade, dict):
                continue
            trades.append(TradeFill.from_dict(raw_trade))

        snapshots: list[PortfolioSnapshot] = []
        for raw_snapshot in payload.get("snapshots", []):
            if not isinstance(raw_snapshot, dict):
                continue
            snapshots.append(PortfolioSnapshot.from_dict(raw_snapshot))

        return cls(
            symbol=str(payload.get("symbol", symbol)),
            cash=float(payload.get("cash", initial_cash)),
            fee_bps=float(payload.get("fee_bps", fee_bps)),
            peak_equity=float(payload.get("peak_equity", initial_cash)),
            position=Position.from_dict(payload.get("position"), symbol),
            trades=trades,
            snapshots=snapshots,
            risk_state=RiskState.from_dict(payload.get("risk_state")),
        )

    @classmethod
    def load(cls, path: str | Path, symbol: str, initial_cash: float, fee_bps: float) -> "PaperBroker":
        state_path = Path(path)
        if not state_path.exists():
            return cls(symbol=symbol, cash=initial_cash, fee_bps=fee_bps, position=Position(symbol=symbol))
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        return cls.from_dict(payload, symbol=symbol, initial_cash=initial_cash, fee_bps=fee_bps)

    def save(self, path: str | Path) -> None:
        state_path = Path(path)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


class AlpacaBroker:
    def __init__(
        self,
        api_key: str,
        api_secret: str,
        mode: str,
        allow_live_trading: bool = False,
    ) -> None:
        if mode == "live" and not allow_live_trading:
            raise RuntimeError("Per usare fondi reali devi impostare allow_live_trading=true.")

        if mode not in {"paper", "live"}:
            raise RuntimeError(f"Modalita broker non supportata: {mode}")

        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = "https://paper-api.alpaca.markets" if mode == "paper" else "https://api.alpaca.markets"

    def account_state(self, symbol: str) -> AccountState:
        account = self._request_json("GET", "/v2/account")
        position_payload = self._get_position(symbol)
        position = Position(symbol=symbol)
        if position_payload:
            position.quantity = int(float(position_payload.get("qty", 0)))
            position.avg_price = float(position_payload.get("avg_entry_price", 0.0))
        return AccountState(
            cash=float(account.get("cash", 0.0)),
            equity=float(account.get("equity", 0.0)),
            position=position,
        )

    def rebalance_to_target(
        self,
        symbol: str,
        target_exposure: float,
        last_price: float,
        rebalance_threshold: float,
    ) -> dict[str, object] | None:
        state = self.account_state(symbol)
        current_exposure = 0.0
        if state.equity > 0:
            current_exposure = (state.position.quantity * last_price) / state.equity
        if abs(target_exposure - current_exposure) < rebalance_threshold:
            return None

        target_quantity = math.floor(abs(state.equity * target_exposure) / last_price)
        if target_exposure < 0:
            target_quantity *= -1

        quantity_delta = target_quantity - state.position.quantity
        if quantity_delta == 0:
            return None

        payload = {
            "symbol": symbol,
            "qty": str(abs(quantity_delta)),
            "side": "buy" if quantity_delta > 0 else "sell",
            "type": "market",
            "time_in_force": "day",
        }
        return self._request_json("POST", "/v2/orders", payload)

    def _get_position(self, symbol: str) -> dict[str, object] | None:
        try:
            return self._request_json("GET", f"/v2/positions/{symbol}")
        except RuntimeError as exc:
            if "404" in str(exc):
                return None
            raise

    def _request_json(self, method: str, path: str, payload: dict[str, object] | None = None) -> dict[str, object]:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            f"{self.base_url}{path}",
            data=body,
            method=method,
            headers={
                "APCA-API-KEY-ID": self.api_key,
                "APCA-API-SECRET-KEY": self.api_secret,
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            payload = exc.read().decode("utf-8")
            raise RuntimeError(f"Errore Alpaca {exc.code}: {payload}") from exc
