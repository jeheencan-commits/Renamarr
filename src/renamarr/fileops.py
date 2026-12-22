"""Safe moving and renaming, with a history file so every batch can be undone.

Rules:
- Never overwrite an existing file. A move whose target exists is skipped.
- Every move that happens is written to the history *before* the next one starts,
  so even a crash leaves an accurate record.
- Undo plays a batch backwards and removes folders the batch created if they are empty.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from renamarr.settings import data_dir

_LOCK = threading.Lock()


@dataclass
class Move:
    src: Path
    dst: Path


def history_dir() -> Path:
    path = data_dir() / "history"
    path.mkdir(parents=True, exist_ok=True)
    return path


def check_moves(moves: list[Move]) -> list[str]:
    """Problems that would stop a batch, in plain words. Empty list means OK."""
    problems: list[str] = []
    targets: dict[str, Path] = {}
    sources = {os.path.normcase(str(m.src)) for m in moves}
    for move in moves:
        if not move.src.exists():
            problems.append(f"'{move.src.name}' is no longer there.")
        key = os.path.normcase(str(move.dst))
        if key in targets and targets[key] != move.src:
            problems.append(f"Two files would both become '{move.dst.name}'.")
        targets[key] = move.src
        same_file = os.path.normcase(str(move.src)) == key
        if move.dst.exists() and not same_file and key not in sources:
            # A case-only rename (movie.mkv -> Movie.mkv) is fine on any system.
            if not (move.src.exists() and move.dst.samefile(move.src)):
                problems.append(f"'{move.dst}' already exists.")
    return problems


def _move(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.parent == dst.parent and src.name.casefold() == dst.name.casefold():
        tmp = src.with_name(f".renamarr-{uuid.uuid4().hex[:8]}")
        os.rename(src, tmp)
        os.rename(tmp, dst)
        return
    if dst.exists():
        raise FileExistsError(str(dst))
    try:
        os.rename(src, dst)
    except OSError:
        shutil.move(str(src), str(dst))  # different drive


def _created_dirs(dst: Path) -> list[Path]:
    created = []
    parent = dst.parent
    while not parent.exists():
        created.append(parent)
        parent = parent.parent
    return created


def remove_empty_dirs(start: Path, stop_at: Path) -> list[str]:
    """Delete now-empty folders from ``start`` upward, never above ``stop_at``."""
    removed: list[str] = []
    current = start
    try:
        stop = stop_at.resolve()
    except OSError:
        return removed
    while True:
        try:
            resolved = current.resolve()
        except OSError:
            break
        if resolved == stop or stop not in resolved.parents:
            break
        try:
            leftovers = [p for p in current.iterdir() if p.name not in {".DS_Store", "Thumbs.db"}]
            if leftovers:
                break
            for p in current.iterdir():
                p.unlink()
            current.rmdir()
            removed.append(str(current))
        except OSError:
            break
        current = current.parent
    return removed


def apply_moves(moves: list[Move], label: str, cleanup_root: Path | None = None) -> dict[str, Any]:
    """Run a batch. Returns a summary with counts and any per-file errors."""
    batch_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    record: dict[str, Any] = {
        "id": batch_id, "label": label, "created": time.time(), "state": "running",
        "moves": [], "made_dirs": [], "removed_dirs": [], "errors": [],
    }
    path = history_dir() / f"{batch_id}.json"
    with _LOCK:
        _write(path, record)
        for move in moves:
            if os.path.normcase(str(move.src)) == os.path.normcase(str(move.dst)) and \
                    move.src.name == move.dst.name:
                continue
            try:
                made = _created_dirs(move.dst)
                _move(move.src, move.dst)
            except OSError as exc:
                record["errors"].append(f"{move.src.name}: {exc.strerror or exc}")
                continue
            record["made_dirs"].extend(str(d) for d in reversed(made))
            record["moves"].append([str(move.src), str(move.dst)])
            _write(path, record)
        if cleanup_root is not None:
            for src, _ in record["moves"]:
                record["removed_dirs"].extend(remove_empty_dirs(Path(src).parent, cleanup_root))
        record["state"] = "done" if not record["errors"] else "partly done"
        _write(path, record)
    return summary(record)


def summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": record["id"], "label": record["label"], "created": record["created"],
        "state": record["state"], "moved": len(record["moves"]), "errors": record["errors"],
        "moves": record["moves"],
    }


def _write(path: Path, record: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1), "utf-8")
    tmp.replace(path)


def list_history(limit: int = 50) -> list[dict[str, Any]]:
    items = []
    for path in sorted(history_dir().glob("*.json"), reverse=True)[:limit]:
        try:
            items.append(summary(json.loads(path.read_text("utf-8"))))
        except (OSError, ValueError, KeyError):
            continue
    return items


def undo(batch_id: str) -> dict[str, Any]:
    if not batch_id.replace("-", "").isalnum():
        raise ValueError("Unknown batch.")
    path = history_dir() / f"{batch_id}.json"
    if not path.exists():
        raise ValueError("Unknown batch.")
    with _LOCK:
        record = json.loads(path.read_text("utf-8"))
        if record["state"] == "undone":
            raise ValueError("This batch was already undone.")
        errors: list[str] = []
        for d in record.get("removed_dirs", []):
            Path(d).mkdir(parents=True, exist_ok=True)
        restored = 0
        for src, dst in reversed(record["moves"]):
            try:
                if not Path(dst).exists():
                    errors.append(f"'{Path(dst).name}' was moved or deleted since, skipped.")
                    continue
                if Path(src).exists() and not Path(src).samefile(Path(dst)):
                    errors.append(f"Cannot put back '{Path(src).name}': something is in its place.")
                    continue
                _move(Path(dst), Path(src))
                restored += 1
            except OSError as exc:
                errors.append(f"{Path(dst).name}: {exc}")
        for d in reversed(record.get("made_dirs", [])):
            try:
                Path(d).rmdir()
            except OSError:
                pass
        record["state"] = "undone" if not errors else "partly undone"
        record["undo_errors"] = errors
        _write(path, record)
    return {"restored": restored, "errors": errors, "state": record["state"]}
