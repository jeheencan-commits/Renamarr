import pytest

from renamarr.video_parse import parse_video_name


@pytest.mark.parametrize("name, title, season, episodes, hint", [
    # Language tags must never become the episode title (the old "German" bug).
    ("XYZ.S01E02.GERMAN.1080p.WEB.x264-GRP.mkv", "XYZ", 1, [2], ""),
    ("XYZ.S01E02.German.DL.720p.mkv", "XYZ", 1, [2], ""),
    ("XYZ.S01E02.MULTi.1080p.mkv", "XYZ", 1, [2], ""),
    ("XYZ.S01E02.FRENCH.HDTV.mkv", "XYZ", 1, [2], ""),
    ("Dark.S01E01.Secrets.GERMAN.DL.1080p.mkv", "Dark", 1, [1], "Secrets"),
    ("The.Office.US.S02E03.The.Fire.720p.HDTV.mkv", "The Office US", 2, [3], "The Fire"),
    ("Breaking Bad - 3x07 - One Minute.mkv", "Breaking Bad", 3, [7], "One Minute"),
    ("show.s01e01e02.mkv", "Show", 1, [1, 2], ""),
    ("Show S01E01-E03 [1080p].mkv", "Show", 1, [1, 2, 3], ""),
])
def test_episodes(name, title, season, episodes, hint):
    parsed = parse_video_name(name)
    assert parsed.kind == "episode"
    assert parsed.title == title
    assert parsed.season == season
    assert parsed.episodes == episodes
    assert parsed.episode_title_hint == hint


def test_episode_uses_folders_when_name_is_bare():
    parsed = parse_video_name("05 - The Thing.mkv", ("Season 2", "Doctor Who (2005)"))
    assert (parsed.title, parsed.season, parsed.episodes) == ("Doctor Who", 2, [5])
    parsed = parse_video_name("S03E04.mkv", ("Season 3", "Lost"))
    assert parsed.title == "Lost"


def test_show_year_is_kept_separately():
    parsed = parse_video_name("Doctor.Who.2005.S01E01.Rose.mkv")
    assert (parsed.title, parsed.year) == ("Doctor Who", 2005)


@pytest.mark.parametrize("name, title, year", [
    ("The.Matrix.1999.1080p.BluRay.x264-YIFY.mkv", "The Matrix", 1999),
    ("Blade Runner 2049 (2017) [1080p].mkv", "Blade Runner 2049", 2017),
    ("2001.A.Space.Odyssey.1968.mkv", "2001 A Space Odyssey", 1968),
    ("Amélie.2001.FRENCH.720p.mkv", "Amélie", 2001),
    ("Dune.Part.Two.2024.2160p.WEB-DL.DDP5.1.Atmos.mkv", "Dune Part Two", 2024),
    ("Some Movie.mkv", "Some Movie", None),
])
def test_movies(name, title, year):
    parsed = parse_video_name(name)
    assert parsed.kind == "movie"
    assert (parsed.title, parsed.year) == (title, year)


def test_movie_year_from_folder():
    assert parse_video_name("Inception.mkv", ("Inception (2010)",)).year == 2010


def test_anime_release_names():
    p = parse_video_name("[SubsPlease] Frieren - 05 (1080p) [ABCD1234].mkv")
    assert (p.kind, p.title, p.season, p.episodes) == ("episode", "Frieren", 1, [5])
    p = parse_video_name("[Erai-raws] One Piece - 1085 [1080p][Multiple Subtitle].mkv", ("Season 21",))
    assert (p.title, p.season, p.episodes) == ("One Piece", 21, [1085])
    assert parse_video_name("[Grp] Show - 03v2.mkv").episodes == [3]
    # without a [group] tag, or when the number is a year, it stays a movie
    assert parse_video_name("[Grp] Blade Runner - 2049 [1080p].mkv").kind == "movie"
    assert parse_video_name("Some Film - 05.mkv").kind == "movie"
