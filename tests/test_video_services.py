"""Tests for metadata-backed movie and TV workflow services."""
from pathlib import Path

from renamerr.models import FileNode
from renamerr.services.video import (
    VideoIdentity,
    build_completeness_report,
    build_video_rename_plan,
)


def node(path: Path, directory: bool = False) -> FileNode:
    stat = path.stat()
    return FileNode(path, directory, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev)


def test_movie_plan_renames_movie_and_matching_sidecars(tmp_path: Path) -> None:
    folder = tmp_path / "old movie"
    folder.mkdir()
    video = folder / "Snowpiercer.2013.mkv"
    subtitle = folder / "Snowpiercer.2013.en.forced.srt"
    video.write_bytes(b"video")
    subtitle.write_bytes(b"subtitle")
    folder_node = node(folder, True)
    video_node = node(video)
    subtitle_node = node(subtitle)

    plan = build_video_rename_plan(
        [folder_node, video_node, subtitle_node],
        {video: VideoIdentity("movie", "Snowpiercer", year=2013)},
    )

    destinations = {op.src: op.dst for op in plan.ops}
    assert destinations[video] == folder / "Snowpiercer (2013).mkv"
    assert destinations[subtitle] == folder / "Snowpiercer (2013).en.forced.srt"
    assert destinations[folder] == tmp_path / "Snowpiercer (2013)"


def test_episode_plan_uses_iso_air_date_and_season_year_switch(tmp_path: Path) -> None:
    season = tmp_path / "Season 01"
    season.mkdir()
    episode = season / "Ride.or.Die.S01E03.mkv"
    episode.write_bytes(b"episode")
    nodes = [node(season, True), node(episode)]
    identity = VideoIdentity(
        "tv", "Ride or Die", series="Ride or Die", first_air_year=2026,
        season=1, episode=3, episode_title="Strangers on a Train",
        air_date="2026-01-03", season_year=2026,
    )

    with_year = build_video_rename_plan(nodes, {episode: identity}, season_year_enabled=True)
    without_year = build_video_rename_plan(nodes, {episode: identity}, season_year_enabled=False)

    assert any(op.dst == tmp_path / "Season 01 (2026)" for op in with_year.ops)
    assert any(op.dst == season / "Ride or Die - S01E03 - Strangers on a Train.mkv"
               for op in with_year.ops)
    assert any(op.dst == season / "Season 01" for op in without_year.ops) is False


def test_multi_episode_and_movie_part_templates(tmp_path: Path) -> None:
    movie = tmp_path / "Movie (2020) part 1.mkv"
    episode = tmp_path / "Show.S01E01-E02.mkv"
    movie.write_bytes(b"movie")
    episode.write_bytes(b"episode")
    plan = build_video_rename_plan(
        [node(movie), node(episode)],
        {
            movie: VideoIdentity("movie", "Movie", year=2020, part_number=1),
            episode: VideoIdentity(
                "tv", "Show", series="Show", first_air_year=2020, season=1,
                episode=1, episode_end=2, episode_title="Pilot & Part Two",
            ),
        },
    )
    destinations = {op.src: op.dst for op in plan.ops}
    assert destinations[movie] == tmp_path / "Movie (2020) - part1.mkv"
    assert destinations[episode] == tmp_path / "Show - S01E01-E02 - Pilot & Part Two.mkv"


def test_completeness_excludes_unaired_and_reports_missing() -> None:
    report = build_completeness_report(
        {1: [1, 2, 3, 4], 2: [1, 2]},
        {1: [1, 3, 4, 99], 2: [1]},
    )
    assert report[0].missing == (2,)
    assert report[0].summary == "Season 01: 3 of 4 aired episodes found"
    assert report[1].missing == (2,)


def test_unconfirmed_or_incomplete_metadata_never_gets_a_plan(tmp_path: Path) -> None:
    movie = tmp_path / "Unknown (2020).mkv"
    movie.write_bytes(b"movie")
    plan = build_video_rename_plan(
        [node(movie)], {movie: VideoIdentity("movie", "Unknown", year=None)}
    )
    assert not plan.ops
    assert plan.conflicts[0].code == "E_METADATA"


def test_series_and_season_folders_follow_existing_tree_layout(tmp_path: Path) -> None:
    show = tmp_path / "Old Show"
    season = show / "Season 01"
    season.mkdir(parents=True)
    episode = season / "Old.Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    nodes = [node(show, True), node(season, True), node(episode)]
    identity = VideoIdentity(
        "tv", "Show", series="Show", first_air_year=2020,
        season=1, episode=1, episode_title="Pilot", season_year=2020,
    )

    plan = build_video_rename_plan(nodes, {episode: identity})
    destinations = {op.src: op.dst for op in plan.ops}

    assert destinations[episode] == season / "Show - S01E01 - Pilot.mkv"
    assert destinations[season] == show / "Season 01 (2020)"
    assert destinations[show] == tmp_path / "Show (2020)"


def test_daily_episode_template_uses_iso_air_date(tmp_path: Path) -> None:
    episode = tmp_path / "Daily.Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    plan = build_video_rename_plan(
        [node(episode)],
        {
            episode: VideoIdentity(
                "tv", "Daily Show", series="Daily Show", season=1, episode=1,
                episode_title="Morning", air_date="2026-04-05",
            )
        },
        templates={
            "episode_file": (
                "{Series} - {AirDate} - S{SS:02}E{EE:02} - {EpisodeTitle}"
            )
        },
    )

    assert plan.ops[0].dst == tmp_path / (
        "Daily Show - 2026-04-05 - S01E01 - Morning.mkv"
    )


def test_unknown_season_year_is_a_warning_not_an_invented_year(tmp_path: Path) -> None:
    season = tmp_path / "Season 01"
    season.mkdir()
    episode = season / "Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    identity = VideoIdentity(
        "tv", "Show", series="Show", season=1, episode=1,
        episode_title="Pilot", season_year=None,
    )

    plan = build_video_rename_plan(
        [node(season, True), node(episode)], {episode: identity}
    )

    assert any(item.code == "W_SEASON_YEAR" for item in plan.warnings)
    assert any(op.dst == tmp_path / "Season 01" for op in plan.ops) is False


def test_sidecar_prefix_collision_does_not_match_unrelated_video(tmp_path: Path) -> None:
    short = tmp_path / "Film.mkv"
    long = tmp_path / "Film.DirectorsCut.mkv"
    subtitle = tmp_path / "Film.DirectorsCut.en.srt"
    for path in (short, long, subtitle):
        path.write_bytes(b"sample")
    plan = build_video_rename_plan(
        [node(short), node(long), node(subtitle)],
        {
            short: VideoIdentity("movie", "Short Film", year=2020),
            long: VideoIdentity("movie", "Director's Cut", year=2020),
        },
    )

    destinations = {op.src: op.dst for op in plan.ops}
    assert destinations[subtitle] == tmp_path / "Director's Cut (2020).en.srt"


def test_disabling_season_year_removes_year_from_existing_folder(tmp_path: Path) -> None:
    season = tmp_path / "Season 01 (2026)"
    season.mkdir()
    episode = season / "Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    identity = VideoIdentity(
        "tv", "Show", series="Show", first_air_year=2026,
        season=1, episode=1, episode_title="Pilot", season_year=2026,
    )

    plan = build_video_rename_plan(
        [node(season, True), node(episode)],
        {episode: identity},
        season_year_enabled=False,
    )

    assert any(op.dst == tmp_path / "Season 01" for op in plan.ops)


def test_special_season_zero_never_receives_a_year(tmp_path: Path) -> None:
    season = tmp_path / "Season 00 (2026)"
    season.mkdir()
    episode = season / "Show.S00E01.mkv"
    episode.write_bytes(b"episode")
    identity = VideoIdentity(
        "tv", "Show", series="Show", season=0, episode=1,
        episode_title="Special", season_year=2026,
    )

    plan = build_video_rename_plan(
        [node(season, True), node(episode)], {episode: identity}
    )

    assert any(op.dst == tmp_path / "Season 00" for op in plan.ops)
    assert not any(item.code == "W_SEASON_YEAR" for item in plan.warnings)


def test_custom_movie_template_and_character_style_are_used(tmp_path: Path) -> None:
    from renamerr.naming.style import NamingStyle

    movie = tmp_path / "Original.mkv"
    movie.write_bytes(b"movie")
    plan = build_video_rename_plan(
        [node(movie)],
        {movie: VideoIdentity("movie", "Film: Special", year=2024)},
        templates={"movie_file": "{Title} [{Year}]"},
        style=NamingStyle({":": "_"}),
    )

    assert plan.ops[0].dst == tmp_path / "Film_ Special [2024].mkv"
