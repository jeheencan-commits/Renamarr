"""AniList: anime show and film names (English, Romaji and Japanese). Free, no key needed.

Uses the public AniList GraphQL API (https://anilist.co), which is free for non-commercial use.
AniList has no episode names, so episodes keep their numbers and the episode-name part is left out.
Renamarr credits AniList on its About page.
"""

from __future__ import annotations

import re

from renamarr.providers.base import Candidate, Http

API = "https://graphql.anilist.co"

QUERY = """
query ($search: String, $format: [MediaFormat]) {
  Page(perPage: 10) {
    media(search: $search, type: ANIME, format_in: $format, sort: SEARCH_MATCH) {
      id
      title { english romaji native }
      startDate { year }
      description(asHtml: false)
      coverImage { medium }
    }
  }
}
"""

TV_FORMATS = ["TV", "TV_SHORT", "ONA", "OVA", "SPECIAL"]
MOVIE_FORMATS = ["MOVIE"]


def _plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


class AniList:
    name = "AniList"
    kinds = ("movie", "tv")

    def __init__(self) -> None:
        self.http = Http("AniList")

    def _search(self, kind: str, title: str, year: int | None) -> list[Candidate]:
        formats = MOVIE_FORMATS if kind == "movie" else TV_FORMATS
        answer = self.http.post(API, {"query": QUERY, "variables": {"search": title, "format": formats}}) or {}
        media = (((answer.get("data") or {}).get("Page") or {}).get("media")) or []
        cands = []
        for m in media:
            names = m.get("title") or {}
            shown = names.get("english") or names.get("romaji") or names.get("native") or ""
            original = names.get("romaji") or names.get("native") or shown
            cands.append(Candidate(kind, str(m.get("id")), shown, (m.get("startDate") or {}).get("year"),
                                   _plain(m.get("description") or "")[:400],
                                   (m.get("coverImage") or {}).get("medium") or "", original, "anilist"))
        if year:
            cands.sort(key=lambda c: 0 if c.year == year else 1)
        return cands

    def check(self) -> None:
        self._search("tv", "Cowboy Bebop", None)

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search("movie", title, year)

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search("tv", title, year)

    def season_episodes(self, show_id: str, season: int) -> dict[int, str]:
        return {}  # AniList doesn't list episode names
