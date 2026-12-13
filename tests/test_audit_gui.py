"""Tests for the Library Audit and completeness report dialogs."""

from pathlib import Path

from PySide6.QtWidgets import QDialog

from renamerr.audit import audit_video_library
from renamerr.gui.audit_dialog import (
    AuditDialog,
    AuditFixPreviewDialog,
    AuditWorker,
    CompletenessDialog,
)
from renamerr.models import FileNode
from renamerr.naming.style import DEFAULT_REPLACEMENTS, DEFAULT_TEMPLATES, NamingStyle
from renamerr.services.video import (
    EpisodeDetails,
    SeasonCompleteness,
    SeasonDetails,
    SeasonInfo,
    VideoIdentity,
)
from renamerr.providers.tmdb import ShowDetails


def _node(path: Path, is_dir: bool = False) -> FileNode:
    stat = path.stat()
    return FileNode(path, is_dir, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev)


def test_audit_dialog_previews_a_fix_before_emitting_plan(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    folder = tmp_path / "Movies"
    folder.mkdir()
    movie = folder / "Old Name.mkv"
    movie.write_bytes(b"movie")
    nodes = [_node(folder, True), _node(movie)]
    identities = {movie: VideoIdentity("movie", "New Name", year=2024)}
    finding = next(
        item for item in audit_video_library(nodes, identities)
        if item.code == "AU001" and item.path == movie
    )
    dialog = AuditDialog(
        (finding,),
        nodes,
        identities,
        season_year_enabled=True,
        templates=dict(DEFAULT_TEMPLATES),
        style=NamingStyle(dict(DEFAULT_REPLACEMENTS)),
    )
    qtbot.addWidget(dialog)
    monkeypatch.setattr(
        AuditFixPreviewDialog,
        "exec",
        lambda _self: QDialog.DialogCode.Accepted,
    )

    button = dialog.table.cellWidget(0, 5)
    with qtbot.waitSignal(dialog.fixRequested, timeout=1000) as signal:
        button.click()

    assert signal.args[0].ops[0].src == movie
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_completeness_dialog_lists_missing_aired_episodes(qtbot) -> None:
    report = (
        (
            "Example Show",
            (
                SeasonCompleteness(
                    season=1,
                    aired=(1, 2, 3),
                    present=(1, 3),
                    missing=(2,),
                ),
            ),
        ),
    )
    dialog = CompletenessDialog(report)
    qtbot.addWidget(dialog)

    assert dialog.table.rowCount() == 1
    assert dialog.table.item(0, 0).text() == "Example Show"
    assert dialog.table.item(0, 4).text() == "E02"


def test_audit_worker_builds_completeness_using_aired_episodes_only(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    episode = tmp_path / "Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    identity = VideoIdentity(
        "tv", "Show", series="Show", first_air_year=2020,
        season=1, episode=1, episode_title="Pilot",
        provider="TMDb", provider_id=123,
    )

    class FakeProvider:
        def __init__(self, _token: str) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def get_show(self, _series_id: int):
            return ShowDetails(
                "TMDb", 123, "Show",
                seasons=(SeasonDetails(1, "Season 1", "2020-01-01", 3),),
            )

        def get_season(self, _series_id: int, season_number: int):
            return SeasonInfo(
                "TMDb", 123, season_number, "Season 1", "2020-01-01", 3,
                episodes=(
                    EpisodeDetails("TMDb", 123, 1, 1, "Pilot", "2020-01-01"),
                    EpisodeDetails("TMDb", 123, 1, 2, "Second", "2020-01-08"),
                    EpisodeDetails("TMDb", 123, 1, 3, "Future", "2099-01-01"),
                ),
            )

    monkeypatch.setattr("renamerr.gui.audit_dialog.TMDbProvider", FakeProvider)
    worker = AuditWorker(
        [_node(episode)],
        {episode: identity},
        season_year_enabled=True,
        templates=dict(DEFAULT_TEMPLATES),
        style=NamingStyle(dict(DEFAULT_REPLACEMENTS)),
        token="test-token",
    )

    with qtbot.waitSignal(worker.signals.completed, timeout=1000) as signal:
        worker.run()

    findings, reports = signal.args[0]
    assert len(reports) == 1
    show, seasons = reports[0]
    assert show == "Show"
    assert seasons[0].aired == (1, 2)
    assert seasons[0].present == (1,)
    assert seasons[0].missing == (2,)
    assert any(item.code == "AU003" and "missing E02" in item.message for item in findings)
