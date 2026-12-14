"""Hardcover GraphQL book metadata adapter."""
from __future__ import annotations

import os
from typing import Any

import httpx

from renamerr.book_metadata import BookCandidate
from renamerr.cache import SQLiteCache
from renamerr.providers.usage import DailyUsageCounter
from renamerr.transport import AuthError, HttpClient, ProviderError, RateLimited, RateLimiter

SEARCH_TTL = 24 * 60 * 60
BOOK_TTL = 30 * 24 * 60 * 60
DAILY_REQUEST_LIMIT = 5_000
ENDPOINT = "https://api.hardcover.app/v1/graphql"

_SEARCH_QUERY = """
query Search($query: String!, $query_type: String!, $per_page: Int!) {
  search(query: $query, query_type: $query_type, per_page: $per_page) {
    results
    ids
    query
    query_type
    page
    per_page
  }
}
"""

_SERIES_QUERY = """
query BookSeries($ids: [Int!]!) {
  books(where: {id: {_in: $ids}}) {
    id
    book_series {
      position
      series {
        id
        name
      }
    }
  }
}
"""


def _authors(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(
            item.strip() for item in value
            if isinstance(item, str) and item.strip()
        )
    if isinstance(value, str) and value.strip():
        return (value.strip(),)
    return ()


def _year(value: Any) -> int | None:
    if isinstance(value, int) and 0 < value < 3000:
        return value
    if isinstance(value, str) and len(value) >= 4 and value[:4].isdigit():
        return int(value[:4])
    return None


def _series_fields(value: Any) -> tuple[str | None, str | None]:
    if not isinstance(value, list):
        return None, None
    for relation in value:
        if not isinstance(relation, dict):
            continue
        series = relation.get("series")
        name = series.get("name") if isinstance(series, dict) else None
        position = relation.get("position")
        if isinstance(name, str) and name.strip():
            return name.strip(), str(position) if position is not None else None
    return None, None


class HardcoverProvider:
    """Search Hardcover's book catalog using the user's private API token."""

    def __init__(
        self,
        token: str,
        *,
        client: httpx.Client | None = None,
        cache: SQLiteCache | None = None,
        rate_limiter: RateLimiter | None = None,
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
            "Hardcover",
            client=client,
            cache=cache,
            contact_email=contact_email,
            rate_limiter=rate_limiter or RateLimiter(1.0),
            before_request=self.usage.consume,
        )
        # Hardcover's current API expects the personal token as-is in authorization.
        self._headers = {"Authorization": token.strip()}

    @property
    def remaining_requests_today(self) -> int:
        return self.usage.remaining_today()

    def close(self) -> None:
        self._http.close()

    def _graphql(
        self,
        query: str,
        variables: dict[str, object],
        *,
        cache_ttl: int,
        refresh: bool = False,
    ) -> dict[str, Any]:
        payload = self._http.request_json(
            "POST",
            ENDPOINT,
            headers=self._headers,
            json_body={"query": query, "variables": variables},
            cache_ttl=cache_ttl,
            refresh=refresh,
        )
        if not isinstance(payload, dict):
            raise ProviderError("Hardcover returned an unexpected response.")
        errors = payload.get("errors")
        if errors:
            first = errors[0] if isinstance(errors, list) and errors else {}
            message = (
                str(first.get("message", "GraphQL query failed"))
                if isinstance(first, dict)
                else "GraphQL query failed"
            )
            extensions = first.get("extensions", {}) if isinstance(first, dict) else {}
            code = str(extensions.get("code", "")).upper() if isinstance(extensions, dict) else ""
            if code in {"UNAUTHENTICATED", "INVALID_TOKEN", "UNAUTHORIZED"}:
                raise AuthError("Hardcover rejected the API token. Update it in Settings.")
            if code == "RATE_LIMITED":
                raise RateLimited("Hardcover rate limit reached. Try again later.")
            raise ProviderError(f"Hardcover search failed: {message}")
        return payload

    def search_book(
        self,
        query: str,
        *,
        per_page: int = 20,
        refresh: bool = False,
    ) -> list[BookCandidate]:
        """Search Hardcover and enrich results with series names and positions."""
        if not query.strip():
            raise ValueError("Enter a book title, author, or ISBN to search.")
        if not 1 <= per_page <= 20:
            raise ValueError("Hardcover search page size must be between 1 and 20.")

        payload = self._graphql(
            _SEARCH_QUERY,
            {"query": query.strip(), "query_type": "book", "per_page": per_page},
            cache_ttl=SEARCH_TTL,
            refresh=refresh,
        )
        data = payload.get("data")
        search = data.get("search") if isinstance(data, dict) else None
        results = search.get("results") if isinstance(search, dict) else None
        if not isinstance(results, list):
            raise ProviderError("Hardcover returned an unexpected search result list.")

        raw_books = [item for item in results if isinstance(item, dict)]
        ids = [
            int(item["id"]) for item in raw_books
            if isinstance(item.get("id"), int)
        ]
        series_by_id: dict[int, Any] = {}
        if ids:
            detail_payload = self._graphql(
                _SERIES_QUERY,
                {"ids": ids},
                cache_ttl=BOOK_TTL,
                refresh=refresh,
            )
            detail_data = detail_payload.get("data")
            detail_books = detail_data.get("books") if isinstance(detail_data, dict) else None
            if isinstance(detail_books, list):
                series_by_id = {
                    int(item["id"]): item.get("book_series", [])
                    for item in detail_books
                    if isinstance(item, dict) and isinstance(item.get("id"), int)
                }

        candidates: list[BookCandidate] = []
        for item in raw_books:
            title = item.get("title")
            book_id = item.get("id")
            if not isinstance(title, str) or not title.strip() or not isinstance(book_id, int):
                continue
            isbns = item.get("isbns")
            isbn = (
                next((value for value in isbns if isinstance(value, str)), None)
                if isinstance(isbns, list)
                else None
            )
            series, number = _series_fields(series_by_id.get(book_id))
            candidates.append(BookCandidate(
                provider="Hardcover",
                provider_id=str(book_id),
                title=title.strip(),
                authors=_authors(item.get("author_names")),
                series=series,
                number=number,
                year=_year(item.get("release_year")),
                isbn=isbn,
                subtitle=item.get("subtitle") if isinstance(item.get("subtitle"), str) else None,
            ))
        return candidates
