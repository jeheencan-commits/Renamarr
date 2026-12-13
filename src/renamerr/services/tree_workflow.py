"""GUI-facing orchestration for safe library tree building."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from renamerr.exec.executor import ApplyResult, Executor
from renamerr.exec.journal import Journal
from renamerr.exec.undo import UndoService
from renamerr.messages import MESSAGES
from renamerr.models import FileNode, Finding, PlanOp
from renamerr.scanner import scan_tree
from renamerr.tree_builder import TreeBuildResult, TreeUnit, build_tree_plan


class TreeWorkflowService:
    """Scan, plan, apply, undo and recover library tree operations."""

    def __init__(
        self,
        executor: Executor | None = None,
        undo_service: UndoService | None = None,
    ) -> None:
        if executor is None:
            journal = Journal()
            self.executor = Executor(journal)
            self.undo_service = undo_service or UndoService(journal)
        else:
            self.executor = executor
            self.undo_service = undo_service or UndoService(executor.journal)
        self.journal = self.executor.journal

    def scan(self, roots: Sequence[Path]) -> list[FileNode]:
        """Read selected source folders and the library root into one snapshot."""
        found: dict[Path, FileNode] = {}
        for root in roots:
            for node in scan_tree(Path(root)):
                found[node.path] = node
        return sorted(found.values(), key=lambda node: str(node.path).casefold())

    def plan(
        self,
        library_root: Path,
        snapshots: Sequence[FileNode],
        units: Sequence[TreeUnit],
        *,
        extra_file_choices: dict[Path, str] | None = None,
        remove_empty_sources: bool = False,
    ) -> TreeBuildResult:
        """Build a read-only tree plan from the current filesystem snapshot."""
        return build_tree_plan(
            library_root,
            snapshots,
            units,
            extra_file_choices=extra_file_choices,
            remove_empty_sources=remove_empty_sources,
        )

    def apply(
        self,
        result: TreeBuildResult,
        snapshots: Sequence[FileNode],
        *,
        confirm_remove_empty: bool = False,
        label: str = "Renamerr library organization",
        progress: Callable[[int, int, PlanOp], None] | None = None,
    ) -> ApplyResult:
        """Apply only after unknown files and empty-folder removals are confirmed."""
        if result.requires_review:
            findings = [
                Finding(
                    "W_TREE_EXTRA_REVIEW", "warning", path,
                    MESSAGES["tree_unknown_extra"],
                )
                for path in result.unknown_files
            ]
            return ApplyResult(None, "blocked", findings=findings)
        if result.requires_empty_folder_confirmation and not confirm_remove_empty:
            return ApplyResult(None, "blocked", findings=[Finding(
                "W_TREE_RMDIR_CONFIRM", "warning", None,
                MESSAGES["tree_rmdir_confirmation"],
            )])
        if not result.plan.ops and not result.plan.conflicts:
            return ApplyResult(None, "no_changes")
        return self.executor.apply(
            result.plan,
            snapshots={node.path: node for node in snapshots},
            label=label,
            progress=progress,
        )

    def undo(self, batch_id: str) -> None:
        self.undo_service.undo(batch_id)

    def history(self) -> list[dict[str, object]]:
        return self.journal.list_batches()

    def recover(self) -> list[dict[str, object]]:
        return self.executor.recover()
