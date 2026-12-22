import shutil

import pytest

from renamarr import books
from renamarr.naming import DEFAULT_TEMPLATES

from .helpers import make_mp3

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def _scan(root):
    found = books.find_books(root)
    for book in found:
        books.identify(book)
        books.build_name(book, DEFAULT_TEMPLATES)
    return {b.source.name: b for b in found}


@needs_ffmpeg
def test_tags_place_book_in_series(tmp_path):
    root = tmp_path / "incoming"
    folder = root / "random download name"
    for n in (1, 2):
        make_mp3(folder / f"{n:02d}.mp3", 1, title=f"Chapter {n}", album="Wizards First Rule",
                 artist="Terry Goodkind", extra={"album_artist": "Terry Goodkind",
                                                 "SERIES": "Sword of Truth", "SERIES-PART": "1"})
    book = _scan(root)["random download name"]
    assert (book.author, book.series, book.sequence, book.title) == (
        "Terry Goodkind", "Sword of Truth", "1", "Wizards First Rule")
    assert book.status == "ready"
    assert book.new_rel == "Terry Goodkind/Sword of Truth/1 - Wizards First Rule"
    moves = books.organize_moves(book, tmp_path / "lib")
    assert moves[0][1] == tmp_path / "lib/Terry Goodkind/Sword of Truth/1 - Wizards First Rule/01.mp3"
    renames = books.rename_moves(book, DEFAULT_TEMPLATES)
    assert [b.name for _, b in renames] == ["Wizards First Rule - 01.mp3", "Wizards First Rule - 02.mp3"]
    assert all(a.parent == b.parent for a, b in renames)  # renaming never moves folders


@needs_ffmpeg
def test_standalone_from_folder_names(tmp_path):
    root = tmp_path / "lib"
    make_mp3(root / "Andy Weir" / "Project Hail Mary" / "part1.mp3", 1)
    make_mp3(root / "Andy Weir" / "Project Hail Mary" / "part2.mp3", 1)
    book = _scan(root)["Project Hail Mary"]
    assert (book.author, book.series, book.title) == ("Andy Weir", "", "Project Hail Mary")
    assert book.status == "check"  # guessed from folders, so the person should glance at it
    assert book.new_rel == "Andy Weir/Project Hail Mary"


@needs_ffmpeg
def test_existing_abs_layout_is_understood(tmp_path):
    root = tmp_path / "lib"
    make_mp3(root / "Brandon Sanderson" / "Stormlight" / "2 - Words of Radiance" / "a.mp3", 1)
    book = _scan(root)["2 - Words of Radiance"]
    assert (book.author, book.series, book.sequence, book.title) == (
        "Brandon Sanderson", "Stormlight", "2", "Words of Radiance")
    assert book.new_rel == "Brandon Sanderson/Stormlight/2 - Words of Radiance"


@needs_ffmpeg
def test_disc_folders_stay_with_their_book(tmp_path):
    root = tmp_path / "lib"
    make_mp3(root / "Author - Big Book" / "CD1" / "01.mp3", 1)
    make_mp3(root / "Author - Big Book" / "CD2" / "01.mp3", 1)
    found = _scan(root)
    assert list(found) == ["Author - Big Book"]
    book = found["Author - Big Book"]
    assert (book.author, book.title) == ("Author", "Big Book")
    targets = [b.relative_to(tmp_path).as_posix() for _, b in books.organize_moves(book, tmp_path)]
    assert sorted(targets) == ["Author/Big Book/CD1/01.mp3", "Author/Big Book/CD2/01.mp3"]


def test_edits_fix_a_problem(tmp_path):
    root = tmp_path / "lib"
    (root / "x").mkdir(parents=True)
    (root / "x" / "a.m4b").write_bytes(b"not really audio")
    book = _scan(root)["x"]
    books.apply_edits(book, {"author": "Ursula K. Le Guin", "title": "The Dispossessed"})
    books.build_name(book, DEFAULT_TEMPLATES)
    assert book.status == "ready"
    assert book.new_rel == "Ursula K. Le Guin/The Dispossessed"
    # A lone audio file is named after the book.
    moves = books.rename_moves(book, DEFAULT_TEMPLATES)
    assert moves[0][1] == root / "x" / "The Dispossessed.m4b"


def test_split_helpers():
    assert books.split_series("The Expanse, Book 3") == ("The Expanse", "3")
    assert books.split_sequence_from_title("03 - The Way of Kings") == ("The Way of Kings", "3")
    assert books.split_sequence_from_title("Book 2 - Dune Messiah") == ("Dune Messiah", "2")
    assert books.split_sequence_from_title("1984") == ("1984", "")
