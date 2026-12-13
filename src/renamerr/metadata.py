"""Provider-neutral metadata candidates and conservative title matching."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from renamerr.models import Confidence


@dataclass(frozen=True, slots=True)
class MediaCandidate:
    provider: str
    provider_id: int | str
    media_type: str
    title: str
    year: int | None
    original_title: str | None = None
    overview: str = ""
    original_language: str | None = None
    poster_path: str | None = None
    match_score: int = 0
    match_reasons: tuple[str, ...] = ()
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class MovieDetails:
    provider: str
    movie_id: int
    title: str
    release_date: str | None = None
    original_title: str | None = None
    overview: str = ""
    poster_path: str | None = None


@dataclass(frozen=True, slots=True)
class ShowDetails:
    provider: str
    series_id: int
    title: str
    first_air_date: str | None = None
    status: str | None = None
    seasons: tuple[SeasonDetails, ...] = ()


@dataclass(frozen=True, slots=True)
class SeasonDetails:
    season_number: int
    name: str
    air_date: str | None = None
    episode_count: int = 0


@dataclass(frozen=True, slots=True)
class SeasonInfo:
    provider: str
    series_id: int
    season_number: int
    name: str
    air_date: str | None
    episode_count: int
    episodes: tuple[EpisodeDetails, ...] = ()

    @property
    def season_year(self) -> int | None:
        dates = [episode.air_date for episode in self.episodes if episode.air_date]
        if not dates:
            dates = [self.air_date] if self.air_date else []
        years: list[int] = []
        for value in dates:
            try:
                years.append(int(value[:4]))
            except (TypeError, ValueError):
                continue
        return min(years) if years else None


@dataclass(frozen=True, slots=True)
class EpisodeGroupSummary:
    group_id: str
    name: str
    group_count: int = 0
    episode_count: int = 0
    group_type: int | None = None


@dataclass(frozen=True, slots=True)
class EpisodeGroup:
    group_id: str
    name: str
    order: int
    episodes: tuple[EpisodeDetails, ...] = ()
    group_type: int | None = None


@dataclass(frozen=True, slots=True)
class EpisodeDetails:
    provider: str
    series_id: int
    season_number: int
    episode_number: int
    name: str
    air_date: str | None = None
    overview: str = ""
    still_path: str | None = None


def rank_candidates(
    query_title: str, query_year: int | None, candidates: list[MediaCandidate]
) -> list[MediaCandidate]:
    """Rank candidates with the shared identity scorer; never auto-select."""
    from dataclasses import replace

    from renamerr.match.scoring import score_candidates

    result = score_candidates(query_title, query_year, candidates)
    return [
        replace(
            item.candidate,
            match_score=round(item.score * 100),
            match_reasons=item.reasons,
            score=item.score,
        )
        for item in result.ranked
    ]


@dataclass(frozen=True, slots=True)
class EpisodeResolutionCandidate:
    season_number: int
    episodes: tuple[EpisodeDetails, ...]
    season_year: int | None


@dataclass(frozen=True, slots=True)
class EpisodeResolution:
    source_path: Path | None
    confidence: Confidence
    candidates: tuple[EpisodeResolutionCandidate, ...]
    selected: EpisodeResolutionCandidate | None
    reasons: tuple[str, ...]
    duplicate: bool = False
