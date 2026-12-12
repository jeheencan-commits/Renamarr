"""Pre-flight checked reverse execution for journaled batches."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from renamerr.exec.fsops import mkdir_one, rename_noreplace, rmdir_empty
from renamerr.exec.journal import Journal


class UndoConflict(RuntimeError):
    """Undo was blocked because its pre-flight checks found conflicts."""


def _key(value: str | Path) -> str:
    return unicodedata.normalize("NFC", str(value)).casefold()


class UndoService:
    def __init__(self, journal: Journal | None = None) -> None:
        self.journal = journal or Journal()

    def _newer_batch_touched_paths(self, batch_id: str, paths: set[str]) -> bool:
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
                if paths & touched:
                    return True
        return False

    def undo(self, batch_id: str) -> None:
        batch = self.journal.get_batch(batch_id)
        if batch is None:
            raise KeyError(batch_id)
        if batch["state"] not in {"applied", "partial"}:
            raise UndoConflict("Only applied or partial batches can be undone.")

        operations = [
            operation
            for operation in self.journal.list_operations(batch_id)
            if operation["state"] == "done"
        ]
        paths = {
            _key(value)
            for operation in operations
            for value in (operation["src"], operation["dst"])
            if value
        }
        if self._newer_batch_touched_paths(batch_id, paths):
            raise UndoConflict("Undo the newer batch first.")

        problems: list[str] = []
        for operation in operations:
            op = str(operation["op"])
            src = Path(str(operation["src"])) if operation["src"] else None
            dst = Path(str(operation["dst"])) if operation["dst"] else None
            if op in {"rename", "move"}:
                if dst is None or not dst.exists():
                    problems.append(f"Cannot undo: destination is missing: {dst}")
                if src is not None and (src.exists() or src.is_symlink()):
                    problems.append(f"Cannot undo: original path is occupied: {src}")
            elif op == "mkdir":
                result = json.loads(str(operation.get("result") or "{}"))
                if result.get("created", True):
                    if dst is None or not dst.is_dir() or dst.is_symlink():
                        problems.append(f"Cannot undo: created folder is missing: {dst}")
                    elif any(dst.iterdir()):
                        problems.append(f"Cannot undo: created folder is not empty: {dst}")
            elif op == "rmdir":
                if src is None or src.exists() or src.is_symlink():
                    problems.append(f"Cannot undo: removed folder path is occupied: {src}")
                elif src.parent.exists() is False:
                    problems.append(f"Cannot undo: parent folder is missing: {src.parent}")
        if problems:
            raise UndoConflict("\n".join(problems))

        try:
            for operation in reversed(operations):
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
                self.journal.mark_operation(batch_id, int(operation["seq"]), "undone")
            self.journal.mark_batch(batch_id, "undone")
        except Exception:
            self.journal.mark_batch(batch_id, "partial")
            raise
