"""Shared pieces for the online services: one HTTP helper and the search result shape."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from renamarr import __version__

USER_AGENT = f"Renamarr/{__version__} (open-source file renamer)"


class ProviderError(Exception):
    """A service problem, written so the person understands it."""


@dataclass
class Candidate:
    kind: str  # "movie" or "tv"
    id: str
    title: str
    year: int | None
    overview: str = ""
    poster: str = ""  # full image URL, or ""
    original_title: str = ""
    provider: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "id": self.id, "title": self.title, "year": self.year,
            "overview": self.overview[:300], "poster": self.poster,
            "original_title": self.original_title, "provider": self.provider,
        }


def year_of(value: Any) -> int | None:
    text = str(value or "")
    if len(text) >= 4 and text[:4].isdigit():
        return int(text[:4])
    return None


class Http:
    """GET/POST JSON with a small cache, polite retries and plain-language errors."""

    def __init__(self, service: str, timeout: float = 15.0) -> None:
        self.service = service
        self.timeout = timeout
        self._cache: dict[str, Any] = {}
        self._lock = threading.Lock()

    def get(self, url: str, params: dict[str, Any] | None = None,
            headers: dict[str, str] | None = None, cache: bool = True) -> Any:
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
        full = f"{url}?{query}" if query else url
        if cache:
            with self._lock:
                if full in self._cache:
                    return self._cache[full]
        data = self._request(urllib.request.Request(full, headers=self._headers(headers)))
        if cache:
            with self._lock:
                self._cache[full] = data
        return data

    def post(self, url: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        merged = self._headers(headers)
        merged["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=merged, method="POST")
        return self._request(request)

    @staticmethod
    def _headers(extra: dict[str, str] | None) -> dict[str, str]:
        return {"Accept": "application/json", "User-Agent": USER_AGENT, **(extra or {})}

    def _request(self, request: urllib.request.Request) -> Any:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8") or "null")
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    raise ProviderError(
                        f"{self.service} refused the key. Check it on the Settings page."
                    ) from exc
                if exc.code == 404:
                    return None
                if exc.code == 429 and attempt < 2:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise ProviderError(f"{self.service} answered with error {exc.code}.") from exc
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                if attempt < 2:
                    time.sleep(1)
                    continue
                raise ProviderError(
                    f"Could not reach {self.service}. Is the internet connected?"
                ) from exc
        raise ProviderError(f"{self.service} is busy. Try again in a minute.")
