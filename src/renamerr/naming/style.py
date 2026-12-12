"""Editable filename replacement rules and shared naming defaults."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_TEMPLATES: dict[str, str] = {
    "movie_folder": "{Title} ({Year})",
    "movie_file": "{Title} ({Year})",
    "series_folder": "{Series} ({FirstAirYear})",
    "season_folder": "Season {SS:02}< ({SeasonYear})>",
    "episode_file": "{Series} - S{SS:02}E{EE:02} - {EpisodeTitle}",
    "multi_episode_file": "{Series} - S{SS:02}E{EE:02}-E{EE2:02} - {EpisodeTitle}",
    "author_folder": "{Author}",
    "book_series_folder": "{Series}",
    "book_folder": "<{Series} - Book {NN:02} - >{Title}",
    "book_file": "<{Series} - Book {NN:02} - >{Title}",
    "chapter_file": "Part {NN:02}",
    "standalone_book_folder": "{Title}",
    "standalone_book_file": "{Title}",
}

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
