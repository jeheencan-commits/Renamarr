from pathlib import Path

from renamerr.database import Database
from renamerr.main import MainWindow, QDialog, QInputDialog, QMessageBox
from renamerr.match.corrections import CorrectionStore
from renamerr.metadata import (
    EpisodeDetails,
    EpisodeGroup,
    MediaCandidate,
    MovieDetails,
    SeasonDetails,
    SeasonInfo,
)
from renamerr.parser import parse_filename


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
        lambda token, match, resolved, number, _path: chosen.append(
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



def test_date_like_suffix_is_compared_with_tmdb_air_date(
    qtbot, monkeypatch
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.E13.160304.HDTV.H264.1080p-Rumors")
    details = EpisodeDetails(
        "TMDb", 42, 2, 13, "The Thirteenth Episode", "2016-03-04"
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: messages.append(args[2]),
    )

    window._show_episode_details(parsed, details)

    assert "160304" in messages[0]
    assert "matches TMDb air date 2016-03-04" in messages[0]
    assert "Air date: 2016-03-04" in messages[0]


def test_date_like_suffix_conflict_is_explicitly_reported(
    qtbot, monkeypatch
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.E13.160304.HDTV.H264.1080p-Rumors")
    details = EpisodeDetails(
        "TMDb", 42, 2, 13, "The Thirteenth Episode", "2016-03-05"
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: messages.append(args[2]),
    )

    window._show_episode_details(parsed, details)

    assert "CONFLICTS with TMDb air date 2016-03-05" in messages[0]


def test_numeric_episode_suffix_remains_unresolved_after_metadata_lookup(
    qtbot, monkeypatch
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.S02E02.2.1080p.HMAX.WEB-DL.DDP2.0.H.264-Normal1406")
    details = EpisodeDetails(
        "TMDb", 42, 2, 2, "The Second Episode", "2016-03-04"
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: messages.append(args[2]),
    )

    window._show_episode_details(parsed, details)

    assert "Unresolved numeric suffix: .2." in messages[0]
    assert "has not assigned it a meaning" in messages[0]


def test_episode_title_match_ignores_punctuation_and_case(qtbot, monkeypatch) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Ride.or.Die.S01E03.Strangers.on.a.Train.1080p.WEBRip")
    details = EpisodeDetails("TMDb", 42, 1, 3, "STRANGERS ON A TRAIN")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_episode_details(parsed, details)

    assert "detected episode title matches TMDb" in messages[0]
    assert "REVIEW REQUIRED" not in messages[0]


def test_episode_title_mismatch_requires_review_in_file_row(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    filename = "Ride.or.Die.S01E03.Strangers.on.a.Train.mkv"
    (tmp_path / filename).write_bytes(b"episode")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    details = EpisodeDetails("TMDb", 42, 1, 3, "The Spanish Prisoner")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_episode_details(parsed, details)

    assert "REVIEW REQUIRED" in messages[0]
    assert "differs from the TMDb title" in messages[0]
    assert window.table.item(0, 7).text() == "Review"
    assert window._parsed_by_row[0].needs_review
    assert "differs from TMDb title" in window.table.item(0, 7).toolTip()


def test_missing_filename_episode_title_requires_review(qtbot, monkeypatch) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.S01E03.1080p.HDTV.x264")
    details = EpisodeDetails("TMDb", 42, 1, 3, "Episode Three")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_episode_details(parsed, details)

    assert "filename contains no episode title" in messages[0]
    assert "REVIEW REQUIRED" in messages[0]


def test_missing_tmdb_episode_title_is_reported_as_unresolved(
    qtbot, monkeypatch
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.S01E03.Episode.Three.1080p.HDTV")
    details = EpisodeDetails("TMDb", 42, 1, 3, "")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_episode_details(parsed, details)

    assert "TMDb did not supply an episode title" in messages[0]
    assert "cannot be compared" in messages[0]
    assert "REVIEW REQUIRED" in messages[0]


def test_matching_date_token_does_not_clear_missing_title_review(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    filename = "Signal.S02E13.160304.HDTV.H264.1080p.mkv"
    (tmp_path / filename).write_bytes(b"episode")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    details = EpisodeDetails("TMDb", 42, 2, 13, "The Thirteenth Episode", "2016-03-04")
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    assert window.table.item(0, 7).text() == "Review"
    window._show_episode_details(parsed, details)

    assert window.table.item(0, 7).text() == "Review"
    assert window._parsed_by_row[0].needs_review
    assert any(
        warning.startswith("Filename episode title is missing")
        for warning in window._parsed_by_row[0].warnings
    )
    assert not any(
        warning.startswith("Date-like numeric token")
        for warning in window._parsed_by_row[0].warnings
    )


def test_conflicting_date_token_keeps_file_in_review_state(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    filename = "Signal.S02E13.160304.HDTV.H264.1080p.mkv"
    (tmp_path / filename).write_bytes(b"episode")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    details = EpisodeDetails("TMDb", 42, 2, 13, "The Thirteenth Episode", "2016-03-05")
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    window._show_episode_details(parsed, details)

    assert window.table.item(0, 7).text() == "Review"
    assert window._parsed_by_row[0].needs_review
    assert any(
        "conflicts with TMDb air date" in warning
        for warning in window._parsed_by_row[0].warnings
    )




def test_movie_metadata_match_is_shown_without_marking_review(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    filename = "Snowpiercer (2013).mkv"
    (tmp_path / filename).write_bytes(b"movie")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    details = MovieDetails(
        "TMDb", 99, "Snowpiercer", "2013-08-01",
        overview="A train travels through a frozen world.",
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_movie_details(parsed, details)

    assert "The detected movie title matches TMDb" in messages[0]
    assert "TMDb release year: 2013" in messages[0]
    assert window.table.item(0, 7).text() == "OK"


def test_movie_title_or_year_conflict_requires_review(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    filename = "Alfie (1966).mkv"
    (tmp_path / filename).write_bytes(b"movie")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    details = MovieDetails("TMDb", 100, "Alfie", "2004-10-22")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_movie_details(parsed, details)

    assert "differs from TMDb release year 2004" in messages[0]
    assert "REVIEW REQUIRED" in messages[0]
    assert window.table.item(0, 7).text() == "Review"
    assert any(
        "Filename year 1966 differs from TMDb release year 2004" in warning
        for warning in window._parsed_by_row[0].warnings
    )


def test_dotted_date_token_is_verified_using_iso_display_date(
    qtbot, monkeypatch
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("Signal.S02E13.2016.03.04.HDTV.H264.1080p")
    details = EpisodeDetails(
        "TMDb", 42, 2, 13, "The Thirteenth Episode", "2016-03-04"
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args: messages.append(args[2])
    )

    window._show_episode_details(parsed, details)

    assert "matches TMDb air date 2016-03-04" in messages[0]


def test_search_again_uses_manual_query_without_changing_parsed_identity(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "Snowpiercer (2013).mkv").write_bytes(b"movie")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    window.table.selectRow(0)
    monkeypatch.setattr(
        QInputDialog, "getText", lambda *args: ("Snowpiercer film", True)
    )
    calls: list[tuple[object, str]] = []
    monkeypatch.setattr(
        window,
        "_start_tmdb_search",
        lambda parsed, query: calls.append((parsed, query)),
    )

    window.search_again_selected_file()

    assert calls[0][0].title == "Snowpiercer"
    assert calls[0][1] == "Snowpiercer film"


def test_manual_candidate_selection_persists_correction(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    filename = "Snowpiercer (2013).mkv"
    (tmp_path / filename).write_bytes(b"movie")
    window = MainWindow()
    qtbot.addWidget(window)
    window.folder_label.setText(str(tmp_path))
    window.scan_selected_folder()
    parsed = window._parsed_by_row[0]
    candidate = MediaCandidate("TMDb", 99, "movie", "Snowpiercer", 2013)
    store = CorrectionStore(Database(tmp_path / "corrections.sqlite3"))
    window._correction_store = store

    class AcceptedDialog:
        selected_candidate = candidate

        def __init__(self, *_args) -> None:
            pass

        def exec(self) -> int:
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr("renamerr.main.CandidateDialog", AcceptedDialog)
    monkeypatch.setattr(window, "_verify_selected_movie", lambda *_args: None)

    window._show_candidates(parsed, [candidate], tmp_path / filename)

    correction = store.get("movie", "Snowpiercer", 2013)
    assert correction is not None
    assert correction.provider_id == "99"


def test_anime_absolute_mapping_flows_into_episode_verification(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("[Group] Naruto - 01 (1080p).mkv")
    candidate = MediaCandidate("TMDb", 42, "tv", "Naruto", 2002)
    episode = EpisodeDetails("TMDb", 42, 5, 1, "The Final Battle", "2006-02-08")
    season = SeasonInfo("TMDb", 42, 5, "Season 5", "2006-02-08", 1, (episode,))
    group = EpisodeGroup("absolute-1", "Absolute", 1, (episode,), group_type=2)
    selected = []
    monkeypatch.setattr(
        window,
        "_start_episode_verification",
        lambda token, match, resolved, number, path: selected.append(
            (token, match, resolved, number, path)
        ),
    )

    window._resolve_anime_mapping(
        parsed, candidate, "test-token", ([season], [group]), tmp_path / parsed.original
    )

    assert len(selected) == 1
    assert selected[0][0] == "test-token"
    assert selected[0][1] == candidate
    assert selected[0][2].season == 5
    assert selected[0][2].episode == 1
    # Absolute mapping resolves only the season/episode warning. The filename
    # still has no episode title, so that independent review warning must remain.
    assert selected[0][2].needs_review
    assert selected[0][2].warnings == ("Filename episode title is missing.",)
    assert selected[0][3] == 5
    assert selected[0][4] == tmp_path / parsed.original



def test_anime_regular_season_fallback_requires_explicit_confirmation(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("[Group] Naruto - 03 - Episode 3.mkv")
    candidate = MediaCandidate("TMDb", 42, "tv", "Naruto", 2002)
    seasons = [
        SeasonInfo(
            "TMDb", 42, 1, "Season 1", None, 2,
            (
                EpisodeDetails("TMDb", 42, 1, 1, "Episode 1"),
                EpisodeDetails("TMDb", 42, 1, 2, "Episode 2"),
            ),
        ),
        SeasonInfo(
            "TMDb", 42, 2, "Season 2", None, 1,
            (EpisodeDetails("TMDb", 42, 2, 1, "Episode 3"),),
        ),
    ]
    selected = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        window,
        "_start_episode_verification",
        lambda token, match, resolved, number, path: selected.append(resolved),
    )

    window._resolve_anime_mapping(
        parsed, candidate, "test-token", (seasons, []), tmp_path / parsed.original
    )

    assert len(selected) == 1
    assert selected[0].season == 2
    assert selected[0].episode == 1


def test_declined_anime_regular_season_fallback_stays_unresolved(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("[Group] Naruto - 03 - Episode 3.mkv")
    candidate = MediaCandidate("TMDb", 42, "tv", "Naruto", 2002)
    seasons = [
        SeasonInfo(
            "TMDb", 42, 1, "Season 1", None, 2,
            (
                EpisodeDetails("TMDb", 42, 1, 1, "Episode 1"),
                EpisodeDetails("TMDb", 42, 1, 2, "Episode 2"),
            ),
        ),
        SeasonInfo(
            "TMDb", 42, 2, "Season 2", None, 1,
            (EpisodeDetails("TMDb", 42, 2, 1, "Episode 3"),),
        ),
    ]
    selected = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args: QMessageBox.StandardButton.No,
    )
    monkeypatch.setattr(
        window,
        "_start_episode_verification",
        lambda *args: selected.append(args),
    )

    window._resolve_anime_mapping(
        parsed, candidate, "test-token", (seasons, []), tmp_path / parsed.original
    )

    assert selected == []
    assert "not confirmed" in window.status_label.text()

def test_ambiguous_anime_absolute_groups_require_user_selection(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    parsed = parse_filename("[Group] Naruto - 01 (1080p).mkv")
    candidate = MediaCandidate("TMDb", 42, "tv", "Naruto", 2002)
    first_episode = EpisodeDetails("TMDb", 42, 1, 1, "Start", "2002-10-03")
    second_episode = EpisodeDetails("TMDb", 42, 2, 1, "Later", "2003-01-08")
    seasons = [
        SeasonInfo("TMDb", 42, 1, "Season 1", "2002-10-03", 1, (first_episode,)),
        SeasonInfo("TMDb", 42, 2, "Season 2", "2003-01-08", 1, (second_episode,)),
    ]
    groups = [
        EpisodeGroup("absolute-a", "Absolute A", 1, (first_episode,), group_type=2),
        EpisodeGroup("absolute-b", "Absolute B", 1, (second_episode,), group_type=2),
        EpisodeGroup("absolute-too-short", "Incomplete Absolute", 1, (), group_type=2),
    ]
    selected = []
    offered_choices = []
    def choose_group(*args):
        offered_choices.extend(args[3])
        return "Absolute B (absolute-b)", True
    monkeypatch.setattr(QInputDialog, "getItem", choose_group)
    monkeypatch.setattr(
        window,
        "_start_episode_verification",
        lambda token, match, resolved, number, path: selected.append(resolved),
    )

    window._resolve_anime_mapping(
        parsed, candidate, "test-token", (seasons, groups), tmp_path / parsed.original
    )

    assert len(selected) == 1
    assert selected[0].season == 2
    assert selected[0].episode == 1
    assert offered_choices == [
        "Absolute A (absolute-a)",
        "Absolute B (absolute-b)",
    ]
