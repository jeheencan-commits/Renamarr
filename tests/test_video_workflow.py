"""End-to-end tests for the GUI-facing video workflow service."""

from pathlib import Path

from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.models import Plan
from renamerr.services.video import VideoIdentity
from renamerr.services.video_workflow import VideoWorkflowService


def test_video_workflow_scans_plans_applies_and_undoes(tmp_path: Path) -> None:
    folder = tmp_path / "Unsorted Film"
    folder.mkdir()
    video = folder / "Snowpiercer.2013.mkv"
    subtitle = folder / "Snowpiercer.2013.en.forced.srt"
    video.write_bytes(b"video")
    subtitle.write_text("subtitle", encoding="utf-8")

    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = VideoWorkflowService(Executor(journal))

    snapshots = service.scan(tmp_path)
    assert {node.path for node in snapshots} >= {folder, video, subtitle}

    plan = service.plan(
        snapshots,
        {video: VideoIdentity("movie", "Snowpiercer", year=2013)},
    )
    assert len(plan.ops) == 3

    result = service.apply(plan, snapshots, label="Movie workflow test")
    assert result.state == "applied"
    assert result.batch_id is not None
    renamed_folder = tmp_path / "Snowpiercer (2013)"
    renamed_video = renamed_folder / "Snowpiercer (2013).mkv"
    renamed_subtitle = renamed_folder / "Snowpiercer (2013).en.forced.srt"
    assert renamed_video.read_bytes() == b"video"
    assert renamed_subtitle.read_text(encoding="utf-8") == "subtitle"
    assert service.history()[0]["id"] == result.batch_id

    service.undo(result.batch_id)
    assert video.read_bytes() == b"video"
    assert subtitle.read_text(encoding="utf-8") == "subtitle"
    assert folder.is_dir()
    assert not renamed_folder.exists()
    assert journal.get_batch(result.batch_id)["state"] == "undone"


def test_empty_video_plan_does_not_create_a_journal_batch(tmp_path: Path) -> None:
    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = VideoWorkflowService(Executor(journal))

    result = service.apply(Plan(), [])

    assert result.state == "no_changes"
    assert result.batch_id is None
    assert service.history() == []


def test_tv_workflow_renames_series_and_season_and_undoes(tmp_path: Path) -> None:
    show = tmp_path / "Old Show"
    season = show / "Season 01"
    season.mkdir(parents=True)
    episode = season / "Old.Show.S01E01.mkv"
    episode.write_bytes(b"episode")

    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = VideoWorkflowService(Executor(journal))
    snapshots = service.scan(tmp_path)
    plan = service.plan(
        snapshots,
        {
            episode: VideoIdentity(
                "tv", "Show", series="Show", first_air_year=2020,
                season=1, episode=1, episode_title="Pilot", season_year=2020,
            )
        },
    )

    result = service.apply(plan, snapshots, label="TV workflow test")
    assert result.state == "applied"
    renamed_show = tmp_path / "Show (2020)"
    renamed_season = renamed_show / "Season 01 (2020)"
    renamed_episode = renamed_season / "Show - S01E01 - Pilot.mkv"
    assert renamed_episode.read_bytes() == b"episode"

    service.undo(result.batch_id)
    assert episode.read_bytes() == b"episode"
    assert show.is_dir()
    assert season.is_dir()
    assert not renamed_show.exists()
    assert journal.get_batch(result.batch_id)["state"] == "undone"


def test_video_corpus_batch_handles_movie_parts_tv_season_sidecars_and_undo(
    tmp_path: Path,
) -> None:
    movie_folder = tmp_path / "Unsorted Film"
    movie_folder.mkdir()
    part_one = movie_folder / "Film.part1.mkv"
    part_two = movie_folder / "Film.part2.mkv"
    subtitle = movie_folder / "Film.part2.en.forced.srt"
    for item in (part_one, part_two, subtitle):
        item.write_bytes(item.name.encode())

    show_folder = tmp_path / "Old Series"
    season_folder = show_folder / "Season 01"
    season_folder.mkdir(parents=True)
    episode_one = season_folder / "Old.Series.S01E01.mkv"
    episode_two = season_folder / "Old.Series.S01E02.mkv"
    for item in (episode_one, episode_two):
        item.write_bytes(item.name.encode())

    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = VideoWorkflowService(Executor(journal))
    snapshots = service.scan(tmp_path)
    identities = {
        part_one: VideoIdentity("movie", "Film", year=2024, part_number=1),
        part_two: VideoIdentity("movie", "Film", year=2024, part_number=2),
        episode_one: VideoIdentity(
            "tv", "Series", series="Series", first_air_year=2020,
            season=1, episode=1, episode_title="Pilot", season_year=2020,
        ),
        episode_two: VideoIdentity(
            "tv", "Series", series="Series", first_air_year=2020,
            season=1, episode=2, episode_title="Second Episode", season_year=2020,
        ),
    }

    plan = service.plan(snapshots, identities)
    result = service.apply(plan, snapshots, label="Video corpus batch")
    assert result.state == "applied"

    renamed_movie = tmp_path / "Film (2024)"
    assert (renamed_movie / "Film (2024) - part1.mkv").read_bytes() == part_one.name.encode()
    assert (renamed_movie / "Film (2024) - part2.mkv").read_bytes() == part_two.name.encode()
    assert (
        renamed_movie / "Film (2024) - part2.en.forced.srt"
    ).read_bytes() == subtitle.name.encode()

    renamed_season = tmp_path / "Series (2020)" / "Season 01 (2020)"
    assert (
        renamed_season / "Series - S01E01 - Pilot.mkv"
    ).read_bytes() == episode_one.name.encode()
    assert (
        renamed_season / "Series - S01E02 - Second Episode.mkv"
    ).read_bytes() == episode_two.name.encode()

    service.undo(result.batch_id)
    for original in (part_one, part_two, subtitle, episode_one, episode_two):
        assert original.read_bytes() == original.name.encode()
    assert movie_folder.is_dir()
    assert show_folder.is_dir()
    assert season_folder.is_dir()
    assert not renamed_movie.exists()
    assert not (tmp_path / "Series (2020)").exists()
