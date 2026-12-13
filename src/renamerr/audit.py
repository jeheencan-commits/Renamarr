"""Read-only video library audit and safe fix-plan helpers."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.sanitize import ILLEGAL, sanitize_component
from renamerr.naming.style import NamingStyle
from renamerr.plan.planner import build_rename_plan
from renamerr.services.video import (
    VideoIdentity,
    build_completeness_report,
    build_video_rename_plan,
)

_SEASON_FOLDER = re.compile(r"^(?:season[ ._-]*|s)\d{1,3}(?:\b|$)", re.IGNORECASE)
_CURLY_QUOTES = {"“", "”", "‘", "’"}
FIXABLE_AUDIT_CODES = frozenset({"AU001", "AU004", "AU005"})


def _style_problems(name: str, *, is_dir: bool = False) -> tuple[str, ...]:
    stem = name if is_dir else Path(name).stem
    problems: list[str] = []
    if "  " in name:
        problems.append(MESSAGES["audit_style_double_spaces"])
    if any(char in name for char in _CURLY_QUOTES):
        problems.append(MESSAGES["audit_style_curly_quotes"])
    if any(char in name for char in ILLEGAL):
        problems.append(MESSAGES["audit_style_illegal_chars"])
    if name.endswith((".", " ")):
        problems.append(MESSAGES["audit_style_trailing_dot"])
    if any(
        left != right and left in "._-" and right in "._-"
        for left, right in zip(stem, stem[1:], strict=False)
    ):
        problems.append(MESSAGES["audit_style_mixed_separators"])
    return tuple(problems)


def _episode_numbers(identity: VideoIdentity) -> range:
    start = identity.episode or 0
    end = identity.episode_end or start
    return range(start, end + 1)


def audit_video_library(
    nodes: Sequence[FileNode],
    identities: Mapping[Path, VideoIdentity],
    *,
    season_year_enabled: bool = True,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
    aired_episode_numbers: Mapping[int, Sequence[int]] | None = None,
    resolved_episode_numbers: Mapping[int, Sequence[int]] | None = None,
) -> tuple[Finding, ...]:
    """Return AU001–AU005 findings for the selected, identity-confirmed video library."""
    configured_style = style or NamingStyle.default()
    plan = build_video_rename_plan(
        nodes,
        identities,
        season_year_enabled=season_year_enabled,
        templates=templates,
        style=configured_style,
    )
    findings: list[Finding] = []

    for operation in plan.ops:
        if operation.src is None or operation.dst is None:
            continue
        if operation.is_dir and _SEASON_FOLDER.match(operation.src.name):
            findings.append(Finding(
                "AU004",
                "warning",
                operation.src,
                MESSAGES["audit_au004_message"].format(
                    current=operation.src.name, expected=operation.dst.name
                ),
                MESSAGES["audit_au004_suggestion"],
            ))
        else:
            findings.append(Finding(
                "AU001",
                "warning",
                operation.src,
                MESSAGES["audit_au001_message"].format(
                    current=operation.src.name, expected=operation.dst.name
                ),
                MESSAGES["audit_au001_suggestion"],
            ))

    duplicate_index: dict[
        tuple[str, int | None, int | str | None, int, int], set[Path]
    ] = defaultdict(set)
    for path, identity in identities.items():
        if (
            identity.media_type != "tv" or not identity.series
            or identity.season is None or identity.episode is None
        ):
            continue
        for episode_number in _episode_numbers(identity):
            duplicate_index[
                (
                    identity.series.casefold(),
                    identity.first_air_year,
                    identity.provider_id,
                    identity.season,
                    episode_number,
                )
            ].add(path)
    duplicate_findings: set[tuple[Path, int, str]] = set()
    for (
        series, first_air_year, _provider_id, season, episode
    ), paths in duplicate_index.items():
        if len(paths) < 2:
            continue
        ordered_paths = sorted(paths, key=lambda item: str(item).casefold())
        for path in ordered_paths:
            others = [item.name for item in ordered_paths if item != path]
            duplicate_findings.add((
                path,
                episode,
                MESSAGES["audit_au002_message"].format(
                    season=season,
                    episode=episode,
                    series=series,
                    year=first_air_year or MESSAGES["audit_year_unknown"],
                    others=", ".join(others),
                ),
            ))
    for path, _episode, message in sorted(
        duplicate_findings, key=lambda item: (str(item[0]).casefold(), item[1])
    ):
        findings.append(Finding(
            "AU002", "error", path, message,
            MESSAGES["audit_au002_suggestion"],
        ))

    if aired_episode_numbers is not None:
        report = build_completeness_report(
            aired_episode_numbers, resolved_episode_numbers or {}
        )
        for season in report:
            if not season.missing:
                continue
            missing = ", ".join(f"E{number:02d}" for number in season.missing)
            findings.append(Finding(
                "AU003",
                "warning",
                None,
                MESSAGES["audit_au003_message"].format(
                    season=season.season,
                    missing=missing,
                    present=len(season.present),
                    aired=len(season.aired),
                ),
                MESSAGES["audit_au003_suggestion"],
            ))

    for node in nodes:
        problems = _style_problems(node.path.name, is_dir=node.is_dir)
        if not problems:
            continue
        findings.append(Finding(
            "AU005",
            "warning",
            node.path,
            MESSAGES["audit_au005_message"].format(problems=", ".join(problems)),
            MESSAGES["audit_au005_suggestion"],
        ))

    severity_order = {"error": 0, "warning": 1, "info": 2}
    return tuple(sorted(
        findings,
        key=lambda item: (
            severity_order.get(item.severity, 3),
            str(item.path or "").casefold(),
            item.code,
        ),
    ))


def build_audit_fix_plan(
    finding: Finding,
    nodes: Sequence[FileNode],
    identities: Mapping[Path, VideoIdentity],
    *,
    season_year_enabled: bool = True,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
) -> Plan:
    """Create an ordinary preview plan for one fixable audit finding."""
    if finding.code not in FIXABLE_AUDIT_CODES or finding.path is None:
        return Plan(conflicts=[Finding(
            "E_AUDIT_MANUAL",
            "error",
            finding.path,
            MESSAGES["audit_manual_fix_error"],
        )])

    if finding.code in {"AU001", "AU004"}:
        expected = build_video_rename_plan(
            nodes,
            identities,
            season_year_enabled=season_year_enabled,
            templates=templates,
            style=style,
        )
        operation = next(
            (
                item for item in expected.ops
                if item.src == finding.path and item.dst is not None
            ),
            None,
        )
        if operation is None or operation.dst is None:
            return Plan(conflicts=[Finding(
                "E_AUDIT_STALE",
                "error",
                finding.path,
                MESSAGES["audit_stale_error"],
            )])
        return build_rename_plan(
            nodes,
            {finding.path: operation.dst.name},
            group_id=f"audit-{finding.code.lower()}",
        )

    configured_style = style or NamingStyle.default()
    try:
        if finding.path.is_dir():
            raw_name = finding.path.name
            raw_name = re.sub(r"[._-]{2,}", "-", raw_name)
            new_name = sanitize_component(raw_name, style=configured_style)
        else:
            raw_stem = re.sub(
                r"[._-]{2,}", "-", finding.path.stem
            )
            new_name = (
                sanitize_component(raw_stem, style=configured_style)
                + finding.path.suffix
            )
    except ValueError:
        return Plan(conflicts=[Finding(
            "E_AUDIT_STYLE",
            "error",
            finding.path,
            MESSAGES["audit_style_fix_error"],
        )])
    if new_name == finding.path.name:
        return Plan()
    return build_rename_plan(
        nodes,
        {finding.path: new_name},
        group_id="audit-au005",
    )
