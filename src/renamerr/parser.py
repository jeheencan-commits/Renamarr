"""Conservative filename parsing for movies and television.

Parsing proposes metadata only. It never renames or moves files.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePath

VIDEO_SUFFIXES = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".mpg", ".mpeg", ".ts", ".webm"}
PLACEHOLDER_SUFFIX = re.compile(r"\s+\((?:mkv|mp4|avi|m4v|mov|webm)\)$", re.IGNORECASE)
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
SEASON_EPISODE_RE = re.compile(
    r"(?i)(?:^|[ ._\-])S(?P<season>\d{1,2})[ ._\-]*E(?P<episode>\d{1,3})(?P<range>\s*-\s*E\d{1,3})?"
)
EPISODE_ONLY_RE = re.compile(r"(?i)(?:^|[ ._\-])E(?P<episode>\d{1,3})(?!\d)")
RELEASE_RE = re.compile(
    r"(?i)(?:^|[ ._\-])(?:\d{3,4}p|4k|8k|web[- .]?dl|webrip|bluray|blu[- .]?ray|"
    r"hdtv|dsnp|netflix|web[- .]?dl|ddp?\d(?:\.\d)?|aac\d?(?:\.\d)?|"
    r"x26[45]|h\.?26[45]|avc|proper|repack|remux)(?:$|[ ._\-])"
)
DATE_TOKEN_RE = re.compile(r"^\d{6,8}$")


@dataclass(frozen=True, slots=True)
class ParsedFilename:
    media_type: str
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    episode_title: str | None = None
    date_token: str | None = None
    numeric_suffix: str | None = None
    needs_review: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)
    original: str = ""


def _clean_title(value: str) -> str:
    value = re.sub(r"[._]+", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip(" -._()")


def _remove_extension(value: str) -> str:
    value = PLACEHOLDER_SUFFIX.sub("", value)
    suffix = PurePath(value).suffix
    if suffix.casefold() in VIDEO_SUFFIXES:
        value = value[: -len(suffix)]
    return value.strip()


def _release_start(value: str) -> int:
    match = RELEASE_RE.search(value)
    return match.start() if match else len(value)


def parse_filename(filename: str) -> ParsedFilename:
    """Parse a movie or TV filename without making filesystem changes.

    Unknown or ambiguous details are retained as warnings for a human review.
    """
    original = filename
    stem = _remove_extension(filename.strip())
    truncated = stem.endswith("...")
    if truncated:
        stem = stem[:-3].rstrip()

    # Prefer explicit SxxEyy episode markers.
    match = SEASON_EPISODE_RE.search(stem)
    seasonless = False
    if match is None:
        match = EPISODE_ONLY_RE.search(stem)
        seasonless = match is not None

    if match is not None:
        series_prefix = stem[: match.start()]
        series_year_match = YEAR_RE.search(series_prefix)
        series_year = int(series_year_match.group(1)) if series_year_match else None
        if series_year_match:
            series_prefix = series_prefix[:series_year_match.start()]
        series = _clean_title(series_prefix)
        marker_end = match.end()
        season = None if seasonless else int(match.group("season"))
        episode = int(match.group("episode"))
        range_match = re.match(r"\s*-\s*E(\d{1,3})", stem[marker_end:], re.IGNORECASE)
        episode_end = int(range_match.group(1)) if range_match else None
        suffix_start = marker_end + (range_match.end() if range_match else 0)
        remainder = stem[suffix_start:].lstrip(" ._-")
        warnings: list[str] = []
        date_token: str | None = None
        numeric_suffix: str | None = None
        if seasonless:
            warnings.append("Season is missing; resolve the series and season from metadata.")
        if truncated:
            warnings.append("Filename is visibly truncated; remaining details are incomplete.")
        # END is a marker only immediately after the episode number.
        if remainder.casefold().startswith("end") and (
            len(remainder) == 3 or remainder[3] in " ._-"
        ):
            remainder = remainder[3:].lstrip(" ._-")
        # A four-digit year is metadata; longer dates and stray numbers need review.
        numeric = re.match(r"(\d{1,8})(?:[ ._-]|$)", remainder)
        if numeric and len(numeric.group(1)) == 4 and 1900 <= int(numeric.group(1)) <= 2099:
            if series_year is None:
                series_year = int(numeric.group(1))
            remainder = remainder[numeric.end():].lstrip(" ._-")
        elif numeric and DATE_TOKEN_RE.fullmatch(numeric.group(1)):
            date_token = numeric.group(1)
            warnings.append(
                "Date-like numeric token follows the episode number; "
                "compare it with the metadata air date."
            )
            remainder = remainder[numeric.end():].lstrip(" ._-")
        elif numeric:
            numeric_suffix = numeric.group(1)
            warnings.append(
                "Unexpected numeric token follows the episode number; its meaning is unresolved."
            )
            remainder = remainder[numeric.end():].lstrip(" ._-")
        release_at = _release_start(remainder)
        episode_title = _clean_title(remainder[:release_at]) or None
        if truncated:
            episode_title = episode_title or None
        return ParsedFilename(
            media_type="tv",
            title=series,
            year=series_year,
            season=season,
            episode=episode,
            episode_end=episode_end,
            episode_title=episode_title,
            date_token=date_token,
            numeric_suffix=numeric_suffix,
            needs_review=bool(warnings),
            warnings=tuple(warnings),
            original=original,
        )

    # Movie titles are identified only from a plausible year token.
    year_match = YEAR_RE.search(stem)
    if year_match:
        title = _clean_title(stem[: year_match.start()])
        warnings = []
        if truncated:
            warnings.append("Filename is visibly truncated; remaining details are incomplete.")
        if not title:
            warnings.append("Could not confidently identify a movie title.")
        return ParsedFilename(
            media_type="movie",
            title=title,
            year=int(year_match.group(1)),
            needs_review=bool(warnings),
            warnings=tuple(warnings),
            original=original,
        )

    return ParsedFilename(
        media_type="unknown",
        title=_clean_title(stem),
        needs_review=True,
        warnings=("No reliable movie year or TV episode marker was found.",),
        original=original,
    )
