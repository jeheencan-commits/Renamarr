"""TMDb search adapter. It only searches and returns candidates; it never selects one."""
from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from renamerr.metadata import (
    EpisodeDetails,
    MediaCandidate,
    MovieDetails,
    SeasonDetails,
    rank_candidates,
)


class MetadataProviderError(RuntimeError):
    """A provider request failed or returned an unusable response."""


class TMDbProvider:
    BASE_URL = "https://api.themoviedb.org/3"
    IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w342"

    def __init__(
        self,
        access_token: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 12.0,
    ) -> None:
        if not access_token.strip():
            raise ValueError("A TMDb API Read Access Token is required.")
        self._client = client or httpx.Client(timeout=timeout)
        self._owns_client = client is None
        self._headers = {
            "Authorization": f"Bearer {access_token.strip()}",
            "accept": "application/json",
        }

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> TMDbProvider:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def search(
        self, media_type: str, title: str, year: int | None = None
    ) -> list[MediaCandidate]:
        """Search TMDb for movie or TV candidates and rank them for human review."""
        if media_type not in {"movie", "tv"}:
            raise ValueError("TMDb search supports only 'movie' or 'tv'.")
        if not title.strip():
            raise ValueError("A non-empty title is required.")

        params: dict[str, str | int | bool] = {
            "query": title.strip(),
            "include_adult": "false",
        }
        if year is not None:
            params["year" if media_type == "movie" else "first_air_date_year"] = year

        try:
            response = self._client.get(
                f"{self.BASE_URL}/search/{media_type}",
                params=params,
                headers=self._headers,
            )
            response.raise_for_status()
            payload: Any = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MetadataProviderError(_friendly_error(exc)) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise MetadataProviderError("TMDb returned an unexpected search response.")

        candidates: list[MediaCandidate] = []
        for item in payload["results"]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), int):
                continue
            title_field = "title" if media_type == "movie" else "name"
            original_field = "original_title" if media_type == "movie" else "original_name"
            date_field = "release_date" if media_type == "movie" else "first_air_date"
            candidate_title = item.get(title_field)
            if not isinstance(candidate_title, str) or not candidate_title.strip():
                continue
            raw_date = item.get(date_field)
            candidate_year = _year_from_date(raw_date)
            poster = item.get("poster_path")
            candidates.append(
                MediaCandidate(
                    provider="TMDb",
                    provider_id=item["id"],
                    media_type=media_type,
                    title=candidate_title,
                    year=candidate_year,
                    original_title=_optional_string(item.get(original_field)),
                    overview=_optional_string(item.get("overview")) or "",
                    original_language=_optional_string(item.get("original_language")),
                    poster_path=(
                        f"{self.IMAGE_BASE_URL}{poster}"
                        if isinstance(poster, str) and poster
                        else None
                    ),
                )
            )
        return rank_candidates(title, year, candidates)

    def get_movie(self, movie_id: int) -> MovieDetails:
        """Fetch full details for a movie selected by the user."""
        if movie_id <= 0:
            raise ValueError("A valid movie ID is required.")
        try:
            response = self._client.get(
                f"{self.BASE_URL}/movie/{movie_id}",
                headers=self._headers,
            )
            response.raise_for_status()
            payload: Any = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MetadataProviderError(_friendly_error(exc)) from exc

        if (
            not isinstance(payload, dict)
            or payload.get("id") != movie_id
            or not isinstance(payload.get("title"), str)
            or not payload["title"].strip()
        ):
            raise MetadataProviderError("TMDb returned unexpected movie details.")

        poster = payload.get("poster_path")
        return MovieDetails(
            provider="TMDb",
            movie_id=movie_id,
            title=payload["title"].strip(),
            release_date=_optional_string(payload.get("release_date")),
            original_title=_optional_string(payload.get("original_title")),
            overview=_optional_string(payload.get("overview")) or "",
            poster_path=(
                f"{self.IMAGE_BASE_URL}{poster}"
                if isinstance(poster, str) and poster
                else None
            ),
        )

    def get_seasons(self, series_id: int) -> list[SeasonDetails]:
        """List available seasons for a user-selected TV series."""
        if series_id <= 0:
            raise ValueError("A valid series ID is required.")
        try:
            response = self._client.get(
                f"{self.BASE_URL}/tv/{series_id}",
                headers=self._headers,
            )
            response.raise_for_status()
            payload: Any = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MetadataProviderError(_friendly_error(exc)) from exc

        raw_seasons = payload.get("seasons") if isinstance(payload, dict) else None
        if not isinstance(raw_seasons, list):
            raise MetadataProviderError("TMDb returned an unexpected season list.")
        seasons: list[SeasonDetails] = []
        seen_numbers: set[int] = set()
        for item in raw_seasons:
            if not isinstance(item, dict):
                continue
            number = item.get("season_number")
            if not isinstance(number, int) or number < 0 or number in seen_numbers:
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                name = f"Season {number}"
            count = item.get("episode_count")
            seasons.append(
                SeasonDetails(
                    season_number=number,
                    name=name.strip(),
                    air_date=_optional_string(item.get("air_date")),
                    episode_count=count if isinstance(count, int) and count >= 0 else 0,
                )
            )
            seen_numbers.add(number)
        return sorted(seasons, key=lambda season: season.season_number)

    def get_episode(
        self, series_id: int, season_number: int, episode_number: int
    ) -> EpisodeDetails:
        """Fetch one exact TV episode after a user has selected its series."""
        if series_id <= 0 or season_number < 0 or episode_number <= 0:
            raise ValueError("A valid series, season, and episode number are required.")
        try:
            response = self._client.get(
                f"{self.BASE_URL}/tv/{series_id}/season/{season_number}/episode/"
                f"{episode_number}",
                headers=self._headers,
            )
            response.raise_for_status()
            payload: Any = response.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise MetadataProviderError(
                    "TMDb does not list that season and episode for the selected series."
                ) from exc
            raise MetadataProviderError(_friendly_error(exc)) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise MetadataProviderError(_friendly_error(exc)) from exc

        if (
            not isinstance(payload, dict)
            or payload.get("season_number") != season_number
            or payload.get("episode_number") != episode_number
            or not isinstance(payload.get("name"), str)
            or not payload["name"].strip()
        ):
            raise MetadataProviderError("TMDb returned unexpected episode details.")

        still = payload.get("still_path")
        return EpisodeDetails(
            provider="TMDb",
            series_id=series_id,
            season_number=season_number,
            episode_number=episode_number,
            name=payload["name"].strip(),
            air_date=_optional_string(payload.get("air_date")),
            overview=_optional_string(payload.get("overview")) or "",
            still_path=(
                f"{self.IMAGE_BASE_URL}{still}"
                if isinstance(still, str) and still
                else None
            ),
        )


def _year_from_date(value: object) -> int | None:
    if not isinstance(value, str) or len(value) < 4:
        return None
    try:
        return date.fromisoformat(value[:10]).year
    except ValueError:
        return None


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "TMDb did not respond in time. Check your connection and try again."
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in {401, 403}:
            return "TMDb rejected the access token. Check the token in Renamerr settings."
        if status == 429:
            return "TMDb rate limit reached. Wait briefly before searching again."
        if status >= 500:
            return "TMDb is temporarily unavailable. Try again later."
        return f"TMDb request failed (HTTP {status})."
    if isinstance(exc, httpx.RequestError):
        return "Could not connect to TMDb. Check your internet connection."
    return "TMDb returned data Renamerr could not read."
