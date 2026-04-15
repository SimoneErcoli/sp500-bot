from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def is_nyse_trading_day(candidate: date) -> bool:
    return candidate.weekday() < 5 and candidate not in nyse_holidays(candidate.year)


def is_nyse_holiday(candidate: date) -> bool:
    return candidate in nyse_holidays(candidate.year)


@lru_cache(maxsize=None)
def nyse_holidays(year: int) -> frozenset[date]:
    holidays: set[date] = set()

    _add_if_same_year(holidays, _observed_fixed_holiday(date(year, 1, 1), observe_saturday=False), year)
    if year >= 1998:
        holidays.add(_nth_weekday_of_month(year, 1, weekday=0, occurrence=3))
    holidays.add(_nth_weekday_of_month(year, 2, weekday=0, occurrence=3))
    holidays.add(_easter_sunday(year) - timedelta(days=2))
    holidays.add(_last_weekday_of_month(year, 5, weekday=0))
    if year >= 2022:
        _add_if_same_year(holidays, _observed_fixed_holiday(date(year, 6, 19)), year)
    _add_if_same_year(holidays, _observed_fixed_holiday(date(year, 7, 4)), year)
    holidays.add(_nth_weekday_of_month(year, 9, weekday=0, occurrence=1))
    holidays.add(_nth_weekday_of_month(year, 11, weekday=3, occurrence=4))
    _add_if_same_year(holidays, _observed_fixed_holiday(date(year, 12, 25)), year)

    return frozenset(sorted(holidays))


def _add_if_same_year(target: set[date], candidate: date | None, year: int) -> None:
    if candidate is not None and candidate.year == year:
        target.add(candidate)


def _observed_fixed_holiday(actual: date, observe_saturday: bool = True) -> date | None:
    if actual.weekday() == 5:
        if not observe_saturday:
            return None
        return actual - timedelta(days=1)
    if actual.weekday() == 6:
        return actual + timedelta(days=1)
    return actual


def _nth_weekday_of_month(year: int, month: int, weekday: int, occurrence: int) -> date:
    current = date(year, month, 1)
    while current.weekday() != weekday:
        current += timedelta(days=1)
    current += timedelta(days=(occurrence - 1) * 7)
    return current


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    if month == 12:
        current = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        current = date(year, month + 1, 1) - timedelta(days=1)
    while current.weekday() != weekday:
        current -= timedelta(days=1)
    return current


def _easter_sunday(year: int) -> date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)
