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


DEFAULT_SEARCH_LINKS = [
    {"name": "Audible", "url": "https://www.audible.ca/search?keywords={query}"},
    {"name": "Goodreads", "url": "https://www.goodreads.com/search?q={query}"},
    {"name": "Storytel", "url": "https://www.storytel.com/search?query={query}"},
    {"name": "Google Books", "url": "https://www.google.com/search?tbm=bks&q={query}"},
]

DEFAULTS: dict[str, Any] = {
    # Keys for online services: {"tmdb": {"key": "..."}, "tvdb": {"key": "...", "pin": "..."}}
    "services": {},
    # Which service to ask first: "auto" uses the first one that is set up.
    "source_choice": {"movie": "auto", "tv": "auto", "book": "auto"},
    # Book websites the person can open with one click to look a name up by hand.
    "search_links": DEFAULT_SEARCH_LINKS,
    "templates": dict(DEFAULT_TEMPLATES),
    # A movie or episode sitting loose in the chosen folder (not in a folder of its own):
    # False = only rename the file where it is. True = also make the folders from the naming rule.
    "loose_into_folders": False,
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


def _merge(base: Any, change: Any) -> Any:
    """Deep-merge dicts; replace lists and text. Keeps the stored shape safe."""
    if isinstance(base, dict) and isinstance(change, dict):
        out = dict(base)
        for key, value in change.items():
            out[key] = _merge(base.get(key), value) if key in base else value
        return out
    return change


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "settings.json"
        self.values: dict[str, Any] = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text("utf-8"))
            except (OSError, ValueError):
                stored = {}
            if stored.get("tmdb_key"):  # settings from version 2.0
                stored.setdefault("services", {}).setdefault("tmdb", {})["key"] = stored["tmdb_key"]
            self.update(stored, save=False)
        env_key = os.environ.get("TMDB_API_KEY")
        if env_key and not self.service("tmdb").get("key"):
            self.values["services"]["tmdb"] = {"key": env_key}

    def service(self, service_id: str) -> dict[str, str]:
        return self.values["services"].get(service_id) or {}

    def update(self, changes: dict[str, Any], save: bool = True) -> None:
        for key, value in changes.items():
            if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
                continue
            value = _clean(value)
            if key == "skip_words":
                value = [str(v) for v in value if str(v)]
            elif key == "search_links":
                value = [{"name": str(v.get("name", ""))[:40], "url": str(v.get("url", ""))}
                         for v in value if isinstance(v, dict) and str(v.get("url", "")).startswith("https://")]
            if isinstance(DEFAULTS[key], dict):
                self.values[key] = _merge(self.values[key], value)
            else:
                self.values[key] = value
        if save:
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.values, indent=2), "utf-8")
        tmp.replace(self.path)
        try:
            self.path.chmod(0o600)  # holds service keys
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
        """Settings for the web page. Keys are never sent back, only whether they are set."""
        data = {k: v for k, v in self.values.items() if k != "services"}
        data["services_set"] = {
            sid: {field: bool(value) for field, value in fields.items()}
            for sid, fields in self.values["services"].items()
        }
        data["backup_dir_effective"] = str(self.backup_dir())
        return data
