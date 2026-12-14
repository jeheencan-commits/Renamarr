import json
from pathlib import Path

import httpx
import pytest

from renamerr.transport import RateLimiter
from renamerr.metadata import MediaCandidate, rank_candidates
from renamerr.providers.tmdb import MetadataProviderError, TMDbProvider


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_tmdb_movie_search_returns_ranked_candidates_without_auto_selecting() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/search/movie"
        assert request.url.params["query"] == "Snowpiercer"
        assert request.url.params["year"] == "2013"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 99,
                        "title": "Snowpiercer",
                        "original_title": "Snowpiercer",
                        "release_date": "2013-08-01",
                        "overview": "A train travels through a frozen world.",
                        "original_language": "en",
                        "poster_path": "/poster.jpg",
                    },
                    {
                        "id": 100,
                        "title": "Snowpiercer: The Series",
                        "original_title": "Snowpiercer",
                        "release_date": "2020-01-01",
                    },
                ]
            },
        )

    client = _client(handler)
    with TMDbProvider("test-token", client=client) as provider:
        results = provider.search("movie", "Snowpiercer", 2013)

    assert len(results) == 2
    assert results[0].provider_id == 99
    assert results[0].year == 2013
    assert results[0].match_score == 100
    assert "Year matches" in results[0].match_reasons
    assert results[0].poster_path == "https://image.tmdb.org/t/p/w342/poster.jpg"
    assert all(item.provider == "TMDb" for item in results)


def test_tmdb_tv_search_uses_first_air_date_year() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/search/tv"
        assert request.url.params["first_air_date_year"] == "2016"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 42,
                        "name": "Signal",
                        "original_name": "Signal",
                        "first_air_date": "2016-01-22",
                    }
                ]
            },
        )

    with TMDbProvider("token", client=_client(handler)) as provider:
        results = provider.search("tv", "Signal", 2016)

    assert results[0].title == "Signal"
    assert results[0].year == 2016
    assert results[0].media_type == "tv"


def test_tmdb_season_lookup_returns_sorted_unique_seasons() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42"
        assert request.headers["Authorization"] == "Bearer token"
        return httpx.Response(
            200,
            json={
                "seasons": [
                    {
                        "season_number": 2,
                        "name": "Season 2",
                        "air_date": "2017-03-11",
                        "episode_count": 16,
                    },
                    {"season_number": 0, "name": "Specials", "episode_count": 1},
                    {
                        "season_number": 1,
                        "name": "Season 1",
                        "air_date": "2016-01-22",
                        "episode_count": 16,
                    },
                    {"season_number": 1, "name": "Duplicate", "episode_count": 99},
                ]
            },
        )

    with TMDbProvider("token", client=_client(handler)) as provider:
        seasons = provider.get_seasons(42)

    assert [season.season_number for season in seasons] == [0, 1, 2]
    assert seasons[1].air_date == "2016-01-22"
    assert seasons[1].episode_count == 16


def test_tmdb_season_lookup_rejects_unexpected_payload() -> None:
    with TMDbProvider("token", client=_client(lambda _: httpx.Response(200, json={}))) as provider:
        with pytest.raises(MetadataProviderError, match="unexpected season list"):
            provider.get_seasons(42)


def test_tmdb_episode_lookup_returns_exact_episode_details() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42/season/1/episode/4"
        assert request.headers["Authorization"] == "Bearer token"
        return httpx.Response(
            200,
            json={
                "name": "The Spanish Prisoner",
                "season_number": 1,
                "episode_number": 4,
                "air_date": "2026-04-12",
                "overview": "The crew faces a difficult choice.",
                "still_path": "/still.jpg",
            },
        )

    with TMDbProvider("token", client=_client(handler)) as provider:
        episode = provider.get_episode(42, 1, 4)

    assert episode.name == "The Spanish Prisoner"
    assert episode.air_date == "2026-04-12"
    assert episode.still_path == "https://image.tmdb.org/t/p/w342/still.jpg"


def test_tmdb_episode_lookup_reports_missing_episode() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"status_message": "Not found"})

    with TMDbProvider("token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="does not list that season"):
            provider.get_episode(42, 1, 99)


def test_tmdb_episode_lookup_rejects_mismatched_response_numbers() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"name": "Wrong episode", "season_number": 2, "episode_number": 3},
        )

    with TMDbProvider("token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="unexpected episode details"):
            provider.get_episode(42, 1, 3)


def test_tmdb_authentication_error_is_explained() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"status_message": "Invalid token"})

    with TMDbProvider("bad-token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="rejected the access token"):
            provider.search("movie", "Alfie", 1966)


def test_provider_rejects_unsupported_media_type_and_blank_title() -> None:
    with TMDbProvider("token", client=_client(lambda _: httpx.Response(200, json={}))) as provider:
        with pytest.raises(ValueError, match="only 'movie' or 'tv'"):
            provider.search("book", "Some book")
        with pytest.raises(ValueError, match="non-empty title"):
            provider.search("movie", "  ")


def test_candidate_ranking_uses_title_and_year_as_evidence() -> None:
    candidates = [
        MediaCandidate("TMDb", 1, "movie", "Alfie", 1966),
        MediaCandidate("TMDb", 2, "movie", "Alfie", 2004),
        MediaCandidate("TMDb", 3, "movie", "Alfred", 1966),
    ]
    ranked = rank_candidates("Alfie", 1966, candidates)
    assert [candidate.provider_id for candidate in ranked] == [1, 3, 2]
    assert ranked[0].match_score == 100
    assert "Year differs by 38" in ranked[2].match_reasons


def test_tmdb_movie_lookup_returns_full_selected_movie_details() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/movie/99"
        assert request.headers["Authorization"] == "Bearer token"
        return httpx.Response(
            200,
            json={
                "id": 99,
                "title": "Snowpiercer",
                "original_title": "Snowpiercer",
                "release_date": "2013-08-01",
                "overview": "A train travels through a frozen world.",
                "poster_path": "/poster.jpg",
            },
        )

    with TMDbProvider("token", client=_client(handler)) as provider:
        movie = provider.get_movie(99)

    assert movie.movie_id == 99
    assert movie.title == "Snowpiercer"
    assert movie.release_date == "2013-08-01"
    assert movie.poster_path == "https://image.tmdb.org/t/p/w342/poster.jpg"


def test_tmdb_movie_lookup_rejects_wrong_movie_response() -> None:
    with TMDbProvider(
        "token",
        client=_client(lambda _: httpx.Response(200, json={"id": 100, "title": "Wrong"})),
    ) as provider:
        with pytest.raises(MetadataProviderError, match="unexpected movie details"):
            provider.get_movie(99)


def test_tmdb_shared_signal_search_keeps_both_years_for_review() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["language"] == "en-US"
        fixture = Path(__file__).parent / "fixtures" / "tmdb" / "signal_search.json"
        return httpx.Response(200, json=json.loads(fixture.read_text(encoding="utf-8")))

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        results = provider.search("tv", "Signal")

    assert [candidate.provider_id for candidate in results] == [42, 43]
    assert all(candidate.match_score == 80 for candidate in results)


def test_tmdb_season_details_derive_year_from_earliest_episode() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42/season/2"
        assert request.url.params["language"] == "en-US"
        return httpx.Response(
            200,
            json={
                "name": "Season 2",
                "air_date": "2017-03-12",
                "episode_count": 2,
                "episodes": [
                    {
                        "season_number": 2,
                        "episode_number": 2,
                        "name": "Second",
                        "air_date": "2017-03-19",
                    },
                    {
                        "season_number": 2,
                        "episode_number": 1,
                        "name": "First",
                        "air_date": "2017-03-11",
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        season = provider.get_season(42, 2)

    assert season.season_year == 2017
    assert season.air_date == "2017-03-11"
    assert [episode.episode_number for episode in season.episodes] == [2, 1]


def test_tmdb_episode_group_endpoints_return_ordered_groups() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/tv/42/episode_groups":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "group-b",
                            "name": "Alternate order",
                            "group_count": 1,
                            "episode_count": 1,
                            "type": 1,
                        }
                    ]
                },
            )
        assert request.url.path == "/3/tv/episode_group/group-b"
        return httpx.Response(
            200,
            json={
                "name": "Alternate order",
                "groups": [
                    {
                        "name": "Second group",
                        "order": 2,
                        "episodes": [
                            {
                                "season_number": 1,
                                "episode_number": 2,
                                "name": "Second episode",
                            }
                        ],
                    },
                    {
                        "name": "First group",
                        "order": 1,
                        "episodes": [
                            {
                                "season_number": 1,
                                "episode_number": 1,
                                "name": "First episode",
                            }
                        ],
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        summaries = provider.get_episode_groups(42)
        groups = provider.get_episode_group(summaries[0].group_id, series_id=42)

    assert summaries[0].group_id == "group-b"
    assert [group.order for group in groups] == [1, 2]
    assert groups[0].episodes[0].name == "First episode"


def test_tmdb_show_details_include_status_and_seasons() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42"
        assert request.url.params["language"] == "en-US"
        return httpx.Response(
            200,
            json={
                "id": 42,
                "name": "Signal",
                "first_air_date": "2016-01-22",
                "status": "Ended",
                "seasons": [
                    {
                        "season_number": 2,
                        "name": "Season 2",
                        "air_date": "2017-03-11",
                        "episode_count": 16,
                    },
                    {
                        "season_number": 1,
                        "name": "Season 1",
                        "air_date": "2016-01-22",
                        "episode_count": 16,
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        show = provider.get_show(42)

    assert show.title == "Signal"
    assert show.status == "Ended"
    assert [season.season_number for season in show.seasons] == [1, 2]



def test_tmdb_absolute_episode_group_helper_fetches_only_type_two_groups():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/tv/42/episode_groups":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "absolute-1", "name": "Absolute", "type": 2,
                            "group_count": 1, "episode_count": 2,
                        },
                        {
                            "id": "dvd-1", "name": "DVD order", "type": 3,
                            "group_count": 1, "episode_count": 2,
                        },
                    ]
                },
            )
        if request.url.path == "/3/tv/episode_group/absolute-1":
            return httpx.Response(
                200,
                json={
                    "name": "Absolute",
                    "groups": [{
                        "name": "Season 1",
                        "order": 1,
                        "episodes": [
                            {
                                "name": "Episode 1", "episode_number": 1,
                                "season_number": 1, "air_date": "2020-01-01",
                            },
                            {
                                "name": "Episode 2", "episode_number": 2,
                                "season_number": 1, "air_date": "2020-01-08",
                            },
                        ],
                    }],
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    with TMDbProvider("token", client=_client(handler)) as provider:
        groups = provider.get_absolute_episode_groups(42)

    assert len(groups) == 1
    assert groups[0].group_id == "absolute-1"
    assert groups[0].group_type == 2
    assert [episode.episode_number for episode in groups[0].episodes] == [1, 2]


def test_tmdb_episode_group_rejects_an_episode_that_would_shift_absolute_order():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/tv/episode_group/absolute-1":
            return httpx.Response(
                200,
                json={
                    "name": "Absolute",
                    "groups": [{
                        "name": "Season 1",
                        "order": 1,
                        "episodes": [
                            {
                                "name": "Episode 1",
                                "episode_number": 1,
                                "season_number": 1,
                            },
                            {
                                "name": "",
                                "episode_number": 2,
                                "season_number": 1,
                            },
                            {
                                "name": "Episode 3",
                                "episode_number": 3,
                                "season_number": 1,
                            },
                        ],
                    }],
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    with TMDbProvider("token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="incomplete episode entry"):
            provider.get_episode_group("absolute-1", series_id=42, group_type=2)


def test_tmdb_episode_group_rejects_duplicate_group_order_values():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/tv/episode_group/absolute-1":
            return httpx.Response(
                200,
                json={
                    "name": "Absolute",
                    "groups": [
                        {
                            "name": "Part A",
                            "order": 1,
                            "episodes": [{
                                "name": "Episode 1",
                                "episode_number": 1,
                                "season_number": 1,
                            }],
                        },
                        {
                            "name": "Part B",
                            "order": 1,
                            "episodes": [{
                                "name": "Episode 2",
                                "episode_number": 2,
                                "season_number": 1,
                            }],
                        },
                    ],
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    with TMDbProvider("token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="duplicate episode-group ordering"):
            provider.get_episode_group("absolute-1", series_id=42, group_type=2)


def test_tmdb_absolute_group_rejects_episode_count_mismatch():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/3/tv/42/episode_groups":
            return httpx.Response(
                200,
                json={
                    "results": [{
                        "id": "absolute-1",
                        "name": "Absolute",
                        "type": 2,
                        "group_count": 1,
                        "episode_count": 3,
                    }],
                },
            )
        if request.url.path == "/3/tv/episode_group/absolute-1":
            return httpx.Response(
                200,
                json={
                    "name": "Absolute",
                    "groups": [{
                        "name": "Season 1",
                        "order": 1,
                        "episodes": [
                            {
                                "name": "Episode 1",
                                "episode_number": 1,
                                "season_number": 1,
                            },
                            {
                                "name": "Episode 2",
                                "episode_number": 2,
                                "season_number": 1,
                            },
                        ],
                    }],
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    with TMDbProvider("token", client=_client(handler)) as provider:
        with pytest.raises(MetadataProviderError, match="incomplete Absolute episode-group data"):
            provider.get_absolute_episode_groups(42)


def test_tmdb_season_rejects_malformed_episode_instead_of_dropping_it():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42/season/1"
        return httpx.Response(
            200,
            json={
                "episode_count": 2,
                "episodes": [
                    {
                        "season_number": 1,
                        "episode_number": 1,
                        "name": "Episode 1",
                    },
                    {
                        "season_number": 1,
                        "episode_number": 2,
                        "name": "",
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        with pytest.raises(MetadataProviderError, match="incomplete season episode entry"):
            provider.get_season(42, 1)


def test_tmdb_season_rejects_episode_count_mismatch():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42/season/1"
        return httpx.Response(
            200,
            json={
                "episode_count": 3,
                "episodes": [
                    {
                        "season_number": 1,
                        "episode_number": 1,
                        "name": "Episode 1",
                    },
                    {
                        "season_number": 1,
                        "episode_number": 2,
                        "name": "Episode 2",
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        with pytest.raises(MetadataProviderError, match="season episode count"):
            provider.get_season(42, 1)


def test_tmdb_regular_season_rejects_episode_numbering_gaps():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/tv/42/season/1"
        return httpx.Response(
            200,
            json={
                "episode_count": 2,
                "episodes": [
                    {
                        "season_number": 1,
                        "episode_number": 1,
                        "name": "Episode 1",
                    },
                    {
                        "season_number": 1,
                        "episode_number": 3,
                        "name": "Episode 3",
                    },
                ],
            },
        )

    with TMDbProvider(
        "token", client=_client(handler), rate_limiter=RateLimiter(0)
    ) as provider:
        with pytest.raises(MetadataProviderError, match="gap in regular-season"):
            provider.get_season(42, 1)
