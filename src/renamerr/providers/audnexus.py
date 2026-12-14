"""Audnexus audiobook metadata adapter."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from renamerr.book_metadata import BookCandidate
from renamerr.cache import SQLiteCache
from renamerr.transport import HttpClient, NotFound, ProviderError, RateLimiter

BOOK_TTL = 30 * 24 * 60 * 60


def _value(payload: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if payload.get(key) is not None:
            return payload[key]
    return None


def _authors(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(";") if part.strip())
    if isinstance(value, list):
        return tuple(
            str(item.get("name") if isinstance(item, dict) else item).strip()
            for item in value if item
        )
    return ()


class AudnexusProvider:
    """ASIN-first adapter for the community Audnexus metadata service."""

    def __init__(
        self, *, base_url: str = "https://api.audnex.us",
        client: httpx.Client | None = None, cache: SQLiteCache | None = None,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        if cache is None and client is None:
            cache = SQLiteCache()
        self.base_url = base_url.rstrip("/")
        self._http = HttpClient(
            "Audnexus", client=client, cache=cache,
            rate_limiter=rate_limiter or RateLimiter(1.0),
        )

    def close(self) -> None:
        self._http.close()

    def search_by_asin(self, asin: str, *, region: str = "us") -> BookCandidate:
        value = asin.strip().upper()
        if len(value) != 10 or not value.startswith("B"):
            raise ValueError("Enter a valid Audible ASIN.")
        payload = self._http.get_json(
            f"{self.base_url}/books/{quote(value)}",
            params={"region": region.lower()},
            cache_ttl=BOOK_TTL,
        )
        if not isinstance(payload, dict):
            raise ProviderError("Audnexus returned an unexpected audiobook response.")
        title = _value(payload, "title", "bookTitle")
        if not isinstance(title, str) or not title.strip():
            raise NotFound("Audnexus does not list that Audible ASIN.")
        series = _value(payload, "series", "seriesName")
        if isinstance(series, dict):
            series_name = _value(series, "name", "title")
            series_number = _value(series, "position", "sequence")
        else:
            series_name, series_number = series, _value(payload, "seriesPart", "seriesPosition")
        author_values = _authors(_value(payload, "authors", "author"))
        return BookCandidate(
            provider="Audnexus", provider_id=value, title=title.strip(),
            authors=author_values,
            series=str(series_name).strip() if series_name else None,
            number=str(series_number) if series_number is not None else None,
            asin=value,
            subtitle=_value(payload, "subtitle"),
        )
