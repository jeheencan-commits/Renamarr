from renamarr import fileops


def test_apply_and_undo(tmp_path):
    src = tmp_path / "in" / "a.mkv"
    src.parent.mkdir()
    src.write_text("x")
    dst = tmp_path / "Movie (1999)" / "Movie (1999).mkv"
    result = fileops.apply_moves([fileops.Move(src, dst)], "test", cleanup_root=tmp_path)
    assert result["moved"] == 1 and dst.exists() and not src.exists()
    assert not (tmp_path / "in").exists()  # emptied folder removed
    undone = fileops.undo(result["id"])
    assert undone["restored"] == 1 and src.exists() and not dst.exists()
    assert not (tmp_path / "Movie (1999)").exists()
    assert fileops.list_history()[0]["state"] == "undone"


def test_never_overwrites(tmp_path):
    a, b = tmp_path / "a.mkv", tmp_path / "b.mkv"
    a.write_text("a")
    b.write_text("b")
    assert fileops.check_moves([fileops.Move(a, b)])
    result = fileops.apply_moves([fileops.Move(a, b)], "test")
    assert result["errors"] and b.read_text() == "b" and a.exists()


def test_duplicate_targets_are_reported(tmp_path):
    a, b = tmp_path / "a.mkv", tmp_path / "b.mkv"
    a.write_text("a")
    b.write_text("b")
    target = tmp_path / "same.mkv"
    problems = fileops.check_moves([fileops.Move(a, target), fileops.Move(b, target)])
    assert any("Two files" in p for p in problems)


def test_case_only_rename(tmp_path):
    folder = tmp_path / "lib"
    folder.mkdir()
    a = folder / "movie.mkv"
    a.write_text("a")
    b = folder / "Movie.mkv"
    assert not fileops.check_moves([fileops.Move(a, b)])
    fileops.apply_moves([fileops.Move(a, b)], "case")
    assert [p.name for p in folder.iterdir()] == ["Movie.mkv"]
