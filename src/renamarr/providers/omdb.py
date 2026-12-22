"""OMDb: movies and TV (IMDb-style data). Free key by email, more with a Patreon plan.

Get a key at https://www.omdbapi.com/apikey.aspx . Data is CC BY-NC 4.0.
"""

from __future__ import annotations

from renamarr.providers.base import Candidate, Http, ProviderError, year_of

API = "https://www.omdbapi.com/"


class OMDb:
    name = "OMDb"
    kinds = ("movie", "tv")

    def __init__(self, key: str) -> None:
        if not key:
            raise ProviderError("No OMDb key yet. Add one on the Settings page.")
        self.key = key.strip()
        self.http = Http("OMDb")

    def _get(self, **params):
        data = self.http.get(API, {"apikey": self.key, **params}) or {}
        if data.get("Response") == "False" and "key" in str(data.get("Error", "")).lower():
            raise ProviderError("OMDb refused the key. Check it on the Settings page.")
        return data

    def check(self) -> None:
        self._get(i="tt0133093")

    def _search(self, title: str, year: int | None, kind: str) -> list[Candidate]:
        omdb_type = "movie" if kind == "movie" else "series"
        results = self._get(s=title, y=year, type=omdb_type).get("Search") or []
        if not results and year:
            results = self._get(s=title, type=omdb_type).get("Search") or []
        return [Candidate(kind, r.get("imdbID", ""), r.get("Title", ""), year_of(r.get("Year")), "",
                          r.get("Poster") if str(r.get("Poster", "")).startswith("http") else "",
                          r.get("Title", ""), "omdb") for r in results[:10]]

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search(title, year, "movie")

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search(title, year, "tv")

    def season_episodes(self, show_id: str, season: int) -> dict[int, str]:
        data = self._get(i=show_id, Season=season)
        out = {}
        for e in data.get("Episodes") or []:
            if str(e.get("Episode", "")).isdigit():
                out[int(e["Episode"])] = (e.get("Title") or "").strip()
        return out
