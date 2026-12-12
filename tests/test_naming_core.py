from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from renamerr.naming.dates import display_date, parse_date, store_date
from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import TemplateError, parse_template, render_template


@pytest.mark.parametrize(
    ("template", "values", "expected"),
    [
        ("{Title}", {"Title": "Alien"}, "Alien"),
        ("{Title} ({Year})", {"Title": "Alien", "Year": 1979}, "Alien (1979)"),
        ("{SS:02}", {"SS": 1}, "01"),
        ("{EE:02}", {"EE": 9}, "09"),
        ("{EE:03}", {"EE": 9}, "009"),
        ("{NN:02}", {"NN": 1}, "01"),
        ("{NN:02}", {"NN": 1.5}, "01.5"),
        ("{Title}", {"Title": ""}, ""),
        ("<{Series} - >{Title}", {"Series": "", "Title": "Book"}, "Book"),
        ("<{Series} - >{Title}", {"Series": "Saga", "Title": "Book"}, "Saga - Book"),
        (
            "{Author}< - {Series} - Book {NN:02}> - {Title}",
            {"Author": "A", "Series": "", "NN": 2, "Title": "B"},
            "A - B",
        ),
        ("{Title}< ({Year})>", {"Title": "Alien", "Year": None}, "Alien"),
        ("{Title}< ({Year})>", {"Title": "Alien", "Year": 1979}, "Alien (1979)"),
        ("A<< - {Series}>>B", {"Series": "Saga"}, "A - SagaB"),
        ("A<< - {Series}>>B", {"Series": ""}, "AB"),
        ("{Series} - S{SS:02}E{EE:02}", {"Series": "Show", "SS": 2, "EE": 3}, "Show - S02E03"),
        (
            "{Series} - S{SS:02}E{EE:02}-E{EE2:02}",
            {"Series": "Show", "SS": 2, "EE": 3, "EE2": 4},
            "Show - S02E03-E04",
        ),
        ("{Title}.{Year}", {"Title": "Film", "Year": 2020}, "Film.2020"),
        ("{Title}", {"Title": "A & B"}, "A & B"),
        ("Part {NN:02}", {"NN": 12}, "Part 12"),
        ("{Title}< - {Subtitle}>", {"Title": "Book", "Subtitle": "Notes"}, "Book - Notes"),
        ("{Title}< - {Subtitle}>", {"Title": "Book", "Subtitle": ""}, "Book"),
        ("{AirDate}", {"AirDate": "2026-12-12"}, "2026-12-12"),
        ("{FirstAirYear}", {"FirstAirYear": 2026}, "2026"),
        ("{Title}", {"Title": "中文"}, "中文"),
        ("{Title}", {"Title": "Café"}, "Café"),
        ("{Title}", {"Title": 42}, "42"),
        ("{Title}< ({Year})>", {"Title": "Film", "Year": 0}, "Film (0)"),
        ("{Title}", {"Title": "0"}, "0"),
        ("{Title} - {Year}", {"Title": "Film", "Year": 2026}, "Film - 2026"),
        ("<{Series} - >{Title}", {"Series": "Saga", "Title": "Book"}, "Saga - Book"),
    ],
)
def test_template_rendering_table(template, values, expected):
    assert render_template(template, values) == expected


@pytest.mark.parametrize(
    ("template", "kind"),
    [
        ("{Title} ({Year})", "movie"),
        ("{Series} - S{SS:02}E{EE:02} - {EpisodeTitle}", "episode"),
        ("{Author}/{Title}", "book"),
        ("Part {NN:02}", "part"),
    ],
)
def test_template_type_validation_accepts_allowed_fields(template, kind):
    assert parse_template(template, kind).fields()


@pytest.mark.parametrize(
    ("template", "kind"),
    [
        ("{Series}", "movie"),
        ("{EpisodeTitle}", "movie"),
        ("{AirDate}", "book"),
        ("{Year}", "part"),
    ],
)
def test_template_type_validation_rejects_unknown_fields(template, kind):
    with pytest.raises(TemplateError, match="not valid"):
        parse_template(template, kind)


@pytest.mark.parametrize(
    "template",
    ["{Title", "Title}", "<{Title}", "{Title}>", "{Bad Field}", "{Title:99}"],
)
def test_malformed_templates_are_rejected(template):
    with pytest.raises(TemplateError):
        parse_template(template)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("movie_folder", "movie"), ("movie_file", "movie"),
        ("series_folder", "series"), ("season_folder", "season"),
        ("episode_file", "episode"), ("multi_episode_file", "episode"),
        ("author_folder", "book"), ("book_series_folder", "book"),
        ("book_folder", "book"), ("book_file", "book"),
        ("chapter_file", "part"), ("standalone_book_folder", "book"),
        ("standalone_book_file", "book"),
    ],
)
def test_all_approved_default_templates_parse(name, kind):
    assert parse_template(DEFAULT_TEMPLATES[name], kind)


def test_optional_group_is_removed_when_any_nested_field_is_empty():
    template = parse_template("{Title}< - {Series}< - {Subtitle}>>")
    assert template.render({"Title": "Book", "Series": "Saga", "Subtitle": ""}) == "Book"


def test_date_helpers_use_iso_format_for_display_and_storage():
    value = date(2026, 12, 5)
    assert display_date(value) == "2026-12-05"
    assert store_date(value) == "2026-12-05"
    assert parse_date("2026-12-05") == value


def test_date_helpers_reject_non_iso_date():
    with pytest.raises(ValueError):
        parse_date("05/12/2026")


def test_sanitizer_applies_replacement_table_and_unicode_normalization():
    assert sanitize_component('A:B/C\\D?*"<E>|') == "A - B-C-DE"


def test_sanitizer_normalizes_curly_punctuation_and_whitespace():
    assert sanitize_component("  Café…Film  ") == "Café...Film"


@pytest.mark.parametrize("reserved", ["CON", "con.txt", "PRN", "LPT1.log"])
def test_sanitizer_avoids_reserved_windows_names(reserved):
    result = sanitize_component(reserved)
    assert result.split(".", 1)[0].endswith("_")


def test_sanitizer_rejects_empty_result():
    with pytest.raises(ValueError, match="empty"):
        sanitize_component(' ?*"< >| ')


def test_sanitizer_shortens_only_free_text_and_keeps_extension():
    fixed = "A" * 20
    free = "é" * 200
    result = sanitize_component(
        fixed + " - " + free + ".mkv", free_text=free, extension=".mkv"
    )
    assert result.endswith(".mkv")
    assert len(result.encode("utf-8")) <= 255
    assert result.startswith(fixed + " - ")


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",))))
def test_sanitizer_property_no_illegal_characters(value):
    try:
        result = sanitize_component(value)
    except ValueError:
        return
    assert not any(char in result for char in '<>:"/\\\\|?*')


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",))))
def test_sanitizer_property_utf8_limit(value):
    try:
        result = sanitize_component(value)
    except ValueError:
        return
    assert len(result.encode("utf-8")) <= 255


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",))))
def test_sanitizer_property_is_idempotent(value):
    try:
        once = sanitize_component(value)
        twice = sanitize_component(once)
    except ValueError:
        return
    assert twice == once


def test_custom_style_replacement_table_is_supported():
    style = NamingStyle({":": " - ", "/": "_", "\\": "_"})
    assert sanitize_component("A:B/C\\D", style=style) == "A - B_C_D"


def test_style_rejects_replacements_that_introduce_illegal_characters():
    style = NamingStyle({":": "/"})
    with pytest.raises(ValueError):
        style.validate()
