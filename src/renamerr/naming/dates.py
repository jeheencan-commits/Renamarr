"""ISO date parsing, storage and user-facing display helpers."""

from __future__ import annotations

from datetime import date, datetime

DATE_FORMAT = "%Y-%m-%d"


def parse_date(value: str | date | datetime) -> date:
    """Parse an ISO yyyy-mm-dd date or date-like object."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def store_date(value: str | date | datetime) -> str:
    """Return the canonical yyyy-mm-dd storage representation."""
    return parse_date(value).isoformat()


def display_date(value: str | date | datetime) -> str:
    """Return the required yyyy-mm-dd display representation."""
    return parse_date(value).strftime(DATE_FORMAT)
