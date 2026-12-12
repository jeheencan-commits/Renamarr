from pathlib import Path

from renamerr.main import MainWindow
from renamerr.metadata import MediaCandidate, SeasonDetails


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



def test_seasonless_episode_requires_user_season_choice(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    from renamerr.main import QInputDialog

    (tmp_path / "Signal.E01.720p.HDTV.x264.mkv").write_bytes(b"episode")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    window.table.selectRow(0)

    parsed = window._parsed_by_row[0]
    candidate = MediaCandidate("TMDb", 42, "tv", "Signal", 2016)
    season = SeasonDetails(2, "Season 2", "2016-03-11", 16)
    chosen: list[tuple[object, ...]] = []

    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        lambda *args: ("Season 02 — Season 2 (2016; 16 episodes)", True),
    )
    monkeypatch.setattr(
        window,
        "_start_episode_verification",
        lambda token, match, resolved, number: chosen.append(
            (token, match, resolved, number)
        ),
    )

    window._choose_season(
        parsed,
        candidate,
        "test-token",
        [season],
        tmp_path / "Signal.E01.720p.HDTV.x264.mkv",
    )

    assert window._parsed_by_row[0].season == 2
    assert window._parsed_by_row[0].episode == 1
    assert not any("Season is missing" in warning for warning in window._parsed_by_row[0].warnings)
    assert window.table.item(0, 5).text() == "S02E01"
    assert chosen[0][0] == "test-token"
    assert chosen[0][1] == candidate
    assert chosen[0][2].season == 2
    assert chosen[0][3] == 2
    assert (tmp_path / "Signal.E01.720p.HDTV.x264.mkv").read_bytes() == b"episode"
