"""Developer-only comparison of anime filename parsers on the fixed corpus.

Run after installing the project development dependencies:
    python tools/anime_parser_bakeoff.py

This benchmark is diagnostic. It does not call metadata services, inspect media
contents, or allow technical release tags to influence identity scoring.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aniparse import parse as parse_aniparse
from anitopy import parse as parse_anitopy
from guessit import guessit

from renamerr.video import parse_video_filename

CORPUS_PATH = (
    Path(__file__).resolve().parents[1]
    / "tests"
    / "fixtures"
    / "anime_parser_corpus.json"
)


def _normalise(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return "".join(character for character in text if character.isalnum())


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def _episode_number(value: Any) -> int | None:
    value = _first(value)
    if isinstance(value, dict):
        value = value.get("number", value.get("start"))
    if isinstance(value, bool) or value is None:
        return None
    match = re.search(r"\d+", str(value))
    return int(match.group()) if match else None


def _guessit(filename: str) -> tuple[str | None, int | None, str | None]:
    result = guessit(filename, {"type": "episode", "episode_prefer_number": True})
    return (
        result.get("title"),
        _episode_number(result.get("episode")),
        result.get("episode_title"),
    )


def _anitopy(filename: str) -> tuple[str | None, int | None, str | None]:
    result = parse_anitopy(filename)
    return (
        result.get("anime_title"),
        _episode_number(result.get("episode_number")),
        result.get("episode_title"),
    )


def _aniparse(filename: str) -> tuple[str | None, int | None, str | None]:
    result = parse_aniparse(filename)
    series_entries = result.get("series") if isinstance(result, dict) else None
    series = _first(series_entries)
    if not isinstance(series, dict):
        return None, None, None
    episode = _first(series.get("episode"))
    if not isinstance(episode, dict):
        return series.get("title"), None, None
    return (
        series.get("title"),
        _episode_number(episode),
        episode.get("title"),
    )


def _renamerr(filename: str) -> tuple[str | None, int | None, str | None]:
    result = parse_video_filename(filename)
    return result.series, result.absolute, result.episode_title


PARSERS: dict[
    str, Callable[[str], tuple[str | None, int | None, str | None]]
] = {
    "guessit 4.5.5": _guessit,
    "anitopy 2.1.1": _anitopy,
    "aniparse 2.0.0": _aniparse,
    "Renamerr (selected Anitopy adapter)": _renamerr,
}


def _evaluate(
    parser: Callable[[str], tuple[str | None, int | None, str | None]],
    corpus: list[dict[str, Any]],
) -> tuple[int, int, int, int]:
    exact = series_hits = episode_hits = title_hits = 0
    for item in corpus:
        try:
            series, episode, title = parser(item["filename"])
        except Exception as exc:  # report a parser failure as a failed case
            print(f"  ERROR {item['filename']}: {type(exc).__name__}: {exc}")
            continue
        series_ok = _normalise(series) == _normalise(item["series"])
        episode_ok = episode == item["absolute"]
        title_ok = _normalise(title) == _normalise(item["episode_title"])
        series_hits += series_ok
        episode_hits += episode_ok
        title_hits += title_ok
        exact += series_ok and episode_ok and title_ok
    return exact, series_hits, episode_hits, title_hits


def main() -> int:
    import json

    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    print(f"Anime parser bake-off: {len(corpus)} fixed cases")
    print("Scoring: exact series + absolute episode + episode title (all three)")
    print()
    print(f"{'Parser':42} {'Exact':>7} {'Series':>8} {'Episode':>8} {'Title':>8}")
    print("-" * 78)
    for name, parser in PARSERS.items():
        exact, series, episode, title = _evaluate(parser, corpus)
        print(
            f"{name:42} {exact:>3}/{len(corpus):<3} "
            f"{series:>3}/{len(corpus):<3} "
            f"{episode:>3}/{len(corpus):<3} "
            f"{title:>3}/{len(corpus):<3}"
        )
    print()
    print(
        "Selection rule: choose only after reviewing per-case results; a parser "
        "must meet the 90% exact-resolution target without silently misidentifying "
        "a series or absolute episode. The current parser is shown as a baseline."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
