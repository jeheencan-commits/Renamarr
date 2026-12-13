"""Tests for metadata-backed movie and TV workflow services."""
from datetime import date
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
