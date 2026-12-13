"""GUI-facing orchestration for the video scan, plan, apply and undo workflow.

The service is intentionally thin: scanning and planning are read-only, while
all filesystem changes go through the journaled Executor.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from renamerr.exec.executor import ApplyResult, Executor
from renamerr.exec.journal import Journal
from renamerr.exec.undo import UndoService
from renamerr.models import FileNode, Plan, PlanOp
from renamerr.naming.style import NamingStyle
from renamerr.scanner import scan_tree

from .video import VideoIdentity, build_video_rename_plan


class VideoWorkflowService:
    """Orchestrate safe video operations for GUI pages and background workers."""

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

    def scan(self, root: Path) -> list[FileNode]:
        """Return a read-only snapshot of the selected tree."""
        return scan_tree(Path(root))

    def plan(
        self,
        nodes: Sequence[FileNode],
        identities: Mapping[Path, VideoIdentity],
        *,
        season_year_enabled: bool = True,
        templates: Mapping[str, str] | None = None,
        style: NamingStyle | None = None,
    ) -> Plan:
        """Build a preview plan without touching the scanned files."""
        return build_video_rename_plan(
            nodes,
            identities,
            season_year_enabled=season_year_enabled,
            templates=templates,
            style=style,
        )

    def apply(
        self,
        plan: Plan,
        snapshots: Sequence[FileNode],
        *,
        label: str = "Renamerr video batch",
        progress: Callable[[int, int, PlanOp], None] | None = None,
    ) -> ApplyResult:
        """Apply an approved plan using the existing validator and journal."""
        if not plan.ops and not plan.conflicts:
            return ApplyResult(None, "no_changes")
        return self.executor.apply(
            plan,
            snapshots={node.path: node for node in snapshots},
            label=label,
            progress=progress,
        )

    def undo(self, batch_id: str) -> None:
        """Undo a previously applied batch after the journal's pre-flight checks."""
        self.undo_service.undo(batch_id)

    def history(self) -> list[dict[str, object]]:
        """Return journaled batches for the GUI's Undo history."""
        return self.journal.list_batches()

    def recover(self) -> list[dict[str, object]]:
        """Recover interrupted batches before the GUI offers further changes."""
        return self.executor.recover()
