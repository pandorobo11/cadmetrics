"""The options of the 3D view's Display menu."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from cadmetrics.gui.gui_formatters import wrap_tooltip
from cadmetrics.gui.gui_types import ViewerOptions

ARROW_TOOLTIP = "Show the projection direction of the selected result."
CENTROID_TOOLTIP = "Show the centroid marker for the selected result."
PROJECTION_ONLY_TOOLTIP = "Projected area only: Sections show cutting planes instead."


class DisplayOptions(QtWidgets.QWidget):
    """Checkboxes that decide what the 3D view shows."""

    changed = QtCore.Signal(object)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("displayOptions")
        self._checkboxes: list[QtWidgets.QCheckBox] = []
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 16, 8)
        layout.setSpacing(2)
        layout.addWidget(self._heading("Model"))
        self.transparent_shape = self._check("Transparent", False)
        self.mesh_edges = self._check("Mesh edges", False)
        self.feature_edges = self._check("Feature edges", True)
        self.show_base_face = self._check("Base face", False)
        self.show_newly_exposed_surface = self._check("Newly exposed surface", True)
        self.show_base_face.setToolTip("Available when an Xmax base face is found.")
        self.show_newly_exposed_surface.setToolTip(
            wrap_tooltip(
                "Unavailable: no newly exposed surfaces. Available when component subtraction "
                "creates newly exposed surfaces."
            )
        )
        for checkbox in (self.show_base_face, self.show_newly_exposed_surface):
            checkbox.setEnabled(False)
        layout.addSpacing(6)
        layout.addWidget(self._heading("Annotations"))
        self.show_projection_arrow = self._check("Projection arrow", True, ARROW_TOOLTIP)
        self.show_centroid = self._check("Centroid", True, CENTROID_TOOLTIP)
        self.show_grid = self._check(
            "Grid", True, "Show coordinate grid lines, axis titles, and tick labels."
        )
        self.show_overlay = self._check(
            "Overlay", False, "Show the values in the 3D view, also in its saved image."
        )
        self.detailed_overlay = self._check(
            "Detailed overlay",
            False,
            "Show geometry bounds, calculation metadata, and diagnostic values in the overlay.",
        )
        self.detailed_overlay.setEnabled(False)
        self.show_overlay.toggled.connect(self.detailed_overlay.setEnabled)

    def focus_first(self) -> None:
        """Let the keyboard act on the options as soon as the menu opens."""
        self._checkboxes[0].setFocus(QtCore.Qt.FocusReason.PopupFocusReason)

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        """Move with Tab and the arrow keys, also where macOS skips checkboxes with Tab."""
        enabled = [checkbox for checkbox in self._checkboxes if checkbox.isEnabled()]
        focused = self.focusWidget()
        index = next((i for i, checkbox in enumerate(enabled) if checkbox is focused), -1)
        if index < 0:
            index = -1 if forward else 0
        step = 1 if forward else -1
        enabled[(index + step) % len(enabled)].setFocus(
            QtCore.Qt.FocusReason.TabFocusReason
            if forward
            else QtCore.Qt.FocusReason.BacktabFocusReason
        )
        return True

    def options(self) -> ViewerOptions:
        return ViewerOptions(
            transparent_shape=self.transparent_shape.isChecked(),
            mesh_edges=self.mesh_edges.isChecked(),
            feature_edges=self.feature_edges.isChecked(),
            show_projection_arrow=self.show_projection_arrow.isChecked(),
            show_centroid=self.show_centroid.isChecked(),
            show_base_face=self.show_base_face.isChecked(),
            show_newly_exposed_surface=self.show_newly_exposed_surface.isChecked(),
            show_overlay=self.show_overlay.isChecked(),
            detailed_overlay=self.detailed_overlay.isChecked(),
            show_grid=self.show_grid.isChecked(),
        )

    def set_section_mode(self, sections: bool) -> None:
        """Sections draw a cutting plane; there is no projection arrow or centroid."""
        for checkbox, tooltip in (
            (self.show_projection_arrow, ARROW_TOOLTIP),
            (self.show_centroid, CENTROID_TOOLTIP),
        ):
            checkbox.setEnabled(not sections)
            checkbox.setToolTip(PROJECTION_ONLY_TOOLTIP if sections else tooltip)

    @QtCore.Slot(bool)
    def set_base_face_available(self, available: bool) -> None:
        self.show_base_face.setEnabled(available)
        self.show_base_face.setToolTip(
            "Highlight the Xmax base face." if available else "No Xmax base face found."
        )
        if not available:
            self.show_base_face.setChecked(False)

    @QtCore.Slot(bool)
    def set_newly_exposed_surface_available(self, available: bool) -> None:
        checkbox = self.show_newly_exposed_surface
        was_available = checkbox.isEnabled()
        checkbox.setEnabled(available)
        checkbox.setToolTip(
            "Highlight surfaces newly exposed by subtraction."
            if available
            else "No newly exposed subtraction surfaces found."
        )
        if not available:
            checkbox.setChecked(False)
        elif not was_available:
            # A subtraction that newly exposes surfaces highlights them at once.
            checkbox.setChecked(True)

    def _check(self, text: str, checked: bool, tooltip: str = "") -> QtWidgets.QCheckBox:
        checkbox = QtWidgets.QCheckBox(text)
        checkbox.setChecked(checked)
        checkbox.setToolTip(tooltip)
        checkbox.toggled.connect(lambda _checked: self.changed.emit(self.options()))
        layout = self.layout()
        assert layout is not None
        layout.addWidget(checkbox)
        self._checkboxes.append(checkbox)
        return checkbox

    @staticmethod
    def _heading(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("subheadingLabel")
        return label
