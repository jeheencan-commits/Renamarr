from renamerr.parser import parse_filename
from renamerr.video import parse_video_filename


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


ANIME_CORPUS = [
    ("[SubsPlease] Frieren - 01 (1080p) [ABCD1234].mkv", "Frieren", 1, None),
    ("[Erai-raws] Frieren - 02 - A New Journey [1080p].mkv", "Frieren", 2, "A New Journey"),
    ("One Piece - 1098 - The World Shakes [1080p].mkv", "One Piece", 1098, "The World Shakes"),
    ("[Fansub] Anime.Name - 01 - Pilot [1080p].mkv", "Anime Name", 1, "Pilot"),
    ("[Group] Anime 2 - 01 - Pilot [1080p].mkv", "Anime 2", 1, "Pilot"),
    ("Attack on Titan - 25 - The Wall [720p].mkv", "Attack on Titan", 25, "The Wall"),
    ("My Hero Academia - 138 - Final [1080p].mkv", "My Hero Academia", 138, "Final"),
    ("Naruto - 220 (1080p).mkv", "Naruto", 220, None),
    (
        "Steins;Gate - 24 - Achievement Point [1080p].mkv",
        "Steins;Gate",
        24,
        "Achievement Point",
    ),
    (
        "[Group] Violet Evergarden - 13 - Auto Memory Doll [1080p].mkv",
        "Violet Evergarden",
        13,
        "Auto Memory Doll",
    ),
]


def test_anime_regression_corpus_resolves_at_least_ninety_percent():
    resolved = 0
    for filename, series, absolute, episode_title in ANIME_CORPUS:
        parsed = parse_video_filename(filename)
        if (
            parsed.kind.value == "episode"
            and parsed.series == series
            and parsed.absolute == absolute
            and parsed.episode_title == episode_title
        ):
            resolved += 1
        else:
            assert "anime_candidate" in parsed.flags or parsed.kind.value == "episode", filename
    assert resolved / len(ANIME_CORPUS) >= 0.9
