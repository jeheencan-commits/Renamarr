from pathlib import Path

from renamerr.match.episode import resolve_episode
from renamerr.metadata import EpisodeDetails, EpisodeGroup, SeasonInfo
from renamerr.models import Confidence, Kind, ParsedName


def _episode(season, number, name=None):
    return EpisodeDetails(
        "TMDb", 42, season, number, name or f"Episode {number}",
        f"2010-01-{number:02d}",
    )


def _season(number, episodes):
    return SeasonInfo(
        "TMDb", 42, number, f"Season {number}", None, len(episodes), tuple(episodes)
    )


def _parsed(absolute):
    return ParsedName(
        Kind.EPISODE, "Anime Series", absolute=absolute, original="Anime Series - 3.mkv"
    )


def test_tmdb_absolute_group_maps_absolute_episode_to_canonical_season_episode():
    group = EpisodeGroup(
        "absolute-1",
        "Absolute",
        1,
        (
            _episode(1, 1, "Start"),
            _episode(1, 2, "Next"),
            _episode(2, 1, "Later"),
        ),
        group_type=2,
    )
    result = resolve_episode(_parsed(3), [], episode_groups=[group])

    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert result.selected.episodes[0].episode_number == 1


def test_absolute_fallback_counts_regular_episodes_and_excludes_specials():
    seasons = [
        _season(0, [_episode(0, 1, "Special")]),
        _season(1, [_episode(1, 1), _episode(1, 2)]),
        _season(2, [_episode(2, 1)]),
    ]
    result = resolve_episode(_parsed(3), seasons)

    assert result.confidence == Confidence.YELLOW
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert result.selected.episodes[0].episode_number == 1
    assert "excluding Specials" in result.reasons[0]
    assert "Explicit user confirmation is required." in result.reasons[0]


def test_conflicting_absolute_groups_require_user_choice():
    first = EpisodeGroup(
        "absolute-a", "Absolute A", 1, (_episode(1, 1),), group_type=2
    )
    second = EpisodeGroup(
        "absolute-b", "Absolute B", 1, (_episode(2, 1),), group_type=2
    )
    result = resolve_episode(_parsed(1), [], episode_groups=[first, second])

    assert result.confidence == Confidence.YELLOW
    assert result.selected is None
    assert {candidate.season_number for candidate in result.candidates} == {1, 2}


def test_user_selected_absolute_group_resolves_ambiguity():
    first = EpisodeGroup(
        "absolute-a", "Absolute A", 1, (_episode(1, 1),), group_type=2
    )
    second = EpisodeGroup(
        "absolute-b", "Absolute B", 1, (_episode(2, 1),), group_type=2
    )
    result = resolve_episode(
        _parsed(1),
        [],
        episode_groups=[first, second],
        selected_episode_group="absolute-b",
        source_path=Path("episode.mkv"),
    )

    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert result.source_path == Path("episode.mkv")


def test_non_absolute_tmdb_groups_are_ignored_and_fallback_requires_review():
    dvd = EpisodeGroup(
        "dvd", "DVD order", 1, (_episode(2, 1),), group_type=3
    )
    seasons = [_season(1, [_episode(1, 1)]), _season(2, [_episode(2, 1)])]
    result = resolve_episode(_parsed(2), seasons, episode_groups=[dvd])

    assert result.confidence == Confidence.YELLOW
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert "Explicit user confirmation is required." in result.reasons[0]


def test_absolute_episode_outside_available_group_is_red():
    group = EpisodeGroup(
        "absolute-1", "Absolute", 1, (_episode(1, 1),), group_type=2
    )
    result = resolve_episode(_parsed(99), [], episode_groups=[group])
    assert result.confidence == Confidence.RED
    assert result.selected is None


def test_absolute_episode_outside_regular_season_count_is_red():
    seasons = [_season(1, [_episode(1, 1)])]
    result = resolve_episode(_parsed(2), seasons)
    assert result.confidence == Confidence.RED
    assert result.selected is None
