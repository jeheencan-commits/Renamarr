from dataclasses import replace
from pathlib import Path

from renamerr.database import Database
from renamerr.exec.executor import Executor
from renamerr.exec.journal import Journal
from renamerr.services.tree_workflow import TreeWorkflowService
from renamerr.scanner import scan_tree
from renamerr.tree_builder import TreeUnit, build_tree_plan


def _make_tree(tmp_path):
    library = tmp_path / "Library"
    source_root = tmp_path / "Inbox"
    source = source_root / "Loose" / "Book.epub"
    source.parent.mkdir(parents=True)
    library.mkdir()
    source.write_bytes(b"ebook")
    return library, source_root, source


def test_tree_plan_orders_mkdir_move_and_optional_rmdir(tmp_path):
    library, source_root, source = _make_tree(tmp_path)
    nodes = scan_tree(tmp_path)
    unit = TreeUnit(
        "book-1", "book", (source,), Path("Author") / "Book"
    )
    result = build_tree_plan(
        library, nodes, [unit], remove_empty_sources=True
    )
    operations = result.plan.ops
    assert [item.op for item in operations] == ["mkdir", "mkdir", "move", "rmdir", "rmdir"]
    assert operations[0].dst == library / "Author"
    assert operations[1].dst == library / "Author" / "Book"
    assert operations[2].src == source
    assert operations[2].dst == library / "Author" / "Book" / "Book.epub"
    assert operations[-1].src == source_root


def test_tree_plan_apply_and_undo_recreates_source_folders(tmp_path):
    library, source_root, source = _make_tree(tmp_path)
    nodes = scan_tree(tmp_path)
    unit = TreeUnit("book-1", "book", (source,), Path("Author") / "Book")
    result = build_tree_plan(library, nodes, [unit], remove_empty_sources=True)
    journal = Journal(Database(tmp_path / "renamerr.sqlite3"), tmp_path / "batches")
    service = TreeWorkflowService(Executor(journal))

    blocked = service.apply(result, nodes)
    assert blocked.state == "blocked"
    applied = service.apply(
        result, nodes, confirm_remove_empty=True, label="Tree builder test"
    )
    target = library / "Author" / "Book" / "Book.epub"
    assert applied.state == "applied"
    assert target.read_bytes() == b"ebook"
    assert not source_root.exists()

    service.undo(applied.batch_id)
    assert source.read_bytes() == b"ebook"
    assert not target.exists()
    assert journal.get_batch(applied.batch_id)["state"] == "undone"


def test_existing_folder_is_reused_when_only_case_differs(tmp_path):
    library, _, source = _make_tree(tmp_path)
    (library / "Author").mkdir()
    nodes = scan_tree(tmp_path)
    unit = TreeUnit("book-1", "book", (source,), Path("author") / "Book")
    result = build_tree_plan(library, nodes, [unit])
    assert any(item.code == "W_TREE_CASE" for item in result.plan.warnings)
    move = next(item for item in result.plan.ops if item.op == "move")
    assert move.dst == library / "Author" / "Book" / "Book.epub"


def test_unknown_extra_file_requires_a_choice_and_can_be_moved(tmp_path):
    library, _, source = _make_tree(tmp_path)
    extra = source.parent / "cover.jpg"
    extra.write_bytes(b"cover")
    nodes = scan_tree(tmp_path)
    unit = TreeUnit(
        "book-1", "book", (source,), Path("Author") / "Book",
        unknown_files=(extra,),
    )
    unresolved = build_tree_plan(library, nodes, [unit])
    assert unresolved.requires_review
    assert unresolved.unknown_files == (extra,)
    assert all(item.src != extra for item in unresolved.plan.ops)

    resolved = build_tree_plan(
        library, nodes, [unit], extra_file_choices={extra: "move"}
    )
    assert not resolved.requires_review
    assert any(item.src == extra for item in resolved.plan.ops)


def test_unknown_extra_can_be_left_or_skipped(tmp_path):
    library, _, source = _make_tree(tmp_path)
    extra = source.parent / "notes.txt"
    extra.write_text("notes")
    nodes = scan_tree(tmp_path)
    unit = TreeUnit(
        "book-1", "book", (source,), Path("Author") / "Book",
        unknown_files=(extra,),
    )
    left = build_tree_plan(library, nodes, [unit], extra_file_choices={extra: "leave"})
    skipped = build_tree_plan(library, nodes, [unit], extra_file_choices={extra: "skip"})
    assert not left.requires_review
    assert not any(item.src == extra for item in left.plan.ops)
    assert skipped.skipped_files == (extra,)


def test_tree_plan_refuses_cross_device_sources(tmp_path):
    library, _, source = _make_tree(tmp_path)
    nodes = scan_tree(tmp_path)
    source_node = next(node for node in nodes if node.path == source)
    altered = [replace(node, dev=node.dev + 1) if node.path == source else node for node in nodes]
    unit = TreeUnit("book-1", "book", (source,), Path("Author") / "Book")
    result = build_tree_plan(library, altered, [unit])
    assert any(item.code == "E_CROSS_DEVICE" for item in result.plan.conflicts)


def test_tree_plan_marks_existing_file_collision_red(tmp_path):
    library, _, source = _make_tree(tmp_path)
    target_folder = library / "Author" / "Book"
    target_folder.mkdir(parents=True)
    collision = target_folder / "Book.epub"
    collision.write_bytes(b"existing")
    nodes = scan_tree(tmp_path)
    unit = TreeUnit("book-1", "book", (source,), Path("Author") / "Book")
    result = build_tree_plan(library, nodes, [unit])
    assert any(item.code == "E_TREE_COLLISION" for item in result.plan.conflicts)


def test_tree_plan_rejects_target_outside_library_root(tmp_path):
    library, _, source = _make_tree(tmp_path)
    nodes = scan_tree(tmp_path)
    unit = TreeUnit("book-1", "book", (source,), tmp_path / "Elsewhere")
    result = build_tree_plan(library, nodes, [unit])
    assert any(item.code == "E_TREE_OUTSIDE_ROOT" for item in result.plan.conflicts)



def test_tree_workflow_blocks_apply_until_unknown_files_are_resolved(tmp_path):
    library, _, source = _make_tree(tmp_path)
    extra = source.parent / "unknown.txt"
    extra.write_text("unknown")
    service = TreeWorkflowService()
    nodes = service.scan([tmp_path])
    unit = TreeUnit(
        "book-1", "book", (source,), Path("Author") / "Book",
        unknown_files=(extra,),
    )
    result = service.plan(library, nodes, [unit])
    applied = service.apply(result, nodes)
    assert applied.state == "blocked"
    assert any(item.code == "W_TREE_EXTRA_REVIEW" for item in applied.findings)


def test_tree_workflow_applies_without_rmdir_confirmation_when_no_source_folders_removed(tmp_path):
    library, _, source = _make_tree(tmp_path)
    service = TreeWorkflowService()
    nodes = service.scan([tmp_path])
    unit = TreeUnit("book-1", "book", (source,), Path("Author") / "Book")
    result = service.plan(library, nodes, [unit])
    assert not result.requires_empty_folder_confirmation
    applied = service.apply(result, nodes)
    assert applied.state == "applied"
