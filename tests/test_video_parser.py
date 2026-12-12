from datetime import date

import pytest

from renamerr.models import Kind
from renamerr.tokens import (
    find_release_start,
    normalise_title,
    parse_date_token,
    tokenize_filename,
)
from renamerr.video import parse_video_filename
from tests.fixtures.parser_regression_corpus import MOVIE_FILENAMES, TV_FILENAMES


@pytest.mark.parametrize("filename", MOVIE_FILENAMES)
def test_normalized_parser_recognizes_all_owner_movie_examples(filename: str) -> None:
    parsed = parse_video_filename(filename)
    assert parsed.kind == Kind.MOVIE
    assert parsed.title
    assert parsed.year is not None


@pytest.mark.parametrize("filename", TV_FILENAMES)
def test_normalized_parser_recognizes_all_owner_tv_examples(filename: str) -> None:
    parsed = parse_video_filename(filename)
    assert parsed.kind == Kind.EPISODE
    assert parsed.title
    assert parsed.episodes


def test_tokenizer_removes_extension_and_placeholder_suffix() -> None:
    parsed = tokenize_filename("Film (2020) WEB-DL-2160p (mkv)")
    assert parsed.stem == "Film (2020) WEB-DL-2160p"
    assert parsed.extension == ""
    assert parsed.release_text == "WEB-DL-2160p"


def test_tokenizer_removes_sidecar_language_and_forced_qualifiers() -> None:
    parsed = tokenize_filename("Film (2020).en.forced.srt")
    assert parsed.stem == "Film (2020)"
    assert parsed.is_sidecar
    assert parsed.extension == ".srt"


def test_release_token_detection_and_unicode_title_normalization() -> None:
    assert find_release_start("Episode.Title.1080p.WEB-DL") == 13
    assert normalise_title("Boiúna.and.the.Sea") == "Boiúna and the Sea"


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("160304", date(2016, 3, 4)),
        ("20160304", date(2016, 3, 4)),
        ("2016.03.04", date(2016, 3, 4)),
        ("2016-03-04", date(2016, 3, 4)),
        ("991332", None),
    ],
)
def test_date_tokens_are_candidates_not_confirmed_metadata(
    token: str, expected: date | None
) -> None:
    assert parse_date_token(token) == expected


SYNTHETIC_CASES = [
    ("The Matrix (1999).mkv", Kind.MOVIE, "The Matrix", 1999, None, None, None),
    (
        "2001.A.Space.Odyssey.1968.mkv",
        Kind.MOVIE,
        "2001 A Space Odyssey",
        1968,
        None,
        None,
        None,
    ),
    ("Film.Part.1.(2020).mkv", Kind.MOVIE, "Film", 2020, None, None, "1"),
    (
        "Film.(2020).Part.2.WEB-DL.1080p.mkv",
        Kind.MOVIE,
        "Film",
        2020,
        None,
        None,
        "2",
    ),
    (
        "Show.S01E01-E03.Pilot.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1, 3],
        None,
    ),
    (
        "Show.1x02.Second.Episode.WEBRip.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [2],
        None,
    ),
    (
        "Show.E04.160304.HDTV.mkv",
        Kind.EPISODE,
        "Show",
        None,
        None,
        [4],
        None,
    ),
    (
        "Show.S02E02.20160304.HDTV.mkv",
        Kind.EPISODE,
        "Show",
        None,
        2,
        [2],
        None,
    ),
    (
        "Show.S02E02.2016.1080p.mkv",
        Kind.EPISODE,
        "Show",
        2016,
        2,
        [2],
        None,
    ),
    (
        "Show.S02E03.END.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        2,
        [3],
        None,
    ),
    (
        "Show.S01E01.End.of.the.World.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01.The.End.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "[Fansub] Anime.Name - 01 - Pilot [1080p].mkv",
        Kind.EPISODE,
        "Anime Name",
        None,
        None,
        [],
        None,
    ),
    (
        "Film (2020).en.forced.srt",
        Kind.SIDECAR,
        "Film",
        2020,
        None,
        None,
        None,
    ),
    (
        "Film.2020.WEB-DL.2160p.HDR10.DDP5.1.x265-GROUP.mkv",
        Kind.MOVIE,
        "Film",
        2020,
        None,
        None,
        None,
    ),
    (
        "Series.Name.S01E01.1080p.WEB-DL.DDP5.1.H.264-GROUP.mkv",
        Kind.EPISODE,
        "Series Name",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01.Episode.Title.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01-E02.Multi.Part.1080p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1, 2],
        None,
    ),
    (
        "Show.S01E01.2016.03.04.WEBRip.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01.2.720p.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "The 40 Year Old Virgin (2005).mkv",
        Kind.MOVIE,
        "The 40 Year Old Virgin",
        2005,
        None,
        None,
        None,
    ),
    ("1917 (2019).mkv", Kind.MOVIE, "1917", 2019, None, None, None),
    ("Movie (2020) (mkv)", Kind.MOVIE, "Movie", 2020, None, None, None),
    (
        "[Group] Show.S01E01.Pilot [1080p].mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show_S01_E01_Pilot.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show - S01E01 - Pilot.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01.END.160304.HDTV.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01-E04.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1, 4],
        None,
    ),
    (
        "Show.1x01-03.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1, 3],
        None,
    ),
    (
        "Show.S01E01.2020",
        Kind.EPISODE,
        "Show",
        2020,
        1,
        [1],
        None,
    ),
    (
        "Show.S01E01.2016-03-04",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    ("Show.E01", Kind.EPISODE, "Show", None, None, [1], None),
    ("Show.S01E01", Kind.EPISODE, "Show", None, 1, [1], None),
    (
        "Show.S01E01.Pilot.mkv",
        Kind.EPISODE,
        "Show",
        None,
        1,
        [1],
        None,
    ),
    (
        "Film Part 1 (2020)",
        Kind.MOVIE,
        "Film",
        2020,
        None,
        None,
        "1",
    ),
    (
        "[SubsPlease] Anime 2 - 01 - Pilot [1080p].mkv",
        Kind.EPISODE,
        "Anime 2",
        None,
        None,
        [],
        None,
    ),
    (
        "Movie 2020",
        Kind.MOVIE,
        "Movie",
        2020,
        None,
        None,
        None,
    ),
]


@pytest.mark.parametrize(
    ("filename", "kind", "title", "year", "season", "episodes", "number"),
    SYNTHETIC_CASES,
)
def test_synthetic_parser_cases(
    filename: str,
    kind: Kind,
    title: str,
    year: int | None,
    season: int | None,
    episodes: list[int] | None,
    number: str | None,
) -> None:
    parsed = parse_video_filename(filename)
    assert parsed.kind == kind, filename
    assert parsed.title == title, filename
    assert parsed.year == year, filename
    assert parsed.season == season, filename
    if episodes is not None:
        assert parsed.episodes == episodes, filename
    assert parsed.number == number, filename


def test_date_token_is_unresolved_until_metadata_verifies_it() -> None:
    parsed = parse_video_filename("Signal.E13.160304.HDTV.H264.1080p-Rumors")
    assert parsed.date_token == "160304"
    assert parsed.date_candidates == [date(2016, 3, 4), date(2004, 3, 16)]
    assert "date_token_unresolved" in parsed.flags
    assert parsed.needs_review


def test_end_word_in_an_ordinary_episode_title_is_preserved() -> None:
    parsed = parse_video_filename("Show.S01E01.End.of.the.World.1080p.mkv")
    assert parsed.episode_title == "End of the World"
    assert "end_marker" not in parsed.flags


def test_terminal_end_marker_is_removed_only_in_marker_position() -> None:
    parsed = parse_video_filename("Show.S01E01.END.160304.HDTV.mkv")
    assert parsed.episode_title is None
    assert "end_marker" in parsed.flags
    assert parsed.date_token == "160304"


def test_anime_group_and_absolute_episode_are_kept_as_candidates() -> None:
    parsed = parse_video_filename(
        "[SubsPlease] Anime 2 - 01 - Pilot [1080p].mkv"
    )
    assert parsed.kind == Kind.EPISODE
    assert parsed.title == "Anime 2"
    assert parsed.absolute == 1
    assert parsed.episode_title == "Pilot"
    assert "anime_candidate" in parsed.flags
    assert "group:SubsPlease" in parsed.tags


def test_release_tags_do_not_pollute_movie_or_episode_identity() -> None:
    movie = parse_video_filename(
        "Film.2020.WEB-DL.2160p.HDR10.DDP5.1.x265-GROUP.mkv"
    )
    episode = parse_video_filename(
        "Series.Name.S01E01.1080p.WEB-DL.DDP5.1.H.264-GROUP.mkv"
    )
    assert movie.title == "Film"
    assert episode.title == "Series Name"
    assert "1080p" not in episode.title
