from renamerr.parser import parse_filename


def test_movie_title_and_year_are_extracted() -> None:
    parsed = parse_filename("Austin Powers - The Spy Who Shagged Me (1999) WEBDL-1080p (mkv)")
    assert parsed.media_type == "movie"
    assert parsed.title == "Austin Powers - The Spy Who Shagged Me"
    assert parsed.year == 1999
    assert not parsed.needs_review


def test_movie_release_tags_do_not_enter_title() -> None:
    parsed = parse_filename("From Beijing with Love (1994) Bluray-1080p Proper (mkv)")
    assert parsed.title == "From Beijing with Love"
    assert parsed.year == 1994


def test_standard_dotted_tv_filename() -> None:
    parsed = parse_filename(
        "Ride.or.Die.S01E03.Strangers.on.a.Train.1080p.WEBRip.10bit.DDP5.1.x265-N..."
    )
    assert parsed.media_type == "tv"
    assert parsed.title == "Ride or Die"
    assert parsed.season == 1
    assert parsed.episode == 3
    assert parsed.episode_title == "Strangers on a Train"
    assert parsed.needs_review  # The supplied example visibly ends with an ellipsis.


def test_seasonless_episode_is_flagged_not_assigned_season_one() -> None:
    parsed = parse_filename("Signal.E01.720p.HDTV.x264-AREA11")
    assert parsed.title == "Signal"
    assert parsed.season is None
    assert parsed.episode == 1
    assert parsed.needs_review
    assert any("Season is missing" in warning for warning in parsed.warnings)


def test_date_like_episode_suffix_is_flagged() -> None:
    parsed = parse_filename("Signal.E13.160304.HDTV.H264.1080p-Rumors")
    assert parsed.episode == 13
    assert parsed.needs_review
    assert any("Date-like" in warning for warning in parsed.warnings)
    assert parsed.date_token == "160304"
    assert parsed.numeric_suffix is None


def test_end_marker_is_removed_from_episode_title() -> None:
    parsed = parse_filename("Signal.S01E16.END.160312.HDTV.H264.720p-WITH")
    assert parsed.title == "Signal"
    assert parsed.season == 1
    assert parsed.episode == 16
    assert parsed.episode_title is None
    assert parsed.needs_review


def test_unmapped_numeric_episode_suffix_is_flagged() -> None:
    parsed = parse_filename("Signal.S02E02.2.1080p.HMAX.WEB-DL.DDP2.0.H.264-Normal1406")
    assert parsed.season == 2
    assert parsed.episode == 2
    assert parsed.needs_review
    assert any("Unexpected numeric" in warning for warning in parsed.warnings)
    assert parsed.numeric_suffix == "2"
    assert parsed.date_token is None


def test_truncated_tv_filename_is_preserved_and_flagged() -> None:
    parsed = parse_filename("Only.Murders.in.the.Building.S05E03...")
    assert parsed.title == "Only Murders in the Building"
    assert parsed.season == 5
    assert parsed.episode == 3
    assert parsed.needs_review
    assert any("truncated" in warning for warning in parsed.warnings)


def test_unknown_filename_is_not_guessed() -> None:
    parsed = parse_filename("Some.Random.File")
    assert parsed.media_type == "unknown"
    assert parsed.needs_review
