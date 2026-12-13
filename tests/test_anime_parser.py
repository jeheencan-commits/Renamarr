import json
from pathlib import Path

from renamerr.anime_parser import parse_anime_filename
from renamerr.parser import parse_filename
from renamerr.video import parse_video_filename


def test_selected_anitopy_adapter_returns_only_anime_identity_fields():
    parsed = parse_anime_filename(
        "[Erai-raws] Frieren - 02 - A New Journey [1080p].mkv"
    )

    assert parsed is not None
    assert parsed.series == "Frieren"
    assert parsed.absolute_episode == 2
    assert parsed.episode_title == "A New Journey"


def test_four_digit_year_after_dash_is_not_an_anime_episode():
    parsed = parse_video_filename("A Movie Title - 2020.mkv")

    assert parsed.kind.value == "movie"
    assert parsed.title == "A Movie Title"
    assert parsed.year == 2020



def test_bracketed_anime_filename_parses_absolute_number_and_group():
    parsed = parse_video_filename(
        "[SubsPlease] Frieren - 01 (1080p) [ABCD1234].mkv"
    )
    assert parsed.series == "Frieren"
    assert parsed.absolute == 1
    assert parsed.episode_title is None
    assert "group:SubsPlease" in parsed.tags
    assert "anime_candidate" in parsed.flags
    assert parsed.needs_review


def test_bracketed_anime_filename_parses_episode_title():
    parsed = parse_video_filename(
        "[Erai-raws] Frieren - 02 - A New Journey [1080p].mkv"
    )
    assert parsed.series == "Frieren"
    assert parsed.absolute == 2
    assert parsed.episode_title == "A New Journey"


def test_dash_style_anime_filename_without_release_group_is_parsed():
    parsed = parse_video_filename(
        "One Piece - 1098 - The World Shakes [1080p].mkv"
    )
    assert parsed.series == "One Piece"
    assert parsed.absolute == 1098
    assert parsed.episode_title == "The World Shakes"


def test_anime_parser_facade_exposes_absolute_episode_number():
    parsed = parse_filename("[Group] Naruto - 220 (1080p).mkv")
    assert parsed.media_type == "tv"
    assert parsed.absolute == 220
    assert parsed.needs_review


def test_standard_season_episode_filename_is_not_reclassified_as_anime():
    parsed = parse_video_filename("My Hero Academia S01E01 - Izuku Midoriya.mkv")
    assert parsed.season == 1
    assert parsed.episodes == [1]
    assert parsed.absolute is None
    assert "anime_candidate" not in parsed.flags


def test_parenthesized_resolution_is_removed_from_anime_episode_identity():
    parsed = parse_video_filename(
        "[SubsPlease] Frieren - 01 (1080p) [ABCD1234].mkv"
    )
    assert parsed.series == "Frieren"
    assert parsed.absolute == 1
    assert parsed.episode_title is None
    assert "1080p" not in (parsed.episode_title or "")


ANIME_CORPUS = json.loads(
    (Path(__file__).parent / "fixtures" / "anime_parser_corpus.json").read_text(
        encoding="utf-8"
    )
)


def test_anime_regression_corpus_resolves_at_least_ninety_percent():
    resolved = 0
    for item in ANIME_CORPUS:
        parsed = parse_video_filename(item["filename"])
        assert parsed.needs_review
        assert (
            "Absolute episode number requires a season/episode mapping."
            in parsed.warnings
        )
        if (
            parsed.kind.value == "episode"
            and parsed.series == item["series"]
            and parsed.absolute == item["absolute"]
            and parsed.episode_title == item["episode_title"]
        ):
            resolved += 1
        else:
            assert (
                "anime_candidate" in parsed.flags or parsed.kind.value == "episode"
            ), item["filename"]
    assert resolved / len(ANIME_CORPUS) >= 0.9
