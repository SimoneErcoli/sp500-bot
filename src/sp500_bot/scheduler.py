from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sp500_bot.market_calendar import is_nyse_holiday


MARKET_TZ = ZoneInfo("America/New_York")
MARKET_CLOSE_TIME = time(hour=16, minute=0)


@dataclass(frozen=True)
class DaemonSchedule:
    mode: str
    daily_times: tuple[time, ...] = ()
    interval_seconds: int | None = None
    after_close_minutes: int = 10
    run_weekends: bool = False
    respect_market_holidays: bool = True


def parse_daily_times(raw_values: list[str] | None) -> tuple[time, ...]:
    if not raw_values:
        return (time(hour=22, minute=10),)

    parsed: set[time] = set()
    for raw_value in raw_values:
        for chunk in raw_value.split(","):
            candidate = chunk.strip()
            if not candidate:
                continue
            try:
                hour_text, minute_text = candidate.split(":", 1)
                parsed.add(time(hour=int(hour_text), minute=int(minute_text)))
            except ValueError as exc:
                raise RuntimeError(
                    f"Orario non valido '{candidate}'. Usa il formato HH:MM."
                ) from exc

    if not parsed:
        raise RuntimeError("Devi specificare almeno un orario valido per --daily-at.")
    return tuple(sorted(parsed))


def schedule_description(schedule: DaemonSchedule) -> str:
    if schedule.mode == "interval":
        return f"ogni {schedule.interval_seconds}s"
    holiday_text = "con festivita NYSE" if schedule.respect_market_holidays else "senza filtro festivita NYSE"
    if schedule.mode == "daily":
        daily_text = ", ".join(slot.strftime("%H:%M") for slot in schedule.daily_times)
        weekend_text = "anche weekend" if schedule.run_weekends else "solo lun-ven"
        return f"orari locali {daily_text} ({weekend_text}, {holiday_text})"
    weekend_text = "anche weekend" if schedule.run_weekends else "solo lun-ven"
    return (
        "chiusura mercato USA "
        f"+ {schedule.after_close_minutes}m ({weekend_text}, {holiday_text}, timezone America/New_York)"
    )


def next_run_after(now: datetime, schedule: DaemonSchedule) -> datetime:
    if schedule.mode == "interval":
        if not schedule.interval_seconds or schedule.interval_seconds <= 0:
            raise RuntimeError("--interval-seconds deve essere maggiore di zero.")
        return now + timedelta(seconds=schedule.interval_seconds)
    if schedule.mode == "daily":
        return _next_daily_run(
            now,
            schedule.daily_times,
            run_weekends=schedule.run_weekends,
            respect_market_holidays=schedule.respect_market_holidays,
        )
    if schedule.mode == "market-close":
        return _next_market_close_run(
            now,
            after_close_minutes=schedule.after_close_minutes,
            run_weekends=schedule.run_weekends,
            respect_market_holidays=schedule.respect_market_holidays,
        )
    raise RuntimeError(f"Modalita scheduler non supportata: {schedule.mode}")


def _next_daily_run(
    now: datetime,
    daily_times: tuple[time, ...],
    run_weekends: bool,
    respect_market_holidays: bool,
) -> datetime:
    if not daily_times:
        raise RuntimeError("Nessun orario giornaliero configurato.")
    tzinfo = now.tzinfo
    if tzinfo is None:
        raise RuntimeError("Lo scheduler richiede un datetime con timezone.")

    for offset in range(14):
        candidate_date = now.date() + timedelta(days=offset)
        if not run_weekends and candidate_date.weekday() >= 5:
            continue
        if respect_market_holidays and is_nyse_holiday(candidate_date):
            continue
        for daily_time in daily_times:
            candidate = _combine(candidate_date, daily_time, tzinfo)
            if candidate > now:
                return candidate

    raise RuntimeError("Impossibile calcolare il prossimo run giornaliero.")


def _next_market_close_run(
    now: datetime,
    after_close_minutes: int,
    run_weekends: bool,
    respect_market_holidays: bool,
) -> datetime:
    tzinfo = now.tzinfo
    if tzinfo is None:
        raise RuntimeError("Lo scheduler richiede un datetime con timezone.")

    for offset in range(14):
        candidate_date = now.date() + timedelta(days=offset)
        if not run_weekends and candidate_date.weekday() >= 5:
            continue
        if respect_market_holidays and is_nyse_holiday(candidate_date):
            continue
        market_close = _combine(candidate_date, MARKET_CLOSE_TIME, MARKET_TZ)
        candidate = market_close + timedelta(minutes=after_close_minutes)
        localized_candidate = candidate.astimezone(tzinfo)
        if localized_candidate > now:
            return localized_candidate

    raise RuntimeError("Impossibile calcolare il prossimo run market-close.")


def _combine(candidate_date: date, candidate_time: time, tzinfo: ZoneInfo | object) -> datetime:
    return datetime(
        year=candidate_date.year,
        month=candidate_date.month,
        day=candidate_date.day,
        hour=candidate_time.hour,
        minute=candidate_time.minute,
        second=candidate_time.second,
        microsecond=candidate_time.microsecond,
        tzinfo=tzinfo,
    )
