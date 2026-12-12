"""Provider-neutral metadata candidates and conservative title matching."""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher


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
    seasons: tuple["SeasonDetails", ...] = ()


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
    episodes: tuple["EpisodeDetails", ...] = ()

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
    episodes: tuple["EpisodeDetails", ...] = ()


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


def _normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def rank_candidates(
    query_title: str, query_year: int | None, candidates: list[MediaCandidate]
) -> list[MediaCandidate]:
    """Rank likely matches for display; never declares a match or auto-selects one."""
    query = _normalise(query_title)
    ranked: list[MediaCandidate] = []
    for candidate in candidates:
        reasons: list[str] = []
        title = _normalise(candidate.title)
        original = _normalise(candidate.original_title or "")
        similarity = max(
            SequenceMatcher(None, query, title).ratio(),
            SequenceMatcher(None, query, original).ratio() if original else 0.0,
        )
        score = round(similarity * 90)
        if similarity >= 0.98:
            reasons.append("Title is an exact or near-exact match")
        elif similarity >= 0.75:
            reasons.append("Title is similar")
        else:
            reasons.append("Title differs; check carefully")

        if query_year is not None and candidate.year is not None:
            difference = abs(query_year - candidate.year)
            if difference == 0:
                score += 10
                reasons.append("Year matches")
            elif difference == 1:
                score += 4
                reasons.append("Year differs by one")
            else:
                reasons.append(f"Year differs by {difference}")
        elif query_year is not None:
            reasons.append("Provider did not supply a year")

        ranked.append(
            MediaCandidate(
                provider=candidate.provider,
                provider_id=candidate.provider_id,
                media_type=candidate.media_type,
                title=candidate.title,
                year=candidate.year,
                original_title=candidate.original_title,
                overview=candidate.overview,
                original_language=candidate.original_language,
                poster_path=candidate.poster_path,
                match_score=min(score, 100),
                match_reasons=tuple(reasons),
            )
        )
    return sorted(ranked, key=lambda item: item.match_score, reverse=True)
