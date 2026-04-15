from __future__ import annotations

import csv
import io
import random
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sp500_bot.models import Bar


def _normalize_row(row: dict[str, str]) -> dict[str, str]:
    return {key.strip().lower(): value.strip() for key, value in row.items() if key}


def _parse_timestamp(raw_value: str) -> datetime:
    return datetime.fromisoformat(raw_value)


def _parse_float(row: dict[str, str], *keys: str, default: float = 0.0) -> float:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return float(value)
    return default


def _rows_to_bars(rows: Iterable[dict[str, str]]) -> list[Bar]:
    bars: list[Bar] = []
    for raw_row in rows:
        row = _normalize_row(raw_row)
        timestamp = _parse_timestamp(row.get("timestamp") or row.get("date") or row.get("datetime"))
        open_price = _parse_float(row, "open")
        high_price = _parse_float(row, "high", default=open_price)
        low_price = _parse_float(row, "low", default=open_price)
        close_price = _parse_float(row, "adjusted_close", "adjusted close", "close")
        volume = _parse_float(row, "volume", default=0.0)
        bars.append(
            Bar(
                timestamp=timestamp,
                open=open_price,
                high=high_price,
                low=low_price,
                close=close_price,
                volume=volume,
            )
        )
    return sorted(bars, key=lambda bar: bar.timestamp)


class MarketDataFeed(ABC):
    @abstractmethod
    def get_bars(self, symbol: str) -> list[Bar]:
        raise NotImplementedError


class CsvDailyBarFeed(MarketDataFeed):
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def get_bars(self, symbol: str) -> list[Bar]:
        del symbol
        with self.path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return _rows_to_bars(reader)


class SyntheticTrendFeed(MarketDataFeed):
    def __init__(self, length: int = 320, seed: int = 7, start_price: float = 400.0) -> None:
        self.length = length
        self.seed = seed
        self.start_price = start_price

    def get_bars(self, symbol: str) -> list[Bar]:
        del symbol
        rng = random.Random(self.seed)
        bars: list[Bar] = []
        close_price = self.start_price
        current_day = datetime.utcnow() - timedelta(days=self.length * 2)

        while len(bars) < self.length:
            current_day += timedelta(days=1)
            if current_day.weekday() >= 5:
                continue

            if len(bars) < self.length * 0.35:
                drift = 0.0022
            elif len(bars) < self.length * 0.55:
                drift = -0.0018
            elif len(bars) < self.length * 0.82:
                drift = 0.0014
            else:
                drift = -0.0007

            shock = rng.gauss(0, 0.0075)
            open_price = close_price
            close_price = max(10.0, close_price * (1 + drift + shock))
            high_price = max(open_price, close_price) * (1 + abs(rng.gauss(0, 0.004)))
            low_price = min(open_price, close_price) * (1 - abs(rng.gauss(0, 0.004)))
            volume = abs(rng.gauss(65_000_000, 12_000_000))

            bars.append(
                Bar(
                    timestamp=current_day.replace(hour=0, minute=0, second=0, microsecond=0),
                    open=round(open_price, 2),
                    high=round(high_price, 2),
                    low=round(low_price, 2),
                    close=round(close_price, 2),
                    volume=round(volume, 0),
                )
            )

        return bars


class AlphaVantageDailyFeed(MarketDataFeed):
    base_url = "https://www.alphavantage.co/query"

    def __init__(self, api_key: str, outputsize: str = "compact") -> None:
        self.api_key = api_key
        self.outputsize = outputsize

    def get_bars(self, symbol: str) -> list[Bar]:
        csv_payload = self.fetch_csv(symbol)
        reader = csv.DictReader(io.StringIO(csv_payload))
        bars = _rows_to_bars(reader)
        if not bars:
            raise RuntimeError("Alpha Vantage non ha restituito barre valide.")
        return bars

    def fetch_csv(self, symbol: str) -> str:
        params = self._build_params(symbol)
        request = Request(
            f"{self.base_url}?{urlencode(params)}",
            headers={"User-Agent": "sp500-bot/0.1"},
        )
        with urlopen(request, timeout=30) as response:
            payload = response.read().decode("utf-8")

        if payload.startswith("{"):
            raise RuntimeError(f"Risposta Alpha Vantage non valida: {payload}")
        return payload

    def _build_params(self, symbol: str) -> dict[str, str]:
        normalized_symbol = symbol.upper()
        if normalized_symbol == "SPX":
            return {
                "function": "INDEX_DATA",
                "symbol": "SPX",
                "interval": "daily",
                "datatype": "csv",
                "apikey": self.api_key,
            }
        return {
            "function": "TIME_SERIES_DAILY",
            "symbol": normalized_symbol,
            "outputsize": self.outputsize,
            "datatype": "csv",
            "apikey": self.api_key,
        }
