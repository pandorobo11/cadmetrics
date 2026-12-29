"""Row selection and clipboard copying shared by the result tables."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.result_schema import CsvValue


def full_precision(value: CsvValue) -> str:
    """Return a copied cell: 12 significant digits, on one line, with no tabs."""
    text = f"{value:.12g}" if isinstance(value, float) else "" if value is None else str(value)
    return text.replace("\t", " ").replace("\n", " ")


def tsv(header: Sequence[str], rows: Iterable[Sequence[CsvValue]]) -> str:
    """Serialize a header and rows as tab-separated text for pasting into a spreadsheet."""
    lines = ["\t".join(header)]
    lines.extend("\t".join(full_precision(value) for value in row) for row in rows)
    return "\n".join(lines) + "\n"


class RowTableView(QtWidgets.QTableView):
    """A table that selects one whole row at a time."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSelectionBehavior(self.SelectionBehavior.SelectRows)
        self.setSelectionMode(self.SelectionMode.SingleSelection)
        # Shaded rows guide the eye along a row without grid lines.
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(28)

    def selectionCommand(
        self,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
        event: QtCore.QEvent | None = None,
    ) -> QtCore.QItemSelectionModel.SelectionFlag:
        """Keep the current row selected when it is clicked with Command or Ctrl.

        Qt would deselect it, while the chart and the 3D view still show that row.
        """
        flags = QtCore.QItemSelectionModel.SelectionFlag
        command = super().selectionCommand(index, event)
        return flags.ClearAndSelect | flags.Rows if command & flags.Deselect else command

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        """Keep the current row in view when the table gets shorter."""
        super().resizeEvent(event)
        row = self.visualRect(self.currentIndex())
        if row.isValid() and row.top() >= 0 and row.bottom() < event.oldSize().height():
            self.show_current_row()

    def show_current_row(self) -> None:
        """Scroll up or down to the current row, unless it is in view already."""
        current = self.currentIndex()
        row = self.visualRect(current)
        if row.isValid() and (row.top() < 0 or row.bottom() >= self.viewport().height()):
            sideways = self.horizontalScrollBar().value()
            self.scrollTo(current)
            self.horizontalScrollBar().setValue(sideways)


class TableCopyActions:
    """Copy the clicked value, the selected row, or every row, from shortcuts or a menu.

    ``copy_value`` receives the model index under the pointer, or the current index when
    the value is copied from the keyboard.
    """

    def __init__(
        self,
        table: QtWidgets.QTableView,
        *,
        copy_value: Callable[[QtCore.QModelIndex | QtCore.QPersistentModelIndex], None],
        copy_row: Callable[[], None],
        copy_all: Callable[[], None],
    ) -> None:
        self._table = table
        self._copy_value = copy_value
        self._clicked = QtCore.QPersistentModelIndex()
        self.copy_value = self._action("Copy Value", self._copy_clicked_value)
        self.copy_row = self._action("Copy Row", copy_row, QtGui.QKeySequence.StandardKey.Copy)
        self.copy_all = self._action("Copy All Rows", copy_all, QtGui.QKeySequence("Ctrl+Shift+C"))
        table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self._show_menu)

    def _action(
        self,
        text: str,
        slot: Callable[[], None],
        shortcut: QtGui.QKeySequence | QtGui.QKeySequence.StandardKey | None = None,
    ) -> QtGui.QAction:
        action = QtGui.QAction(text, self._table)
        if shortcut is not None:
            action.setShortcut(shortcut)
            action.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            # Show the shortcut in the menu as well as handling the key on the table.
            action.setShortcutVisibleInContextMenu(True)
            self._table.addAction(action)
        action.triggered.connect(lambda _checked=False: slot())
        return action

    def menu(self, index: QtCore.QModelIndex) -> QtWidgets.QMenu:
        """Build the context menu for a click on ``index``."""
        self._clicked = QtCore.QPersistentModelIndex(index)
        has_rows = self._table.model().rowCount() > 0
        self.copy_value.setEnabled(index.isValid())
        self.copy_row.setEnabled(index.isValid() or self._table.currentIndex().isValid())
        self.copy_all.setEnabled(has_rows)
        menu = QtWidgets.QMenu(self._table)
        menu.addAction(self.copy_value)
        menu.addAction(self.copy_row)
        menu.addSeparator()
        menu.addAction(self.copy_all)
        # Menu availability must not leave the table shortcuts disabled afterwards.
        menu.aboutToHide.connect(self._enable_shortcuts)
        return menu

    def _enable_shortcuts(self) -> None:
        self.copy_row.setEnabled(True)
        self.copy_all.setEnabled(True)

    def _show_menu(self, position: QtCore.QPoint) -> None:
        menu = self.menu(self._table.indexAt(position))
        menu.exec(self._table.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _copy_clicked_value(self) -> None:
        self._copy_value(self._clicked if self._clicked.isValid() else self._table.currentIndex())
