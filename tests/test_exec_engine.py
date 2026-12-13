import errno
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from renamerr.database import Database
from renamerr.exec.executor import Executor, SimulatedCrash
from renamerr.exec.fsops import mkdir_one, rename_noreplace, rmdir_empty
from renamerr.exec.journal import Journal
from renamerr.exec.undo import UndoConflict, UndoService
from renamerr.models import FileNode, Plan, PlanOp
from renamerr.plan.planner import build_rename_plan


def file_node(path: Path) -> FileNode:
    stat = path.stat()
    return FileNode(path, False, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev)


def make_journal(tmp_path: Path) -> Journal:
    return Journal(
        Database(tmp_path / "renamerr.sqlite3"),
        tmp_path / "batches",
    )


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux renameat2 test")
def test_rename_noreplace_moves_file(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    destination = tmp_path / "destination.bin"
    source.write_bytes(b"payload")
    rename_noreplace(source, destination)
    assert not source.exists()
    assert destination.read_bytes() == b"payload"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux renameat2 test")
def test_rename_noreplace_never_overwrites_destination(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    destination = tmp_path / "destination.bin"
    source.write_bytes(b"source")
    destination.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        rename_noreplace(source, destination)
    assert source.read_bytes() == b"source"
    assert destination.read_bytes() == b"keep"


def test_mkdir_is_idempotent_and_rmdir_refuses_nonempty(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    assert mkdir_one(folder) is True
    assert mkdir_one(folder) is False
    (folder / "file.txt").write_text("keep")
    with pytest.raises(OSError):
        rmdir_empty(folder)
    (folder / "file.txt").unlink()
    rmdir_empty(folder)
    assert not folder.exists()


def test_database_initializes_all_required_tables(tmp_path: Path) -> None:
    database = Database(tmp_path / "data.sqlite3")
    database.initialize()
    with database.connection() as connection:
        names = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {
            "http_cache", "corrections", "batches", "ops", "authors",
            "provider_usage", "book_group_corrections",
        } <= names
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4


def test_journal_writes_sqlite_and_readable_json_backup(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"payload")
    operation = PlanOp(1, "rename", source, tmp_path / "new.bin", False, "g")
    journal = make_journal(tmp_path)
    batch_id = journal.create_batch([operation], "Test batch")

    assert journal.get_batch(batch_id)["state"] == "applying"
    row = journal.list_operations(batch_id)[0]
    assert row["state"] == "pending"
    backup = json.loads((tmp_path / "batches" / f"{batch_id}.json").read_text())
    assert backup["ops"][0]["src"] == str(source.resolve())
    assert backup["ops"][0]["state"] == "pending"


def test_executor_apply_and_undo_round_trip(tmp_path: Path) -> None:
    source = tmp_path / "Original.bin"
    source.write_bytes(b"important")
    node = file_node(source)
    plan = build_rename_plan([node], {source: "Renamed.bin"})
    journal = make_journal(tmp_path)
    executor = Executor(journal)

    result = executor.apply(plan, snapshots={source: node}, label="Round trip")
    assert result.state == "applied"
    assert result.applied_count == 1
    assert not source.exists()
    assert (tmp_path / "Renamed.bin").read_bytes() == b"important"

    UndoService(journal).undo(result.batch_id)
    assert source.read_bytes() == b"important"
    assert not (tmp_path / "Renamed.bin").exists()
    assert journal.get_batch(result.batch_id)["state"] == "undone"


def test_executor_dry_run_does_not_create_a_batch_or_change_files(tmp_path: Path) -> None:
    source = tmp_path / "Original.bin"
    source.write_bytes(b"data")
    node = file_node(source)
    plan = build_rename_plan([node], {source: "Preview.bin"})
    journal = make_journal(tmp_path)

    result = Executor(journal).apply(
        plan, snapshots={source: node}, dry_run=True
    )
    assert result.state == "dry_run"
    assert result.batch_id is None
    assert source.exists()
    assert not (tmp_path / "Preview.bin").exists()
    assert journal.list_batches() == []


def test_crash_recovery_detects_rename_completed_before_journal_commit(
    tmp_path: Path,
) -> None:
    source = tmp_path / "Before.bin"
    destination = tmp_path / "After.bin"
    source.write_bytes(b"payload")
    node = file_node(source)
    plan = build_rename_plan([node], {source: destination.name})
    journal = make_journal(tmp_path)
    executor = Executor(journal)

    def crash_after_action(_operation: PlanOp) -> None:
        raise SimulatedCrash()

    with pytest.raises(SimulatedCrash):
        executor.apply(
            plan,
            snapshots={source: node},
            after_action_hook=crash_after_action,
        )
    assert not source.exists()
    assert destination.exists()
    batch_id = journal.list_batches()[0]["id"]

    recovered = executor.recover()
    assert recovered == [{"batch_id": batch_id, "state": "applied", "pending": 0}]
    assert journal.list_operations(batch_id)[0]["state"] == "done"


def test_undo_refuses_when_original_path_has_been_reoccupied(tmp_path: Path) -> None:
    source = tmp_path / "Original.bin"
    source.write_bytes(b"payload")
    node = file_node(source)
    plan = build_rename_plan([node], {source: "Renamed.bin"})
    journal = make_journal(tmp_path)
    result = Executor(journal).apply(plan, snapshots={source: node})
    source.write_bytes(b"someone else's file")

    with pytest.raises(UndoConflict, match="original path is occupied"):
        UndoService(journal).undo(result.batch_id)
    assert source.read_bytes() == b"someone else's file"
    assert (tmp_path / "Renamed.bin").exists()


def test_undo_does_not_remove_a_folder_that_already_existed(tmp_path: Path) -> None:
    existing = tmp_path / "existing"
    existing.mkdir()
    journal = make_journal(tmp_path)
    plan = Plan([PlanOp(1, "mkdir", None, existing, True, "g")])
    result = Executor(journal).apply(plan)
    assert result.state == "applied"
    UndoService(journal).undo(result.batch_id)
    assert existing.is_dir()


def test_undo_removes_a_folder_created_by_the_batch(tmp_path: Path) -> None:
    created = tmp_path / "created"
    journal = make_journal(tmp_path)
    plan = Plan([PlanOp(1, "mkdir", None, created, True, "g")])
    result = Executor(journal).apply(plan)
    assert created.is_dir()
    UndoService(journal).undo(result.batch_id)
    assert not created.exists()


@given(
    st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_",
        min_size=1,
        max_size=24,
    )
)
def test_rename_undo_round_trip_property(name: str) -> None:
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        target_name = "new-" + (name.strip(" .") or "renamed")
        source = tmp_path / "original.bin"
        source.write_bytes(b"round-trip")
        node = file_node(source)
        plan = build_rename_plan([node], {source: f"{target_name}.bin"})
        journal = make_journal(tmp_path)
        result = Executor(journal).apply(plan, snapshots={source: node})
        assert result.state == "applied"
        UndoService(journal).undo(result.batch_id)
        assert source.read_bytes() == b"round-trip"
        assert not (tmp_path / f"{target_name}.bin").exists()


def test_executor_round_trips_a_two_file_swap(tmp_path: Path) -> None:
    alpha = tmp_path / "Alpha.bin"
    beta = tmp_path / "Beta.bin"
    alpha.write_bytes(b"alpha")
    beta.write_bytes(b"beta")
    snapshots = {alpha: file_node(alpha), beta: file_node(beta)}
    plan = build_rename_plan(
        [snapshots[alpha], snapshots[beta]],
        {alpha: "Beta.bin", beta: "Alpha.bin"},
    )
    journal = make_journal(tmp_path)
    result = Executor(journal).apply(plan, snapshots=snapshots)

    assert result.state == "applied", {
        "ops": [(str(op.src), str(op.dst)) for op in plan.ops],
        "findings": [(item.code, str(item.path), item.message) for item in result.findings],
    }
    assert alpha.read_bytes() == b"beta"
    assert beta.read_bytes() == b"alpha"
    UndoService(journal).undo(result.batch_id)
    assert alpha.read_bytes() == b"alpha"
    assert beta.read_bytes() == b"beta"


def test_executor_round_trips_file_and_nested_directory_renames(
    tmp_path: Path,
) -> None:
    series = tmp_path / "Series"
    season = series / "Season 01"
    season.mkdir(parents=True)
    episode = season / "Episode.mkv"
    episode.write_bytes(b"episode")
    nodes = {
        series: FileNode(
            series, True, series.stat().st_size, series.stat().st_mtime_ns,
            series.stat().st_ino, series.stat().st_dev,
        ),
        season: FileNode(
            season, True, season.stat().st_size, season.stat().st_mtime_ns,
            season.stat().st_ino, season.stat().st_dev,
        ),
        episode: file_node(episode),
    }
    plan = build_rename_plan(
        list(nodes.values()),
        {
            series: "New Series",
            season: "Season 02",
            episode: "New Episode.mkv",
        },
    )
    journal = make_journal(tmp_path)
    result = Executor(journal).apply(plan, snapshots=nodes)

    assert result.state == "applied"
    renamed_episode = tmp_path / "New Series" / "Season 02" / "New Episode.mkv"
    assert renamed_episode.read_bytes() == b"episode"
    UndoService(journal).undo(result.batch_id)
    assert episode.read_bytes() == b"episode"
    assert series.is_dir()
    assert season.is_dir()


def test_newer_batch_must_be_undone_before_older_batch(tmp_path: Path) -> None:
    original = tmp_path / "Original.bin"
    original.write_bytes(b"payload")
    journal = make_journal(tmp_path)

    first_node = file_node(original)
    first_plan = build_rename_plan([first_node], {original: "Renamed.bin"})
    first = Executor(journal).apply(first_plan, snapshots={original: first_node})

    renamed = tmp_path / "Renamed.bin"
    second_node = file_node(renamed)
    second_plan = build_rename_plan([second_node], {renamed: "Newer.bin"})
    second = Executor(journal).apply(second_plan, snapshots={renamed: second_node})

    with pytest.raises(UndoConflict, match="Undo the newer batch first"):
        UndoService(journal).undo(first.batch_id)

    UndoService(journal).undo(second.batch_id)
    UndoService(journal).undo(first.batch_id)
    assert original.read_bytes() == b"payload"


def test_executor_stops_on_source_disappearing_mid_batch(tmp_path: Path) -> None:
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    snapshots = {first: file_node(first), second: file_node(second)}
    plan = build_rename_plan(
        list(snapshots.values()),
        {first: "first-new.bin", second: "second-new.bin"},
    )
    journal = make_journal(tmp_path)

    def progress(_done: int, _total: int, operation: PlanOp) -> None:
        if operation.src == first:
            second.unlink()

    result = Executor(journal).apply(
        plan, snapshots=snapshots, progress=progress
    )
    assert result.state == "partial"
    assert result.applied_count == 1
    assert (tmp_path / "first-new.bin").exists()
    assert not (tmp_path / "second-new.bin").exists()

    UndoService(journal).undo(result.batch_id)
    assert first.read_bytes() == b"first"


def test_executor_handles_case_only_rename_with_staging(tmp_path: Path) -> None:
    source = tmp_path / "Film.mkv"
    destination = tmp_path / "film.mkv"
    source.write_bytes(b"film")
    node = file_node(source)
    plan = build_rename_plan([node], {source: destination.name})
    journal = make_journal(tmp_path)
    result = Executor(journal).apply(plan, snapshots={source: node})

    assert result.state == "applied"
    assert destination.read_bytes() == b"film"
    UndoService(journal).undo(result.batch_id)
    assert source.read_bytes() == b"film"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux renameat2 test")
def test_destination_created_after_validation_is_never_overwritten(
    tmp_path: Path, monkeypatch
) -> None:
    import renamerr.exec.executor as executor_module

    source = tmp_path / "source.bin"
    destination = tmp_path / "destination.bin"
    source.write_bytes(b"source")
    node = file_node(source)
    plan = build_rename_plan([node], {source: destination.name})
    journal = make_journal(tmp_path)
    safe_rename = rename_noreplace

    def race_create_destination(src: Path, dst: Path) -> None:
        dst.write_bytes(b"arrived after validation")
        safe_rename(src, dst)

    monkeypatch.setattr(executor_module, "rename_noreplace", race_create_destination)
    result = Executor(journal).apply(plan, snapshots={source: node})

    assert result.state == "partial"
    assert source.read_bytes() == b"source"
    assert destination.read_bytes() == b"arrived after validation"


def test_fsops_refuses_cross_device_rename_before_mutating(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.bin"
    destination = tmp_path / "destination.bin"
    source.write_bytes(b"source")
    real_stat = Path.stat

    def fake_stat(path: Path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        if path == source:
            values = list(result)
            values[2] = result.st_dev + 1
            return os.stat_result(values)
        return result

    monkeypatch.setattr(Path, "stat", fake_stat)
    with pytest.raises(OSError) as error:
        rename_noreplace(source, destination)
    assert error.value.errno == errno.EXDEV
    assert source.read_bytes() == b"source"
    assert not destination.exists()


def test_validator_reports_read_only_destination_folder(tmp_path: Path) -> None:
    from renamerr.plan.validator import validate_plan

    folder = tmp_path / "read-only"
    folder.mkdir()
    source = folder / "source.bin"
    source.write_bytes(b"source")
    node = file_node(source)
    plan = build_rename_plan([node], {source: "target.bin"})
    folder.chmod(0o555)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("The test process can write despite read-only mode bits.")
        findings = validate_plan(plan, {source: node})
        assert any(item.code == "E_NO_PERM" for item in findings)
    finally:
        folder.chmod(0o755)


@given(
    st.lists(
        st.text(
            alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
            min_size=1,
            max_size=8,
        ),
        min_size=1,
        max_size=8,
        unique_by=str.casefold,
    )
)
def test_planner_never_emits_duplicate_destinations(names: list[str]) -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        nodes = []
        proposed = {}
        for index, name in enumerate(names):
            source = root / f"source-{index}.bin"
            source.write_bytes(b"x")
            nodes.append(file_node(source))
            proposed[source] = f"{name}.bin"
        plan = build_rename_plan(nodes, proposed)
        destinations = [str(operation.dst).casefold() for operation in plan.ops]
        assert len(destinations) == len(set(destinations))


def test_executor_rmdir_is_reversible(tmp_path: Path) -> None:
    folder = tmp_path / "empty-folder"
    folder.mkdir()
    journal = make_journal(tmp_path)
    plan = Plan([PlanOp(1, "rmdir", folder, None, True, "g")])
    result = Executor(journal).apply(plan)

    assert result.state == "applied"
    assert not folder.exists()
    UndoService(journal).undo(result.batch_id)
    assert folder.is_dir()
