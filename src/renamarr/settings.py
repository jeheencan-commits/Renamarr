"""Settings stored in a small JSON file in the person's home folder."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from renamarr.naming import DEFAULT_TEMPLATES


def data_dir() -> Path:
    base = os.environ.get("RENAMARR_DATA")
    if base:
        path = Path(base)
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base_dir = Path(xdg) if xdg else Path.home() / ".local" / "share"
        path = base_dir / "renamarr"
        old = base_dir / "renamerr"  # the app's earlier spelling: keep settings and history
        if old.is_dir() and not path.exists():
            try:
                old.rename(path)
            except OSError:
                pass
    path.mkdir(parents=True, exist_ok=True)
    return path


DEFAULTS: dict[str, Any] = {
    "tmdb_key": "",
    "templates": dict(DEFAULT_TEMPLATES),
    # Where originals go when MP3s are joined into an M4B. Never inside the library,
    # so Audiobookshelf doesn't see the book twice.
    "backup_dir": "",
    "m4b_bitrate": "64k",
    "last_folders": {"video": "", "books": "", "m4b": ""},
    # Words in a track name that suggest a publisher intro or outro.
    "skip_words": [
        "intro", "introduction by", "opening credits", "closing credits", "credits",
        "outro", "publisher", "copyright", "preview", "excerpt", "end credits",
        "audible", "brilliance audio", "recorded books", "about the author",
    ],
}


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "settings.json"
        self.values: dict[str, Any] = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text("utf-8"))
            except (OSError, ValueError):
                stored = {}
            self.update(stored, save=False)
        env_key = os.environ.get("TMDB_API_KEY")
        if env_key and not self.values["tmdb_key"]:
            self.values["tmdb_key"] = env_key

    def update(self, changes: dict[str, Any], save: bool = True) -> None:
        for key, value in changes.items():
            if key not in DEFAULTS:
                continue
            if isinstance(DEFAULTS[key], dict) and isinstance(value, dict):
                merged = dict(self.values[key])
                merged.update({k: v for k, v in value.items() if isinstance(v, str)})
                self.values[key] = merged
            elif isinstance(DEFAULTS[key], list) and isinstance(value, list):
                self.values[key] = [str(v).strip() for v in value if str(v).strip()]
            elif isinstance(DEFAULTS[key], str) and isinstance(value, str):
                self.values[key] = value.strip()
        if save:
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.values, indent=2), "utf-8")
        tmp.replace(self.path)
        try:
            self.path.chmod(0o600)  # holds the TMDb key
        except OSError:
            pass

    def backup_dir(self) -> Path:
        configured = self.values.get("backup_dir") or ""
        path = Path(configured).expanduser() if configured else data_dir() / "backups"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    def public(self) -> dict[str, Any]:
        """Settings for the web page. The key itself is never sent back."""
        data = dict(self.values)
        key = data.pop("tmdb_key", "")
        data["tmdb_key_set"] = bool(key)
        data["backup_dir_effective"] = str(self.backup_dir())
        return data
