"""Plan a same-device library tree without changing files during review."""
from __future__ import annotations

import os
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding, Plan, PlanOp


def _path_key(path: Path) -> str:
    return unicodedata.normalize("NFC", str(path)).casefold()


def _name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


@dataclass(frozen=True, slots=True)
class TreeUnit:
    """One movie, show-season, or book to place under the library root."""

    unit_id: str
    kind: str
    source_files: tuple[Path, ...]
    target_folder: Path
    target_names: Mapping[Path, str] = field(default_factory=dict)
    sidecars: tuple[Path, ...] = ()
    unknown_files: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class TreeBuildResult:
    plan: Plan
    unknown_files: tuple[Path, ...] = ()
    skipped_files: tuple[Path, ...] = ()

    @property
    def requires_review(self) -> bool:
        return bool(self.unknown_files)

    @property
    def requires_empty_folder_confirmation(self) -> bool:
        return any(operation.op == "rmdir" for operation in self.plan.ops)


def _resolve_target_folder(
    root: Path,
    target: Path,
    virtual: dict[tuple[Path, str], Path],
) -> tuple[Path, list[Path], list[Finding]]:
    """Resolve existing folders by NFC/casefold name and collect missing directories."""
    absolute_target = target if target.is_absolute() else root / target
    try:
        parts = absolute_target.relative_to(root).parts
    except ValueError:
        return root, [], [Finding(
            "E_TREE_OUTSIDE_ROOT", "error", target,
            MESSAGES["tree_target_outside_root"],
        )]
    if any(part in {".", ".."} for part in parts):
        return root, [], [Finding(
            "E_TREE_PATH", "error", target,
            MESSAGES["tree_invalid_target_path"],
        )]

    current = root
    missing: list[Path] = []
    warnings: list[Finding] = []
    for part in parts:
        key = (current, _name_key(part))
        planned = virtual.get(key)
        if planned is not None:
            current = planned
            continue

        matches: list[Path] = []
        if current.is_dir():
            try:
                matches = [
                    child for child in current.iterdir()
                    if _name_key(child.name) == _name_key(part)
                ]
            except OSError:
                return current, missing, [Finding(
                    "E_TREE_READ", "error", current,
                    "The existing library folder could not be read.",
                )]
        if len(matches) > 1:
            return current, missing, [Finding(
                "E_TREE_AMBIGUOUS", "error", current / part,
                MESSAGES["tree_ambiguous_folder"],
            )]
        if matches:
            existing = matches[0]
            if not existing.is_dir() or existing.is_symlink():
                return existing, missing, [Finding(
                    "E_TREE_TARGET", "error", existing,
                    MESSAGES["tree_target_collision"],
                )]
            if existing.name != part:
                warnings.append(Finding(
                    "W_TREE_CASE", "warning", existing,
                    MESSAGES["tree_case_only_folder"].format(
                        existing=existing.name, requested=part
                    ),
                ))
            current = existing
        else:
            current = current / part
            virtual[key] = current
            missing.append(current)
    return current, missing, warnings


def _source_directories_to_remove(
    nodes: Sequence[FileNode],
    moved_paths: set[Path],
    library_root: Path,
    target_folders: set[Path],
) -> list[Path]:
    """Find scanned source directories that will be empty after all planned moves."""
    directories = sorted(
        (node.path for node in nodes if node.is_dir),
        key=lambda path: len(path.parts),
        reverse=True,
    )
    removed: set[Path] = set()
    for directory in directories:
        if directory == library_root:
            continue
        if any(directory == target or directory in target.parents for target in target_folders):
            continue
        children = [node for node in nodes if node.path.parent == directory]
        if not children:
            continue
        has_moved_descendant = any(
            path == directory or directory in path.parents for path in moved_paths
        )
        if not has_moved_descendant:
            continue
        if all(
            (not child.is_dir and child.path in moved_paths)
            or (child.is_dir and child.path in removed)
            for child in children
        ):
            removed.add(directory)
    return sorted(removed, key=lambda path: len(path.parts), reverse=True)


def build_tree_plan(
    library_root: Path,
    nodes: Sequence[FileNode],
    units: Sequence[TreeUnit],
    *,
    extra_file_choices: Mapping[Path, str] | None = None,
    remove_empty_sources: bool = False,
) -> TreeBuildResult:
    """Build mkdir → move → rmdir operations; no filesystem mutation occurs here."""
    root = Path(library_root).absolute()
    conflicts: list[Finding] = []
    warnings: list[Finding] = []
    unknown_files: list[Path] = []
    skipped_files: list[Path] = []
    snapshots = {node.path: node for node in nodes}
    if root.is_symlink():
        return TreeBuildResult(Plan(conflicts=[Finding(
            "E_TREE_ROOT", "error", root, MESSAGES["tree_root_symlink"]
        )]))
    if not root.exists() or not root.is_dir():
        return TreeBuildResult(Plan(conflicts=[Finding(
            "E_TREE_ROOT", "error", root,
            "Choose an existing library root folder.",
        )]))
    try:
        root_device = root.stat().st_dev
    except OSError as exc:
        return TreeBuildResult(Plan(conflicts=[Finding(
            "E_TREE_ROOT", "error", root, str(exc)
        )]))

    choices = extra_file_choices or {}
    virtual_dirs: dict[tuple[Path, str], Path] = {}
    mkdir_paths: list[Path] = []
    move_ops: list[PlanOp] = []
    moved_paths: set[Path] = set()
    target_folders: set[Path] = set()
    planned_destinations: set[str] = set()
    used_sources: set[Path] = set()

    for unit in units:
        unit_sources = list(dict.fromkeys(
            (*unit.source_files, *unit.sidecars)
        ))
        unit_unknown: list[Path] = []
        for extra in unit.unknown_files:
            choice = choices.get(extra)
            if choice is None:
                unit_unknown.append(extra)
            elif choice == "move":
                unit_sources.append(extra)
            elif choice == "leave":
                continue
            elif choice == "skip":
                skipped_files.append(extra)
                warnings.append(Finding(
                    "W_TREE_EXTRA_SKIPPED", "warning", extra,
                    MESSAGES["tree_extra_skipped"],
                ))
            else:
                conflicts.append(Finding(
                    "E_TREE_EXTRA_CHOICE", "error", extra,
                    MESSAGES["tree_invalid_extra_choice"],
                ))
        unknown_files.extend(unit_unknown)

        unit_conflicts: list[Finding] = []
        for source in unit_sources:
            node = snapshots.get(source)
            if node is None or node.is_dir:
                unit_conflicts.append(Finding(
                    "E_TREE_SOURCE", "error", source,
                    MESSAGES["tree_missing_source"],
                ))
                continue
            if source in used_sources:
                unit_conflicts.append(Finding(
                    "E_TREE_DUP_SOURCE", "error", source,
                    MESSAGES["tree_duplicate_source"],
                ))
                continue
            if node.dev != root_device:
                unit_conflicts.append(Finding(
                    "E_CROSS_DEVICE", "error", source,
                    MESSAGES["tree_different_devices"],
                ))
        if unit_conflicts:
            conflicts.extend(unit_conflicts)
            continue

        unit_virtual = dict(virtual_dirs)
        target_folder, unit_mkdirs, folder_warnings = _resolve_target_folder(
            root, unit.target_folder, unit_virtual
        )
        if folder_warnings and any(item.severity == "error" for item in folder_warnings):
            conflicts.extend(folder_warnings)
            continue

        unit_moves: list[PlanOp] = []
        unit_destinations: set[str] = set()
        for source in unit_sources:
            target_name = unit.target_names.get(source, source.name)
            if Path(target_name).name != target_name or target_name in {"", ".", ".."}:
                unit_conflicts.append(Finding(
                    "E_TREE_NAME", "error", source,
                    MESSAGES["tree_invalid_target_name"],
                ))
                continue
            destination = target_folder / target_name
            if source == destination:
                continue
            destination_key = _path_key(destination)
            if destination_key in planned_destinations or destination_key in unit_destinations:
                unit_conflicts.append(Finding(
                    "E_TREE_COLLISION", "error", destination,
                    MESSAGES["tree_target_collision"],
                ))
                continue
            if destination.parent.is_dir():
                try:
                    existing = next(
                        (
                            child for child in destination.parent.iterdir()
                            if _name_key(child.name) == _name_key(destination.name)
                        ),
                        None,
                    )
                except OSError:
                    existing = None
                if existing is not None and existing != source:
                    unit_conflicts.append(Finding(
                        "E_TREE_COLLISION", "error", existing,
                        MESSAGES["tree_target_collision"],
                    ))
                    continue
            unit_destinations.add(destination_key)
            unit_moves.append(PlanOp(
                0, "move", source, destination, False, unit.unit_id
            ))

        if unit_conflicts:
            conflicts.extend(unit_conflicts)
            continue
        virtual_dirs = unit_virtual
        mkdir_paths.extend(path for path in unit_mkdirs if path not in mkdir_paths)
        warnings.extend(folder_warnings)
        move_ops.extend(unit_moves)
        used_sources.update(unit_sources)
        moved_paths.update(operation.src for operation in unit_moves if operation.src)
        planned_destinations.update(unit_destinations)
        target_folders.add(target_folder)

    mkdir_ops = [
        PlanOp(index, "mkdir", None, path, True, "tree")
        for index, path in enumerate(mkdir_paths, start=1)
    ]
    offset = len(mkdir_ops)
    for index, operation in enumerate(move_ops, start=offset + 1):
        operation.seq = index
    operations = [*mkdir_ops, *move_ops]

    if remove_empty_sources:
        source_dirs = _source_directories_to_remove(
            nodes, moved_paths, root, target_folders
        )
        start = len(operations) + 1
        operations.extend(
            PlanOp(start + index, "rmdir", path, None, True, "tree")
            for index, path in enumerate(source_dirs)
        )

    plan = Plan(ops=operations, conflicts=conflicts, warnings=warnings)
    return TreeBuildResult(plan, tuple(unknown_files), tuple(skipped_files))
