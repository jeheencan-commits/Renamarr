"""TheTVDB (v4 API): TV shows and movies. Needs a project API key and, for most
people, a paid TheTVDB subscription PIN. See https://thetvdb.com/api-information .
"""

from __future__ import annotations

import time

from renamarr.providers.base import Candidate, Http, ProviderError, year_of

API = "https://api4.thetvdb.com/v4"


class TheTVDB:
    name = "TheTVDB"
    kinds = ("movie", "tv")

    def __init__(self, key: str, pin: str = "") -> None:
        if not key:
            raise ProviderError("No TheTVDB key yet. Add one on the Settings page.")
        self.key, self.pin = key.strip(), pin.strip()
        self.http = Http("TheTVDB")
        self._token = ""
        self._token_time = 0.0

    def _auth(self) -> dict[str, str]:
        if not self._token or time.time() - self._token_time > 20 * 24 * 3600:
            body = {"apikey": self.key}
            if self.pin:
                body["pin"] = self.pin
            data = self.http.post(API + "/login", body) or {}
            token = (data.get("data") or {}).get("token")
            if not token:
                raise ProviderError("TheTVDB refused the key or PIN. Check them on the Settings page.")
            self._token, self._token_time = token, time.time()
        return {"Authorization": f"Bearer {self._token}"}

    def check(self) -> None:
        self._token = ""
        self._auth()

    def _search(self, title: str, year: int | None, kind: str) -> list[Candidate]:
        tvdb_type = "series" if kind == "tv" else "movie"
        data = self.http.get(API + "/search", {"query": title, "type": tvdb_type, "year": year},
                             self._auth()) or {}
        out = []
        for r in (data.get("data") or [])[:10]:
            translated = (r.get("translations") or {}).get("eng") or r.get("name") or ""
            out.append(Candidate(kind, str(r.get("tvdb_id") or r.get("id", "")).replace("series-", ""),
                                 translated, year_of(r.get("year") or r.get("first_air_time")),
                                 (r.get("overviews") or {}).get("eng") or r.get("overview") or "",
                                 r.get("image_url") or r.get("thumbnail") or "", r.get("name") or "",
                                 "tvdb"))
        return out

    def search_movie(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search(title, year, "movie")

    def search_tv(self, title: str, year: int | None = None) -> list[Candidate]:
        return self._search(title, year, "tv")

    def season_episodes(self, show_id: str, season: int) -> dict[int, str]:
        out: dict[int, str] = {}
        for page in range(5):
            data = self.http.get(f"{API}/series/{show_id}/episodes/default/eng",
                                 {"season": season, "page": page}, self._auth()) or {}
            episodes = (data.get("data") or {}).get("episodes") or []
            for e in episodes:
                if e.get("seasonNumber") == season and e.get("number") is not None:
                    out[int(e["number"])] = (e.get("name") or "").strip()
            if not (data.get("links") or {}).get("next"):
                break
        return out
