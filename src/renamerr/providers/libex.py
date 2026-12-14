"""Libex public audiobook metadata adapter."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from renamerr.book_metadata import BookCandidate
from renamerr.cache import SQLiteCache
from renamerr.transport import HttpClient, NotFound, ProviderError, RateLimiter

BOOK_TTL = 24 * 60 * 60
SEARCH_TTL = 6 * 60 * 60


def _authors(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(";") if part.strip())
    if isinstance(value, list):
        return tuple(
            str(item.get("name") if isinstance(item, dict) else item).strip()
            for item in value if item
        )
    return ()


def _candidate(item: dict[str, Any], region: str) -> BookCandidate | None:
    asin = item.get("asin") or item.get("ASIN")
    title = item.get("title") or item.get("bookTitle")
    if not isinstance(asin, str) or not isinstance(title, str) or not title.strip():
        return None
    series = item.get("series")
    if isinstance(series, list):
        series = series[0] if series else None
    if isinstance(series, dict):
        series_name = series.get("name")
        number = series.get("position") or series.get("sequence")
    else:
        series_name = series
        number = item.get("seriesPart") or item.get("seriesPosition")
    authors = _authors(item.get("authors") or item.get("author"))
    year = item.get("publicationDate") or item.get("releaseDate")
    if isinstance(year, str) and len(year) >= 4 and year[:4].isdigit():
        year = int(year[:4])
    else:
        year = None
    return BookCandidate(
        provider="Libex", provider_id=asin, title=title.strip(),
        authors=authors, series=series_name if isinstance(series_name, str) else None,
        number=str(number) if number is not None else None, year=year,
        asin=asin, subtitle=item.get("subtitle"),
    )


class LibexProvider:
    """Search and ASIN lookup against the Libex API (public instance by default)."""

    def __init__(
        self, *, base_url: str = "https://libexdb.com",
        region: str = "ca", client: httpx.Client | None = None,
        cache: SQLiteCache | None = None, rate_limiter: RateLimiter | None = None,
    ) -> None:
        if region not in {"us", "uk", "ca", "au", "de", "fr", "it", "es", "jp", "in", "br"}:
            raise ValueError("Unsupported Libex region.")
        if cache is None and client is None:
            cache = SQLiteCache()
        self.base_url = base_url.rstrip("/")
        self.region = region
        self._http = HttpClient(
            "Libex", client=client, cache=cache,
            rate_limiter=rate_limiter or RateLimiter(1.0),
        )

    def close(self) -> None:
        self._http.close()

    def search_book(
        self, *, title: str | None = None, author: str | None = None,
        asin: str | None = None, refresh: bool = False,
    ) -> list[BookCandidate]:
        if asin:
            return [self.get_book(asin, refresh=refresh)]
        if not title and not author:
            raise ValueError("Enter a book title, author, or ASIN to search.")
        params: dict[str, object] = {"region": self.region, "limit": 20}
        if title:
            params["title"] = title
        if author:
            params["author"] = author
        payload = self._http.get_json(
            f"{self.base_url}/db/search/books", params=params,
            cache_ttl=SEARCH_TTL, refresh=refresh,
        )
        items = (
            payload.get("books", payload.get("results", []))
            if isinstance(payload, dict)
            else payload
        )
        if not isinstance(items, list):
            raise ProviderError("Libex returned an unexpected search response.")
        results = []
        for item in items:
            if isinstance(item, dict):
                candidate = _candidate(item, self.region)
                if candidate:
                    results.append(candidate)
        return results

    def get_book(self, asin: str, *, refresh: bool = False) -> BookCandidate:
        value = asin.strip().upper()
        if len(value) != 10 or not value.startswith("B"):
            raise ValueError("Enter a valid Audible ASIN.")
        payload = self._http.get_json(
            f"{self.base_url}/book/{quote(value)}",
            params={"region": self.region}, cache_ttl=BOOK_TTL, refresh=refresh,
        )
        if not isinstance(payload, dict):
            raise ProviderError("Libex returned an unexpected audiobook response.")
        candidate = _candidate(payload, self.region)
        if candidate is None:
            raise NotFound("Libex does not list that Audible ASIN.")
        return candidate
