from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_tz(tz_name: str = "Asia/Ho_Chi_Minh") -> timezone | ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        # Fallback for Asia/Ho_Chi_Minh (UTC+7) when tzdata is absent.
        return timezone(timedelta(hours=7))


def now_local(tz_name: str = "Asia/Ho_Chi_Minh") -> datetime:
    return datetime.now(get_tz(tz_name))


def now_iso(tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    return now_local(tz_name).isoformat(timespec="seconds")


def today_str(tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    return now_local(tz_name).strftime("%Y-%m-%d")


def yesterday_str(tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    return (now_local(tz_name) - timedelta(days=1)).strftime("%Y-%m-%d")


def is_weekend(dt: datetime) -> bool:
    # Monday=0 .. Sunday=6
    return dt.weekday() >= 5


def parse_hhmm(hhmm: str) -> int:
    """Return minutes since midnight (0..1439)."""
    parts = hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time: {hhmm!r}")
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid HH:MM range: {hhmm!r}")
    return hour * 60 + minute


def is_in_blocked_schedule(
    dt: datetime,
    start_hhmm: str,
    end_hhmm: str,
    days_mask: int,
    enabled: bool = True,
) -> bool:
    """Check whether local datetime falls within a blocked schedule.

    days_mask bitmask: Monday=1 (1<<0) .. Sunday=64 (1<<6).
    Handles overnight windows such as 21:00 -> 07:00 accurately:
      - After start (>= start): checks today's weekday bit.
      - Before end (< end): checks yesterday's weekday bit.
    """
    if not enabled or days_mask <= 0:
        return False

    start_min = parse_hhmm(start_hhmm)
    end_min = parse_hhmm(end_hhmm)
    current_min = dt.hour * 60 + dt.minute

    today_bit = 1 << dt.weekday()
    if start_min == end_min:
        return bool(days_mask & today_bit)

    if start_min < end_min:
        return bool(days_mask & today_bit) and start_min <= current_min < end_min

    # Overnight window (e.g., 21:00 -> 07:00)
    if current_min >= start_min:
        return bool(days_mask & today_bit)
    if current_min < end_min:
        prev_day_bit = 1 << ((dt.weekday() - 1) % 7)
        return bool(days_mask & prev_day_bit)
    return False
