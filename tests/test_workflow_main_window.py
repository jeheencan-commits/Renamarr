from pathlib import Path

from PySide6.QtCore import Qt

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
