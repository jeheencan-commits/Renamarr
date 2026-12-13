"""Narrow adapter for the selected anime filename parser.

Anitopy is used only after Renamerr's conservative anime-candidate prefilter.
Only series identity, absolute episode number, and episode title are consumed;
release and technical metadata are deliberately ignored.
"""

from __future__ import annotations

from dataclasses import dataclass

import anitopy


@dataclass(frozen=True, slots=True)
class AnimeFilename:
    series: str
    absolute_episode: int
    episode_title: str | None


def parse_anime_filename(filename: str) -> AnimeFilename | None:
    """Parse an anime filename into the small identity shape used by Renamerr."""
    result = anitopy.parse(filename)
    if not isinstance(result, dict):
        return None

    series = result.get("anime_title")
    episode_number = result.get("episode_number")
    if not isinstance(series, str) or not series.strip():
        return None
    if isinstance(episode_number, bool) or episode_number is None:
        return None

    number_text = str(episode_number).strip()
    if not number_text.isdigit():
        return None
    absolute_episode = int(number_text)
    if absolute_episode < 1:
        return None

    episode_title = result.get("episode_title")
    if not isinstance(episode_title, str) or not episode_title.strip():
        episode_title = None

    return AnimeFilename(
        series=series.strip(),
        absolute_episode=absolute_episode,
        episode_title=episode_title.strip() if episode_title else None,
    )
