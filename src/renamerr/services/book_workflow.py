"""GUI-facing book workflow using the shared safe executor and journal."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from renamerr.author_registry import AuthorRegistry
from renamerr.book_corrections import BookGroupingCorrectionStore
from renamerr.book_grouping import BookUnit, group_book_directory
from renamerr.exec.executor import ApplyResult, Executor
from renamerr.exec.journal import Journal
from renamerr.exec.undo import UndoService
from renamerr.models import FileNode, Plan, PlanOp
from renamerr.naming.style import NamingStyle
from renamerr.scanner import scan_tree
from renamerr.services.books import BookRenameGroup, build_book_rename_plan


class BookWorkflowService:
    """Build, apply, undo, and recover book operations through the shared executor."""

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
        self.grouping_corrections = BookGroupingCorrectionStore(self.journal.database)
        self.author_registry = AuthorRegistry(self.journal.database)

    def scan(self, root: Path) -> list[FileNode]:
        """Return a read-only snapshot of a selected book folder."""
        return scan_tree(Path(root))

    def group_directory(
        self, paths: Sequence[Path], *, library_root: Path
    ) -> list[BookUnit]:
        """Group one source directory using any saved manual split/merge decision."""
        return group_book_directory(
            paths, root=library_root, correction_store=self.grouping_corrections
        )

    def save_grouping_correction(
        self, library_root: Path, source_directory: Path, decision: str
    ) -> None:
        """Persist a user's explicit Split or Merge choice for future scans."""
        self.grouping_corrections.save(library_root, source_directory, decision)

    def reset_grouping_correction(
        self, library_root: Path, source_directory: Path
    ) -> bool:
        """Remove a saved Split/Merge choice and return to automatic grouping."""
        return self.grouping_corrections.delete(library_root, source_directory)

    def plan(
        self,
        nodes: Sequence[FileNode],
        groups: Sequence[BookRenameGroup],
        *,
        templates: Mapping[str, str] | None = None,
        style: NamingStyle | None = None,
    ) -> Plan:
        """Build a read-only book plan using the user's current templates and style."""
        return build_book_rename_plan(nodes, groups, templates=templates, style=style)

    def apply(
        self,
        plan: Plan,
        snapshots: Sequence[FileNode],
        *,
        label: str = "Renamerr book batch",
        progress: Callable[[int, int, PlanOp], None] | None = None,
    ) -> ApplyResult:
        """Apply only an approved plan, validated against the scan-time snapshot."""
        if not plan.ops and not plan.conflicts:
            return ApplyResult(None, "no_changes")
        return self.executor.apply(
            plan,
            snapshots={node.path: node for node in snapshots},
            label=label,
            progress=progress,
        )

    def undo(self, batch_id: str) -> None:
        """Undo a book batch using the same journal as video operations."""
        self.undo_service.undo(batch_id)

    def history(self) -> list[dict[str, object]]:
        return self.journal.list_batches()

    def recover(self) -> list[dict[str, object]]:
        return self.executor.recover()
