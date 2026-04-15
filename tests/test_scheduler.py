from __future__ import annotations

from datetime import datetime, time
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sp500_bot.cli import open_browser_url
from sp500_bot.scheduler import DaemonSchedule, next_run_after, parse_daily_times, schedule_description


class SchedulerTest(unittest.TestCase):
    def test_parse_daily_times_supports_repeated_and_comma_separated_values(self) -> None:
        parsed = parse_daily_times(["22:10,23:05", "09:30"])
        self.assertEqual(parsed, (time(9, 30), time(22, 10), time(23, 5)))

    def test_market_close_schedule_is_translated_to_local_timezone(self) -> None:
        rome = ZoneInfo("Europe/Rome")
        now = datetime(2026, 4, 15, 21, 0, tzinfo=rome)
        schedule = DaemonSchedule(mode="market-close", after_close_minutes=10)
        next_run = next_run_after(now, schedule)
        self.assertEqual(next_run, datetime(2026, 4, 15, 22, 10, tzinfo=rome))

    def test_market_close_schedule_skips_nyse_holiday(self) -> None:
        rome = ZoneInfo("Europe/Rome")
        now = datetime(2026, 4, 2, 23, 0, tzinfo=rome)
        schedule = DaemonSchedule(mode="market-close", after_close_minutes=10)
        next_run = next_run_after(now, schedule)
        self.assertEqual(next_run, datetime(2026, 4, 6, 22, 10, tzinfo=rome))

    def test_daily_schedule_skips_weekend_by_default(self) -> None:
        rome = ZoneInfo("Europe/Rome")
        now = datetime(2026, 4, 17, 23, 0, tzinfo=rome)
        schedule = DaemonSchedule(mode="daily", daily_times=(time(22, 10),))
        next_run = next_run_after(now, schedule)
        self.assertEqual(next_run, datetime(2026, 4, 20, 22, 10, tzinfo=rome))

    def test_interval_schedule_description_is_human_readable(self) -> None:
        description = schedule_description(DaemonSchedule(mode="interval", interval_seconds=300))
        self.assertIn("300s", description)

    def test_open_browser_url_uses_webbrowser_module(self) -> None:
        with patch("sp500_bot.cli.webbrowser.open", return_value=True) as mocked_open:
            opened = open_browser_url("http://127.0.0.1:8000/")
        self.assertTrue(opened)
        mocked_open.assert_called_once()


if __name__ == "__main__":
    unittest.main()
