from renamerr.parser import parse_filename
from tests.fixtures.parser_regression_corpus import MOVIE_FILENAMES, TV_FILENAMES


def test_all_project_owner_movie_examples_are_recognised() -> None:
    assert len(MOVIE_FILENAMES) == 20
    for filename in MOVIE_FILENAMES:
        parsed = parse_filename(filename)
        assert parsed.media_type == "movie", filename
        assert parsed.title, filename
        assert parsed.year is not None, filename


def test_all_project_owner_tv_examples_are_recognised() -> None:
    assert len(TV_FILENAMES) == 26
    for filename in TV_FILENAMES:
        parsed = parse_filename(filename)
        assert parsed.media_type == "tv", filename
        assert parsed.title, filename
        assert parsed.episode is not None, filename


def test_signal_year_variants_do_not_pollute_series_title() -> None:
    parsed = parse_filename("Signal.2016.S02E03.1080p.TVING.WEB-DL.AAC2.0.H.264-CMCAV")
    assert parsed.title == "Signal"
    assert parsed.year == 2016
    assert parsed.season == 2
    assert parsed.episode == 3


def test_episode_suffix_year_is_not_treated_as_episode_title() -> None:
    parsed = parse_filename("Signal.S01E04.2016.1080p.Netflix.WEB-DL.AVC.AAC.2.0-DBTV")
    assert parsed.title == "Signal"
    assert parsed.year == 2016
    assert parsed.episode_title is None
    assert not parsed.needs_review


def test_signal_date_tokens_and_end_marker_remain_conservative() -> None:
    dated = parse_filename("Signal.E13.160304.HDTV.H264.1080p-Rumors")
    ended = parse_filename("Signal.E16.END.160312.HDTV.H264.720p-WITH")

    assert dated.title == "Signal"
    assert dated.season is None
    assert dated.episode == 13
    assert dated.date_token == "160304"
    assert dated.needs_review

    assert ended.title == "Signal"
    assert ended.season is None
    assert ended.episode == 16
    assert ended.date_token == "160312"
    assert ended.episode_title is None
    assert ended.needs_review


def test_signal_numeric_suffix_and_truncated_episode_are_flagged() -> None:
    numeric = parse_filename(
        "Signal.S02E02.2.1080p.HMAX.WEB-DL.DDP2.0.H.264-Normal1406"
    )
    truncated = parse_filename("Only.Murders.in.the.Building.S05E03...")

    assert numeric.title == "Signal"
    assert numeric.season == 2
    assert numeric.episode == 2
    assert numeric.numeric_suffix == "2"
    assert numeric.needs_review

    assert truncated.title == "Only Murders in the Building"
    assert truncated.season == 5
    assert truncated.episode == 3
    assert truncated.episode_title is None
    assert truncated.needs_review
    assert any("truncated" in warning for warning in truncated.warnings)
