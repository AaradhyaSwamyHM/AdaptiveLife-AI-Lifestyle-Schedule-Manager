from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Kolkata"

TIMEZONE_ALIASES: dict[str, str] = {
    "asia/bengaluru": "Asia/Kolkata",
    "asia/bangalore": "Asia/Kolkata",
    "asia/mumbai": "Asia/Kolkata",
    "asia/delhi": "Asia/Kolkata",
    "asia/new_delhi": "Asia/Kolkata",
    "asia/chennai": "Asia/Kolkata",
    "asia/hyderabad": "Asia/Kolkata",
    "asia/pune": "Asia/Kolkata",
    "asia/calcutta": "Asia/Kolkata",
    "ist": "Asia/Kolkata",
}


def normalize_timezone_name(tz_name: str | None) -> str:
    raw = (tz_name or "").strip()
    if not raw:
        return DEFAULT_TIMEZONE
    mapped = TIMEZONE_ALIASES.get(raw.lower(), raw)
    try:
        ZoneInfo(mapped)
        return mapped
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_TIMEZONE


def safe_zoneinfo(tz_name: str | None) -> ZoneInfo:
    return ZoneInfo(normalize_timezone_name(tz_name))
