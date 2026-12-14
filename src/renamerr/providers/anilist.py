"""Optional AniList anime search adapter."""
from __future__ import annotations

from typing import Any

import httpx

from renamerr.cache import SQLiteCache
from renamerr.metadata import MediaCandidate, rank_candidates
from renamerr.transport import HttpClient, ProviderError, RateLimiter

SEARCH_TTL = 7 * 24 * 60 * 60
_SEARCH_QUERY = """
query ($search: String!, $year: Int) {
  Page(page: 1, perPage: 20) {
    media(search: $search, type: ANIME, seasonYear: $year, sort: SEARCH_MATCH) {
      id
      title { english romaji native }
      startDate { year }
      description(asHtml: false)
      coverImage { medium }
    }
  }
}
"""


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _year(value: Any) -> int | None:
    return value if isinstance(value, int) and 0 < value < 3000 else None


class AniListProvider:
    """Search AniList's public GraphQL API; TMDb remains the episode authority."""

    BASE_URL = "https://graphql.anilist.co"

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        cache: SQLiteCache | None = None,
        rate_limiter: RateLimiter | None = None,
        sleep=None,
    ) -> None:
        if cache is None and client is None:
            cache = SQLiteCache()
        options: dict[str, object] = {
            "client": client,
            "cache": cache,
            "rate_limiter": rate_limiter or RateLimiter(2.0),
        }
        if sleep is not None:
            options["sleep"] = sleep
        self._http = HttpClient("AniList", **options)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> AniListProvider:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def search_anime(
        self, title: str, year: int | None = None, *, refresh: bool = False
    ) -> list[MediaCandidate]:
        """Return ranked anime candidates without automatically selecting one."""
        if not title.strip():
            raise ValueError("Enter an anime title to search.")
        variables: dict[str, object] = {"search": title.strip()}
        if year is not None:
            variables["year"] = year
        payload = self._http.request_json(
            "POST",
            self.BASE_URL,
            json_body={"query": _SEARCH_QUERY, "variables": variables},
            cache_ttl=SEARCH_TTL,
            refresh=refresh,
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        page = data.get("Page") if isinstance(data, dict) else None
        media = page.get("media") if isinstance(page, dict) else None
        if not isinstance(media, list):
            errors = payload.get("errors") if isinstance(payload, dict) else None
            detail = " AniList returned GraphQL errors." if errors else ""
            raise ProviderError(f"AniList returned an unexpected search response.{detail}")

        candidates: list[MediaCandidate] = []
        for item in media:
            if not isinstance(item, dict) or not isinstance(item.get("id"), int):
                continue
            titles = item.get("title")
            titles = titles if isinstance(titles, dict) else {}
            candidate_title = (
                _text(titles.get("english"))
                or _text(titles.get("romaji"))
                or _text(titles.get("native"))
            )
            if not candidate_title:
                continue
            start_date = item.get("startDate")
            start_date = start_date if isinstance(start_date, dict) else {}
            cover = item.get("coverImage")
            cover = cover if isinstance(cover, dict) else {}
            candidates.append(
                MediaCandidate(
                    provider="AniList",
                    provider_id=item["id"],
                    media_type="anime",
                    title=candidate_title,
                    year=_year(start_date.get("year")),
                    original_title=_text(titles.get("romaji")),
                    overview=_text(item.get("description")) or "",
                    poster_path=_text(cover.get("medium")),
                )
            )
        return rank_candidates(title, year, candidates)
