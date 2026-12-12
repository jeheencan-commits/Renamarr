from pathlib import Path

from renamerr.main import MainWindow


def test_window_shows_movie_and_episode_interpretations(qtbot, tmp_path: Path) -> None:
    (tmp_path / "Snowpiercer (2013).mkv").write_bytes(b"movie")
    (tmp_path / "Ride.or.Die.S01E03.Strangers.on.a.Train.mkv").write_bytes(b"episode")

    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()

    assert window.table.rowCount() == 2
    rows = {
        window.table.item(row, 1).text(): row
        for row in range(window.table.rowCount())
    }
    movie_row = rows["Snowpiercer (2013).mkv"]
    episode_row = rows["Ride.or.Die.S01E03.Strangers.on.a.Train.mkv"]

    assert window.table.item(movie_row, 2).text() == "MOVIE"
    assert window.table.item(movie_row, 3).text() == "Snowpiercer"
    assert window.table.item(movie_row, 4).text() == "2013"
    assert window.table.item(episode_row, 2).text() == "TV"
    assert window.table.item(episode_row, 3).text() == "Ride or Die"
    assert window.table.item(episode_row, 5).text() == "S01E03"
    assert window.table.item(episode_row, 6).text() == "Strangers on a Train"
    window.table.selectRow(movie_row)
    assert window.search_button.isEnabled()
    assert "No files changed" in window.status_label.text()
