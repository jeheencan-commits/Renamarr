"""Provider orchestration for book and audiobook candidate discovery."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from collections.abc import Callable

from renamerr.book_metadata import BookCandidate
from renamerr.http import ProviderError
from renamerr.providers.audnexus import AudnexusProvider
from renamerr.providers.hardcover import HardcoverProvider
from renamerr.providers.libex import LibexProvider
from renamerr.providers.openlibrary import OpenLibraryProvider


@dataclass(frozen=True, slots=True)
class BookSearchResult:
    candidates: tuple[BookCandidate, ...]
    provider_warnings: tuple[str, ...] = ()


def _key(value: str | None) -> str:
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKD", value).casefold()
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", normalized).split())


def _candidate_key(candidate: BookCandidate) -> tuple[str, ...]:
    if candidate.asin:
        return ("asin", candidate.asin.upper())
    if candidate.isbn:
        return ("isbn", re.sub(r"[^0-9Xx]", "", candidate.isbn).upper())
    return ("title-author", _key(candidate.title), _key(" ".join(candidate.authors)))


class BookMetadataService:
    """Search configured book providers and return reviewable candidates, never a match."""

    def __init__(
        self,
        *,
        hardcover_token: str | None = None,
        region: str = "ca",
        openlibrary_factory: Callable[[], object] = OpenLibraryProvider,
        audnexus_factory: Callable[[], object] = AudnexusProvider,
        libex_factory: Callable[[], object] = LibexProvider,
        hardcover_factory: Callable[[str], object] = HardcoverProvider,
    ) -> None:
        self.hardcover_token = hardcover_token
        self.region = region
        self.openlibrary_factory = openlibrary_factory
        self.audnexus_factory = audnexus_factory
        self.libex_factory = libex_factory
        self.hardcover_factory = hardcover_factory

    def search(
        self,
        *,
        title: str | None = None,
        author: str | None = None,
        isbn: str | None = None,
        asin: str | None = None,
    ) -> BookSearchResult:
        if not any(value and value.strip() for value in (title, author, isbn, asin)):
            raise ValueError("Enter a book title, author, ISBN, or Audible ASIN.")
        candidates: list[BookCandidate] = []
        warnings: list[str] = []

        if asin:
            provider = self.audnexus_factory()
            try:
                candidates.append(provider.search_by_asin(asin, region=self.region))
            except Exception as exc:
                warnings.append(f"Audnexus: {exc}")
            finally:
                close = getattr(provider, "close", None)
                if close:
                    close()
            provider = self.libex_factory()
            try:
                candidates.append(provider.get_book(asin))
            except Exception as exc:
                warnings.append(f"Libex: {exc}")
            finally:
                close = getattr(provider, "close", None)
                if close:
                    close()
        else:
            if self.hardcover_token:
                provider = self.hardcover_factory(self.hardcover_token)
                try:
                    query = " ".join(part for part in (title, author, isbn) if part)
                    candidates.extend(provider.search_book(query))
                except Exception as exc:
                    warnings.append(f"Hardcover: {exc}")
                finally:
                    close = getattr(provider, "close", None)
                    if close:
                        close()
            provider = self.openlibrary_factory()
            try:
                candidates.extend(provider.search_book(title=title, author=author, isbn=isbn))
            except Exception as exc:
                warnings.append(f"Open Library: {exc}")
            finally:
                close = getattr(provider, "close", None)
                if close:
                    close()
            provider = self.libex_factory()
            try:
                candidates.extend(provider.search_book(title=title, author=author))
            except Exception as exc:
                warnings.append(f"Libex: {exc}")
            finally:
                close = getattr(provider, "close", None)
                if close:
                    close()

        unique: dict[tuple[str, ...], BookCandidate] = {}
        for candidate in candidates:
            key = _candidate_key(candidate)
            existing = unique.get(key)
            if existing is None or (
                len(candidate.authors) + bool(candidate.series) + bool(candidate.number)
                > len(existing.authors) + bool(existing.series) + bool(existing.number)
            ):
                unique[key] = candidate
        return BookSearchResult(tuple(unique.values()), tuple(warnings))
