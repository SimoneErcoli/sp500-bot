from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sp500_bot.market_calendar import is_nyse_holiday, is_nyse_trading_day, nyse_holidays


class MarketCalendarTest(unittest.TestCase):
    def test_good_friday_is_holiday(self) -> None:
        self.assertTrue(is_nyse_holiday(date(2026, 4, 3)))

    def test_juneteenth_observed_friday_is_holiday(self) -> None:
        self.assertTrue(is_nyse_holiday(date(2027, 6, 18)))

    def test_new_years_day_saturday_has_no_observed_previous_friday(self) -> None:
        self.assertFalse(is_nyse_holiday(date(2021, 12, 31)))

    def test_regular_trading_day_is_detected(self) -> None:
        self.assertTrue(is_nyse_trading_day(date(2026, 4, 6)))

    def test_holiday_set_contains_core_dates(self) -> None:
        holidays = nyse_holidays(2026)
        self.assertIn(date(2026, 1, 1), holidays)
        self.assertIn(date(2026, 11, 26), holidays)
