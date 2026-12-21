from renamerr.naming import DEFAULT_TEMPLATES, clean_part, format_sequence, render


def test_episode_template():
    rel = render(DEFAULT_TEMPLATES["episode"], {
        "series": "Breaking Bad", "year": 2008, "season": 3, "episode": 7,
        "episode_title": "One Minute"})
    assert rel == "Breaking Bad (2008)/Season 03/Breaking Bad - S03E07 - One Minute"


def test_empty_fields_disappear_neatly():
    rel = render(DEFAULT_TEMPLATES["episode"], {
        "series": "Show", "year": None, "season": 1, "episode": 2, "episode_title": ""})
    assert rel == "Show/Season 01/Show - S01E02"


def test_book_templates():
    assert render(DEFAULT_TEMPLATES["book_in_series"], {
        "author": "Terry Goodkind", "series": "Sword of Truth", "sequence": "1",
        "title": "Wizards First Rule"}) == "Terry Goodkind/Sword of Truth/1 - Wizards First Rule"
    assert render(DEFAULT_TEMPLATES["book_standalone"], {
        "author": "Andy Weir", "title": "Project Hail Mary"}) == "Andy Weir/Project Hail Mary"


def test_unsafe_characters():
    assert clean_part('What If?: A "Story" / Part 2.') == "What If - A 'Story' - Part 2"
    assert render("{title}", {"title": "AC/DC"}) == "AC-DC"


def test_sequence_format():
    assert format_sequence("1.0") == "1"
    assert format_sequence("2.5") == "2.5"
    assert format_sequence("03") == "3"
    assert format_sequence("") == ""
