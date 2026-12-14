"""Open Library search and record adapter (fallback provider)."""
from __future__ import annotations

import os
from typing import Any

import httpx

from renamerr.book_metadata import BookCandidate, BookInfo
from renamerr.cache import SQLiteCache
from renamerr.transport import HttpClient, NotFound, ProviderError, RateLimiter

SEARCH_TTL = 7 * 24 * 60 * 60
BOOK_TTL = 30 * 24 * 60 * 60
_FIELDS = ",".join((
    "key", "title", "subtitle", "author_name", "first_publish_year",
    "isbn", "edition_key", "edition_count",
))


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _year(value: Any) -> int | None:
    return value if isinstance(value, int) and 0 < value < 3000 else None


class OpenLibraryProvider:
    """Small cached adapter using documented Search, Work and Edition endpoints."""

    BASE_URL = "https://openlibrary.org"

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        cache: SQLiteCache | None = None,
        contact_email: str | None = None,
        rate_limiter: RateLimiter | None = None,
        sleep=None,
    ) -> None:
        if cache is None and client is None:
            cache = SQLiteCache()
        contact_email = contact_email or os.environ.get("RENAMERR_CONTACT_EMAIL")
        options: dict[str, object] = {
            "client": client,
            "cache": cache,
            "contact_email": contact_email,
            "rate_limiter": rate_limiter or RateLimiter(0.5),
        }
        if sleep is not None:
            options["sleep"] = sleep
        self._http = HttpClient("Open Library", **options)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> OpenLibraryProvider:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def search_book(
        self,
        title: str | None = None,
        author: str | None = None,
        isbn: str | None = None,
        asin: str | None = None,
        *,
        refresh: bool = False,
    ) -> list[BookCandidate]:
        """Search by exact ISBN first, otherwise by title and/or author."""
        if isbn:
            params: dict[str, object] = {"q": f"isbn:{isbn}", "fields": _FIELDS, "limit": 20}
        else:
            terms = []
            if title and title.strip():
                terms.append(f'title:"{title.strip()}"')
            if author and author.strip():
                terms.append(f'author:"{author.strip()}"')
            if not terms:
                raise ValueError("Enter a book title, author, or ISBN to search.")
            params = {"q": " AND ".join(terms), "fields": _FIELDS, "limit": 20}
        payload = self._http.get_json(
            f"{self.BASE_URL}/search.json", params=params,
            cache_ttl=SEARCH_TTL, refresh=refresh,
        )
        docs = payload.get("docs") if isinstance(payload, dict) else None
        if not isinstance(docs, list):
            raise ProviderError("Open Library returned an unexpected search response.")
        results: list[BookCandidate] = []
        for item in docs:
            if not isinstance(item, dict):
                continue
            key = _text(item.get("key"))
            book_title = _text(item.get("title"))
            if not key or not book_title:
                continue
            raw_authors = item.get("author_name")
            authors = tuple(
                value.strip() for value in raw_authors
                if isinstance(value, str) and value.strip()
            ) if isinstance(raw_authors, list) else ()
            raw_isbns = item.get("isbn")
            found_isbn = next(
                (value for value in raw_isbns if isinstance(value, str)), None
            ) if isinstance(raw_isbns, list) else None
            results.append(BookCandidate(
                provider="Open Library",
                provider_id=key.lstrip("/"),
                title=book_title,
                authors=authors,
                year=_year(item.get("first_publish_year")),
                isbn=found_isbn,
                subtitle=_text(item.get("subtitle")),
            ))
        return results

    def book(self, provider_id: str, *, refresh: bool = False) -> BookInfo:
        """Fetch a Work or Edition JSON record by its Open Library key."""
        key = provider_id.strip().strip("/")
        if not key.startswith(("works/OL", "books/OL")):
            raise ValueError("An Open Library Work or Edition ID is required.")
        payload = self._http.get_json(
            f"{self.BASE_URL}/{key}.json",
            cache_ttl=BOOK_TTL,
            refresh=refresh,
        )
        if not isinstance(payload, dict) or not _text(payload.get("title")):
            raise NotFound("Open Library does not list that book record.")
        authors: list[str] = []
        for item in payload.get("authors", []):
            if not isinstance(item, dict):
                continue
            author = item.get("author")
            if isinstance(author, dict) and _text(author.get("key")):
                try:
                    author_data = self._http.get_json(
                        f"{self.BASE_URL}{author['key']}.json",
                        cache_ttl=BOOK_TTL,
                        refresh=refresh,
                    )
                except Exception:
                    continue
                name = _text(author_data.get("name")) if isinstance(author_data, dict) else None
                if name:
                    authors.append(name)
        raw_isbns = payload.get("isbn_13") or payload.get("isbn_10") or []
        isbn = next(
            (value for value in raw_isbns if isinstance(value, str)), None
        ) if isinstance(raw_isbns, list) else None
        raw_year = payload.get("first_publish_year") or payload.get("first_publish_date")
        parsed_year = _year(raw_year)
        if parsed_year is None and isinstance(raw_year, str):
            import re

            year_match = re.search(r"\b(19\d{2}|20\d{2})\b", raw_year)
            parsed_year = int(year_match.group(1)) if year_match else None
        return BookInfo(
            provider="Open Library",
            provider_id=key,
            title=payload["title"].strip(),
            authors=tuple(authors),
            year=parsed_year,
            isbn=isbn,
            subtitle=_text(payload.get("subtitle")),
        )
