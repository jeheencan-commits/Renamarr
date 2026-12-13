"""Tests for video library audit findings and ordinary fix plans."""

from pathlib import Path

from renamerr.audit import audit_video_library, build_audit_fix_plan
from renamerr.models import FileNode
from renamerr.services.video import VideoIdentity


def node(path: Path, *, is_dir: bool = False) -> FileNode:
    stat = path.stat()
    return FileNode(
        path=path,
        is_dir=is_dir,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        inode=stat.st_ino,
        dev=stat.st_dev,
    )


def test_au001_reports_current_and_template_names_and_builds_fix_plan(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "Movies"
    folder.mkdir()
    movie = folder / "Old Name.mkv"
    movie.write_bytes(b"movie")
    nodes = [node(folder, is_dir=True), node(movie)]
    identities = {movie: VideoIdentity("movie", "New Name", year=2024)}

    findings = audit_video_library(nodes, identities)
    finding = next(item for item in findings if item.code == "AU001" and item.path == movie)

    assert "Old Name.mkv" in finding.message
    assert "New Name (2024).mkv" in finding.message
    plan = build_audit_fix_plan(finding, nodes, identities)
    assert any(op.src == movie and op.dst == folder / "New Name (2024).mkv" for op in plan.ops)


def test_au002_detects_overlapping_episode_identity_duplicates(tmp_path: Path) -> None:
    first = tmp_path / "Show.S01E01-E02.mkv"
    second = tmp_path / "Show.S01E02.mkv"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    identities = {
        first: VideoIdentity(
            "tv", "Show", series="Show", season=1, episode=1,
            episode_end=2, episode_title="One & Two",
        ),
        second: VideoIdentity(
            "tv", "Show", series="Show", season=1, episode=2,
            episode_title="Two",
        ),
    }

    findings = audit_video_library([node(first), node(second)], identities)
    duplicates = [item for item in findings if item.code == "AU002"]

    assert {item.path for item in duplicates} == {first, second}
    assert all("S01E02" in item.message for item in duplicates)
    assert all("will not delete" in (item.suggestion or "") for item in duplicates)


def test_au003_reports_only_aired_missing_episodes(tmp_path: Path) -> None:
    findings = audit_video_library(
        [],
        {},
        aired_episode_numbers={1: [1, 2, 3, 4]},
        resolved_episode_numbers={1: [1, 3, 4, 5]},
    )

    finding = next(item for item in findings if item.code == "AU003")
    assert "missing E02" in finding.message
    assert "3 of 4 aired episodes found" in finding.message


def test_au004_reports_season_folder_mismatch_with_global_setting(
    tmp_path: Path,
) -> None:
    season = tmp_path / "Season 01 (2020)"
    season.mkdir()
    episode = season / "Show.S01E01.mkv"
    episode.write_bytes(b"episode")
    identity = VideoIdentity(
        "tv", "Show", series="Show", first_air_year=2020,
        season=1, episode=1, episode_title="Pilot", season_year=2020,
    )

    findings = audit_video_library(
        [node(season, is_dir=True), node(episode)],
        {episode: identity},
        season_year_enabled=False,
    )
    finding = next(item for item in findings if item.code == "AU004")

    assert finding.path == season
    assert "Season 01 (2020)" in finding.message
    assert "expected: Season 01" in finding.message
    plan = build_audit_fix_plan(
        finding,
        [node(season, is_dir=True), node(episode)],
        {episode: identity},
        season_year_enabled=False,
    )
    assert any(op.src == season and op.dst == tmp_path / "Season 01" for op in plan.ops)


def test_au005_reports_style_problems_and_builds_fix_plan(tmp_path: Path) -> None:
    bad = tmp_path / "Bad  “Film”."
    bad.mkdir()
    nodes = [node(bad, is_dir=True)]

    findings = audit_video_library(nodes, {})
    finding = next(item for item in findings if item.code == "AU005")

    assert "double spaces" in finding.message
    assert "curly quotes" in finding.message
    assert "trailing dot or space" in finding.message
    plan = build_audit_fix_plan(finding, nodes, {})

    assert len(plan.ops) == 1
    assert plan.ops[0].src == bad
    assert plan.ops[0].dst is not None
    assert plan.ops[0].dst.name != bad.name


def test_au005_detects_mixed_separators_in_directory_names(tmp_path: Path) -> None:
    folder = tmp_path / "Show.-Season"
    folder.mkdir()
    findings = audit_video_library([node(folder, is_dir=True)], {})

    finding = next(item for item in findings if item.code == "AU005")
    assert "mixed separators" in finding.message
    plan = build_audit_fix_plan(finding, [node(folder, is_dir=True)], {})
    assert plan.ops[0].dst is not None
    assert ".-" not in plan.ops[0].dst.name


def test_au005_returns_a_manual_conflict_when_sanitizing_would_empty_name(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "???"
    folder.mkdir()
    nodes = [node(folder, is_dir=True)]
    finding = next(
        item for item in audit_video_library(nodes, {}) if item.code == "AU005"
    )

    plan = build_audit_fix_plan(finding, nodes, {})
    assert not plan.ops
    assert any(item.code == "E_AUDIT_STYLE" for item in plan.conflicts)


def test_au002_does_not_merge_distinct_provider_series_with_same_title(
    tmp_path: Path,
) -> None:
    first = tmp_path / "Show.2005.S01E01.mkv"
    second = tmp_path / "Show.2024.S01E01.mkv"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    identities = {
        first: VideoIdentity(
            "tv", "Show", series="Show", first_air_year=2005,
            season=1, episode=1, episode_title="Pilot",
            provider="TMDb", provider_id=100,
        ),
        second: VideoIdentity(
            "tv", "Show", series="Show", first_air_year=2024,
            season=1, episode=1, episode_title="Pilot",
            provider="TMDb", provider_id=200,
        ),
    }

    findings = audit_video_library(
        [node(first), node(second)], identities
    )

    assert not any(item.code == "AU002" for item in findings)
