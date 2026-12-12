from pathlib import Path

from renamerr.database import Database
from renamerr.match.corrections import CorrectionStore
from renamerr.match.group import group_parsed_names, normalize_title
from renamerr.match.scoring import score_candidates
from renamerr.metadata import MediaCandidate
from renamerr.models import Confidence, FileNode, Kind, ParsedName


def _node(path: Path) -> FileNode:
    return FileNode(path, False, 1, 1, 1, 1)


def test_group_normalization_uses_title_and_year_only() -> None:
    first = ParsedName(Kind.MOVIE, "The Matrix", 1999, tags=["release:1080p"])
    second = ParsedName(Kind.MOVIE, "Matrix", 1999, tags=["release:720p"])
    other_year = ParsedName(Kind.MOVIE, "Matrix", 2021)
    entries = [
        (_node(Path("first.mkv")), first),
        (_node(Path("second.mkv")), second),
        (_node(Path("third.mkv")), other_year),
    ]

    groups = group_parsed_names(entries)

    assert len(groups) == 2
    same_title = next(group for group in groups if len(group.nodes) == 2)
    assert same_title.kind == Kind.MOVIE
    assert {node.path.name for node in same_title.nodes} == {"first.mkv", "second.mkv"}
    assert normalize_title("The Boiúna & Sea (2020)", 2020) == "boiuna and sea"


def test_sidecars_join_the_matching_episode_group() -> None:
    episode = ParsedName(Kind.EPISODE, "Signal", 2016, 2, [13])
    sidecar = ParsedName(Kind.SIDECAR, "Signal", 2016, 2, [13])
    groups = group_parsed_names(
        [
            (_node(Path("Signal.S02E13.mkv")), episode),
            (_node(Path("Signal.S02E13.en.srt")), sidecar),
        ]
    )

    assert len(groups) == 1
    assert groups[0].kind == Kind.EPISODE
    assert len(groups[0].nodes) == 2


def test_shared_signal_titles_with_different_years_remain_ambiguous() -> None:
    candidates = [
        MediaCandidate("TMDb", 42, "tv", "Signal", 2016),
        MediaCandidate("TMDb", 43, "tv", "Signal", 2020),
    ]

    result = score_candidates("Signal", None, candidates)

    assert result.confidence == Confidence.YELLOW
    assert [item.candidate.provider_id for item in result.ranked] == [42, 43]
    assert "different years" in result.reasons[0]


def test_scoring_uses_exact_title_year_and_confidence_thresholds() -> None:
    exact = MediaCandidate("TMDb", 1, "movie", "Alfie", 1966)
    close_year = MediaCandidate("TMDb", 2, "movie", "Alfie", 1967)
    wrong_year = MediaCandidate("TMDb", 3, "movie", "Alfie", 2004)

    assert score_candidates("Alfie", 1966, [exact]).confidence == Confidence.GREEN
    assert score_candidates("Alfie", 1966, [close_year]).confidence == Confidence.GREEN
    result = score_candidates("Alfie", 1966, [wrong_year])
    assert result.confidence == Confidence.RED
    assert result.ranked[0].score == 0.5
    assert score_candidates("Alfie", None, [exact]).confidence == Confidence.YELLOW
    assert score_candidates("Alfie", 1966, []).confidence == Confidence.RED


def test_saved_correction_is_reused_and_wins_confidence(tmp_path: Path) -> None:
    store = CorrectionStore(Database(tmp_path / "corrections.sqlite3"))
    store.save("episode", "The Signal", 2016, "TMDb", 42)
    correction = store.get("episode", "Signal", 2016)

    assert correction is not None
    assert correction.provider_id == "42"
    candidates = [
        MediaCandidate("TMDb", 43, "tv", "Signal", 2016),
        MediaCandidate("TMDb", 42, "tv", "Signal", 2016),
    ]
    prioritized, _ = store.prioritize(candidates, "episode", "Signal", 2016)
    result = score_candidates(
        "Signal", 2016, prioritized, corrected_provider_id=correction.provider_id
    )

    assert prioritized[0].provider_id == 42
    assert "Remembered choice." in prioritized[0].match_reasons
    assert result.confidence == Confidence.GREEN
    assert result.ranked[0].candidate.provider_id == 42
    assert "Remembered choice." in result.ranked[0].reasons
