from pathlib import Path

from PySide6.QtCore import Qt

from renamerr.gui.pages import AddPage, ApplyPage, ReviewPage, StepIndicator
from renamerr.gui.review_model import ReviewModel, ReviewNode


def test_step_indicator_emits_requested_step(qtbot) -> None:
    indicator = StepIndicator()
    qtbot.addWidget(indicator)
    indicator.set_current(1)
    with qtbot.waitSignal(indicator.stepSelected, timeout=1000) as signal:
        qtbot.mouseClick(indicator.buttons[1], Qt.MouseButton.LeftButton)
    assert signal.args == [1]


def test_add_page_adds_unique_folders_and_emits_scan_request(qtbot, tmp_path: Path) -> None:
    first = tmp_path / "Movies"
    second = tmp_path / "TV"
    first.mkdir()
    second.mkdir()
    page = AddPage()
    qtbot.addWidget(page)

    assert page.add_folder(first)
    assert not page.add_folder(first)
    assert page.add_folder(second)
    assert page.selected_folders() == [first.resolve(), second.resolve()]

    with qtbot.waitSignal(page.scanRequested, timeout=1000) as signal:
        qtbot.mouseClick(page.scan_button, Qt.MouseButton.LeftButton)
    assert signal.args == [[first.resolve(), second.resolve()]]


def test_add_page_rejects_missing_or_symlink_folders(qtbot, tmp_path: Path) -> None:
    page = AddPage()
    qtbot.addWidget(page)
    assert not page.add_folder(tmp_path / "missing")
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        return
    assert not page.add_folder(link)


def test_review_page_only_green_selects_green_file_rows(qtbot, tmp_path: Path) -> None:
    group = ReviewNode("Movie group")
    green = ReviewNode("Film.mkv", path=tmp_path / "Film.mkv", status="Green")
    yellow = ReviewNode("Unclear.mkv", path=tmp_path / "Unclear.mkv", status="Yellow")
    group.add_child(green)
    group.add_child(yellow)
    page = ReviewPage(ReviewModel([group]))
    qtbot.addWidget(page)

    qtbot.mouseClick(page.only_green_button, Qt.MouseButton.LeftButton)

    assert page.model.checked_paths() == [green.path]


def test_apply_page_emits_apply_and_undo_requests(qtbot) -> None:
    page = ApplyPage()
    qtbot.addWidget(page)
    page.set_summary("Three operations are ready.", 3)

    with qtbot.waitSignal(page.applyRequested, timeout=1000):
        qtbot.mouseClick(page.apply_button, Qt.MouseButton.LeftButton)
    page.set_history([
        {
            "id": "batch-123",
            "created_at": 1_797_000_000_000_000_000,
            "label": "Movie batch",
            "state": "applied",
        }
    ])
    page.set_result(["Renamed Film.mkv"], undo_available=True)
    with qtbot.waitSignal(page.undoRequested, timeout=1000) as signal:
        qtbot.mouseClick(page.undo_button, Qt.MouseButton.LeftButton)
    assert signal.args == ["batch-123"]
    assert page.history_list.count() == 1
    assert "2026-" in page.history_list.item(0).text()
    assert page.results.count() == 1
    assert page.summary.text() == "Three operations are ready."


def test_settings_dialog_saves_templates_style_and_season_year(qtbot) -> None:
    from PySide6.QtWidgets import QDialog

    from renamerr.gui.settings_dialog import SettingsDialog
    from renamerr.settings import default_settings

    dialog = SettingsDialog(default_settings())
    qtbot.addWidget(dialog)

    movie_file_index = dialog.template_selector.findData("movie_file")
    dialog.template_selector.setCurrentIndex(movie_file_index)
    dialog.preview.template_edit.setText("{Title} - {Year}")
    dialog.preview.values["Title"] = "Film: Special"
    colon_row = next(
        row for row in range(dialog.replacement_table.rowCount())
        if dialog.replacement_table.item(row, 0).text() == ":"
    )
    dialog.replacement_table.item(colon_row, 1).setText("_")
    assert dialog.preview.preview_label.text() == "Film_ Special - 2013"
    dialog.season_year_checkbox.setChecked(False)
    dialog.add_replacement_button.click()
    row = dialog.replacement_table.rowCount() - 1
    dialog.replacement_table.item(row, 0).setText("~")
    dialog.replacement_table.item(row, 1).setText("_")

    dialog._save()

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.settings["templates"]["movie_file"] == "{Title} - {Year}"
    assert dialog.settings["season_year_enabled"] is False
    assert dialog.settings["replacements"]["~"] == "_"


def test_undo_history_disables_batches_that_are_already_undone(qtbot) -> None:
    page = ApplyPage()
    qtbot.addWidget(page)
    page.set_history([
        {"id": "old", "label": "Old batch", "state": "undone"},
        {"id": "new", "label": "New batch", "state": "applied"},
    ])

    assert page.undo_button.isEnabled()
    assert page.history_list.item(0).flags() & Qt.ItemFlag.ItemIsEnabled == Qt.ItemFlag(0)
    assert page.history_list.currentItem().data(Qt.ItemDataRole.UserRole) == "new"
