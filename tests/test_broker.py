from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sp500_bot.broker import PaperBroker


class PaperBrokerTest(unittest.TestCase):
    def test_rebalance_opens_and_closes_long_position(self) -> None:
        broker = PaperBroker(symbol="SPY", cash=10_000, fee_bps=0.0)
        timestamp = datetime(2025, 1, 2)

        first_trade = broker.rebalance_to_target(
            target_exposure=0.5,
            price=100.0,
            timestamp=timestamp,
            rebalance_threshold=0.01,
        )
        self.assertIsNotNone(first_trade)
        self.assertEqual(broker.position.quantity, 50)
        self.assertEqual(broker.cash, 5_000)

        second_trade = broker.rebalance_to_target(
            target_exposure=0.0,
            price=110.0,
            timestamp=timestamp,
            rebalance_threshold=0.01,
        )
        self.assertIsNotNone(second_trade)
        self.assertEqual(broker.position.quantity, 0)
        self.assertEqual(broker.cash, 10_500)


if __name__ == "__main__":
    unittest.main()
