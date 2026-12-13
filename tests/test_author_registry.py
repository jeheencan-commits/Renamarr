from renamerr.author_registry import AuthorRegistry
from renamerr.database import Database


def test_author_registry_resolves_aliases_and_normalized_spelling(tmp_path):
    registry = AuthorRegistry(Database(tmp_path / "registry.sqlite3"))
    assert registry.add("J. R. R. Tolkien", ["John Ronald Reuel Tolkien"]) == "J. R. R. Tolkien"
    assert registry.resolve("john ronald reuel tolkien") == "J. R. R. Tolkien"
    assert registry.add("j. r. r. tolkien") == "J. R. R. Tolkien"
    assert registry.resolve("Tolkien, J.R.R.") == "J. R. R. Tolkien"
    assert registry.list_authors() == [
        ("J. R. R. Tolkien", ("John Ronald Reuel Tolkien", "j. r. r. tolkien"))
    ]



def test_author_registry_converts_surname_first_and_joins_coauthors(tmp_path):
    registry = AuthorRegistry(Database(tmp_path / "authors.sqlite3"))
    assert registry.canonicalize_authors(["Tolkien, J. R. R.", "Christopher Tolkien"]) == (
        "J. R. R. Tolkien & Christopher Tolkien"
    )
