"""Headless book and audiobook naming-plan service."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from renamerr.author_registry import AuthorRegistry
from renamerr.book_grouping import BookFile, BookUnit, build_chapter_order
from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding, Plan
from renamerr.naming.sanitize import sanitize_component
from renamerr.naming.style import DEFAULT_TEMPLATES, NamingStyle
from renamerr.naming.template import parse_template
from renamerr.plan.planner import build_rename_plan
from renamerr.tree_builder import TreeUnit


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


@dataclass(frozen=True, slots=True)
class BookTreeUnitResult:
    unit: TreeUnit | None
    conflicts: tuple[Finding, ...] = ()
    warnings: tuple[Finding, ...] = ()


def build_book_tree_unit(
    book_unit: BookUnit,
    *,
    unit_id: str,
    title: str | None = None,
    author: str | None = None,
    series: str | None = None,
    number: str | None = None,
    templates: Mapping[str, str] | None = None,
    style: NamingStyle | None = None,
    author_registry: AuthorRegistry | None = None,
    sidecars: Sequence[Path] = (),
    unknown_files: Sequence[Path] = (),
) -> BookTreeUnitResult:
    """Render a confirmed book into Author/Series/Book and file destinations."""
    configured = dict(templates or {})
    configured_style = style or NamingStyle.default()
    identities = [item.identity for item in book_unit.files]
    if not identities:
        return BookTreeUnitResult(None, (Finding(
            "E_BOOK_IDENTITY", "error", book_unit.directory,
            MESSAGES["book_plan_missing_identity"],
        ),))

    resolved_title = title
    if resolved_title is None:
        album_titles = {
            str(value).strip()
            for item in book_unit.files
            for key, value in item.tags.items()
            if str(key).casefold() == "album" and str(value).strip()
        }
        identity_titles = {item.title for item in identities if item.title}
        if len(album_titles) == 1:
            resolved_title = next(iter(album_titles))
        elif len(identity_titles) == 1:
            resolved_title = next(iter(identity_titles))
    resolved_author = author
    if resolved_author is None:
        authors = {item.author for item in identities if item.author}
        if len(authors) == 1:
            resolved_author = next(iter(authors))
    series_names = {item.series for item in identities if item.series}
    if series is None and len(series_names) > 1:
        return BookTreeUnitResult(None, (Finding(
            "E_BOOK_SERIES", "error", book_unit.directory,
            MESSAGES["book_plan_conflicting_series"],
        ),))
    resolved_series = series or (next(iter(series_names)) if series_names else None)

    numbers = {item.number for item in identities if item.number}
    if number is None and len(numbers) > 1:
        return BookTreeUnitResult(None, (Finding(
            "E_BOOK_NUMBER", "error", book_unit.directory,
            MESSAGES["book_plan_conflicting_number"],
        ),))
    resolved_number = number or (next(iter(numbers)) if numbers else None)

    if not resolved_title or not resolved_author:
        return BookTreeUnitResult(None, (Finding(
            "E_BOOK_IDENTITY", "error", book_unit.directory,
            MESSAGES["book_plan_missing_identity"],
        ),))
    if author_registry is not None:
        author_names = [
            name.strip() for name in resolved_author.split("&") if name.strip()
        ]
        resolved_author = author_registry.canonicalize_authors(author_names)

    values: dict[str, object] = {
        "Author": resolved_author,
        "Series": resolved_series,
        "NN": resolved_number,
        "Title": resolved_title,
    }
    author_folder = _render(
        "author_folder", "book", values, configured, configured_style
    )
    if resolved_series:
        series_folder = _render(
            "book_series_folder", "book", values, configured, configured_style
        )
        book_folder = _render(
            "book_folder", "book", values, configured, configured_style
        )
        target_folder = Path(author_folder) / series_folder / book_folder
        file_template = "book_file"
    else:
        book_folder = _render(
            "standalone_book_folder", "book", values, configured, configured_style
        )
        target_folder = Path(author_folder) / book_folder
        file_template = "standalone_book_file"

    target_names: dict[Path, str] = {}
    warnings: list[Finding] = []
    if book_unit.multi_file:
        chapter_plan = build_chapter_order(book_unit.files)
        for gap in chapter_plan.gaps:
            disc = f" on disc {gap.disc_number}" if gap.disc_number is not None else ""
            missing = ", ".join(str(value) for value in gap.missing_tracks)
            warnings.append(Finding(
                "W_TRACK_GAP", "warning", book_unit.directory,
                MESSAGES["book_plan_track_gap"].format(disc=disc, missing=missing),
            ))
        for chapter in chapter_plan.ordered:
            target_names[chapter.path] = _render(
                "chapter_file", "part",
                {"NN": chapter.part_number, "Total": len(book_unit.files)},
                configured, configured_style, extension=chapter.path.suffix,
            )
    else:
        if len(book_unit.files) != 1:
            return BookTreeUnitResult(None, (Finding(
                "E_BOOK_GROUP", "error", book_unit.directory,
                MESSAGES["book_plan_single_file_count"],
            ),))
        source = book_unit.files[0].path
        target_names[source] = _render(
            file_template, "book", values, configured, configured_style,
            extension=source.suffix, free_text=resolved_title,
        )

    return BookTreeUnitResult(
        TreeUnit(
            unit_id=unit_id,
            kind="book",
            source_files=tuple(item.path for item in book_unit.files),
            target_folder=target_folder,
            target_names=target_names,
            sidecars=tuple(sidecars),
            unknown_files=tuple(unknown_files),
        ),
        warnings=tuple(warnings),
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

    for group in groups:
        paths = [item.path for item in group.files]
        if not group.title.strip() or not group.author.strip():
            conflicts.append(Finding(
                "E_BOOK_IDENTITY", "error", paths[0] if paths else None,
                MESSAGES["book_plan_missing_identity"],
            ))
            continue
        if not paths or any(path not in by_path or by_path[path].is_dir for path in paths):
            conflicts.append(Finding(
                "E_BOOK_SOURCE", "error", paths[0] if paths else None,
                MESSAGES["book_plan_missing_source"],
            ))
            continue
        if len({path.parent for path in paths}) != 1:
            conflicts.append(Finding(
                "E_BOOK_FOLDER", "error", paths[0],
                MESSAGES["book_plan_mixed_folders"],
            ))
            continue
        if any(path in used_paths for path in paths):
            conflicts.append(Finding(
                "E_BOOK_DUPLICATE", "error", paths[0],
                MESSAGES["book_plan_duplicate_file"],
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
                    MESSAGES["book_plan_track_gap"].format(disc=disc, missing=missing),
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
                    MESSAGES["book_plan_single_file_count"],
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
