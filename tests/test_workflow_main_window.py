import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer

from renamerr.gui.main_window import WorkflowMainWindow


def test_workflow_window_starts_on_add_step(qtbot) -> None:
    window = WorkflowMainWindow()
    qtbot.addWidget(window)

    assert window.pages.currentIndex() == 0
    assert window.step_indicator.buttons[0].isChecked()
    assert not window.apply_page.apply_button.isEnabled()


def test_workflow_window_scans_off_ui_thread_and_opens_review(
    qtbot, tmp_path: Path
) -> None:
    folder = tmp_path / "Movies"
    folder.mkdir()
    movie = folder / "Snowpiercer (2013).mkv"
    movie.write_bytes(b"placeholder")
    window = WorkflowMainWindow()
    qtbot.addWidget(window)
    assert window.add_page.add_folder(folder)

    qtbot.mouseClick(window.add_page.scan_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window._scanned, timeout=5000)

    assert window.pages.currentIndex() == 1
    assert window.workflow_service is not None
    assert len(window._snapshots) >= 1
    assert movie.exists()
    assert window.review_page.model.rowCount() == 1
    group = window.review_page.model.index(0, 0)
    assert window.review_page.model.rowCount(group) == 1
    assert window.review_page.model.data(
        window.review_page.model.index(0, 0, group)
    ) == "Snowpiercer (2013).mkv"


def test_review_screen_displays_confirmed_episode_air_date_as_iso(qtbot, tmp_path: Path) -> None:
    from renamerr.services.video import VideoIdentity

    folder = tmp_path / "Shows"
    folder.mkdir()
    episode = folder / "Show.S01E01.mkv"
    episode.write_bytes(b"placeholder")
    window = WorkflowMainWindow()
    qtbot.addWidget(window)
    assert window.add_page.add_folder(folder)

    qtbot.mouseClick(window.add_page.scan_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window._scanned, timeout=5000)

    window._confirmed_video_identities[episode] = VideoIdentity(
        "tv", "Show", series="Show", first_air_year=2026,
        season=1, episode=1, episode_title="Pilot", air_date="2026-01-03",
        season_year=2026,
    )
    window._refresh_review_model()

    group = window.review_page.model.index(0, 0)
    item = window.review_page.model.index(0, 3, group)
    match = window.review_page.model.data(item)
    assert "Air date: 2026-01-03" in match


def test_gui_review_apply_and_undo_round_trip(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    from renamerr.database import Database
    from renamerr.exec.executor import Executor
    from renamerr.exec.journal import Journal
    from renamerr.gui.main_window import QMessageBox
    from renamerr.scanner import scan_folder
    from renamerr.services.video import VideoIdentity
    from renamerr.services.video_workflow import VideoWorkflowService

    folder = tmp_path / "Unsorted"
    folder.mkdir()
    movie = folder / "Snowpiercer.2013.mkv"
    movie.write_bytes(b"movie")

    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = VideoWorkflowService(Executor(journal))
    window = WorkflowMainWindow()
    qtbot.addWidget(window)
    window.workflow_service = service
    window._snapshots = service.scan(tmp_path)
    window._files = scan_folder(folder)
    window._media_roots = [folder for _ in window._files]
    window._scanned = True
    window._confirmed_video_identities = {
        movie: VideoIdentity("movie", "Snowpiercer", year=2013)
    }
    window._refresh_review_model()
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
    )

    group = window.review_page.model.index(0, 0)
    item = window.review_page.model.index(0, 0, group)
    assert (
        window.review_page.model.data(item, Qt.ItemDataRole.CheckStateRole)
        == Qt.CheckState.Checked
    )
    window._apply_approved_plan()
    qtbot.waitUntil(
        lambda: window._apply_worker is None and window._last_batch_id is not None,
        timeout=5000,
    )

    batch_id = window._last_batch_id
    renamed_folder = tmp_path / "Snowpiercer (2013)"
    renamed_movie = renamed_folder / "Snowpiercer (2013).mkv"
    assert renamed_movie.read_bytes() == b"movie"
    assert window.apply_page.history_list.count() == 1

    window._undo_selected_batch(batch_id)
    qtbot.waitUntil(
        lambda: window._undo_worker is None and movie.exists(),
        timeout=5000,
    )
    assert movie.read_bytes() == b"movie"
    assert folder.is_dir()
    assert not renamed_folder.exists()
    assert journal.get_batch(batch_id)["state"] == "undone"


def test_500_file_scan_keeps_gui_event_loop_responsive(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    from renamerr.services.video_workflow import VideoWorkflowService

    folder = tmp_path / "Large Library"
    folder.mkdir()
    for index in range(500):
        (folder / f"Movie {index:03d} (2020).mkv").touch()

    original_scan = VideoWorkflowService.scan

    def slow_scan(service, root):
        time.sleep(0.2)
        return original_scan(service, root)

    monkeypatch.setattr(VideoWorkflowService, "scan", slow_scan)
    window = WorkflowMainWindow()
    qtbot.addWidget(window)
    assert window.add_page.add_folder(folder)
    heartbeat: list[bool] = []
    QTimer.singleShot(20, lambda: heartbeat.append(True))

    qtbot.mouseClick(window.add_page.scan_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: bool(heartbeat), timeout=1000)
    assert not window._scanned
    qtbot.waitUntil(lambda: window._scanned, timeout=10000)
    assert len(window._files) == 500
