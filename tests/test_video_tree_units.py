from pathlib import Path

from renamerr.scanner import scan_tree
from renamerr.services.video import VideoIdentity, build_video_tree_units


def test_movie_tree_unit_includes_movie_folder_filename_and_subtitle(tmp_path):
    source_folder = tmp_path / "Inbox" / "Old Folder"
    source_folder.mkdir(parents=True)
    video = source_folder / "film.mkv"
    subtitle = source_folder / "film.en.srt"
    video.write_bytes(b"video")
    subtitle.write_text("subtitle")
    nodes = scan_tree(tmp_path)

    result = build_video_tree_units(
        nodes,
        {video: VideoIdentity("movie", "The Film", year=2020)},
    )
    assert not result.conflicts
    assert len(result.units) == 1
    unit = result.units[0]
    assert unit.kind == "movie"
    assert unit.target_folder == Path("The Film (2020)")
    assert unit.source_files == (video,)
    assert unit.sidecars == (subtitle,)
    assert unit.target_names[video] == "The Film (2020).mkv"
    assert unit.target_names[subtitle] == "The Film (2020).en.srt"


def test_tv_tree_units_split_by_season_and_use_season_year(tmp_path):
    season_folder = tmp_path / "Inbox" / "Old Show" / "Season 01"
    season_folder.mkdir(parents=True)
    video = season_folder / "episode.mkv"
    subtitle = season_folder / "episode.en.srt"
    video.write_bytes(b"video")
    subtitle.write_text("subtitle")
    nodes = scan_tree(tmp_path)

    result = build_video_tree_units(
        nodes,
        {
            video: VideoIdentity(
                "tv", "Pilot", series="The Show", first_air_year=2010,
                season=1, episode=1, episode_title="Pilot", season_year=2022,
            )
        },
    )
    assert not result.conflicts
    unit = result.units[0]
    assert unit.kind == "tv-season"
    assert unit.target_folder == (
        Path("The Show (2010)") / "Season 01 (2022)"
    )
    assert unit.source_files == (video,)
    assert unit.sidecars == (subtitle,)
    assert unit.target_names[video] == "The Show - S01E01 - Pilot.mkv"
    assert unit.target_names[subtitle] == "The Show - S01E01 - Pilot.en.srt"


def test_tv_tree_units_split_flat_show_folder_into_separate_seasons(tmp_path):
    show_folder = tmp_path / "Inbox" / "The Show"
    show_folder.mkdir(parents=True)
    first = show_folder / "episode-one.mkv"
    second = show_folder / "episode-two.mkv"
    first.touch()
    second.touch()
    nodes = scan_tree(tmp_path)

    result = build_video_tree_units(
        nodes,
        {
            first: VideoIdentity(
                "tv", "Pilot", series="The Show", first_air_year=2010,
                season=1, episode=1, episode_title="Pilot", season_year=2022,
            ),
            second: VideoIdentity(
                "tv", "Second", series="The Show", first_air_year=2010,
                season=2, episode=1, episode_title="Second", season_year=2023,
            ),
        },
    )
    assert len(result.units) == 2
    assert {unit.target_folder for unit in result.units} == {
        Path("The Show (2010)") / "Season 01 (2022)",
        Path("The Show (2010)") / "Season 02 (2023)",
    }


def test_tv_tree_unit_never_adds_year_to_season_zero(tmp_path):
    show_folder = tmp_path / "Inbox" / "The Show"
    show_folder.mkdir(parents=True)
    video = show_folder / "special.mkv"
    video.touch()
    result = build_video_tree_units(
        scan_tree(tmp_path),
        {
            video: VideoIdentity(
                "tv", "Special", series="The Show", first_air_year=2010,
                season=0, episode=1, episode_title="Special", season_year=2015,
            )
        },
    )
    assert result.units[0].target_folder == (
        Path("The Show (2010)") / "Season 00"
    )
