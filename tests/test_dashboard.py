from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sp500_bot.config import BotConfig
from sp500_bot.dashboard import render_dashboard_html, write_dashboard_html
from sp500_bot.models import PortfolioSnapshot, Side, TradeFill


class DashboardTest(unittest.TestCase):
    def test_dashboard_html_contains_core_sections(self) -> None:
        snapshots = [
            PortfolioSnapshot(
                timestamp=datetime(2025, 1, 2) + timedelta(days=index),
                cash=10_000 - (index * 100),
                equity=10_000 + (index * 250),
                position_qty=10 + index,
                avg_price=500.0,
                last_price=505.0 + index,
                exposure=0.45,
            )
            for index in range(6)
        ]
        trades = [
            TradeFill(
                timestamp=datetime(2025, 1, 3),
                symbol="SPY",
                side=Side.BUY,
                quantity=10,
                price=500.0,
                fees=1.2,
            )
        ]
        html = render_dashboard_html(
            title="SPY Backtest",
            subtitle="Test dashboard",
            symbol="SPY",
            starting_cash=10_000.0,
            snapshots=snapshots,
            trades=trades,
            config=BotConfig(),
        )
        self.assertIn("Equity Curve", html)
        self.assertIn("Recent Trades", html)
        self.assertIn("SPY Backtest", html)

    def test_dashboard_html_can_embed_auto_refresh(self) -> None:
        snapshots = [
            PortfolioSnapshot(
                timestamp=datetime(2025, 1, 2),
                cash=10_000,
                equity=10_500,
                position_qty=10,
                avg_price=500.0,
                last_price=505.0,
                exposure=0.45,
            )
        ]
        html = render_dashboard_html(
            title="SPY Auto Refresh",
            subtitle="Test refresh",
            symbol="SPY",
            starting_cash=10_000.0,
            snapshots=snapshots,
            trades=[],
            config=BotConfig(),
            auto_refresh_seconds=12,
        )
        self.assertIn('http-equiv="refresh" content="12"', html)
        self.assertIn("ogni 12s", html)

    def test_write_dashboard_html_creates_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            output = Path(tmp_dir) / "dashboard.html"
            path = write_dashboard_html(output, "<html><body>ok</body></html>")
            self.assertTrue(path.exists())
            self.assertIn("ok", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
