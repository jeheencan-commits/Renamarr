"""Shared immutable and mutable data models for the Renamerr pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any


class Kind(StrEnum):
    MOVIE = "movie"
    EPISODE = "episode"
    BOOK_FILE = "book_file"
    BOOK_FOLDER = "book_folder"
    SIDECAR = "sidecar"
    OTHER = "other"


class Confidence(StrEnum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


@dataclass(frozen=True, slots=True)
class FileNode:
    path: Path
    is_dir: bool
    size: int
    mtime_ns: int
    inode: int
    dev: int


@dataclass(slots=True)
class ParsedName:
    kind: Kind
    title: str
    year: int | None = None
    season: int | None = None
    episodes: list[int] = field(default_factory=list)
    absolute: int | None = None
    date_candidates: list[date] = field(default_factory=list)
    author: str | None = None
    series: str | None = None
    number: str | None = None
    asin: str | None = None
    isbn: str | None = None
    tags: list[str] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    episode_title: str | None = None
    date_token: str | None = None
    numeric_suffix: str | None = None
    original: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.flags or self.warnings)


@dataclass(slots=True)
class Candidate:
    provider: str
    provider_id: str
    title: str
    year: int | None
    score: float
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Group:
    id: str
    kind: Kind
    nodes: list[FileNode]
    parsed: list[ParsedName]
    candidates: list[Candidate] = field(default_factory=list)
    chosen: Candidate | None = None
    confidence: Confidence = Confidence.YELLOW
    reasons: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Finding:
    code: str
    severity: str
    path: Path | None
    message: str
    suggestion: str | None = None


@dataclass(slots=True)
class PlanOp:
    seq: int
    op: str
    src: Path | None
    dst: Path | None
    is_dir: bool
    group_id: str
    state: str = "pending"
    reasons: list[str] = field(default_factory=list)
    result: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class Plan:
    ops: list[PlanOp] = field(default_factory=list)
    conflicts: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)
