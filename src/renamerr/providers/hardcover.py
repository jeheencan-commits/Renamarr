"""Hardcover GraphQL book metadata adapter."""
from __future__ import annotations

import json
import os
from typing import Any

import httpx

from renamerr.book_metadata import BookCandidate
from renamerr.cache import SQLiteCache
from renamerr.http import AuthError, HttpClient, ProviderError, RateLimiter
from renamerr.providers.usage import DailyUsageCounter

SEARCH_TTL = 24 * 60 * 60
DAILY_REQUEST_LIMIT = 5_000
ENDPOINT = "https://api.hardcover.app/v1/graphql"
_SEARCH_QUERY = """
query SearchBooks($query: String!, $query_type: String!, $per_page: Int!, $page: Int!) {
  search(query: $query, query_type: $query_type, per_page: $per_page, page: $page) {
    results
  }
}
"""


def _authors(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, list):
        return tuple(
            str(item.get("name") if isinstance(item, dict) else item).strip()
            for item in value if item
        )
    return ()


def _year(value: Any) -> int | None:
    if isinstance(value, int) and 0 < value < 3000:
        return value
    if isinstance(value, str) and len(value) >= 4 and value[:4].isdigit():
        return int(value[:4])
    return None


class HardcoverProvider:
    """Search Hardcover's public book catalog using the user's private API token."""

    def __init__(
        self, token: str, *, client: httpx.Client | None = None,
        cache: SQLiteCache | None = None, rate_limiter: RateLimiter | None = None,
        usage_counter: DailyUsageCounter | None = None,
    ) -> None:
        if not token or not token.strip():
            raise ValueError("A Hardcover API token is required.")
        if cache is None and client is None:
            cache = SQLiteCache()
        contact_email = os.environ.get("RENAMERR_CONTACT_EMAIL")
        self.usage = usage_counter or DailyUsageCounter(
            "Hardcover",
            daily_limit=DAILY_REQUEST_LIMIT,
            database=cache.database if cache is not None else None,
        )
        self._http = HttpClient(
            "Hardcover", client=client, cache=cache,
            contact_email=contact_email,
            rate_limiter=rate_limiter or RateLimiter(1.0),
            before_request=self.usage.consume,
        )
        self._headers = {"Authorization": f"Bearer {token.strip()}"}

    @property
    def remaining_requests_today(self) -> int:
        return self.usage.remaining_today()

    def close(self) -> None:
        self._http.close()

    def search_book(
        self, query: str, *, per_page: int = 20, page: int = 1,
        refresh: bool = False,
    ) -> list[BookCandidate]:
        if not query.strip():
            raise ValueError("Enter a book title, author, or ISBN to search.")
        if not 1 <= per_page <= 25 or page < 1:
            raise ValueError("Hardcover search page size must be 1–25 and page must be positive.")
        variables = {
            "query": query.strip(), "query_type": "Book",
            "per_page": per_page, "page": page,
        }
        # Hardcover's documented GraphQL API accepts query strings through GET.
        payload = self._http.get_json(
            ENDPOINT,
            params={"query": _SEARCH_QUERY, "variables": json.dumps(variables)},
            headers=self._headers,
            cache_ttl=SEARCH_TTL,
            refresh=refresh,
        )
        if not isinstance(payload, dict):
            raise ProviderError("Hardcover returned an unexpected response.")
        errors = payload.get("errors")
        if errors:
            message = "GraphQL query failed"
            if isinstance(errors, list) and errors:
                message = str(errors[0].get("message", message))
            if "token" in message.casefold() or "auth" in message.casefold():
                raise AuthError("Hardcover rejected the API token. Update it in Settings.")
            raise ProviderError(f"Hardcover search failed: {message}")
        data = payload.get("data")
        search = data.get("search") if isinstance(data, dict) else None
        results = search.get("results") if isinstance(search, dict) else None
        if not isinstance(results, list):
            raise ProviderError("Hardcover returned an unexpected search result list.")
        candidates: list[BookCandidate] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            book_id = item.get("id")
            if not isinstance(title, str) or not title.strip() or book_id is None:
                continue
            isbns = item.get("isbns")
            isbn = (
                next((value for value in isbns if isinstance(value, str)), None)
                if isinstance(isbns, list)
                else None
            )
            series = item.get("featured_series")
            series_name = series.get("name") if isinstance(series, dict) else None
            position = item.get("featured_series_position")
            candidates.append(BookCandidate(
                provider="Hardcover", provider_id=str(book_id), title=title.strip(),
                authors=_authors(item.get("author_names")),
                series=series_name if isinstance(series_name, str) else None,
                number=str(position) if position is not None else None,
                year=_year(item.get("release_year")),
                isbn=isbn,
                subtitle=item.get("subtitle") if isinstance(item.get("subtitle"), str) else None,
            ))
        return candidates
