from pathlib import Path

import pytest

from renamerr.parse.book import parse_book_name, read_audio_tags


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Author Name - Saga - 02 - The Return.m4b", ("The Return", "Author Name", "Saga", "02")),
        ("Saga 02 - The Return.epub", ("The Return", None, "Saga", "02")),
        ("Saga Book 01.5 - Interlude.m4b", ("Interlude", None, "Saga", "01.5")),
        ("The Long Journey (Jane Author).epub", ("The Long Journey", "Jane Author", None, None)),
    ],
)
def test_filename_book_patterns(name, expected):
    result = parse_book_name(name)
    assert (result.title, result.author, result.series, result.number) == expected


def test_tags_take_priority_over_filename_and_folder():
    result = parse_book_name(
        Path("Wrong Name.m4b"),
        tags={"title": ["Tagged Title"], "artist": ["Tagged Author"],
              "series": ["Tagged Series"], "series-part": ["3"]},
        parent_parts=("Folder Author", "Folder Series", "Book Folder"),
    )
    assert (result.title, result.author, result.series, result.number) == (
        "Tagged Title", "Tagged Author", "Tagged Series", "3"
    )
    assert result.sources["title"] == "tags"


def test_folder_structure_is_used_when_tags_are_absent():
    result = parse_book_name("Untitled.m4b", parent_parts=("Author", "Series", "Book"))
    assert result.author == "Author"
    assert result.series == "Series"


def test_asin_is_preserved_for_exact_lookup():
    result = parse_book_name("The Book B012345678.m4b")
    assert result.asin == "B012345678"


def test_read_audio_tags_handles_unavailable_or_invalid_file():
    tags, warnings = read_audio_tags(Path("does-not-exist.m4b"))
    assert isinstance(tags, dict)
    assert warnings
