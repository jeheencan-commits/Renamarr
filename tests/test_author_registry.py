from renamerr.author_registry import AuthorRegistry
from renamerr.database import Database


def test_author_registry_resolves_aliases_and_normalized_spelling(tmp_path):
    registry = AuthorRegistry(Database(tmp_path / "registry.sqlite3"))
    assert registry.add("J. R. R. Tolkien", ["John Ronald Reuel Tolkien"]) == "J. R. R. Tolkien"
    assert registry.resolve("john ronald reuel tolkien") == "J. R. R. Tolkien"
    assert registry.add("j. r. r. tolkien") == "J. R. R. Tolkien"
    assert registry.list_authors() == [
        ("J. R. R. Tolkien", ("John Ronald Reuel Tolkien", "j. r. r. tolkien"))
    ]
