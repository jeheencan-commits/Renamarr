"""TVmaze: TV shows and episode names. Free, no key needed.

Data from https://www.tvmaze.com (CC BY-SA 4.0). Renamarr credits TVmaze on its About page.
"""

from __future__ import annotations

import re

from renamarr.providers.base import Candidate, Http, year_of

API = "https://api.tvmaze.com"


def _plain(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "").strip()


class TVmaze:
    name = "TVmaze"
    kinds = ("tv",)

    def __init__(self) -> None:
        self.http = Http("TVmaze")

    def check(self) -> None:
        self.http.get(API + "/shows/1")

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        return []

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        found = self.http.get(API + "/search/shows", {"q": title}) or []
        cands = []
        for hit in found[:10]:
            show = hit.get("show") or {}
            image = (show.get("image") or {}).get("medium") or ""
            cands.append(Candidate("tv", str(show.get("id")), show.get("name") or "",
                                   year_of(show.get("premiered")), _plain(show.get("summary")),
                                   image, show.get("name") or "", "tvmaze"))
        if year:
            cands.sort(key=lambda c: 0 if c.year == year else 1)
        return cands

    def season_episodes(self, show_id: str, season: int) -> dict[int, str]:
        episodes = self.http.get(f"{API}/shows/{show_id}/episodes") or []
        return {int(e["number"]): (e.get("name") or "").strip() for e in episodes
                if e.get("season") == season and e.get("number") is not None}
