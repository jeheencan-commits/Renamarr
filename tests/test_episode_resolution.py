from datetime import date
from pathlib import Path

from renamerr.match.episode import (
    mark_duplicate_episode_resolutions,
    resolve_episode,
)
from renamerr.metadata import (
    EpisodeDetails,
    SeasonInfo,
)
from renamerr.models import Confidence, Kind, ParsedName


def _episode(
    number: int, air_date: str, name: str | None = None, series_id: int = 42
) -> EpisodeDetails:
    return EpisodeDetails(
        "TMDb", series_id, 2, number, name or f"Episode {number}", air_date
    )


def _season(
    number: int, episodes: list[EpisodeDetails], name: str | None = None
) -> SeasonInfo:
    return SeasonInfo(
        "TMDb",
        42,
        number,
        name or f"Season {number}",
        min((item.air_date for item in episodes if item.air_date), default=None),
        len(episodes),
        tuple(
            EpisodeDetails(
                item.provider,
                item.series_id,
                number,
                item.episode_number,
                item.name,
                item.air_date,
                item.overview,
                item.still_path,
            )
            for item in episodes
        ),
    )


def test_seasonless_episode_uses_season_one_only_as_yellow_fallback() -> None:
    parsed = ParsedName(Kind.EPISODE, "Signal", None, None, [1])
    seasons = [
        _season(1, [_episode(1, "2016-03-04")]),
        _season(2, [_episode(1, "2017-03-04")]),
    ]

    result = resolve_episode(parsed, seasons)

    assert result.confidence == Confidence.YELLOW
    assert result.selected is not None
    assert result.selected.season_number == 1
    assert "review is required" in result.reasons[0]


def test_seasonless_episode_is_resolved_by_unique_air_date() -> None:
    parsed = ParsedName(
        Kind.EPISODE,
        "Signal",
        None,
        None,
        [13],
        date_candidates=[date(2016, 3, 11)],
    )
    seasons = [
        _season(1, [_episode(13, "2016-03-04")]),
        _season(2, [_episode(13, "2016-03-11")]),
    ]

    result = resolve_episode(parsed, seasons)

    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert result.selected.episodes[0].air_date == "2016-03-11"


def test_two_date_interpretations_matching_different_episodes_stay_ambiguous() -> None:
    parsed = ParsedName(
        Kind.EPISODE,
        "Signal",
        None,
        None,
        [13],
        date_candidates=[date(2016, 3, 4), date(2004, 3, 16)],
    )
    seasons = [
        _season(1, [_episode(13, "2016-03-04")]),
        _season(2, [_episode(13, "2004-03-16")]),
    ]

    result = resolve_episode(parsed, seasons)

    assert result.confidence == Confidence.YELLOW
    assert result.selected is None
    assert {candidate.season_number for candidate in result.candidates} == {1, 2}


def test_explicit_season_and_episode_resolve_green() -> None:
    parsed = ParsedName(Kind.EPISODE, "Signal", None, 2, [13])
    seasons = [_season(2, [_episode(13, "2016-03-11")])]

    result = resolve_episode(parsed, seasons)

    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2


def test_multi_episode_range_expands_to_each_episode() -> None:
    parsed = ParsedName(Kind.EPISODE, "Signal", None, 2, [1, 3])
    seasons = [
        _season(
            2,
            [
                _episode(1, "2016-03-04"),
                _episode(2, "2016-03-05"),
                _episode(3, "2016-03-11"),
            ],
        )
    ]

    result = resolve_episode(parsed, seasons)

    assert result.selected is not None
    assert [episode.episode_number for episode in result.selected.episodes] == [1, 2, 3]
    assert result.selected.season_year == 2016


def test_one_day_air_date_difference_is_yellow() -> None:
    parsed = ParsedName(
        Kind.EPISODE,
        "Signal",
        None,
        None,
        [13],
        date_candidates=[date(2016, 3, 4)],
    )
    seasons = [_season(1, [_episode(13, "2016-03-05")])]

    result = resolve_episode(parsed, seasons)

    assert result.confidence == Confidence.YELLOW
    assert result.selected is not None
    assert "one day" in result.reasons[0]


def test_explicit_user_season_selection_wins_over_seasonless_ambiguity() -> None:
    parsed = ParsedName(Kind.EPISODE, "Signal", None, None, [1])
    seasons = [
        _season(1, [_episode(1, "2016-03-04")]),
        _season(2, [_episode(1, "2017-03-04")]),
    ]

    result = resolve_episode(parsed, seasons, selected_season=2)

    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2


def test_duplicate_episode_mappings_mark_all_files_red() -> None:
    parsed = ParsedName(Kind.EPISODE, "Signal", None, 2, [13])
    season = _season(2, [_episode(13, "2016-03-11")])
    first = resolve_episode(parsed, [season], source_path=Path("first.mkv"))
    second = resolve_episode(parsed, [season], source_path=Path("second.mkv"))

    checked = mark_duplicate_episode_resolutions([first, second])

    assert all(item.confidence == Confidence.RED for item in checked)
    assert all(item.duplicate for item in checked)
    assert all("Duplicate episode mapping" in item.reasons[-1] for item in checked)
