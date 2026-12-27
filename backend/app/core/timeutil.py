from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    return utcnow().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def iso_after(
    *, seconds: int = 0, days: int = 0, minutes: int = 0, hours: int = 0
) -> str:
    return iso(
        utcnow()
        + timedelta(seconds=seconds, days=days, minutes=minutes, hours=hours)
    )


def parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_past(value: str | None) -> bool:
    if not value:
        return True
    return parse_iso(value) <= utcnow()


def utc_today() -> str:
    return date.today().isoformat()


def today_utc() -> str:
    return utcnow().date().isoformat()


__all__ = [
    "date",
    "utcnow",
    "utcnow_iso",
    "iso",
    "iso_after",
    "parse_iso",
    "is_past",
    "utc_today",
    "today_utc",
]
