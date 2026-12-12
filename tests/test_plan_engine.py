from pathlib import Path

from renamerr.models import FileNode, Plan, PlanOp
from renamerr.plan.planner import build_rename_plan
from renamerr.plan.validator import validate_plan


def snapshot(path: Path, *, is_dir: bool = False) -> FileNode:
    stat = path.stat()
    return FileNode(path, is_dir, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev)


def test_rename_planner_builds_same_parent_plan_without_changing_files(tmp_path: Path) -> None:
    source = tmp_path / "Original Name.mkv"
    source.write_bytes(b"data")
    node = snapshot(source)
    plan = build_rename_plan([node], {source: "New: Name.mkv"}, group_id="movie-1")

    assert len(plan.ops) == 1
    assert plan.ops[0].src == source
    assert plan.ops[0].dst == tmp_path / "New - Name.mkv"
    assert plan.ops[0].group_id == "movie-1"
    assert source.exists()
    assert source.read_bytes() == b"data"
    assert not plan.ops[0].dst.exists()


def test_rename_planner_stages_swaps_without_overwriting(tmp_path: Path) -> None:
    alpha = tmp_path / "Alpha.mkv"
    beta = tmp_path / "Beta.mkv"
    alpha.write_text("alpha")
    beta.write_text("beta")
    nodes = [snapshot(alpha), snapshot(beta)]
    plan = build_rename_plan(
        nodes, {alpha: "Beta.mkv", beta: "Alpha.mkv"}
    )

    assert len(plan.ops) == 4
    assert all(op.reasons for op in plan.ops)
    assert plan.ops[0].dst.name.startswith(".renamerr_tmp_")
    assert plan.ops[1].dst.name.startswith(".renamerr_tmp_")
    assert alpha.read_text() == "alpha"
    assert beta.read_text() == "beta"


def test_rename_planner_orders_files_before_deepest_directories(tmp_path: Path) -> None:
    series = tmp_path / "Series"
    season = series / "Season 01"
    season.mkdir(parents=True)
    episode = season / "Episode.mkv"
    episode.write_bytes(b"episode")
    nodes = [snapshot(series, is_dir=True), snapshot(season, is_dir=True), snapshot(episode)]
    plan = build_rename_plan(
        nodes,
        {
            episode: "New Episode.mkv",
            series: "New Series",
            season: "Season 02",
        },
    )
    assert [op.src for op in plan.ops] == [episode, season, series]


def test_rename_planner_reports_names_that_sanitize_to_empty(tmp_path: Path) -> None:
    source = tmp_path / "Original.mkv"
    source.write_bytes(b"data")
    plan = build_rename_plan([snapshot(source)], {source: '?*"<>|'})

    assert not plan.ops
    assert plan.conflicts[0].code == "E_NAME"


def test_validator_detects_existing_destination(tmp_path: Path) -> None:
    source = tmp_path / "source.mkv"
    destination = tmp_path / "destination.mkv"
    source.write_text("source")
    destination.write_text("occupied")
    node = snapshot(source)
    plan = Plan([PlanOp(1, "rename", source, destination, False, "g")])

    findings = validate_plan(plan, {source: node})
    assert any(item.code == "E_EXISTS" for item in findings)


def test_validator_detects_duplicate_destinations_case_insensitively(tmp_path: Path) -> None:
    first = tmp_path / "first.mkv"
    second = tmp_path / "second.mkv"
    first.write_text("1")
    second.write_text("2")
    target = tmp_path / "Target.mkv"
    plan = Plan(
        [
            PlanOp(1, "rename", first, target, False, "g"),
            PlanOp(2, "rename", second, tmp_path / "target.mkv", False, "g"),
        ]
    )
    findings = validate_plan(plan, {first: snapshot(first), second: snapshot(second)})
    assert any(item.code == "E_DUP_DST" for item in findings)


def test_validator_detects_stale_source_snapshot(tmp_path: Path) -> None:
    source = tmp_path / "source.mkv"
    source.write_text("before")
    node = snapshot(source)
    source.write_text("after, changed")
    plan = Plan([PlanOp(1, "rename", source, tmp_path / "target.mkv", False, "g")])

    findings = validate_plan(plan, {source: node})
    assert any(item.code == "E_STALE" for item in findings)


def test_validator_detects_missing_source(tmp_path: Path) -> None:
    source = tmp_path / "missing.mkv"
    plan = Plan([PlanOp(1, "rename", source, tmp_path / "target.mkv", False, "g")])
    findings = validate_plan(plan)
    assert any(item.code == "E_MISSING" for item in findings)


def test_validator_reports_recent_file_as_warning(tmp_path: Path) -> None:
    source = tmp_path / "recent.mkv"
    source.write_text("new")
    node = snapshot(source)
    plan = Plan([PlanOp(1, "rename", source, tmp_path / "target.mkv", False, "g")])
    findings = validate_plan(
        plan, {source: node}, now_ns=node.mtime_ns + 1_000_000_000
    )
    assert any(item.code == "W_RECENT" and item.severity == "warning" for item in findings)
