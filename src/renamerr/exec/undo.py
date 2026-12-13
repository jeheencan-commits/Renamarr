"""Pre-flight checked reverse execution for journaled batches."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

from renamerr.exec.fsops import mkdir_one, rename_noreplace, rmdir_empty
from renamerr.exec.journal import Journal


class UndoConflict(RuntimeError):
    """Undo was blocked because its pre-flight checks found conflicts."""


def _key(value: str | Path) -> str:
    return unicodedata.normalize("NFC", str(value)).casefold()


def _effective_after(
    path: Path,
    index: int,
    operations: list[dict[str, Any]],
) -> Path:
    """Resolve a path to its final location after later operations in the batch."""
    result = path
    for later in operations[index + 1 :]:
        if later["state"] != "done" or later["op"] not in {"rename", "move"}:
            continue
        if not later["src"] or not later["dst"]:
            continue
        source = Path(str(later["src"]))
        destination = Path(str(later["dst"]))
        if result == source or (bool(later["is_dir"]) and source in result.parents):
            result = destination / result.relative_to(source)
    return result


def _effective_source_slot(
    path: Path,
    index: int,
    operations: list[dict[str, Any]],
) -> Path:
    """Apply only later parent-directory renames to an operation's original slot."""
    result = path
    for later in operations[index + 1 :]:
        if (
            later["state"] != "done"
            or later["op"] not in {"rename", "move"}
            or not bool(later["is_dir"])
            or not later["src"]
            or not later["dst"]
        ):
            continue
        source = Path(str(later["src"]))
        if source in result.parents:
            result = Path(str(later["dst"])) / result.relative_to(source)
    return result


class UndoService:
    def __init__(self, journal: Journal | None = None) -> None:
        self.journal = journal or Journal()

    def _newer_batch_touched_paths(
        self, batch_id: str, paths: set[str], directories: set[str]
    ) -> bool:
        current = self.journal.get_batch(batch_id)
        if current is None:
            raise KeyError(batch_id)
        created_at = int(current["created_at"])
        for batch in self.journal.list_batches():
            if (
                int(batch["created_at"]) <= created_at
                or batch["id"] == batch_id
                or batch["state"] not in {"applied", "partial", "applying"}
            ):
                continue
            for operation in self.journal.list_operations(str(batch["id"])):
                touched = {
                    _key(value)
                    for value in (operation["src"], operation["dst"])
                    if value
                }
                newer_directories = {
                    _key(value)
                    for value in (operation["src"], operation["dst"])
                    if value and bool(operation["is_dir"])
                }
                if paths & touched:
                    return True
                if any(
                    Path(path).is_relative_to(Path(directory))
                    for path in touched for directory in directories
                ):
                    return True
                if any(
                    Path(path).is_relative_to(Path(directory))
                    for path in paths for directory in newer_directories
                ):
                    return True
        return False

    def undo(self, batch_id: str) -> None:
        batch = self.journal.get_batch(batch_id)
        if batch is None:
            raise KeyError(batch_id)
        if batch["state"] not in {"applied", "partial"}:
            raise UndoConflict("Only applied or partial batches can be undone.")

        operations = self.journal.list_operations(batch_id)
        completed = [operation for operation in operations if operation["state"] == "done"]
        paths = {
            _key(value)
            for operation in completed
            for value in (operation["src"], operation["dst"])
            if value
        }
        directory_paths = {
            _key(value)
            for operation in completed if bool(operation["is_dir"])
            for value in (operation["src"], operation["dst"]) if value
        }
        if self._newer_batch_touched_paths(batch_id, paths, directory_paths):
            raise UndoConflict("Undo the newer batch first.")

        final_destinations: set[str] = set()
        for index, operation in enumerate(operations):
            if operation["state"] != "done" or not operation["dst"]:
                continue
            destination = _effective_after(
                Path(str(operation["dst"])), index, operations
            )
            final_destinations.add(_key(destination))

        recreated_directories = {
            _key(_effective_source_slot(Path(str(operation["src"])), index, operations))
            for index, operation in enumerate(operations)
            if operation["state"] == "done"
            and operation["op"] == "rmdir"
            and operation["src"]
        }

        problems: list[str] = []
        for index, operation in enumerate(operations):
            if operation["state"] != "done":
                continue
            op = str(operation["op"])
            src = Path(str(operation["src"])) if operation["src"] else None
            dst = Path(str(operation["dst"])) if operation["dst"] else None
            current_dst = (
                _effective_after(dst, index, operations) if dst is not None else None
            )
            current_src = (
                _effective_source_slot(src, index, operations) if src is not None else None
            )
            if op in {"rename", "move"}:
                if current_dst is None or not current_dst.exists() or current_dst.is_symlink():
                    problems.append(f"Cannot undo: destination is missing: {current_dst}")
                if (
                    current_src is not None
                    and (current_src.exists() or current_src.is_symlink())
                    and _key(current_src) not in final_destinations
                ):
                    problems.append(
                        f"Cannot undo: original path is occupied: {current_src}"
                    )
            elif op == "mkdir":
                result = json.loads(str(operation.get("result") or "{}"))
                if result.get("created", True):
                    if (
                        current_dst is None
                        or not current_dst.is_dir()
                        or current_dst.is_symlink()
                    ):
                        problems.append(
                            f"Cannot undo: created folder is missing: {current_dst}"
                        )
                    elif any(
                        _key(child) not in final_destinations
                        for child in current_dst.iterdir()
                    ):
                        problems.append(
                            f"Cannot undo: created folder is not empty: {current_dst}"
                        )
            elif op == "rmdir":
                if (
                    current_src is None
                    or current_src.exists()
                    or current_src.is_symlink()
                ):
                    problems.append(
                        f"Cannot undo: removed folder path is occupied: {current_src}"
                    )
                elif not current_src.parent.exists() and not any(
                    _key(current_src.parent) == directory
                    or directory in {
                        _key(parent) for parent in current_src.parent.parents
                    }
                    for directory in recreated_directories
                ):
                    problems.append(
                        f"Cannot undo: parent folder is missing: {current_src.parent}"
                    )
        if problems:
            raise UndoConflict("\n".join(problems))

        try:
            for operation in reversed(completed):
                op = str(operation["op"])
                src = Path(str(operation["src"])) if operation["src"] else None
                dst = Path(str(operation["dst"])) if operation["dst"] else None
                if op in {"rename", "move"}:
                    assert src is not None and dst is not None
                    rename_noreplace(dst, src)
                elif op == "mkdir":
                    result = json.loads(str(operation.get("result") or "{}"))
                    if result.get("created", True):
                        assert dst is not None
                        rmdir_empty(dst)
                elif op == "rmdir":
                    assert src is not None
                    mkdir_one(src)
                self.journal.mark_operation(
                    batch_id, int(operation["seq"]), "undone"
                )
            self.journal.mark_batch(batch_id, "undone")
        except Exception:
            self.journal.mark_batch(batch_id, "partial")
            raise
