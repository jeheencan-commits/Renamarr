import json
import shutil
import subprocess

import pytest

from renamarr import fileops, m4b

from .helpers import make_mp3

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def test_intro_outro_are_suggested_for_skipping(tmp_path):
    book = tmp_path / "Book"
    make_mp3(book / "00 - Opening Credits.mp3", 5)
    make_mp3(book / "01 - Chapter One.mp3", 60, title="Chapter One", album="My Book")
    make_mp3(book / "02 - Chapter Two.mp3", 60)
    make_mp3(book / "03.mp3", 10)  # short last track = probably a publisher outro
    data = m4b.inspect(book, ["opening credits", "credits"])
    names = [(t["name"], t["include"]) for t in data["tracks"]]
    assert names == [("00 - Opening Credits.mp3", False), ("01 - Chapter One.mp3", True),
                     ("02 - Chapter Two.mp3", True), ("03.mp3", False)]
    assert data["tracks"][1]["title"] == "Chapter One"
    assert data["tracks"][2]["title"] == "Chapter Two"


def test_natural_order(tmp_path):
    book = tmp_path / "Book"
    for n in (1, 2, 10):
        make_mp3(book / f"Track {n}.mp3", 1)
    data = m4b.inspect(book, [])
    assert [t["name"] for t in data["tracks"]] == ["Track 1.mp3", "Track 2.mp3", "Track 10.mp3"]


def test_convert_keeps_chapters_and_backs_up_originals(tmp_path):
    book = tmp_path / "lib" / "Author" / "My Book"
    intro = make_mp3(book / "00 intro.mp3", 3)
    one = make_mp3(book / "01.mp3", 4)
    two = make_mp3(book / "02.mp3", 5)
    tracks = [
        {"path": str(intro), "include": False, "title": "Intro"},
        {"path": str(one), "include": True, "title": "The Beginning"},
        {"path": str(two), "include": True, "title": "The End"},
    ]
    backup = tmp_path / "backup"
    backup.mkdir()
    job = m4b.convert(book, tracks, {"title": "My Book", "author": "Author"}, "My Book", backup)
    assert job.state == "done", job.message
    out = book / "My Book.m4b"
    assert out.exists()
    assert sorted(p.name for p in book.iterdir()) == ["My Book.m4b"]
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-show_format", "-of", "json", str(out)],
        capture_output=True, text=True, check=True).stdout)
    assert [c["tags"]["title"] for c in info["chapters"]] == ["The Beginning", "The End"]
    assert abs(float(info["chapters"][1]["start_time"]) - 4.0) < 0.2
    assert info["format"]["tags"]["artist"] == "Author"
    saved = sorted(p.name for p in backup.rglob("*.mp3"))
    assert saved == ["00 intro.mp3", "01.mp3", "02.mp3"]

    # Undo puts the MP3s back and takes the M4B out of the library.
    fileops.undo(job.result["batch"])
    assert sorted(p.name for p in book.iterdir()) == ["00 intro.mp3", "01.mp3", "02.mp3"]


def test_refuses_to_overwrite(tmp_path):
    book = tmp_path / "B"
    one = make_mp3(book / "01.mp3", 2)
    (book / "B.m4b").write_text("existing")
    job = m4b.convert(book, [{"path": str(one), "include": True, "title": "x"}], {}, "B", tmp_path)
    assert job.state == "failed" and "already exists" in job.message
    assert one.exists()
