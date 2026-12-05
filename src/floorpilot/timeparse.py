"""Turn phrases like "yesterday" or "last shift" into a [start, end) window.

Everything is relative to `now`, which the Analyst takes from the
`current_time` tool (the warehouse clock), never from the model.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

SHIFT_START_HOUR = 6
SHIFT_HOURS = 8


def _midnight(d: datetime) -> datetime:
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def last_shift(now: datetime) -> tuple[datetime, datetime]:
    start = _midnight(now).replace(hour=SHIFT_START_HOUR)
    if start > now:
        start -= timedelta(days=1)
    return start, start + timedelta(hours=SHIFT_HOURS)


def parse_window(text: str, now: datetime, default: str = "last shift") -> tuple[datetime, datetime, str]:
    """Return (start, end, label). Falls back to `default` when no phrase matches."""
    q = text.lower()
    now = now.astimezone(timezone.utc)
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", q):
        day = datetime.fromisoformat(m.group(1)).replace(tzinfo=timezone.utc)
        return day, day + timedelta(days=1), m.group(1)
    if m := re.search(r"\b(?:last|past)\s+(\d+)\s+(hour|day)s?\b", q):
        n, unit = int(m.group(1)), m.group(2)
        delta = timedelta(hours=n) if unit == "hour" else timedelta(days=n)
        return now - delta, now, f"last {n} {unit}s"
    if "yesterday" in q:
        today = _midnight(now)
        return today - timedelta(days=1), today, "yesterday"
    if "today" in q:
        return _midnight(now), now, "today"
    if "this week" in q:
        monday = _midnight(now) - timedelta(days=now.weekday())
        return monday, now, "this week"
    if re.search(r"\b(?:last|latest|previous|this)\s+shift\b", q) or default == "last shift":
        start, end = last_shift(now)
        return start, min(end, now + timedelta(seconds=1)), "last shift"
    return parse_window(default, now, default="last shift")
