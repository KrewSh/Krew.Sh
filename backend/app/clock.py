"""The bakery clock: one place for "now" and for the bakery's local time.

Timestamps are stored and compared as timezone-aware UTC instants. Pickup times are
*spoken and shown* in the bakery's configured timezone (settings.bakery_timezone), so
"3 PM today" means 15:00 on the bakery's wall clock, never 15:00 UTC.

`now()` is the only source of the current time for slot and confirmation checks. Tests
freeze it with `frozen(...)` instead of depending on the real time."""

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo
from app.config import settings

_frozen: datetime | None = None


def now() -> datetime:
    """Current time as an aware UTC datetime (frozen in tests)."""
    return _frozen if _frozen is not None else datetime.now(timezone.utc)


@contextmanager
def frozen(at: datetime):
    """Freeze `now()` at an aware datetime (any timezone) for the duration of the block."""
    global _frozen
    if at.tzinfo is None:
        raise ValueError("frozen() needs a timezone-aware datetime")
    previous, _frozen = _frozen, at.astimezone(timezone.utc)
    try:
        yield
    finally:
        _frozen = previous


@lru_cache
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def bakery_tz() -> ZoneInfo:
    return _zone(settings().bakery_timezone)


def local(dt: datetime) -> datetime:
    """An instant on the bakery's wall clock."""
    return dt.astimezone(bakery_tz())


def as_instant(dt: datetime) -> datetime:
    """Aware UTC instant. A naive datetime is read as bakery local time."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=bakery_tz())
    return dt.astimezone(timezone.utc)


def label(dt: datetime) -> str:
    """Human label on the bakery clock, e.g. 'Thu 17 Dec, 3:00 PM'."""
    t = local(dt)
    return f"{t:%a} {t.day} {t:%b}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def is_past(starts_at: datetime, at: datetime | None = None) -> bool:
    """A pickup slot can be booked only while its start is strictly in the future."""
    return as_instant(starts_at) <= (at or now())
