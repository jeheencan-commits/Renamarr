"""Conservative movie/TV filename parsing into the shared ParsedName model."""

from __future__ import annotations

import re

from renamerr.anime_parser import parse_anime_filename
from renamerr.models import Kind, ParsedName
from renamerr.tokens import (
    BRACKET_PREFIX_RE,
    DATE_TOKEN_RE,
    PART_RE,
    YEAR_RE,
    find_release_start,
    is_date_token,
    normalise_title,
    parse_date_candidates,
    tokenize_filename,
)

SEASON_EPISODE_RE = re.compile(
    r"(?i)(?:^|[ ._-])S(?P<season>\d{1,3})[ ._-]*E(?P<episode>\d{1,4})"
    r"(?:\s*-\s*E(?P<end>\d{1,4}))?"
)
X_EPISODE_RE = re.compile(
    r"(?i)(?:^|[ ._-])(?P<season>\d{1,2})x(?P<episode>\d{1,4})"
    r"(?:\s*-\s*(?P<end>\d{1,4}))?"
)
EPISODE_ONLY_RE = re.compile(
    r"(?i)(?:^|[ ._-])E(?P<episode>\d{1,4})(?:\s*-\s*E(?P<end>\d{1,4}))?"
)
END_MARKER_RE = re.compile(r"(?i)^END(?=$|[ ._-])")
ANIME_ABSOLUTE_RE = re.compile(
    r"^(?P<series>.+?)\s+-\s+(?P<absolute>\d{1,4})"
    r"(?:\s+-\s+(?P<title>.*))?$"
)
ANIME_DASH_ABSOLUTE_RE = ANIME_ABSOLUTE_RE


def _release_tags(release_text: str) -> list[str]:
    value = release_text.strip(" ._-")
    return [f"release:{value}"] if value else []


def _add_truncation(parsed: ParsedName, truncated: bool) -> None:
    if truncated:
        parsed.flags.add("truncated")
        parsed.warnings.append("Filename appears visibly truncated.")


def _remove_terminal_end(remainder: str) -> tuple[str, bool]:
    marker = END_MARKER_RE.match(remainder)
    if marker is None:
        return remainder, False
    after = remainder[marker.end() :].lstrip(" ._-")
    if not after:
        return "", True
    first_date = DATE_TOKEN_RE.match(after)
    first_year = re.match(r"(?:19|20)\d{2}(?=$|[ ._-])", after)
    if first_date is not None or first_year is not None:
        return after, True
    if find_release_start(after) == 0:
        return after, True
    return remainder, False


def _consume_episode_suffix(remainder: str, parsed: ParsedName) -> str:
    remainder = remainder.strip(" ._-")
    remainder, was_end = _remove_terminal_end(remainder)
    if was_end:
        parsed.flags.add("end_marker")

    dotted_date = re.match(
        r"(?P<token>\d{4}[.-]\d{2}[.-]\d{2})(?=$|[ ._-])", remainder
    )
    numeric = re.match(r"(?P<token>\d{1,8})(?=$|[ ._-])", remainder)
    token_match = dotted_date or numeric
    if token_match is not None:
        token = token_match.group("token")
        remainder = remainder[token_match.end() :].lstrip(" ._-")
        if len(token) == 4 and token.isdigit() and 1900 <= int(token) <= 2099:
            parsed.year = int(token)
        elif is_date_token(token):
            parsed.date_token = token
            parsed.date_candidates.extend(parse_date_candidates(token))
            parsed.flags.add("date_token_unresolved")
            parsed.warnings.append(
                f"Date-like numeric token follows the episode number: {token}; "
                "metadata verification is required."
            )
        elif token.isdigit():
            parsed.numeric_suffix = token
            parsed.flags.add("numeric_suffix_unresolved")
            parsed.warnings.append(
                f"Unexpected numeric suffix: .{token}. This remains unresolved; "
                "Renamerr has not assigned it a meaning."
            )
    return remainder


def _parse_anime_absolute(
    stem: str,
    original: str,
    tags: list[str],
    truncated: bool,
    is_sidecar: bool,
) -> ParsedName | None:
    bracket = BRACKET_PREFIX_RE.match(stem)
    if bracket is not None:
        group = bracket.group("group").strip()
        rest = bracket.group("rest").strip()
        pattern = ANIME_ABSOLUTE_RE
    else:
        group = None
        rest = stem
        pattern = ANIME_DASH_ABSOLUTE_RE

    release_start = find_release_start(rest)
    identity = rest[:release_start] if release_start is not None else rest
    match = pattern.match(identity.strip(" ._-"))
    if match is None:
        return None

    raw_absolute = int(match.group("absolute"))
    # A four-digit year after a dash is not an anime episode number.
    if 1900 <= raw_absolute <= 2099:
        return None

    anime = parse_anime_filename(original)
    if anime is None or anime.absolute_episode != raw_absolute:
        return None

    series = normalise_title(anime.series)
    episode_title = normalise_title(anime.episode_title or "")
    if not series:
        return None

    parsed = ParsedName(
        kind=Kind.SIDECAR if is_sidecar else Kind.EPISODE,
        title=series,
        series=series,
        episodes=[],
        absolute=anime.absolute_episode,
        tags=tags + ([f"group:{group}"] if group else []),
        flags={"anime_candidate"},
        episode_title=episode_title or None,
        original=original,
    )
    parsed.warnings.append(
        "Absolute episode number requires a season/episode mapping."
    )
    if not episode_title:
        parsed.flags.add("episode_title_missing")
        parsed.warnings.append("Filename episode title is missing.")
    _add_truncation(parsed, truncated)
    return parsed


def _parse_episode(
    stem: str,
    original: str,
    release_text: str,
    truncated: bool,
    is_sidecar: bool,
) -> ParsedName | None:
    marker = SEASON_EPISODE_RE.search(stem)
    marker_kind = "season"
    if marker is None:
        marker = X_EPISODE_RE.search(stem)
        marker_kind = "season"
    if marker is None:
        marker = EPISODE_ONLY_RE.search(stem)
        marker_kind = "episode"
    if marker is None:
        return None

    prefix = stem[: marker.start()]
    year_matches = list(YEAR_RE.finditer(prefix))
    year: int | None = None
    if year_matches:
        year_match = year_matches[-1]
        year = int(year_match.group())
        prefix = prefix[: year_match.start()] + " " + prefix[year_match.end() :]

    series = normalise_title(prefix)
    season = int(marker.group("season")) if marker_kind == "season" else None
    episode = int(marker.group("episode"))
    episode_end = int(marker.group("end")) if marker.group("end") else None
    episodes = [episode]
    if episode_end is not None:
        episodes.append(episode_end)

    parsed = ParsedName(
        kind=Kind.SIDECAR if is_sidecar else Kind.EPISODE,
        title=series,
        year=year,
        season=season,
        episodes=episodes,
        series=series,
        tags=_release_tags(release_text),
        original=original,
    )
    if not series:
        parsed.flags.add("series_title_missing")
        parsed.warnings.append("The series title could not be identified.")
    if season is None:
        parsed.flags.add("season_missing")
        parsed.warnings.append(
            "Season is missing; Renamerr requires an explicit user season choice."
        )
    if episode_end is not None:
        if episode_end < episode:
            parsed.flags.add("invalid_episode_range")
            parsed.warnings.append("The episode range ends before it starts.")
        else:
            parsed.flags.add("multi_episode")

    remainder = stem[marker.end() :]
    remainder = _consume_episode_suffix(remainder, parsed)
    release_start = find_release_start(remainder)
    title_text = remainder[:release_start] if release_start is not None else remainder
    episode_title = normalise_title(title_text)
    parsed.episode_title = episode_title or None
    if parsed.episode_title is None and truncated:
        parsed.flags.add("episode_title_missing")
    _add_truncation(parsed, truncated)
    return parsed


def _parse_movie(
    stem: str,
    original: str,
    release_text: str,
    truncated: bool,
    is_sidecar: bool,
) -> ParsedName:
    release_start = find_release_start(stem)
    identity_end = release_start if release_start is not None else len(stem)
    identity = stem[:identity_end]
    years = list(YEAR_RE.finditer(identity))
    if not years:
        return ParsedName(
            kind=Kind.OTHER,
            title=normalise_title(identity),
            tags=_release_tags(release_text),
            flags={"identity_unresolved"},
            original=original,
            warnings=["No reliable movie year or episode marker was found."],
        )

    year_match = years[-1]
    year = int(year_match.group())
    title_text = identity[: year_match.start()]
    part = PART_RE.search(identity)
    number: str | None = None
    flags: set[str] = set()
    tags = _release_tags(release_text)
    if part is not None:
        number = part.group("number")
        flags.add("multi_part")
        tags.append(f"part:{number}")
        if part.start() < year_match.start():
            title_text = (
                identity[: part.start()] + " " + identity[part.end() : year_match.start()]
            )

    title = normalise_title(title_text)
    parsed = ParsedName(
        kind=Kind.SIDECAR if is_sidecar else Kind.MOVIE,
        title=title,
        year=year,
        number=number,
        tags=tags,
        flags=flags,
        original=original,
    )
    if not title:
        parsed.flags.add("movie_title_missing")
        parsed.warnings.append("The movie title could not be identified.")
    _add_truncation(parsed, truncated)
    return parsed


def parse_video_filename(filename: str) -> ParsedName:
    """Parse a movie, TV episode, anime candidate or subtitle sidecar conservatively."""
    tokens = tokenize_filename(filename)
    stem = tokens.stem
    bracket = BRACKET_PREFIX_RE.match(stem)
    tags: list[str] = []
    if bracket is not None:
        tags.append(f"group:{bracket.group('group').strip()}")
        stem_without_group = bracket.group("rest").strip()
    else:
        stem_without_group = stem

    episode = _parse_episode(
        stem_without_group,
        filename,
        tokens.release_text,
        tokens.truncated,
        tokens.is_sidecar,
    )
    if episode is not None:
        if tags:
            episode.tags.extend(tag for tag in tags if tag not in episode.tags)
        return episode

    anime = _parse_anime_absolute(
        stem,
        filename,
        _release_tags(tokens.release_text),
        tokens.truncated,
        tokens.is_sidecar,
    )
    if anime is not None:
        return anime

    movie = _parse_movie(
        stem_without_group,
        filename,
        tokens.release_text,
        tokens.truncated,
        tokens.is_sidecar,
    )
    movie.tags.extend(tag for tag in tags if tag not in movie.tags)
    return movie
