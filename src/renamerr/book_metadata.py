"""Provider-neutral book records and candidate values."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BookCandidate:
    provider: str
    provider_id: str
    title: str
    authors: tuple[str, ...] = ()
    series: str | None = None
    number: str | None = None
    year: int | None = None
    isbn: str | None = None
    asin: str | None = None
    subtitle: str | None = None
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class BookInfo:
    provider: str
    provider_id: str
    title: str
    authors: tuple[str, ...] = ()
    series: str | None = None
    number: str | None = None
    year: int | None = None
    isbn: str | None = None
    asin: str | None = None
    subtitle: str | None = None
