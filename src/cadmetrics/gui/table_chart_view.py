"""A table and a chart of the same results: one at a time, or both when there is room."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.gui.panel_widgets import SegmentedControl
from cadmetrics.gui.table_copy import RowTableView

# Below this width, a table and a chart next to each other are both hard to read.
SIDE_BY_SIDE_WIDTH = 1000
# Dragging the divider never hides one of them.
MINIMUM_WIDTH = 200


class TableChartView(QtWidgets.QSplitter):
    # The table or the chart was shown or hidden.
    changed = QtCore.Signal()

    def __init__(
        self,
        table: RowTableView,
        chart: QtWidgets.QWidget,
        *,
        table_tooltip: str,
        chart_tooltip: str,
        chart_first: bool = False,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(QtCore.Qt.Orientation.Horizontal, parent)
        self._table = table
        self._chart = chart
        self._side_by_side = False
        self.setChildrenCollapsible(False)
        for widget, stretch in ((chart, 3), (table, 2)):
            widget.setMinimumWidth(MINIMUM_WIDTH)
            self.addWidget(widget)
            self.setStretchFactor(self.count() - 1, stretch)
        # Start from the shares of the stretch factors instead of the size hints.
        self.setSizes([600, 400])
        # Shown in the panel's toolbar while only one of the two fits.
        self.switch = SegmentedControl(compact=True)
        self.switch.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed
        )
        self.table_button = self.switch.addItem("Table", tooltip=table_tooltip)
        self.chart_button = self.switch.addItem("Chart", tooltip=chart_tooltip)
        self.chart_button.setChecked(chart_first)
        self.switch.currentIndexChanged.connect(self._sync)
        self._sync()

    @property
    def side_by_side(self) -> bool:
        return self._side_by_side

    @property
    def chart_shown(self) -> bool:
        return self._side_by_side or self.chart_button.isChecked()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        # The old size in the event is not reliable: the view may have been hidden meanwhile.
        side_by_side = self.width() >= SIDE_BY_SIDE_WIDTH
        if side_by_side != self._side_by_side:
            self._side_by_side = side_by_side
            self._sync()

    def _sync(self) -> None:
        table_was_hidden = self._table.isHidden()
        self._chart.setVisible(self.chart_shown)
        self._table.setVisible(self._side_by_side or not self.chart_button.isChecked())
        self.refresh()  # Give both their new sizes now instead of with the next event.
        if table_was_hidden and not self._table.isHidden():
            self._table.show_current_row()  # It may have been chosen in the chart.
        self.changed.emit()
