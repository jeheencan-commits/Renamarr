from pathlib import Path

import httpx

from renamerr.match.episode import resolve_episode
from renamerr.metadata import EpisodeDetails, EpisodeGroup, SeasonInfo
from renamerr.models import Confidence, Kind, ParsedName
from renamerr.providers.tmdb import TMDbProvider
from renamerr.video import parse_video_filename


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


def test_tmdb_provider_to_anime_absolute_mapping_integration():
    requested_group_details = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/3/tv/42":
            return httpx.Response(
                200,
                json={
                    "seasons": [
                        {"season_number": 1, "name": "Season 1", "episode_count": 2},
                        {"season_number": 2, "name": "Season 2", "episode_count": 1},
                    ]
                },
            )
        if path == "/3/tv/42/season/1":
            return httpx.Response(
                200,
                json={
                    "name": "Season 1",
                    "episode_count": 2,
                    "episodes": [
                        {"season_number": 1, "episode_number": 1, "name": "Episode 1"},
                        {"season_number": 1, "episode_number": 2, "name": "Episode 2"},
                    ],
                },
            )
        if path == "/3/tv/42/season/2":
            return httpx.Response(
                200,
                json={
                    "name": "Season 2",
                    "episode_count": 1,
                    "episodes": [
                        {"season_number": 2, "episode_number": 1, "name": "Episode 3"},
                    ],
                },
            )
        if path == "/3/tv/42/episode_groups":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "absolute-order",
                            "name": "Absolute",
                            "type": 2,
                            "group_count": 2,
                            "episode_count": 3,
                        },
                        {
                            "id": "dvd-order",
                            "name": "DVD order",
                            "type": 3,
                            "group_count": 1,
                            "episode_count": 3,
                        },
                    ]
                },
            )
        if path == "/3/tv/episode_group/absolute-order":
            requested_group_details.append(path)
            return httpx.Response(
                200,
                json={
                    "name": "Absolute",
                    "groups": [
                        {
                            "name": "Season 1",
                            "order": 1,
                            "episodes": [
                                {"season_number": 1, "episode_number": 1, "name": "Episode 1"},
                                {"season_number": 1, "episode_number": 2, "name": "Episode 2"},
                            ],
                        },
                        {
                            "name": "Season 2",
                            "order": 2,
                            "episodes": [
                                {"season_number": 2, "episode_number": 1, "name": "Episode 3"},
                            ],
                        },
                    ],
                },
            )
        raise AssertionError(f"Unexpected TMDb request: {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TMDbProvider("test-token", client=client) as provider:
        summaries = provider.get_seasons(42)
        seasons = [
            provider.get_season(42, summary.season_number)
            for summary in summaries
        ]
        groups = provider.get_absolute_episode_groups(42)

    parsed = parse_video_filename("Naruto - 03 - Episode 3.mkv")
    result = resolve_episode(parsed, seasons, episode_groups=groups)

    assert requested_group_details == ["/3/tv/episode_group/absolute-order"]
    assert result.confidence == Confidence.GREEN
    assert result.selected is not None
    assert result.selected.season_number == 2
    assert result.selected.episodes[0].episode_number == 1


def test_absolute_mapping_rejects_gapped_group_order_values():
    groups = [
        EpisodeGroup("absolute-gap", "Part 1", 1, (_episode(1, 1),), group_type=2),
        EpisodeGroup("absolute-gap", "Part 3", 3, (_episode(2, 1),), group_type=2),
    ]
    result = resolve_episode(_parsed(2), [], episode_groups=groups)

    assert result.confidence == Confidence.RED
    assert result.selected is None
    assert "missing or invalid group ordering" in result.reasons[0]


def test_absolute_mapping_rejects_duplicate_canonical_episode_coordinates():
    groups = [
        EpisodeGroup(
            "absolute-duplicate", "Part 1", 1, (_episode(1, 1),), group_type=2
        ),
        EpisodeGroup(
            "absolute-duplicate", "Part 2", 2, (_episode(1, 1),), group_type=2
        ),
    ]
    result = resolve_episode(_parsed(2), [], episode_groups=groups)

    assert result.confidence == Confidence.RED
    assert result.selected is None
    assert "duplicate episode coordinates" in result.reasons[0]


def test_absolute_mapping_rejects_empty_group_parts():
    groups = [
        EpisodeGroup("absolute-empty", "Part 1", 1, (_episode(1, 1),), group_type=2),
        EpisodeGroup("absolute-empty", "Part 2", 2, (), group_type=2),
    ]
    result = resolve_episode(_parsed(2), [], episode_groups=groups)

    assert result.confidence == Confidence.RED
    assert result.selected is None
    assert "contains an empty group" in result.reasons[0]


def test_absolute_mapping_rejects_missing_group_order_without_crashing():
    groups = [
        EpisodeGroup(
            "absolute-missing-order", "Part 1", None, (_episode(1, 1),), group_type=2
        ),
    ]
    result = resolve_episode(_parsed(1), [], episode_groups=groups)

    assert result.confidence == Confidence.RED
    assert result.selected is None
    assert "missing or invalid group order" in result.reasons[0]


def test_absolute_mapping_rejects_mixed_series_ids():
    groups = [
        EpisodeGroup(
            "absolute-mixed-series",
            "Part 1",
            1,
            (
                _episode(1, 1),
                EpisodeDetails("TMDb", 99, 1, 2, "Wrong series", "2010-01-02"),
            ),
            group_type=2,
        ),
    ]
    result = resolve_episode(_parsed(2), [], episode_groups=groups)

    assert result.confidence == Confidence.RED
    assert result.selected is None
    assert "mixes series identities" in result.reasons[0]
