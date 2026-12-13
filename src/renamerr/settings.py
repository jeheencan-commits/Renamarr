"""Validated, private JSON settings for the Renamerr desktop application."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from renamerr.config import settings_file
from renamerr.naming.style import DEFAULT_REPLACEMENTS, DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import TemplateError, parse_template

SETTINGS_VERSION = 1
DATE_FORMAT = "yyyy-mm-dd"
TEMPLATE_TYPES = {
    "movie_folder": "movie",
    "movie_file": "movie",
    "series_folder": "series",
    "season_folder": "season",
    "episode_file": "episode",
    "multi_episode_file": "episode",
    "author_folder": "book",
    "book_series_folder": "book",
    "book_folder": "book",
    "book_file": "book",
    "chapter_file": "part",
    "standalone_book_folder": "book",
    "standalone_book_file": "book",
}


class SettingsError(ValueError):
    """A settings file or proposed settings value is invalid."""


def default_settings() -> dict[str, Any]:
    """Return a fresh copy of all user-configurable defaults."""
    return {
        "schema_version": SETTINGS_VERSION,
        "templates": dict(DEFAULT_TEMPLATES),
        "replacements": dict(DEFAULT_REPLACEMENTS),
        "date_format": DATE_FORMAT,
        "season_year_enabled": True,
        "first_run_completed": False,
    }


def validate_settings(values: dict[str, Any]) -> dict[str, Any]:
    """Merge defaults and validate all persisted settings before use."""
    if not isinstance(values, dict):
        raise SettingsError("Settings must be a JSON object.")
    result = default_settings()
    result.update(deepcopy(values))
    if result.get("schema_version") != SETTINGS_VERSION:
        raise SettingsError("This settings file version is not supported.")
    if result.get("date_format") != DATE_FORMAT:
        raise SettingsError("Renamerr dates must use yyyy-mm-dd.")
    if not isinstance(result.get("season_year_enabled"), bool):
        raise SettingsError("The season-year setting must be on or off.")
    if not isinstance(result.get("first_run_completed"), bool):
        raise SettingsError("The first-run setting must be on or off.")

    templates = result.get("templates")
    if not isinstance(templates, dict):
        raise SettingsError("Naming templates must be an object.")
    merged_templates = dict(DEFAULT_TEMPLATES)
    for key, value in templates.items():
        if key not in TEMPLATE_TYPES:
            raise SettingsError(f"Unknown naming template: {key}.")
        if not isinstance(value, str) or not value.strip():
            raise SettingsError(f"The {key} template cannot be empty.")
        try:
            parse_template(value, TEMPLATE_TYPES[key])
        except TemplateError as exc:
            raise SettingsError(f"Invalid {key} template: {exc}") from exc
        merged_templates[key] = value
    result["templates"] = merged_templates

    replacements = result.get("replacements")
    if not isinstance(replacements, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in replacements.items()
    ):
        raise SettingsError("Filename replacements must be a character-to-text table.")
    try:
        NamingStyle(dict(replacements)).validate()
    except ValueError as exc:
        raise SettingsError(str(exc)) from exc
    result["replacements"] = dict(replacements)
    return result


class SettingsStore:
    """Load and atomically save validated settings in the per-user config folder."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else settings_file()

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return default_settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SettingsError(f"Unable to read Renamerr settings: {exc}") from exc
        return validate_settings(raw)

    def save(self, values: dict[str, Any]) -> dict[str, Any]:
        validated = validate_settings(values)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_path = Path(handle.name)
                json.dump(validated, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            if os.name == "posix":
                temporary_path.chmod(0o600)
            os.replace(temporary_path, self.path)
            if os.name == "posix":
                self.path.chmod(0o600)
        except OSError as exc:
            raise SettingsError(f"Unable to save Renamerr settings: {exc}") from exc
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()
        return deepcopy(validated)
