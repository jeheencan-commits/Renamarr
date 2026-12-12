"""Whole-plan and per-operation filesystem validation."""

from __future__ import annotations

import os
import time
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from stat import stat_result

from renamerr.models import FileNode, Finding, Plan, PlanOp

RECENT_WINDOW_NS = 60_000_000_000
MAX_COMPONENT_BYTES = 255
MAX_PATH_BYTES = 4096


def _key(path: Path) -> str:
    return unicodedata.normalize("NFC", str(path)).casefold()


def _nearest_existing(path: Path) -> Path | None:
    candidate = path
    while not candidate.exists():
        parent = candidate.parent
        if parent == candidate:
            return None
        candidate = parent
    return candidate


def _finding(code: str, severity: str, path: Path | None, message: str) -> Finding:
    return Finding(code, severity, path, message)


def validate_operation(
    operation: PlanOp,
    *,
    source_snapshot: FileNode | None = None,
    planned_sources: set[str] | None = None,
    now_ns: int | None = None,
    source_will_be_created: bool = False,
) -> list[Finding]:
    """Validate one operation immediately before it is applied."""
    findings: list[Finding] = []
    planned_sources = planned_sources or set()
    now_ns = time.time_ns() if now_ns is None else now_ns
    src, dst = operation.src, operation.dst

    for candidate in (src, dst):
        if candidate is None:
            continue
        if len(os.fsencode(str(candidate))) > MAX_PATH_BYTES or any(
            len(os.fsencode(part)) > MAX_COMPONENT_BYTES for part in candidate.parts
        ):
            findings.append(
                _finding("E_TOO_LONG", "error", candidate, "The path exceeds the supported length.")
            )

    if operation.op in {"rename", "move"}:
        if src is None:
            findings.append(_finding("E_MISSING", "error", None, "The source path is missing."))
            return findings

        current: stat_result | None = None
        if not source_will_be_created:
            if not os.path.lexists(src):
                findings.append(_finding("E_MISSING", "error", src, "The source no longer exists."))
                return findings
            if src.is_symlink():
                findings.append(
                    _finding("E_SYMLINK", "error", src, "Symbolic links are not renamed.")
                )
                return findings
            try:
                current = src.stat(follow_symlinks=False)
            except OSError as exc:
                findings.append(_finding("E_MISSING", "error", src, str(exc)))
                return findings

        if current is not None and source_snapshot is not None and (
            current.st_size != source_snapshot.size
            or current.st_mtime_ns != source_snapshot.mtime_ns
            or current.st_ino != source_snapshot.inode
            or current.st_dev != source_snapshot.dev
        ):
            findings.append(
                _finding("E_STALE", "error", src, "The source changed after it was scanned.")
            )
        if (
            current is not None
            and current.st_mtime_ns <= now_ns
            and now_ns - current.st_mtime_ns < RECENT_WINDOW_NS
        ):
            findings.append(
                _finding("W_RECENT", "warning", src, "This file changed in the last 60 seconds.")
            )
        if dst is None:
            findings.append(_finding("E_DEST", "error", src, "A rename destination is missing."))
            return findings
        if os.path.lexists(dst) and _key(dst) not in planned_sources:
            findings.append(
                _finding("E_EXISTS", "error", dst, "The destination already exists.")
            )

        parent = _nearest_existing(dst.parent)
        if parent is None or not parent.is_dir() or not os.access(parent, os.W_OK):
            findings.append(
                _finding(
                    "E_NO_PERM", "error", dst.parent,
                    "The destination folder is not writable.",
                )
            )
        else:
            try:
                source_parent = _nearest_existing(src.parent)
                source_device = (
                    current.st_dev
                    if current is not None
                    else source_parent.stat().st_dev
                    if source_parent is not None
                    else parent.stat().st_dev
                )
                if source_device != parent.stat().st_dev:
                    findings.append(
                        _finding(
                            "E_CROSS_DEVICE", "error", dst,
                            "The operation crosses filesystems.",
                        )
                    )
            except OSError as exc:
                findings.append(_finding("E_NO_PERM", "error", parent, str(exc)))

    elif operation.op == "mkdir":
        if dst is None:
            findings.append(_finding("E_DEST", "error", None, "A folder destination is missing."))
        else:
            if os.path.lexists(dst) and (dst.is_symlink() or not dst.is_dir()):
                findings.append(
                    _finding(
                        "E_EXISTS", "error", dst,
                        "A non-folder already occupies the destination.",
                    )
                )
            parent = _nearest_existing(dst.parent)
            if parent is None or not parent.is_dir() or not os.access(parent, os.W_OK):
                findings.append(
                    _finding(
                        "E_NO_PERM", "error", dst.parent,
                        "The destination folder is not writable.",
                    )
                )

    elif operation.op == "rmdir":
        if src is None or src.is_symlink() or not src.is_dir():
            findings.append(
                _finding("E_MISSING", "error", src, "The folder to remove is missing.")
            )
    else:
        findings.append(
            _finding("E_OPERATION", "error", src, f"Unknown operation: {operation.op}")
        )
    return findings


def validate_plan(
    plan: Plan,
    snapshots: Mapping[Path, FileNode] | None = None,
    *,
    now_ns: int | None = None,
) -> list[Finding]:
    """Validate destination uniqueness and every operation in a plan."""
    snapshots = snapshots or {}
    findings = list(plan.conflicts)
    sources = {_key(op.src) for op in plan.ops if op.src is not None}
    destinations: dict[str, PlanOp] = {}
    produced: set[str] = set()

    for operation in plan.ops:
        source_will_be_created = (
            operation.src is not None and _key(operation.src) in produced
        )
        if operation.dst is not None:
            key = _key(operation.dst)
            if key in destinations:
                findings.append(
                    _finding(
                        "E_DUP_DST", "error", operation.dst,
                        "Two operations target the same path.",
                    )
                )
            else:
                destinations[key] = operation
        findings.extend(
            validate_operation(
                operation,
                source_snapshot=snapshots.get(operation.src) if operation.src else None,
                planned_sources=sources,
                now_ns=now_ns,
                source_will_be_created=source_will_be_created,
            )
        )
        if operation.dst is not None:
            produced.add(_key(operation.dst))
    return findings
