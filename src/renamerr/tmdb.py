"""Small TMDb (The Movie Database) client: search movies and shows, read episode names.

Get a free key at https://www.themoviedb.org/settings/api . Both the short
"API Key" and the long "API Read Access Token" work.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

API = "https://api.themoviedb.org/3"


class TMDbError(Exception):
    pass


@dataclass
class Candidate:
    kind: str  # "movie" or "tv"
    id: int
    title: str
    year: int | None
    overview: str = ""
    poster: str = ""
    popularity: float = 0.0
    original_title: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "id": self.id, "title": self.title, "year": self.year,
            "overview": self.overview[:300], "poster": self.poster,
            "original_title": self.original_title,
        }


def _year(value: str | None) -> int | None:
    if value and len(value) >= 4 and value[:4].isdigit():
        return int(value[:4])
    return None


class TMDb:
    def __init__(self, key: str, language: str = "en-US", timeout: float = 15.0) -> None:
        if not key:
            raise TMDbError("No TMDb key yet. Add one on the Settings page.")
        self.key = key.strip()
        self.language = language
        self.timeout = timeout
        self._cache: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _get(self, path: str, **params: Any) -> Any:
        query = {"language": self.language, **{k: v for k, v in params.items() if v is not None}}
        headers = {"Accept": "application/json", "User-Agent": "Renamerr"}
        if len(self.key) > 40:  # long "read access token"
            headers["Authorization"] = f"Bearer {self.key}"
        else:
            query["api_key"] = self.key
        url = f"{API}{path}?{urllib.parse.urlencode(query)}"
        cache_key = path + "?" + urllib.parse.urlencode(sorted(params.items()))
        with self._lock:
            if cache_key in self._cache:
                return self._cache[cache_key]
        for attempt in range(3):
            try:
                request = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 401:
                    raise TMDbError("TMDb refused the key. Check it on the Settings page.") from exc
                if exc.code == 404:
                    data = None
                    break
                if exc.code == 429 and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise TMDbError(f"TMDb answered with error {exc.code}.") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < 2:
                    time.sleep(1)
                    continue
                raise TMDbError("Could not reach TMDb. Is the internet connected?") from exc
        with self._lock:
            self._cache[cache_key] = data
        return data

    def check_key(self) -> bool:
        self._get("/configuration")
        return True

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        data = self._get("/search/movie", query=title, year=year) or {}
        results = data.get("results", [])
        if not results and year:
            results = (self._get("/search/movie", query=title) or {}).get("results", [])
        return [
            Candidate(
                "movie", r["id"], r.get("title") or r.get("original_title") or "",
                _year(r.get("release_date")), r.get("overview") or "",
                r.get("poster_path") or "", float(r.get("popularity") or 0),
                r.get("original_title") or "",
            )
            for r in results[:10]
        ]

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        data = self._get("/search/tv", query=title, first_air_date_year=year) or {}
        results = data.get("results", [])
        if not results and year:
            results = (self._get("/search/tv", query=title) or {}).get("results", [])
        return [
            Candidate(
                "tv", r["id"], r.get("name") or r.get("original_name") or "",
                _year(r.get("first_air_date")), r.get("overview") or "",
                r.get("poster_path") or "", float(r.get("popularity") or 0),
                r.get("original_name") or "",
            )
            for r in results[:10]
        ]

    def season_episodes(self, show_id: int, season: int) -> dict[int, str]:
        """Episode number -> episode name for one season. Empty if the season is unknown."""
        data = self._get(f"/tv/{show_id}/season/{season}")
        if not data:
            return {}
        return {
            int(e["episode_number"]): (e.get("name") or "").strip()
            for e in data.get("episodes", [])
            if e.get("episode_number") is not None
        }
