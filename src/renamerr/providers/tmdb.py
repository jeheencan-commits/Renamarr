"""TMDb adapter using the shared HTTP, cache and rate-limit layer."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import httpx

from renamerr.cache import SQLiteCache
from renamerr.metadata import (
    EpisodeDetails,
    EpisodeGroup,
    EpisodeGroupSummary,
    MediaCandidate,
    MovieDetails,
    SeasonDetails,
    SeasonInfo,
    ShowDetails,
    rank_candidates,
)
from renamerr.transport import (
    HttpClient,
    NotFound,
    ProviderError,
    RateLimiter,
)

MetadataProviderError = ProviderError

SEARCH_TTL = 7 * 24 * 60 * 60
SHOW_TTL = 24 * 60 * 60
SEASON_TTL = 7 * 24 * 60 * 60
MOVIE_TTL = 30 * 24 * 60 * 60


class TMDbProvider:
    BASE_URL = "https://api.themoviedb.org/3"
    IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w342"

    def __init__(
        self,
        access_token: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
        cache: SQLiteCache | None = None,
        rate_limiter: RateLimiter | None = None,
        contact_email: str | None = None,
        sleep=None,
        retry_delays: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0),
    ) -> None:
        if not access_token.strip():
            raise ValueError("A TMDb API Read Access Token is required.")
        if cache is None and client is None:
            cache = SQLiteCache()
        contact_email = contact_email or os.environ.get("RENAMERR_CONTACT_EMAIL")
        options: dict[str, object] = {
            "client": client,
            "timeout": timeout,
            "contact_email": contact_email,
            "cache": cache,
            "rate_limiter": rate_limiter,
            "retry_delays": retry_delays,
        }
        if sleep is not None:
            options["sleep"] = sleep
        self._http = HttpClient("TMDb", **options)
        self._headers = {
            "Authorization": f"Bearer {access_token.strip()}",
            "accept": "application/json",
        }

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> TMDbProvider:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get(
        self,
        path: str,
        *,
        params: dict[str, str | int | bool] | None = None,
        cache_ttl: int,
        refresh: bool = False,
    ) -> Any:
        query: dict[str, object] = {"language": "en-US"}
        query.update(params or {})
        return self._http.get_json(
            f"{self.BASE_URL}{path}",
            params=query,
            headers=self._headers,
            cache_ttl=cache_ttl,
            refresh=refresh,
        )

    def search(
        self,
        media_type: str,
        title: str,
        year: int | None = None,
        *,
        refresh: bool = False,
    ) -> list[MediaCandidate]:
        """Search TMDb for movie or TV candidates and rank them for human review."""
        if media_type not in {"movie", "tv"}:
            raise ValueError("TMDb search supports only 'movie' or 'tv'.")
        if not title.strip():
            raise ValueError("A non-empty title is required.")

        params: dict[str, str | int | bool] = {
            "query": title.strip(),
            "include_adult": False,
        }
        if year is not None:
            params["year" if media_type == "movie" else "first_air_date_year"] = year

        payload = self._get(
            f"/search/{media_type}",
            params=params,
            cache_ttl=SEARCH_TTL,
            refresh=refresh,
        )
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
            poster = item.get("poster_path")
            candidates.append(
                MediaCandidate(
                    provider="TMDb",
                    provider_id=item["id"],
                    media_type=media_type,
                    title=candidate_title.strip(),
                    year=_year_from_date(raw_date),
                    original_title=_optional_string(item.get(original_field)),
                    overview=_optional_string(item.get("overview")) or "",
                    original_language=_optional_string(item.get("original_language")),
                    poster_path=_image_url(poster),
                )
            )
        return rank_candidates(title, year, candidates)

    def get_movie(self, movie_id: int, *, refresh: bool = False) -> MovieDetails:
        """Fetch full details for a movie selected by the user."""
        if movie_id <= 0:
            raise ValueError("A valid movie ID is required.")
        payload = self._get(
            f"/movie/{movie_id}", cache_ttl=MOVIE_TTL, refresh=refresh
        )
        if (
            not isinstance(payload, dict)
            or payload.get("id") != movie_id
            or not isinstance(payload.get("title"), str)
            or not payload["title"].strip()
        ):
            raise MetadataProviderError("TMDb returned unexpected movie details.")
        return MovieDetails(
            provider="TMDb",
            movie_id=movie_id,
            title=payload["title"].strip(),
            release_date=_optional_string(payload.get("release_date")),
            original_title=_optional_string(payload.get("original_title")),
            overview=_optional_string(payload.get("overview")) or "",
            poster_path=_image_url(payload.get("poster_path")),
        )

    def get_show(self, series_id: int, *, refresh: bool = False) -> ShowDetails:
        """Fetch the selected show's identity, status and season summaries."""
        if series_id <= 0:
            raise ValueError("A valid series ID is required.")
        payload = self._get(
            f"/tv/{series_id}", cache_ttl=SHOW_TTL, refresh=refresh
        )
        if (
            not isinstance(payload, dict)
            or payload.get("id") != series_id
            or not isinstance(payload.get("name"), str)
            or not payload["name"].strip()
        ):
            raise MetadataProviderError("TMDb returned unexpected show details.")
        seasons = tuple(_parse_seasons(payload.get("seasons")))
        return ShowDetails(
            provider="TMDb",
            series_id=series_id,
            title=payload["name"].strip(),
            first_air_date=_optional_string(payload.get("first_air_date")),
            status=_optional_string(payload.get("status")),
            seasons=seasons,
        )

    def get_seasons(self, series_id: int, *, refresh: bool = False) -> list[SeasonDetails]:
        """List available seasons for a user-selected TV series."""
        if series_id <= 0:
            raise ValueError("A valid series ID is required.")
        payload = self._get(
            f"/tv/{series_id}", cache_ttl=SHOW_TTL, refresh=refresh
        )
        raw_seasons = payload.get("seasons") if isinstance(payload, dict) else None
        if not isinstance(raw_seasons, list):
            raise MetadataProviderError("TMDb returned an unexpected season list.")
        return _parse_seasons(raw_seasons)

    def get_season(
        self, series_id: int, season_number: int, *, refresh: bool = False
    ) -> SeasonInfo:
        """Fetch every episode in a season and derive its earliest aired year."""
        if series_id <= 0 or season_number < 0:
            raise ValueError("A valid series and season number are required.")
        payload = self._get(
            f"/tv/{series_id}/season/{season_number}",
            cache_ttl=SEASON_TTL,
            refresh=refresh,
        )
        if not isinstance(payload, dict):
            raise MetadataProviderError("TMDb returned unexpected season details.")
        raw_episodes = payload.get("episodes")
        if not isinstance(raw_episodes, list):
            raise MetadataProviderError("TMDb returned an unexpected episode list.")
        parsed_episodes = [
            _parse_episode(item, series_id, season_number)
            for item in raw_episodes
        ]
        if any(episode is None for episode in parsed_episodes):
            raise MetadataProviderError(
                "TMDb returned an incomplete season episode entry; "
                "episode ordering cannot be verified."
            )
        episodes = tuple(
            episode for episode in parsed_episodes if episode is not None
        )
        episode_numbers = [episode.episode_number for episode in episodes]
        if len(set(episode_numbers)) != len(episode_numbers):
            raise MetadataProviderError(
                "TMDb returned duplicate episode numbers for this season; "
                "episode ordering cannot be verified."
            )
        if season_number > 0 and set(episode_numbers) != set(
            range(1, len(episodes) + 1)
        ):
            raise MetadataProviderError(
                "TMDb returned a gap in regular-season episode numbering; "
                "absolute fallback mapping cannot be verified."
            )
        raw_count = payload.get("episode_count")
        if (
            isinstance(raw_count, int)
            and not isinstance(raw_count, bool)
            and raw_count >= 0
            and raw_count != len(episodes)
        ):
            raise MetadataProviderError(
                "TMDb season episode count does not match the returned details; "
                "episode ordering cannot be verified."
            )
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            name = f"Season {season_number}"
        air_dates = sorted(
            episode.air_date for episode in episodes if episode.air_date
        )
        season_air_date = air_dates[0] if air_dates else _optional_string(
            payload.get("air_date")
        )
        count = (
            raw_count
            if isinstance(raw_count, int) and not isinstance(raw_count, bool)
            else len(episodes)
        )
        return SeasonInfo(
            provider="TMDb",
            series_id=series_id,
            season_number=season_number,
            name=name.strip(),
            air_date=season_air_date,
            episode_count=count,
            episodes=episodes,
        )

    def get_season_episodes(
        self, series_id: int, season_number: int, *, refresh: bool = False
    ) -> list[EpisodeDetails]:
        return list(self.get_season(series_id, season_number, refresh=refresh).episodes)

    def get_episode(
        self,
        series_id: int,
        season_number: int,
        episode_number: int,
        *,
        refresh: bool = False,
    ) -> EpisodeDetails:
        """Fetch one exact TV episode after a user has selected its series."""
        if series_id <= 0 or season_number < 0 or episode_number <= 0:
            raise ValueError("A valid series, season, and episode number are required.")
        try:
            payload = self._get(
                f"/tv/{series_id}/season/{season_number}/episode/{episode_number}",
                cache_ttl=SEASON_TTL,
                refresh=refresh,
            )
        except NotFound as exc:
            raise NotFound(
                "TMDb does not list that season and episode for the selected series."
            ) from exc
        episode = _parse_episode(payload, series_id, season_number)
        if episode is None or episode.episode_number != episode_number:
            raise MetadataProviderError("TMDb returned unexpected episode details.")
        return episode

    def get_episode_groups(
        self, series_id: int, *, refresh: bool = False
    ) -> list[EpisodeGroupSummary]:
        """List TMDb's alternate episode-ordering groups for a show."""
        if series_id <= 0:
            raise ValueError("A valid series ID is required.")
        payload = self._get(
            f"/tv/{series_id}/episode_groups",
            cache_ttl=SEASON_TTL,
            refresh=refresh,
        )
        raw_groups = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(raw_groups, list):
            raise MetadataProviderError("TMDb returned an unexpected episode-group list.")
        groups: list[EpisodeGroupSummary] = []
        for item in raw_groups:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            groups.append(
                EpisodeGroupSummary(
                    group_id=item["id"],
                    name=name.strip(),
                    group_count=_nonnegative_int(item.get("group_count")),
                    episode_count=_nonnegative_int(item.get("episode_count")),
                    group_type=(
                        item.get("type") if isinstance(item.get("type"), int) else None
                    ),
                )
            )
        return groups

    def get_absolute_episode_groups(
        self, series_id: int, *, refresh: bool = False
    ) -> list[EpisodeGroup]:
        """Fetch all TMDb episode groups explicitly typed as Absolute (type 2)."""
        groups: list[EpisodeGroup] = []
        for summary in self.get_episode_groups(series_id, refresh=refresh):
            if summary.group_type != 2:
                continue
            details = self.get_episode_group(
                summary.group_id,
                series_id=series_id,
                group_type=summary.group_type,
                refresh=refresh,
            )
            episode_total = sum(len(group.episodes) for group in details)
            if (
                summary.group_count
                and len(details) != summary.group_count
            ) or (
                summary.episode_count
                and episode_total != summary.episode_count
            ):
                raise MetadataProviderError(
                    "TMDb returned incomplete Absolute episode-group data; "
                    "episode mapping cannot be verified."
                )
            groups.extend(details)
        return groups

    def get_episode_group(
        self, group_id: str, *, series_id: int = 0,
        group_type: int | None = None, refresh: bool = False
    ) -> list[EpisodeGroup]:
        """Fetch the episodes in each group of a TMDb alternate ordering."""
        if not group_id.strip():
            raise ValueError("A valid episode-group ID is required.")
        payload = self._get(
            f"/tv/episode_group/{group_id}",
            cache_ttl=SEASON_TTL,
            refresh=refresh,
        )
        raw_groups = payload.get("groups") if isinstance(payload, dict) else None
        if not isinstance(raw_groups, list):
            raise MetadataProviderError("TMDb returned unexpected episode-group details.")
        top_name = _optional_string(payload.get("name")) or group_id
        result: list[EpisodeGroup] = []
        seen_orders: set[int] = set()
        for item in raw_groups:
            if not isinstance(item, dict) or not isinstance(item.get("episodes"), list):
                raise MetadataProviderError(
                    "TMDb returned an incomplete episode group; "
                    "episode mapping cannot be verified."
                )
            order = item.get("order")
            if not isinstance(order, int) or order < 1 or order in seen_orders:
                raise MetadataProviderError(
                    "TMDb returned missing or duplicate episode-group ordering; "
                    "episode mapping cannot be verified."
                )
            seen_orders.add(order)
            episodes: list[EpisodeDetails] = []
            for raw in item["episodes"]:
                expected_season = (
                    _nonnegative_int(raw.get("season_number"))
                    if isinstance(raw, dict)
                    else 0
                )
                episode = _parse_episode(raw, series_id, expected_season)
                if episode is None:
                    raise MetadataProviderError(
                        "TMDb returned an incomplete episode entry; "
                        "episode mapping cannot be verified."
                    )
                episodes.append(episode)
            result.append(
                EpisodeGroup(
                    group_id=group_id,
                    name=_optional_string(item.get("name")) or top_name,
                    order=order,
                    episodes=tuple(episodes),
                    group_type=group_type,
                )
            )
        return sorted(result, key=lambda group: group.order)


def _parse_seasons(value: object) -> list[SeasonDetails]:
    if not isinstance(value, list):
        return []
    seasons: list[SeasonDetails] = []
    seen: set[int] = set()
    for item in value:
        if not isinstance(item, dict):
            continue
        number = item.get("season_number")
        if not isinstance(number, int) or number < 0 or number in seen:
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            name = f"Season {number}"
        seasons.append(
            SeasonDetails(
                season_number=number,
                name=name.strip(),
                air_date=_optional_string(item.get("air_date")),
                episode_count=_nonnegative_int(item.get("episode_count")),
            )
        )
        seen.add(number)
    return sorted(seasons, key=lambda season: season.season_number)


def _parse_episode(
    payload: object, series_id: int, expected_season: int
) -> EpisodeDetails | None:
    if not isinstance(payload, dict):
        return None
    season = payload.get("season_number")
    number = payload.get("episode_number")
    name = payload.get("name")
    if (
        isinstance(season, bool)
        or season != expected_season
        or isinstance(number, bool)
        or not isinstance(number, int)
        or number <= 0
        or not isinstance(name, str)
        or not name.strip()
    ):
        return None
    return EpisodeDetails(
        provider="TMDb",
        series_id=series_id,
        season_number=expected_season,
        episode_number=number,
        name=name.strip(),
        air_date=_optional_string(payload.get("air_date")),
        overview=_optional_string(payload.get("overview")) or "",
        still_path=_image_url(payload.get("still_path")),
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


def _image_url(value: object) -> str | None:
    return f"{TMDbProvider.IMAGE_BASE_URL}{value}" if isinstance(value, str) and value else None


def _nonnegative_int(value: object) -> int:
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        else 0
    )
