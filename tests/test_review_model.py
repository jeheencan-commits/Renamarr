from pathlib import Path

from PySide6.QtCore import Qt

from renamerr.gui.review_model import ReviewModel, ReviewNode


def make_model(tmp_path: Path) -> tuple[ReviewModel, ReviewNode, ReviewNode, ReviewNode]:
    group = ReviewNode("Movie: Snowpiercer (2013)", status="Green", match="TMDb")
    video = ReviewNode(
        "Snowpiercer.2013.mkv", "Snowpiercer (2013).mkv", "Green",
        "Snowpiercer (2013)", tmp_path / "Snowpiercer.2013.mkv",
    )
    subtitle = ReviewNode(
        "Snowpiercer.2013.en.srt", "Snowpiercer (2013).en.srt", "Green",
        "Sidecar", tmp_path / "Snowpiercer.2013.en.srt",
    )
    group.add_child(video)
    group.add_child(subtitle)
    return ReviewModel([group]), group, video, subtitle


def test_review_model_exposes_tree_structure_and_columns(tmp_path: Path) -> None:
    model, group, _video, _subtitle = make_model(tmp_path)

    assert model.columnCount() == 4
    assert model.rowCount() == 1
    group_index = model.index(0, 0)
    assert model.rowCount(group_index) == 2
    assert model.data(model.index(0, 0, group_index)) == "Snowpiercer.2013.mkv"
    assert model.headerData(1, Qt.Orientation.Horizontal) == "New Name"
    assert model.parent(model.index(0, 0, group_index)) == group_index
    assert group.status == "Green"


def test_group_checkbox_selects_and_deselects_all_files(tmp_path: Path) -> None:
    model, _group, video, subtitle = make_model(tmp_path)
    group_index = model.index(0, 0)

    assert model.data(group_index, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked
    assert model.setData(
        group_index, Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole
    )
    assert video.checked and subtitle.checked
    assert model.data(group_index, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
    assert model.checked_paths() == [video.path, subtitle.path]

    model.setData(
        model.index(0, 0, group_index),
        Qt.CheckState.Unchecked,
        Qt.ItemDataRole.CheckStateRole,
    )
    assert model.data(group_index, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.PartiallyChecked
    assert model.checked_paths() == [subtitle.path]


def test_review_model_allows_editing_new_names_only_on_file_rows(tmp_path: Path) -> None:
    model, _group, video, _subtitle = make_model(tmp_path)
    group_index = model.index(0, 0)
    file_index = model.index(0, 1, group_index)

    assert model.flags(file_index) & Qt.ItemFlag.ItemIsEditable
    assert not (model.flags(model.index(0, 1)) & Qt.ItemFlag.ItemIsEditable)
    assert model.setData(file_index, "Snowpiercer (2013) - part1.mkv")
    assert video.new_name == "Snowpiercer (2013) - part1.mkv"
    assert model.set_new_name(video.path, "Snowpiercer (2013).mkv")
    assert model.data(file_index) == "Snowpiercer (2013).mkv"


def test_review_model_status_and_tooltip_are_visible(tmp_path: Path) -> None:
    model, _group, video, _subtitle = make_model(tmp_path)
    index = model.index(0, 2, model.index(0, 0))

    assert model.data(index) == "Green"
    assert model.data(index, Qt.ItemDataRole.DecorationRole).isNull() is False
    assert model.data(index, Qt.ItemDataRole.ToolTipRole) == str(video.path)
