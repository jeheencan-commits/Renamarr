"""Compatibility facade over the normalized movie/TV parser."""

from __future__ import annotations

from dataclasses import dataclass

from renamerr.models import Kind
from renamerr.video import parse_video_filename


@dataclass(frozen=True, slots=True)
class ParsedFilename:
    original: str
    media_type: str
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    episode_title: str | None = None
    date_token: str | None = None
    numeric_suffix: str | None = None
    absolute: int | None = None
    needs_review: bool = False
    warnings: tuple[str, ...] = ()


def parse_filename(filename: str) -> ParsedFilename:
    """Return the legacy UI shape while the application migrates to ParsedName."""
    parsed = parse_video_filename(filename)
    if parsed.kind == Kind.MOVIE:
        media_type = "movie"
    elif parsed.kind == Kind.EPISODE:
        media_type = "tv"
    else:
        media_type = "unknown"
    return ParsedFilename(
        original=filename,
        media_type=media_type,
        title=parsed.title,
        year=parsed.year,
        season=parsed.season,
        episode=parsed.episodes[0] if parsed.episodes else None,
        episode_end=parsed.episodes[1] if len(parsed.episodes) > 1 else None,
        episode_title=parsed.episode_title,
        date_token=parsed.date_token,
        numeric_suffix=parsed.numeric_suffix,
        absolute=parsed.absolute,
        needs_review=parsed.needs_review,
        warnings=tuple(parsed.warnings),
    )
