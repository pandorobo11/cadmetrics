"""The key values above the 3D view: the selected result, then the model's own values."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from cadmetrics.gui.flow_layout import FlowLayout
from cadmetrics.gui.gui_formatters import format_metric, wrap_tooltip
from cadmetrics.gui.panel_widgets import refresh_style
from cadmetrics.types import ModelData

NO_VALUE = "—"
PENDING_TOOLTIP = wrap_tooltip(
    "Calculated before your latest changes. Update 3D View or Run applies them."
)


class _Metric(QtWidgets.QWidget):
    """A caption over a value."""

    def __init__(self, caption: str, value_name: str) -> None:
        super().__init__()
        self.setObjectName("metric")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        self.caption = QtWidgets.QLabel(caption)
        self.caption.setObjectName("metricCaption")
        self.value = QtWidgets.QLabel(NO_VALUE)
        self.value.setObjectName(value_name)
        self.value.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.caption)
        layout.addWidget(self.value)


class MetricsBar(QtWidgets.QWidget):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("metricsBar")
        # Without it, a subclass of QWidget ignores the stylesheet's background.
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        # Wraps in a narrow window, so the values never keep the window from shrinking.
        row = FlowLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(24)
        self.result = _Metric("Projected area", "metricResult")
        self.volume = _Metric("Volume", "metricValue")
        self.surface_area = _Metric("Surface area", "metricValue")
        self.base_area = _Metric("Base area", "metricValue")
        row.addWidget(self.result)
        row.addStretch()
        self._model_metrics = (self.volume, self.surface_area, self.base_area)
        for metric in self._model_metrics:
            row.addWidget(metric)

    def set_model(self, model: ModelData) -> None:
        unit = model.output_unit
        self.volume.value.setText(_with_unit(model.volume, f"{unit}³"))
        self.surface_area.value.setText(_with_unit(model.surface_area, f"{unit}²"))
        self.base_area.value.setText(_with_unit(model.base_area, f"{unit}²"))

    @QtCore.Slot(bool)
    def set_model_pending(self, pending: bool) -> None:
        """Dim the model's values while changed settings are not in the loaded model."""
        for metric in self._model_metrics:
            metric.setToolTip(PENDING_TOOLTIP if pending else "")
            refresh_style(metric.value, "stale", pending)

    def set_result(
        self,
        name: str,
        *,
        details: str = "",
        area: float | None = None,
        unit: str = "",
        stale: bool = False,
    ) -> None:
        """Show the selected area; without one, only its name."""
        shown = area is not None
        stale = stale and shown
        parts = [name, details if shown else "", "out of date" if stale else ""]
        self.result.caption.setText("  ·  ".join(part for part in parts if part))
        self.result.value.setText(_with_unit(area, f"{unit}²") if shown else NO_VALUE)
        refresh_style(self.result.value, "stale", stale)


def _with_unit(value: float | None, unit: str) -> str:
    return format_metric(value) if value is None else f"{format_metric(value)} {unit}"
