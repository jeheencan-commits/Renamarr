"""Rename-only planning with sanitized fake/proposed names."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import uuid4

from renamerr.models import FileNode, Finding, Plan, PlanOp
from renamerr.naming.sanitize import sanitize_component


def _path_key(path: Path) -> str:
    return unicodedata.normalize("NFC", str(path)).casefold()


def _ordered(nodes: Sequence[FileNode]) -> list[FileNode]:
    files = sorted(
        (node for node in nodes if not node.is_dir),
        key=lambda node: str(node.path).casefold(),
    )
    directories = sorted(
        (node for node in nodes if node.is_dir),
        key=lambda n: (-len(n.path.parts), str(n.path).casefold()),
    )
    return files + directories


def _expand_safe_renames(
    requests: list[tuple[FileNode, Path, str]], start_seq: int
) -> list[PlanOp]:
    if not requests:
        return []
    source_keys = {_path_key(node.path) for node, _, _ in requests}
    staged: list[tuple[FileNode, Path, str]] = []
    normal: list[tuple[FileNode, Path, str]] = []
    for node, destination, group_id in requests:
        if _path_key(destination) in source_keys or (
            _path_key(node.path) == _path_key(destination) and node.path != destination
        ):
            temporary = node.path.with_name(f".renamerr_tmp_{uuid4().hex}")
            while os.path.lexists(temporary):
                temporary = node.path.with_name(f".renamerr_tmp_{uuid4().hex}")
            staged.append((node, temporary, group_id))
        else:
            normal.append((node, destination, group_id))

    operations: list[PlanOp] = []
    staged_sources: dict[Path, Path] = {}
    seq = start_seq
    for node, temporary, group_id in staged:
        operations.append(
            PlanOp(
                seq, "rename", node.path, temporary, node.is_dir, group_id,
                reasons=["Temporary staging prevents a rename collision."],
            )
        )
        staged_sources[node.path] = temporary
        seq += 1
    for node, destination, group_id in normal:
        operations.append(PlanOp(seq, "rename", node.path, destination, node.is_dir, group_id))
        seq += 1
    for node, destination, group_id in staged:
        operations.append(
            PlanOp(
                seq, "rename", staged_sources[node.path], destination, node.is_dir, group_id,
                reasons=["Complete the staged rename."],
            )
        )
        seq += 1
    return operations


def build_rename_plan(
    nodes: Sequence[FileNode],
    proposed_names: Mapping[Path, str],
    *,
    group_id: str = "manual",
) -> Plan:
    """Build same-parent rename operations; this function never changes files."""
    plan = Plan()
    file_requests: list[tuple[FileNode, Path, str]] = []
    directory_requests: list[tuple[FileNode, Path, str]] = []
    for node in _ordered(nodes):
        if node.path not in proposed_names:
            continue
        try:
            safe_name = sanitize_component(proposed_names[node.path])
        except ValueError as exc:
            plan.conflicts.append(
                Finding("E_NAME", "error", node.path, str(exc), "Edit the proposed name.")
            )
            continue
        destination = node.path.with_name(safe_name)
        if destination == node.path:
            continue
        request = (node, destination, group_id)
        (directory_requests if node.is_dir else file_requests).append(request)

    plan.ops.extend(_expand_safe_renames(file_requests, 1))
    plan.ops.extend(_expand_safe_renames(directory_requests, len(plan.ops) + 1))
    plan.ops = [
        PlanOp(
            seq=index, op=op.op, src=op.src, dst=op.dst, is_dir=op.is_dir,
            group_id=op.group_id, state=op.state, reasons=op.reasons, result=op.result,
        )
        for index, op in enumerate(plan.ops, start=1)
    ]
    return plan
