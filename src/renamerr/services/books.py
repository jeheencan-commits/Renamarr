"""Headless book and audiobook naming-plan service."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Mapping, Sequence

from renamerr.book_grouping import BookFile, build_chapter_order
from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import parse_template
from renamerr.plan.planner import build_rename_plan


@dataclass(frozen=True, slots=True)
class BookRenameGroup:
    """A user-confirmed book identity and its source files."""

    files: tuple[BookFile, ...]
    title: str
    author: str
    series: str | None = None
    number: str | None = None
    subtitle: str | None = None
    year: int | None = None
    multi_file: bool = False


def _render(
    key: str,
    template_type: str,
    values: dict[str, object],
    templates: Mapping[str, str],
    style: NamingStyle,
    *,
    extension: str = "",
    free_text: str | None = None,
) -> str:
    source = templates.get(key, DEFAULT_TEMPLATES[key])
    rendered = parse_template(source, template_type).render(values)
    return sanitize_component(
        rendered + extension, style=style, extension=extension, free_text=free_text
    )


def build_book_rename_plan(
    nodes: Sequence[FileNode],
    groups: Sequence[BookRenameGroup],
    *,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
) -> Plan:
    """Create a preview-only rename plan for confirmed books and audiobook chapters."""
    configured = dict(templates or {})
    configured_style = style or NamingStyle.default()
    by_path = {node.path: node for node in nodes}
    proposed: dict[Path, str] = {}
    warnings: list[Finding] = []
    conflicts: list[Finding] = []
    used_paths: set[Path] = set()

    for group_index, group in enumerate(groups, start=1):
        paths = [item.path for item in group.files]
        if not group.title.strip() or not group.author.strip():
            conflicts.append(Finding(
                "E_BOOK_IDENTITY", "error", paths[0] if paths else None,
                "A book needs a confirmed title and author before it can be renamed.",
            ))
            continue
        if not paths or any(path not in by_path or by_path[path].is_dir for path in paths):
            conflicts.append(Finding(
                "E_BOOK_SOURCE", "error", paths[0] if paths else None,
                "One or more book files are no longer in the scanned folder. Rescan before planning.",
            ))
            continue
        if len({path.parent for path in paths}) != 1:
            conflicts.append(Finding(
                "E_BOOK_FOLDER", "error", paths[0],
                "All files in one book group must be in the same source folder.",
            ))
            continue
        if any(path in used_paths for path in paths):
            conflicts.append(Finding(
                "E_BOOK_DUPLICATE", "error", paths[0],
                "A file was assigned to more than one book group.",
            ))
            continue
        used_paths.update(paths)

        if group.multi_file:
            chapter_plan = build_chapter_order(group.files)
            for gap in chapter_plan.gaps:
                disc = f" on disc {gap.disc_number}" if gap.disc_number is not None else ""
                missing = ", ".join(str(value) for value in gap.missing_tracks)
                warnings.append(Finding(
                    "W_TRACK_GAP", "warning", paths[0],
                    f"Track-number gap{disc}: missing {missing}. Review chapter order.",
                ))
            for chapter in chapter_plan.ordered:
                source = chapter.path
                name = _render(
                    "chapter_file", "part",
                    {"NN": chapter.part_number, "Total": len(paths)},
                    configured, configured_style,
                    extension=source.suffix,
                )
                proposed[source] = name
        else:
            if len(paths) != 1:
                conflicts.append(Finding(
                    "E_BOOK_GROUP", "error", paths[0],
                    "A single-file book group must contain exactly one file.",
                ))
                continue
            source = paths[0]
            is_series = bool(group.series and group.number is not None)
            template_key = "book_file" if is_series else "standalone_book_file"
            values: dict[str, object] = {
                "Author": group.author,
                "Series": group.series,
                "NN": group.number,
                "Title": group.title,
                "Subtitle": group.subtitle,
                "Year": group.year,
            }
            proposed[source] = _render(
                template_key, "book", values, configured, configured_style,
                extension=source.suffix, free_text=group.title,
            )

    if not proposed:
        return Plan(conflicts=conflicts, warnings=warnings)
    plan = build_rename_plan(nodes, proposed, group_id="book")
    plan.conflicts[:0] = conflicts
    plan.warnings[:0] = warnings
    return plan
