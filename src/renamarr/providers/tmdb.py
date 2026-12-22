"""TMDb (The Movie Database): movies and TV. Free key.

Get a key at https://www.themoviedb.org/settings/api . Either the short
"API Key" or the long "API Read Access Token" works.
This product uses the TMDB API but is not endorsed or certified by TMDB.
"""

from __future__ import annotations

from renamarr.providers.base import Candidate, Http, ProviderError, year_of

API = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.org/t/p/w92"


class TMDb:
    name = "TMDb"
    kinds = ("movie", "tv")

    def __init__(self, key: str, language: str = "en-US") -> None:
        if not key:
            raise ProviderError("No TMDb key yet. Add one on the Settings page.")
        self.key = key.strip()
        self.language = language or "en-US"
        self.http = Http("TMDb")

    def _get(self, path: str, **params):
        headers = {}
        if len(self.key) > 40:  # the long "API Read Access Token"
            headers["Authorization"] = f"Bearer {self.key}"
        else:  # the short "API Key"
            params["api_key"] = self.key
        params.setdefault("language", self.language)
        return self.http.get(API + path, params, headers)

    def check(self) -> None:
        self._get("/configuration")

    def _cands(self, kind: str, results: list) -> list[Candidate]:
        out = []
        for r in results[:10]:
            title = r.get("title") or r.get("name") or ""
            original = r.get("original_title") or r.get("original_name") or ""
            date = r.get("release_date") or r.get("first_air_date")
            out.append(Candidate(
                kind, str(r["id"]), title or original, year_of(date), r.get("overview") or "",
                IMAGES + r["poster_path"] if r.get("poster_path") else "", original, "tmdb",
            ))
        return out

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        results = (self._get("/search/movie", query=title, year=year) or {}).get("results", [])
        if not results and year:
            results = (self._get("/search/movie", query=title) or {}).get("results", [])
        return self._cands("movie", results)

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        results = (self._get("/search/tv", query=title, first_air_date_year=year) or {}).get("results", [])
        if not results and year:
            results = (self._get("/search/tv", query=title) or {}).get("results", [])
        return self._cands("tv", results)

    def season_episodes(self, show_id: str, season: int) -> dict[int, str]:
        data = self._get(f"/tv/{show_id}/season/{season}")
        if not data:
            return {}
        return {int(e["episode_number"]): (e.get("name") or "").strip()
                for e in data.get("episodes", []) if e.get("episode_number") is not None}
