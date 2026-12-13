"""Hierarchical, editable review model for the Renamerr GUI."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

_INVALID_INDEX = QModelIndex()
_STATUS_ICONS: dict[str, QIcon] = {}


def _status_icon(status: str) -> QIcon:
    if status not in _STATUS_ICONS:
        colours = {
            "Green": "#238636",
            "Yellow": "#bf8700",
            "Red": "#cf222e",
            "Grey": "#6e7781",
        }
        pixmap = QPixmap(12, 12)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colours.get(status, colours["Grey"])))
        painter.drawEllipse(1, 1, 10, 10)
        painter.end()
        _STATUS_ICONS[status] = QIcon(pixmap)
    return _STATUS_ICONS[status]


@dataclass(slots=True)
class ReviewNode:
    """One group row or one file row in the review tree."""

    current_name: str
    new_name: str = ""
    status: str = "Yellow"
    match: str = ""
    path: Path | None = None
    checked: bool = False
    tooltip: str = ""
    parent_node: ReviewNode | None = field(default=None, repr=False)
    children: list[ReviewNode] = field(default_factory=list)

    def add_child(self, child: ReviewNode) -> None:
        child.parent_node = self
        self.children.append(child)


class ReviewModel(QAbstractItemModel):
    """Tree model with group/file checkboxes and editable proposed names."""

    HEADERS = ("Current Name", "New Name", "Status", "Match")

    def __init__(
        self, roots: list[ReviewNode] | None = None, parent=None
    ) -> None:
        super().__init__(parent)
        self.roots = roots or []
        for root in self.roots:
            root.parent_node = None
            self._set_parent_links(root)

    def _set_parent_links(self, node: ReviewNode) -> None:
        for child in node.children:
            child.parent_node = node
            self._set_parent_links(child)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        del parent
        return len(self.HEADERS)

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        if parent is None:
            parent = _INVALID_INDEX
        if parent.isValid() and parent.column() != 0:
            return 0
        if not parent.isValid():
            return len(self.roots)
        node = parent.internalPointer()
        return len(node.children)

    def index(
        self,
        row: int,
        column: int,
        parent: QModelIndex | None = None,
    ) -> QModelIndex:
        if parent is None:
            parent = _INVALID_INDEX
        if row < 0 or column < 0 or column >= len(self.HEADERS):
            return QModelIndex()
        if parent.isValid() and parent.column() != 0:
            return QModelIndex()
        children = self.roots if not parent.isValid() else parent.internalPointer().children
        if row >= len(children):
            return QModelIndex()
        return self.createIndex(row, column, children[row])

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()
        node: ReviewNode = index.internalPointer()
        parent_node = node.parent_node
        if parent_node is None:
            return QModelIndex()
        grandparent = parent_node.parent_node
        siblings = self.roots if grandparent is None else grandparent.children
        row = siblings.index(parent_node)
        return self.createIndex(row, 0, parent_node)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> str | None:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
            and 0 <= section < len(self.HEADERS)
        ):
            return self.HEADERS[section]
        return None

    def _check_state(self, node: ReviewNode) -> Qt.CheckState:
        if not node.children:
            return Qt.CheckState.Checked if node.checked else Qt.CheckState.Unchecked
        states = [self._check_state(child) for child in node.children]
        if all(state == Qt.CheckState.Checked for state in states):
            return Qt.CheckState.Checked
        if all(state == Qt.CheckState.Unchecked for state in states):
            return Qt.CheckState.Unchecked
        return Qt.CheckState.PartiallyChecked

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        node: ReviewNode = index.internalPointer()
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                node.current_name,
                node.new_name,
                node.status,
                node.match,
            )[column]
        if role == Qt.ItemDataRole.EditRole and column == 1 and node.path is not None:
            return node.new_name
        if role == Qt.ItemDataRole.CheckStateRole and column == 0:
            return self._check_state(node)
        if role == Qt.ItemDataRole.DecorationRole and column == 2:
            return _status_icon(node.status)
        if role == Qt.ItemDataRole.ToolTipRole:
            return node.tooltip or (str(node.path) if node.path is not None else node.current_name)
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        node: ReviewNode = index.internalPointer()
        result = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == 0:
            result |= Qt.ItemFlag.ItemIsUserCheckable
        if index.column() == 1 and node.path is not None:
            result |= Qt.ItemFlag.ItemIsEditable
        return result

    def _set_checked(self, node: ReviewNode, checked: bool) -> list[ReviewNode]:
        changed = [node] if node.checked != checked else []
        node.checked = checked
        for child in node.children:
            changed.extend(self._set_checked(child, checked))
        return changed

    def _index_for_node(self, node: ReviewNode, column: int = 0) -> QModelIndex:
        parent = node.parent_node
        siblings = self.roots if parent is None else parent.children
        return self.createIndex(siblings.index(node), column, node)

    def setData(
        self,
        index: QModelIndex,
        value,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid():
            return False
        node: ReviewNode = index.internalPointer()
        if role == Qt.ItemDataRole.EditRole and index.column() == 1:
            if node.path is None:
                return False
            node.new_name = str(value)
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole, role])
            return True
        if role == Qt.ItemDataRole.CheckStateRole and index.column() == 0:
            checked = value == Qt.CheckState.Checked or value == Qt.CheckState.Checked.value
            changed = self._set_checked(node, checked)
            current = node
            while current.parent_node is not None:
                current = current.parent_node
                changed.append(current)
            seen: set[int] = set()
            for changed_node in changed:
                marker = id(changed_node)
                if marker in seen:
                    continue
                seen.add(marker)
                changed_index = self._index_for_node(changed_node)
                self.dataChanged.emit(
                    changed_index, changed_index, [Qt.ItemDataRole.CheckStateRole]
                )
            return True
        return False

    def set_roots(self, roots: list[ReviewNode]) -> None:
        self.beginResetModel()
        self.roots = roots
        for root in self.roots:
            root.parent_node = None
            self._set_parent_links(root)
        self.endResetModel()

    def iter_nodes(self) -> Iterator[ReviewNode]:
        def visit(node: ReviewNode) -> Iterator[ReviewNode]:
            yield node
            for child in node.children:
                yield from visit(child)

        for root in self.roots:
            yield from visit(root)

    def checked_paths(self) -> list[Path]:
        return [
            node.path
            for node in self.iter_nodes()
            if node.path is not None and not node.children and node.checked
        ]

    def find_path(self, path: Path) -> ReviewNode | None:
        return next((node for node in self.iter_nodes() if node.path == path), None)

    def set_new_name(self, path: Path, new_name: str) -> bool:
        node = self.find_path(path)
        if node is None:
            return False
        node.new_name = new_name
        index = self._index_for_node(node, 1)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])
        return True
