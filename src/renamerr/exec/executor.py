"""Journaled execution and startup crash recovery."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from renamerr.exec.fsops import mkdir_one, rename_noreplace, rmdir_empty
from renamerr.exec.journal import Journal
from renamerr.models import FileNode, Finding, Plan, PlanOp
from renamerr.plan.validator import validate_operation, validate_plan


class SimulatedCrash(BaseException):
    """Test-only crash signal that deliberately bypasses normal error handling."""


@dataclass(slots=True)
class ApplyResult:
    batch_id: str | None
    state: str
    applied_count: int = 0
    findings: list[Finding] = field(default_factory=list)
    cancelled: bool = False


def _apply_operation(operation: PlanOp) -> dict[str, object]:
    if operation.op in {"rename", "move"}:
        if operation.src is None or operation.dst is None:
            raise ValueError("A rename operation requires both source and destination paths.")
        rename_noreplace(operation.src, operation.dst)
        return {}
    elif operation.op == "mkdir":
        if operation.dst is None:
            raise ValueError("A mkdir operation requires a destination.")
        return {"created": mkdir_one(operation.dst)}
    elif operation.op == "rmdir":
        if operation.src is None:
            raise ValueError("An rmdir operation requires a source folder.")
        rmdir_empty(operation.src)
        return {}
    else:
        raise ValueError(f"Unsupported filesystem operation: {operation.op}")


def _refresh_parent_snapshots(
    snapshots: dict[Path, FileNode], operation: PlanOp
) -> None:
    for parent in {
        path.parent for path in (operation.src, operation.dst) if path is not None
    }:
        previous = snapshots.get(parent)
        if previous is None or not previous.is_dir or not parent.is_dir():
            continue
        stat = parent.stat()
        snapshots[parent] = FileNode(
            parent, True, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev
        )


class Executor:
    def __init__(self, journal: Journal | None = None) -> None:
        self.journal = journal or Journal()

    def apply(
        self,
        plan: Plan,
        *,
        snapshots: Mapping[Path, FileNode] | None = None,
        label: str = "Renamerr batch",
        dry_run: bool = False,
        cancel_requested: Callable[[], bool] | None = None,
        progress: Callable[[int, int, PlanOp], None] | None = None,
        after_action_hook: Callable[[PlanOp], None] | None = None,
    ) -> ApplyResult:
        """Validate, journal, then apply; the first hard error stops the batch."""
        runtime_snapshots = dict(snapshots or {})
        findings = validate_plan(plan, runtime_snapshots)
        errors = [finding for finding in findings if finding.severity == "error"]
        if errors:
            return ApplyResult(None, "blocked", findings=findings)
        if dry_run:
            return ApplyResult(None, "dry_run", findings=findings)

        batch_id = self.journal.create_batch(plan.ops, label)
        planned_sources = {
            unicodedata.normalize("NFC", str(operation.src)).casefold()
            for operation in plan.ops
            if operation.src is not None
        }
        completed = 0
        total = len(plan.ops)
        for operation in plan.ops:
            if cancel_requested is not None and cancel_requested():
                self.journal.mark_batch(batch_id, "partial")
                return ApplyResult(
                    batch_id, "partial", completed, findings, cancelled=True
                )
            snapshot = runtime_snapshots.get(operation.src) if operation.src else None
            quick_findings = validate_operation(
                operation,
                source_snapshot=snapshot,
                planned_sources=planned_sources,
            )
            hard_errors = [item for item in quick_findings if item.severity == "error"]
            if hard_errors:
                self.journal.mark_operation(batch_id, operation.seq, "failed")
                self.journal.mark_batch(batch_id, "partial")
                return ApplyResult(
                    batch_id, "partial", completed, findings + quick_findings
                )
            findings.extend(quick_findings)
            try:
                operation_result = _apply_operation(operation)
                if after_action_hook is not None:
                    after_action_hook(operation)
                self.journal.mark_operation(
                    batch_id, operation.seq, "done", operation_result
                )
                _refresh_parent_snapshots(runtime_snapshots, operation)
                completed += 1
                if progress is not None:
                    progress(completed, total, operation)
            except Exception as exc:
                self.journal.mark_operation(batch_id, operation.seq, "failed")
                self.journal.mark_batch(batch_id, "partial")
                findings.append(
                    Finding(
                        "E_EXEC",
                        "error",
                        operation.src or operation.dst,
                        f"Operation {operation.seq} failed: {exc}",
                    )
                )
                return ApplyResult(batch_id, "partial", completed, findings)

        self.journal.mark_batch(batch_id, "applied")
        return ApplyResult(batch_id, "applied", completed, findings)

    def recover(self) -> list[dict[str, object]]:
        """Reconcile pending operations left in applying batches after a crash."""
        recovered: list[dict[str, object]] = []
        for batch in self.journal.batches_in_state("applying"):
            batch_id = str(batch["id"])
            batch_operations = self.journal.list_operations(batch_id)
            failed = any(operation["state"] == "failed" for operation in batch_operations)
            pending = 0
            for operation in batch_operations:
                if operation["state"] != "pending":
                    continue
                op = str(operation["op"])
                src = Path(str(operation["src"])) if operation["src"] else None
                dst = Path(str(operation["dst"])) if operation["dst"] else None
                src_exists = src is not None and os.path.lexists(src)
                dst_exists = dst is not None and os.path.lexists(dst)
                if op in {"rename", "move"}:
                    if src_exists and not dst_exists:
                        pending += 1
                    elif dst_exists and not src_exists:
                        self.journal.mark_operation(batch_id, int(operation["seq"]), "done")
                    else:
                        self.journal.mark_operation(batch_id, int(operation["seq"]), "failed")
                        failed = True
                elif op == "mkdir":
                    if dst is not None and os.path.lexists(dst):
                        # The process may have created it, or it may have pre-existed.
                        # Without a committed result record, fail closed rather than guess.
                        self.journal.mark_operation(batch_id, int(operation["seq"]), "failed")
                        failed = True
                    else:
                        pending += 1
                elif op == "rmdir":
                    if src is not None and not os.path.lexists(src):
                        self.journal.mark_operation(batch_id, int(operation["seq"]), "done")
                    else:
                        pending += 1
                else:
                    self.journal.mark_operation(batch_id, int(operation["seq"]), "failed")
                    failed = True

            if failed:
                self.journal.mark_batch(batch_id, "partial")
                state = "partial"
            elif pending == 0:
                self.journal.mark_batch(batch_id, "applied")
                state = "applied"
            else:
                state = "applying"
            recovered.append({"batch_id": batch_id, "state": state, "pending": pending})
        return recovered
