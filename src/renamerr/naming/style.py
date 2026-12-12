"""Editable filename replacement rules and shared naming defaults."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_REPLACEMENTS: dict[str, str] = {
    ":": "  - ",
    "/": "-",
    "\\": "-",
    "?": "",
    "*": "",
    '"': "",
    "<": "",
    ">": "",
    "|": "",
}


@dataclass(frozen=True, slots=True)
class NamingStyle:
    replacements: dict[str, str]

    @classmethod
    def default(cls) -> NamingStyle:
        return cls(dict(DEFAULT_REPLACEMENTS))

    def validate(self) -> None:
        for source, replacement in self.replacements.items():
            if len(source) != 1:
                raise ValueError("Each replacement-table key must be one character.")
            if any(char in replacement for char in '<>:"/\\|?*'):
                raise ValueError("A replacement cannot introduce an illegal filename character.")
