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
    same_title = next(group for group in groups if group.year if False)
