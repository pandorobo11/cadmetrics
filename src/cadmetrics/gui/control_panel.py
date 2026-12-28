from __future__ import annotations

import math
import re
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.coordinates import AXIS_CHOICES, parse_axis_map
from cadmetrics.gui.gui_formatters import (
    component_display_groups,
    format_file_selection,
    format_model_file_label,
    model_info_text,
    wrap_tooltip,
)
from cadmetrics.gui.gui_types import OperationState, ViewerOptions
from cadmetrics.gui.jobs import AnalysisMode, CalculationRequest, GuiModelPath
from cadmetrics.gui.styles import disclosure_arrow_image_urls
from cadmetrics.io import DEFAULT_BASE_TOLERANCE
from cadmetrics.sections import (
    DEFAULT_SECTION_COUNT,
    DEFAULT_THETA_COUNT,
    MAX_MACH,
    MAX_SECTION_COUNT,
    MAX_THETA_COUNT,
    MIN_SECTION_COUNT,
    theta_angles,
)
from cadmetrics.load_options import (
    AUTO_MESH_DEFLECTION,
    AUTO_PRECISE_MESH_DEFLECTION,
    DEFAULT_ANGULAR_DEFLECTION,
    resolve_angular_deflection,
)
from cadmetrics.sweep import MAX_SWEEP_COMBINATIONS, SweepRange
from cadmetrics.types import ModelData

UNIT_OPTIONS = ["auto", "m", "mm", "cm", "in", "ft"]
OUTPUT_UNIT_OPTIONS = ["m", "mm", "cm", "in", "ft"]
COMPONENT_LIST_MAX_HEIGHT = 200
# Long component lists get a filter field; short ones fit without it.
COMPONENT_FILTER_MIN_COUNT = 9
# "&&" shows one ampersand; a single "&" would mark a keyboard mnemonic.
APPLY_BUTTON_TEXT = "Apply && Reload"
_APPLY_BUTTON_TOOLTIP = (
    "Reload the model now with every pending Setup, Components, and Advanced change. "
    "{} also applies them."
)
APPLY_BUTTON_TOOLTIP = wrap_tooltip(_APPLY_BUTTON_TOOLTIP.format("Run Sweep"))
SECTIONS_APPLY_BUTTON_TOOLTIP = wrap_tooltip(_APPLY_BUTTON_TOOLTIP.format("Run Sections"))
EMPTY_FILE_MESSAGE = "Select one or more model files."
AXIS_MAP_MESSAGE = "Axis map must use each model axis (X, Y, Z) exactly once."
STL_ONLY_TOOLTIP = "STEP only: an STL model is already a mesh, so this setting does not apply."
SUPERSONIC_ONLY_TOOLTIP = wrap_tooltip(
    "Applies above Mach 1 (supersonic area rule), where the planes are cut at each roll "
    "angle. Set Mach above 1 to use it."
)
SECTIONS_ARROW_TOOLTIP = "Projected area only: Sections show cutting planes instead."
COMPONENT_PENDING_TEXT = "Not applied yet — the 3D view shows an approximate preview."
COMPONENT_PENDING_SUBTRACT_TEXT = (
    "Not applied yet — the 3D view marks the parts to cut, not the cut shape."
)
# One label column for every form in the panel so all fields share a left edge.
LABEL_WIDTH = 112
FIELD_GAP = 10  # Between a label and its field.
GRID_GAP = 6  # Between fields in a row.
ROW_GAP = 6
CARD_INSET = 12
CONTROL_HEIGHT = 34  # Matches the stylesheet's input and button height.


class FlexibleDoubleSpinBox(QtWidgets.QDoubleSpinBox):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        # Values are typed; Up/Down keys and the wheel still step a focused field.
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        # Wheel input must not grab focus, or scrolling the panel would edit values.
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        text = f"{value:.{self.decimals()}f}".rstrip("0").rstrip(".")
        return text if "." in text else f"{text}.0"

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()  # Let the scroll area scroll instead of changing the value.
            return
        super().wheelEvent(event)


_SCIENTIFIC_PARTIAL_RE = re.compile(r"^[+-]?(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d*)?|\.)?$")
_EXPONENT_ZERO_RE = re.compile(r"e([+-])0+(\d)")


class ScientificDoubleSpinBox(FlexibleDoubleSpinBox):
    """Decimal field that formats small magnitudes like ``1e-6`` and accepts ``e`` notation."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        # Commit only on Return or focus loss so typing "1e-13" or "1e-" never commits a prefix.
        self.setKeyboardTracking(False)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        text = f"{value:.12g}"
        return _EXPONENT_ZERO_RE.sub(r"e\1\2", text)

    def valueFromText(self, text: str) -> float:  # noqa: N802
        try:
            return float(text.strip())
        except ValueError:
            return self.value()

    def validate(  # noqa: N802
        self, text: str, pos: int
    ) -> tuple[QtGui.QValidator.State, str, int]:
        stripped = text.strip()
        if stripped.startswith("-") and self.minimum() >= 0.0:
            return QtGui.QValidator.State.Invalid, text, pos
        if not _SCIENTIFIC_PARTIAL_RE.match(stripped):
            return QtGui.QValidator.State.Invalid, text, pos
        try:
            value = float(stripped)
        except ValueError:
            return QtGui.QValidator.State.Intermediate, text, pos
        if not math.isfinite(value):
            return QtGui.QValidator.State.Invalid, text, pos
        if self.minimum() <= value <= self.maximum():
            return QtGui.QValidator.State.Acceptable, text, pos
        # Allow intermediate out-of-range typing such as "0." on the way to "0.001".
        if value >= 0.0 and self.minimum() >= 0.0:
            return QtGui.QValidator.State.Intermediate, text, pos
        return QtGui.QValidator.State.Invalid, text, pos

    def stepBy(self, steps: int) -> None:  # noqa: N802
        if not steps:
            return
        editor = self.lineEdit()
        if editor is not None:
            state, _, _ = self.validate(editor.text(), 0)
            if state != QtGui.QValidator.State.Acceptable:
                return
            self.interpretText()
        value = self.value()
        direction = 1 if steps > 0 else -1
        for _ in range(abs(steps)):
            if value <= 0.0:
                decade = self.minimum() if self.minimum() > 0.0 else 1.0
            else:
                exponent = math.floor(math.log10(value))
                decade = 10.0**exponent
                if direction < 0 and math.isclose(value, decade, rel_tol=1e-9):
                    decade = 10.0 ** (exponent - 1)
            stepped = value + direction * decade
            # Round to 12 significant digits so decade steps stay free of binary float noise.
            stepped = float(f"{stepped:.12g}")
            value = max(self.minimum(), min(self.maximum(), stepped))
        self.setValue(value)


class PanelSpinBox(QtWidgets.QSpinBox):
    """Whole-number field styled like the decimal fields."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._even_only = False
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

    def set_even_only(self, enabled: bool) -> None:
        self._even_only = enabled
        self.setSingleStep(2 if enabled else 1)

    def stepBy(self, steps: int) -> None:  # noqa: N802
        if self._even_only and steps:
            value = self.value()
            direction = 1 if steps > 0 else -1
            if value % 2:
                target = value + direction + (steps - direction) * 2
            else:
                target = value + steps * 2
            low = self.minimum() + (self.minimum() % 2)
            high = self.maximum() - (self.maximum() % 2)
            if low <= high:
                self.setValue(max(low, min(high, target)))
                return
        super().stepBy(steps)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class PanelComboBox(QtWidgets.QComboBox):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        # A list view lets the stylesheet size and highlight popup items consistently.
        self.setView(QtWidgets.QListView())
        # A view set before the stylesheet applies would keep a menu popup's hidden scroll bar.
        self.view().setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class PathLineEdit(QtWidgets.QLineEdit):
    """Line edit that reports focus changes, so a loaded path can show compactly."""

    focus_changed = QtCore.Signal(bool)

    def focusInEvent(self, event: QtGui.QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.focus_changed.emit(False)


class ControlPanel(QtWidgets.QWidget):
    calculation_requested = QtCore.Signal(object)
    model_reload_requested = QtCore.Signal(object)
    cancel_requested = QtCore.Signal()
    viewer_options_changed = QtCore.Signal(object)
    request_changed = QtCore.Signal(object)
    # (checked component indexes, component mode), or None when there is nothing to pick.
    component_selection_changed = QtCore.Signal(object)
    # Component index under the pointer in the list, or None.
    component_hovered = QtCore.Signal(object)
    # "projection" or "sections"
    analysis_changed = QtCore.Signal(str)
    error = QtCore.Signal(str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._file_paths: tuple[Path, ...] = ()
        self._component_filter_path: tuple[Path, ...] | None = None
        self._component_checkboxes: list[QtWidgets.QCheckBox] = []
        self._component_group_labels: list[tuple[QtWidgets.QLabel, list[QtWidgets.QCheckBox]]] = []
        # Selection and mode of the loaded model; None until a multi-component model loads.
        self._applied_components: frozenset[int] | None = None
        self._applied_component_mode = "filter"
        self._section_toggles: dict[str, QtWidgets.QToolButton] = {}
        self._model_loaded = False
        self._advanced_dirty = False
        # Setup units and Advanced values the loaded model was read with.
        self._applied_setup: tuple[str, str] | None = None
        self._applied_advanced: tuple[object, ...] | None = None
        # Format and files of the loaded model, for STEP-only settings.
        self._loaded_format: str | None = None
        self._loaded_paths: tuple[Path, ...] = ()
        self._last_directory = ""
        self._step_controls_enabled = True
        self._bulk_component_change = False
        self._busy = False
        self.setMinimumWidth(430)
        self.setMaximumWidth(540)
        self.setObjectName("controlPanel")
        self._build()
        self.set_busy(OperationState.IDLE)
        self._set_advanced_dirty(False)
        self._refresh_validation()

    def _build(self) -> None:
        root_layout = QtWidgets.QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_area.setObjectName("controlScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QtWidgets.QWidget()
        content.setObjectName("controlContent")
        self.scroll_area.setWidget(content)
        root_layout.addWidget(self.scroll_area, 1)
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(8)

        analysis_row = QtWidgets.QHBoxLayout()
        analysis_row.setContentsMargins(0, 0, 0, 0)
        analysis_row.setSpacing(GRID_GAP)
        self.projection_mode_button = self._analysis_button(
            "Projected area", "Projected area for a sweep of attitudes."
        )
        self.sections_mode_button = self._analysis_button(
            "Sections", "Cross-sectional area distribution along X, for area-rule studies."
        )
        self.projection_mode_button.setChecked(True)
        self._analysis_group = QtWidgets.QButtonGroup(self)
        self._analysis_group.setExclusive(True)
        for button in (self.projection_mode_button, self.sections_mode_button):
            self._analysis_group.addButton(button)
            analysis_row.addWidget(button, 1)
        self.sections_mode_button.toggled.connect(self._on_analysis_toggled)
        layout.addLayout(analysis_row)

        setup = self._section(layout, "Setup")
        self.file_edit = PathLineEdit()
        self.file_edit.setPlaceholderText("STL or STEP file(s)")
        self.file_edit.focus_changed.connect(self._sync_file_text)
        self.browse_button = QtWidgets.QPushButton("Browse")
        self.browse_button.setObjectName("secondaryButton")
        self.browse_button.clicked.connect(self._browse)
        file_row = QtWidgets.QHBoxLayout()
        file_row.setContentsMargins(0, 0, 0, 0)
        file_row.setSpacing(8)
        file_row.addWidget(self.file_edit)
        file_row.addWidget(self.browse_button)
        self._add_row(setup, "File", file_row)
        self.input_unit = PanelComboBox()
        self.input_unit.addItems(UNIT_OPTIONS)
        self._add_row(setup, "Input unit", self.input_unit)
        self.output_unit = PanelComboBox()
        self.output_unit.addItems(OUTPUT_UNIT_OPTIONS)
        self._add_row(setup, "Output unit", self.output_unit)
        # Unit edits reload the model; they are shown as pending until applied.
        self.setup_pending_box = QtWidgets.QWidget()
        setup_pending_layout = QtWidgets.QVBoxLayout(self.setup_pending_box)
        setup_pending_layout.setContentsMargins(0, 0, 0, 0)
        setup_pending_layout.setSpacing(ROW_GAP)
        self.setup_status = QtWidgets.QLabel()
        self.setup_status.setObjectName("dirtyStatusLabel")
        self.setup_status.setWordWrap(True)
        self.setup_apply_button = QtWidgets.QPushButton(APPLY_BUTTON_TEXT)
        self.setup_apply_button.setObjectName("applyButton")
        self.setup_apply_button.setProperty("emphasis", True)
        self.setup_apply_button.clicked.connect(self._apply_advanced_settings)
        setup_pending_layout.addWidget(self.setup_status)
        setup_pending_layout.addWidget(self.setup_apply_button)
        for widget in (self.setup_pending_box, self.setup_status, self.setup_apply_button):
            widget.setVisible(False)
        setup.addRow(self.setup_pending_box)

        self.attitude_box = QtWidgets.QGroupBox("Attitude")
        attitude_layout = QtWidgets.QVBoxLayout(self.attitude_box)
        attitude_layout.setContentsMargins(CARD_INSET, 2, CARD_INSET, CARD_INSET)
        attitude_layout.setSpacing(ROW_GAP)
        self.attitude_mode = PanelComboBox()
        self.attitude_mode.addItem("Alpha / Beta", "alpha_beta")
        self.attitude_mode.addItem("Roll / Pitch", "roll_pitch")
        self.attitude_mode.addItem("Unit vector", "vector")
        attitude_layout.addLayout(self._labelled_row("Mode", self.attitude_mode))
        self.alpha_beta_group, self.alpha_fields, self.beta_fields = self._sweep_grid(
            "Alpha", "Beta"
        )
        self.roll_pitch_group, self.roll_fields, self.pitch_fields = self._sweep_grid(
            "Roll", "Pitch"
        )
        self.vector_group, self.vector_fields = self._vector_inputs()
        attitude_layout.addWidget(self.alpha_beta_group)
        attitude_layout.addWidget(self.roll_pitch_group)
        attitude_layout.addWidget(self.vector_group)
        self.case_count = QtWidgets.QLabel("1 result")
        self.case_count.setObjectName("caseCountLabel")
        self.case_count.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        attitude_layout.addWidget(self.case_count)
        layout.addWidget(self.attitude_box)

        self.sections_box = QtWidgets.QGroupBox("Sections")
        sections_layout = QtWidgets.QVBoxLayout(self.sections_box)
        sections_layout.setContentsMargins(CARD_INSET, 2, CARD_INSET, CARD_INSET)
        sections_layout.setSpacing(ROW_GAP)
        self.section_count = PanelSpinBox()
        self.section_count.setRange(MIN_SECTION_COUNT, MAX_SECTION_COUNT)
        self.section_count.setSingleStep(10)
        self.section_count.setValue(DEFAULT_SECTION_COUNT)
        self.section_count.setToolTip(
            "Number of cutting planes, equally spaced from the front to the rear of the model."
        )
        self.mach = FlexibleDoubleSpinBox()
        self.mach.setRange(1.0, MAX_MACH)
        self.mach.setDecimals(3)
        self.mach.setSingleStep(0.1)
        self.mach.setValue(1.0)
        self.mach.setToolTip(
            wrap_tooltip(
                "1 cuts planes normal to the flow (transonic area rule). Above 1, the planes lean "
                "at the Mach angle and are cut at each roll angle (supersonic area rule)."
            )
        )
        self.section_alpha = self._flow_angle_field(
            "Angle of attack at cruise. The sections are cut relative to the flow; "
            "0 means the flow runs along +X."
        )
        self.section_beta = self._flow_angle_field(
            "Sideslip angle. The sections are cut relative to the flow; "
            "0 means the flow runs along +X."
        )
        self.theta_count = PanelSpinBox()
        self.theta_count.setRange(1, MAX_THETA_COUNT)
        self.theta_count.setValue(DEFAULT_THETA_COUNT)
        self.theta_count.setToolTip(
            "Number of equally spaced roll angles around the flow; the wave drag is averaged "
            "over them."
        )
        self.section_symmetric = self._check("Mirror-symmetric about XZ", False)
        self.section_symmetric.setToolTip(
            "Left and right halves are mirror images: calculate about half the roll angles."
        )
        sections_layout.addLayout(self._labelled_row("Sections", self.section_count))
        sections_layout.addLayout(self._labelled_row("Mach", self.mach))
        sections_layout.addLayout(self._labelled_row("Alpha", self.section_alpha))
        sections_layout.addLayout(self._labelled_row("Beta", self.section_beta))
        sections_layout.addLayout(self._labelled_row("Roll angles", self.theta_count))
        sections_layout.addLayout(self._labelled_row("Symmetry", self.section_symmetric))
        self.section_case_count = QtWidgets.QLabel()
        self.section_case_count.setObjectName("caseCountLabel")
        self.section_case_count.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        sections_layout.addWidget(self.section_case_count)
        for field in (self.section_count, self.theta_count):
            field.valueChanged.connect(self._sync_section_controls)
            field.valueChanged.connect(self._emit_preview_request)
            field.valueChanged.connect(self._refresh_validation)
        for decimal_field in (self.mach, self.section_alpha, self.section_beta):
            decimal_field.valueChanged.connect(self._sync_section_controls)
            decimal_field.valueChanged.connect(self._emit_preview_request)
            decimal_field.valueChanged.connect(self._refresh_validation)
        self._theta_count_tooltip = self.theta_count.toolTip()
        self._section_symmetric_tooltip = self.section_symmetric.toolTip()
        self.section_symmetric.toggled.connect(self._sync_section_controls)
        self.section_symmetric.toggled.connect(self._emit_preview_request)
        self.section_symmetric.toggled.connect(self._refresh_validation)
        self.sections_box.setVisible(False)
        layout.addWidget(self.sections_box)
        self.attitude_mode.currentIndexChanged.connect(self._sync_attitude_controls)
        self.attitude_mode.currentIndexChanged.connect(self._emit_preview_request)

        self.run_button = QtWidgets.QPushButton("Run Sweep")
        self.run_button.setObjectName("primaryButton")
        self.run_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.cancel_button = QtWidgets.QPushButton("Cancel")
        self.cancel_button.setObjectName("dangerButton")
        self.cancel_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.run_button.clicked.connect(self._run_calculation)
        self.cancel_button.clicked.connect(self.cancel_requested)
        run_row = QtWidgets.QHBoxLayout()
        run_row.setContentsMargins(0, 0, 0, 0)
        run_row.setSpacing(8)
        run_row.addWidget(self.run_button)
        run_row.addWidget(self.cancel_button)

        components = self._collapsible_widget(layout, "Components")
        components_layout = QtWidgets.QVBoxLayout(components)
        components_layout.setContentsMargins(CARD_INSET, 10, CARD_INSET, CARD_INSET)
        components_layout.setSpacing(6)
        self.component_summary = QtWidgets.QLabel("Load a multi-solid STEP file.")
        self.component_summary.setWordWrap(True)
        components_layout.addWidget(self.component_summary)
        self.component_detail = QtWidgets.QWidget()
        detail_layout = QtWidgets.QVBoxLayout(self.component_detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(6)
        self.component_filter = QtWidgets.QLineEdit()
        self.component_filter.setPlaceholderText("Filter components")
        self.component_filter.setClearButtonEnabled(True)
        self.component_filter.setToolTip("Show only components whose name contains this text.")
        self.component_filter.textChanged.connect(self._apply_component_filter)
        self.component_filter.setVisible(False)
        detail_layout.addWidget(self.component_filter)
        component_list = QtWidgets.QWidget()
        component_list.setObjectName("componentListContent")
        self._component_list = component_list
        self.component_list_layout = QtWidgets.QVBoxLayout(component_list)
        self.component_list_layout.setContentsMargins(6, 4, 6, 4)
        self.component_list_layout.setSpacing(2)
        self.component_scroll = QtWidgets.QScrollArea()
        self.component_scroll.setObjectName("componentList")
        self.component_scroll.setWidgetResizable(True)
        self.component_scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.component_scroll.setFixedHeight(COMPONENT_LIST_MAX_HEIGHT)
        self.component_scroll.setWidget(component_list)
        detail_layout.addWidget(self.component_scroll)
        component_buttons = QtWidgets.QHBoxLayout()
        component_buttons.setContentsMargins(0, 0, 0, 0)
        component_buttons.setSpacing(6)
        self.component_all_button = QtWidgets.QPushButton("All")
        self.component_none_button = QtWidgets.QPushButton("None")
        self.component_all_button.setObjectName("secondaryButton")
        self.component_none_button.setObjectName("secondaryButton")
        self.component_all_button.clicked.connect(lambda: self._set_all_components(True))
        self.component_none_button.clicked.connect(lambda: self._set_all_components(False))
        component_buttons.addWidget(self.component_all_button)
        component_buttons.addWidget(self.component_none_button)
        component_buttons.addStretch(1)
        detail_layout.addLayout(component_buttons)
        self.component_hint = QtWidgets.QLabel(
            "Point at a component to highlight it in the 3D view; "
            "double-click a part there to toggle it."
        )
        self.component_hint.setObjectName("fieldHint")
        self.component_hint.setWordWrap(True)
        detail_layout.addWidget(self.component_hint)
        self.step_component_mode = PanelComboBox()
        self.step_component_mode.addItem("Exclude unchecked (default)", "filter")
        self.step_component_mode.addItem("Subtract unchecked", "subtract")
        self.step_component_mode.setToolTip(
            wrap_tooltip(
                "Exclude: unchecked components are left out of the measurement.\n"
                "Subtract: unchecked components are cut away from the checked ones, "
                "which can expose new surfaces."
            )
        )
        detail_layout.addLayout(self._labelled_row("Mode", self.step_component_mode))
        self.component_status = QtWidgets.QLabel(COMPONENT_PENDING_TEXT)
        self.component_status.setObjectName("dirtyStatusLabel")
        self.component_status.setWordWrap(True)
        self.component_status.setVisible(False)
        detail_layout.addWidget(self.component_status)
        self.component_apply_button = QtWidgets.QPushButton(APPLY_BUTTON_TEXT)
        self.component_apply_button.setObjectName("applyButton")
        self.component_apply_button.setToolTip(APPLY_BUTTON_TOOLTIP)
        self.component_apply_button.clicked.connect(self._apply_advanced_settings)
        detail_layout.addWidget(self.component_apply_button)
        components_layout.addWidget(self.component_detail)
        self.component_detail.setVisible(False)

        display = self._collapsible_widget(layout, "Shape Display")
        display_layout = QtWidgets.QGridLayout(display)
        display_layout.setContentsMargins(CARD_INSET, 10, CARD_INSET, CARD_INSET)
        display_layout.setHorizontalSpacing(12)
        display_layout.setVerticalSpacing(ROW_GAP)
        self.transparent_shape = self._check("Transparent", False)
        self.mesh_edges = self._check("Mesh edges", False)
        self.feature_edges = self._check("Feature edges", True)
        self.show_overlay = self._check("Overlay", True)
        self.show_grid = self._check("Grid", True)
        self.show_grid.setObjectName("showGrid")
        self.show_grid.setToolTip("Show coordinate grid lines, axis titles, and tick labels.")
        self.show_projection_arrow = self._check("Projection arrow", True)
        self.show_centroid = self._check("Centroid", True)
        self.show_centroid.setToolTip("Show the centroid marker for the selected result.")
        self.show_base_face = self._check("Base face", False)
        self.show_base_face.setEnabled(False)
        self.show_base_face.setToolTip("Available when an Xmax base face is found.")
        self.show_newly_exposed_surface = self._check("Newly exposed surface", True)
        self.show_newly_exposed_surface.setEnabled(False)
        self.show_newly_exposed_surface.setToolTip(
            wrap_tooltip(
                "Unavailable: no newly exposed surfaces. Available when component subtraction "
                "creates newly exposed surfaces."
            )
        )
        self.detailed_overlay = self._check("Detailed overlay", False)
        self.detailed_overlay.setToolTip(
            "Show geometry bounds, calculation metadata, and diagnostic values in the 3D view."
        )
        for widget in (
            self.transparent_shape,
            self.mesh_edges,
            self.feature_edges,
            self.show_overlay,
            self.show_grid,
            self.show_projection_arrow,
            self.show_centroid,
            self.show_base_face,
            self.show_newly_exposed_surface,
            self.detailed_overlay,
        ):
            widget.toggled.connect(self._emit_viewer_options)
        self._projection_arrow_tooltip = "Show the projection direction of the selected result."
        self.show_projection_arrow.setToolTip(self._projection_arrow_tooltip)
        self._centroid_tooltip = self.show_centroid.toolTip()
        # One two-column grid, so both groups share their column edges.
        display_layout.addWidget(self._subheading("Rendering"), 0, 0, 1, 2)
        display_layout.addWidget(self.transparent_shape, 1, 0)
        display_layout.addWidget(self.mesh_edges, 1, 1)
        display_layout.addWidget(self.feature_edges, 2, 0)
        display_layout.addWidget(self._subheading("Annotations"), 3, 0, 1, 2)
        display_layout.addWidget(self.show_overlay, 4, 0)
        display_layout.addWidget(self.detailed_overlay, 4, 1)
        display_layout.addWidget(self.show_grid, 5, 0)
        display_layout.addWidget(self.show_projection_arrow, 5, 1)
        display_layout.addWidget(self.show_centroid, 6, 0)
        display_layout.addWidget(self.show_base_face, 6, 1)
        display_layout.addWidget(self.show_newly_exposed_surface, 7, 0, 1, 2)
        display_layout.setColumnStretch(0, 1)
        display_layout.setColumnStretch(1, 1)

        advanced = self._collapsible(layout, "Advanced")
        self.axis_x = self._axis_combo("x")
        self.axis_y = self._axis_combo("y")
        self.axis_z = self._axis_combo("z")
        # Place X/Y/Z above the combos (matching Attitude > Unit vector) so the combos keep
        # room for "-Z" even when the left panel's vertical scrollbar is shown.
        axis_widget = QtWidgets.QWidget()
        axis_grid = QtWidgets.QGridLayout(axis_widget)
        axis_grid.setContentsMargins(0, 0, 0, 0)
        axis_grid.setHorizontalSpacing(GRID_GAP)
        axis_grid.setVerticalSpacing(2)
        axis_label_widget = self._grid_label("Axis map")
        axis_label_widget.setToolTip(
            wrap_tooltip(
                "Choose which model axis becomes cadmetrics X, Y, and Z. "
                "Use a minus sign for a reversed axis."
            )
        )
        axis_grid.addWidget(axis_label_widget, 1, 0)
        axis_grid.setColumnStretch(0, 0)
        for column, (label, combo) in enumerate(
            (("X", self.axis_x), ("Y", self.axis_y), ("Z", self.axis_z)), start=1
        ):
            axis_grid.addWidget(self._column_heading(label), 0, column)
            axis_grid.addWidget(combo, 1, column)
            axis_grid.setColumnStretch(column, 1)
        advanced.addRow(axis_widget)

        self.step_metrics = PanelComboBox()
        self.step_metrics.addItem("B-Rep (default)", "brep")
        self.step_metrics.addItem("Mesh", "mesh")
        self._add_row(advanced, "STEP metrics", self.step_metrics)
        self.mesh_quality = PanelComboBox()
        self.mesh_quality.addItem("Fast (default)", AUTO_MESH_DEFLECTION)
        self.mesh_quality.addItem("Precise", AUTO_PRECISE_MESH_DEFLECTION)
        self.mesh_quality.setToolTip(
            wrap_tooltip(
                "Preset for the Auto mesh deflection; an Auto angular deflection follows it. "
                "Precise meshes much more finely and is slower; Fast projected areas can come out "
                "slightly high or low depending on shape and attitude."
            )
        )
        self._add_row(advanced, "Mesh quality", self.mesh_quality)
        self.mesh_deflection = FlexibleDoubleSpinBox()
        self.mesh_deflection.setRange(1.0e-8, 1.0)
        self.mesh_deflection.setDecimals(8)
        self.mesh_deflection.setValue(1.0e-3)
        self.mesh_deflection.setToolTip(
            wrap_tooltip(
                "Maximum distance between the STEP surface and its tessellation, "
                "in the output length unit."
            )
        )
        self.mesh_deflection_auto = self._check("Auto", True)
        self.mesh_deflection_auto.toggled.connect(self._sync_mesh_controls)
        mesh_row = QtWidgets.QHBoxLayout()
        mesh_row.setContentsMargins(0, 0, 0, 0)
        mesh_row.setSpacing(8)
        mesh_row.addWidget(self.mesh_deflection)
        mesh_row.addWidget(self.mesh_deflection_auto)
        self._add_row(advanced, "Mesh deflection", mesh_row)
        self.angular_deflection = FlexibleDoubleSpinBox()
        self.angular_deflection.setRange(1.0e-6, 1.0)
        self.angular_deflection.setValue(DEFAULT_ANGULAR_DEFLECTION)
        self.angular_deflection.setToolTip("Maximum angle between tessellation facets, in radians.")
        self.angular_deflection_auto = self._check("Auto", True)
        self.angular_deflection_auto.toggled.connect(self._sync_mesh_controls)
        angular_row = QtWidgets.QHBoxLayout()
        angular_row.setContentsMargins(0, 0, 0, 0)
        angular_row.setSpacing(8)
        angular_row.addWidget(self.angular_deflection)
        angular_row.addWidget(self.angular_deflection_auto)
        self._add_row(advanced, "Angular deflection", angular_row)
        self.mesh_quality.currentIndexChanged.connect(self._sync_mesh_controls)
        self.base_tolerance = ScientificDoubleSpinBox()
        self.base_tolerance.setRange(1.0e-12, 1.0)
        self.base_tolerance.setDecimals(12)
        self.base_tolerance.setValue(DEFAULT_BASE_TOLERANCE)
        self.base_tolerance.setToolTip(
            wrap_tooltip(
                "How close a face must be to Xmax to count as base area, relative to the "
                "bounding-box diagonal (accepts scientific notation such as 1e-6)."
            )
        )
        self._add_row(advanced, "Base tolerance", self.base_tolerance)
        self.apply_advanced_button = QtWidgets.QPushButton(APPLY_BUTTON_TEXT)
        self.apply_advanced_button.setObjectName("applyButton")
        self.apply_advanced_button.clicked.connect(self._apply_advanced_settings)
        self.advanced_status = QtWidgets.QLabel("Changes will apply on the next Run Sweep")
        self.advanced_status.setObjectName("dirtyStatusLabel")
        self.advanced_status.setWordWrap(True)
        self.advanced_status.setVisible(False)
        self._step_only_widgets: tuple[QtWidgets.QWidget, ...] = (
            self.step_metrics,
            self.mesh_quality,
            self.mesh_deflection,
            self.mesh_deflection_auto,
            self.angular_deflection,
            self.angular_deflection_auto,
        )
        self._step_only_tooltips: dict[QtWidgets.QWidget, str] = {
            widget: widget.toolTip() for widget in self._step_only_widgets
        }
        advanced.addRow(self.advanced_status)
        advanced.addRow(self.apply_advanced_button)

        model_details = self._collapsible(layout, "Model Details")
        self.model_info = QtWidgets.QTextEdit()
        self.model_info.setReadOnly(True)
        self.model_info.setPlaceholderText("Load a model to inspect geometry details.")
        self.model_info.setMinimumHeight(150)
        self.model_info.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        model_details.addRow(self.model_info)
        layout.addStretch(1)

        action_bar = QtWidgets.QWidget()
        action_bar.setObjectName("actionBar")
        action_layout = QtWidgets.QVBoxLayout(action_bar)
        action_layout.setContentsMargins(12, 9, 12, 11)
        action_layout.setSpacing(6)
        self.operation_label = QtWidgets.QLabel()
        self.operation_label.setObjectName("operationLabel")
        self.operation_label.setVisible(False)
        self.model_summary = QtWidgets.QLabel("No model loaded")
        self.model_summary.setObjectName("modelSummaryLabel")
        self.model_summary.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.validation_label = QtWidgets.QLabel()
        self.validation_label.setObjectName("validationMessageLabel")
        self.validation_label.setWordWrap(True)
        self.validation_label.setVisible(False)
        action_layout.addWidget(self.operation_label)
        action_layout.addWidget(self.validation_label)
        action_layout.addWidget(self.model_summary)
        action_layout.addLayout(run_row)
        root_layout.addWidget(action_bar)

        self.run_button.setToolTip("Run the configured attitude sweep.")
        self.cancel_button.setToolTip("Stop the sweep after the current case finishes.")
        self._sync_section_controls()
        self.component_all_button.setToolTip("Check every listed component.")
        self.component_none_button.setToolTip("Clear every listed component.")
        self._connect_advanced_dirty_signals()
        self._sync_attitude_controls()
        self._sync_mesh_controls()
        self._sync_case_count()
        self.file_edit.textChanged.connect(self._emit_preview_request)
        self.file_edit.textChanged.connect(self._refresh_validation)
        self.file_edit.returnPressed.connect(self._reload_from_edit)
        self.attitude_mode.currentIndexChanged.connect(self._refresh_validation)
        for unit in (self.input_unit, self.output_unit):
            unit.currentIndexChanged.connect(self._emit_preview_request)
            unit.currentIndexChanged.connect(self._sync_pending_state)

    @property
    def file_paths(self) -> tuple[Path, ...]:
        text = self.file_edit.text().strip()
        if self._file_paths and text in (
            format_file_selection(self._file_paths),
            self._file_display_text(self._file_paths, focused=False),
        ):
            return self._file_paths
        if not text:
            raise ValueError(EMPTY_FILE_MESSAGE)
        return (Path(text).expanduser(),)

    def set_file_paths(self, paths: tuple[Path, ...]) -> None:
        self._file_paths = tuple(path.expanduser() for path in paths)
        self.file_edit.setText(
            self._file_display_text(self._file_paths, focused=self.file_edit.hasFocus())
        )
        self.file_edit.setToolTip("\n".join(str(path) for path in self._file_paths))

    @staticmethod
    def _file_display_text(paths: tuple[Path, ...], *, focused: bool) -> str:
        """Full path while editing; otherwise just the file name, which fits the field."""
        if focused or len(paths) != 1:
            return format_file_selection(paths)
        return paths[0].name

    def _sync_file_text(self, focused: bool) -> None:
        if not self._file_paths:
            return
        text = self.file_edit.text().strip()
        if text not in (
            format_file_selection(self._file_paths),
            self._file_display_text(self._file_paths, focused=False),
        ):
            return  # The user typed a different path; leave it as typed.
        display = self._file_display_text(self._file_paths, focused=focused)
        if text != display:
            self.file_edit.setText(display)

    def request(self) -> CalculationRequest:
        paths = self.file_paths
        for path in paths:
            if not path.exists():
                raise ValueError(f"File does not exist: {path}")
        model_path: GuiModelPath = paths[0] if len(paths) == 1 else paths
        alpha_start, alpha_end, alpha_step = (field.value() for field in self.alpha_fields)
        beta_start, beta_end, beta_step = (field.value() for field in self.beta_fields)
        roll_start, roll_end, roll_step = (field.value() for field in self.roll_fields)
        pitch_start, pitch_end, pitch_step = (field.value() for field in self.pitch_fields)
        vector_x, vector_y, vector_z = (field.value() for field in self.vector_fields)
        return CalculationRequest(
            file=model_path,
            attitude_mode=self.attitude_mode.currentData(),
            input_unit=self.input_unit.currentText(),
            output_unit=self.output_unit.currentText(),
            mesh_deflection=(
                self.mesh_quality.currentData()
                if self.mesh_deflection_auto.isChecked()
                else self.mesh_deflection.value()
            ),
            angular_deflection=(
                "auto"
                if self.angular_deflection_auto.isChecked()
                else self.angular_deflection.value()
            ),
            base_tolerance=self.base_tolerance.value(),
            axis_map=self._axis_map_text(),
            step_metric_source=self.step_metrics.currentData(),
            step_components=self._selected_components(paths),
            step_component_mode=self.step_component_mode.currentData(),
            roll_start=roll_start,
            roll_end=roll_end,
            roll_step=roll_step,
            alpha_start=alpha_start,
            alpha_end=alpha_end,
            alpha_step=alpha_step,
            beta_start=beta_start,
            beta_end=beta_end,
            beta_step=beta_step,
            pitch_start=pitch_start,
            pitch_end=pitch_end,
            pitch_step=pitch_step,
            vector_x=vector_x,
            vector_y=vector_y,
            vector_z=vector_z,
            analysis=self.analysis_mode,
            section_count=self.section_count.value(),
            mach=self.mach.value(),
            theta_count=self.theta_count.value(),
            symmetric=self.section_symmetric.isChecked(),
            section_alpha=self.section_alpha.value(),
            section_beta=self.section_beta.value(),
        )

    @property
    def analysis_mode(self) -> AnalysisMode:
        return "sections" if self.sections_mode_button.isChecked() else "projection"

    def set_analysis_mode(self, mode: AnalysisMode) -> None:
        button = self.sections_mode_button if mode == "sections" else self.projection_mode_button
        button.setChecked(True)

    def viewer_options(self) -> ViewerOptions:
        return ViewerOptions(
            transparent_shape=self.transparent_shape.isChecked(),
            mesh_edges=self.mesh_edges.isChecked(),
            feature_edges=self.feature_edges.isChecked(),
            show_projection_arrow=self.show_projection_arrow.isChecked(),
            show_centroid=self.show_centroid.isChecked(),
            show_base_face=self.show_base_face.isChecked(),
            show_newly_exposed_surface=self.show_newly_exposed_surface.isChecked(),
            show_overlay=self.show_overlay.isChecked(),
            show_grid=self.show_grid.isChecked(),
            detailed_overlay=self.detailed_overlay.isChecked(),
        )

    def set_busy(self, state: OperationState) -> None:
        busy = state is not OperationState.IDLE
        self._busy = busy
        for widget in (
            self.file_edit,
            self.browse_button,
            self.input_unit,
            self.output_unit,
            self.attitude_box,
            self.sections_box,
            self.projection_mode_button,
            self.sections_mode_button,
            self.step_component_mode,
        ):
            widget.setEnabled(not busy)
        for checkbox in self._component_checkboxes:
            checkbox.setEnabled(not busy)
        self.component_filter.setEnabled(not busy)
        self._refresh_validation()
        cancellable = state in (OperationState.CALCULATING, OperationState.CANCELLING)
        self.cancel_button.setVisible(cancellable)
        self.cancel_button.setEnabled(state is OperationState.CALCULATING)
        messages = {
            OperationState.LOADING: "Loading model…",
            OperationState.CALCULATING: (
                "Calculating sections… Cancel stops after the current section."
                if self.analysis_mode == "sections"
                else "Calculating sweep… Cancel stops after the current case."
            ),
            OperationState.CANCELLING: "Finishing the current geometry operation…",
        }
        self.operation_label.setText(messages.get(state, ""))
        self.operation_label.setVisible(busy)
        self._sync_component_controls(not busy and bool(self._component_checkboxes))

    def set_model(self, model: ModelData) -> None:
        self._model_loaded = True
        self.model_info.setText(model_info_text(model))
        component_text = ""
        if model.component_names:
            component_text = (
                f" · {len(model.selected_components)}/{len(model.component_names)} components"
            )
        self.model_summary.setText(
            f"{format_model_file_label(model.path)} · {model.source_format.upper()}{component_text}"
        )
        self.model_summary.setToolTip(str(model.path))
        self._loaded_format = model.source_format
        try:
            self._loaded_paths = self.file_paths
        except ValueError:
            self._loaded_paths = ()
        self._populate_components(model)
        self._set_advanced_dirty(False)
        self._refresh_validation()

    def mark_model_changes_applied(self) -> None:
        """Record the current Setup and Advanced values as the ones the model uses."""
        self._set_advanced_dirty(False)

    @property
    def setup_pending(self) -> bool:
        """Whether the units differ from those the loaded model was read with."""
        return (
            self._model_loaded
            and self._applied_setup is not None
            and self._setup_values() != self._applied_setup
        )

    @property
    def advanced_pending(self) -> bool:
        """Whether the Advanced settings differ from those of the loaded model."""
        return (
            self._model_loaded
            and self._applied_advanced is not None
            and self._advanced_values() != self._applied_advanced
        )

    @property
    def has_pending_model_changes(self) -> bool:
        """Whether Apply & Reload would read the model with other settings."""
        return self.setup_pending or self.advanced_pending or self.components_pending

    def can_reload_model(self) -> bool:
        """Whether the current inputs can load a model now."""
        return not self._busy and self._model_load_message() is None

    def _setup_values(self) -> tuple[str, str]:
        return self.input_unit.currentText(), self.output_unit.currentText()

    def _advanced_values(self) -> tuple[object, ...]:
        """The Advanced settings as the model load uses them."""
        return (
            self._axis_map_text(),
            self.step_metrics.currentData(),
            self.mesh_quality.currentData()
            if self.mesh_deflection_auto.isChecked()
            else self.mesh_deflection.value(),
            "auto" if self.angular_deflection_auto.isChecked() else self.angular_deflection.value(),
            self.base_tolerance.value(),
        )

    def _axis_map_text(self) -> str:
        return ",".join(
            (self.axis_x.currentData(), self.axis_y.currentData(), self.axis_z.currentData())
        )

    def _run_label(self) -> str:
        return "Run Sections" if self.analysis_mode == "sections" else "Run Sweep"

    def set_operation_message(self, message: str) -> None:
        self.operation_label.setText(message)
        self.operation_label.setVisible(bool(message))

    @property
    def last_directory(self) -> str:
        return self._last_directory

    @last_directory.setter
    def last_directory(self, directory: str) -> None:
        self._last_directory = directory

    def _browse(self) -> None:
        names, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            "Open CAD file(s)",
            self._browse_directory(),
            "CAD Files (*.stl *.step *.stp);;All Files (*)",
        )
        if not names:
            return
        self._last_directory = str(Path(names[0]).parent)
        self.set_file_paths(tuple(Path(name) for name in names))
        self._clear_components()
        if self._emit_request(self.model_reload_requested):
            self._set_advanced_dirty(False)

    def _browse_directory(self) -> str:
        """Start where the last file was opened, or next to the current model."""
        if self._last_directory:
            return self._last_directory
        for path in self._file_paths:
            if path.parent.is_dir():
                return str(path.parent)
        return ""

    def _reload_from_edit(self) -> None:
        # Enter loads the typed file; unrelated invalid inputs, such as a sweep, only
        # block running.
        if self._busy or (self._file_message() or self._axis_map_message()) is not None:
            return
        self.set_file_paths(self.file_paths)
        self._clear_components()
        if self._emit_request(self.model_reload_requested):
            self._set_advanced_dirty(False)

    def _file_message(self) -> str | None:
        """Return why the file field cannot be loaded, or None when it can."""
        try:
            paths = self.file_paths
        except ValueError as exc:
            return str(exc)
        for path in paths:
            if not path.exists():
                return f"File does not exist: {path}"
        return None

    def _axis_map_message(self) -> str | None:
        try:
            parse_axis_map(self._axis_map_text())
        except ValueError:
            return AXIS_MAP_MESSAGE
        return None

    def _component_message(self) -> str | None:
        if self._component_checkboxes and self._current_paths() == self._component_filter_path:
            if not any(box.isChecked() for box in self._component_checkboxes):
                return "Select at least one STEP component."
        return None

    def _current_paths(self) -> tuple[Path, ...] | None:
        try:
            return self.file_paths
        except ValueError:
            return None

    def _model_load_message(self) -> str | None:
        """Return why the model cannot be loaded with these inputs, or None."""
        return self._file_message() or self._axis_map_message() or self._component_message()

    def sweep_count(self) -> tuple[int | None, str | None]:
        """Return the number of attitudes, or None and why the sweep is invalid."""
        mode = self.attitude_mode.currentData()
        if mode == "vector":
            return 1, None
        groups = (
            (("Roll", self.roll_fields), ("Pitch", self.pitch_fields))
            if mode == "roll_pitch"
            else (("Alpha", self.alpha_fields), ("Beta", self.beta_fields))
        )
        count = 1
        for name, fields in groups:
            try:
                count *= SweepRange(*(field.value() for field in fields)).count
            except ValueError as exc:
                reason = str(exc).rstrip(".")
                return None, f"Check the {name} sweep: {reason[:1].lower()}{reason[1:]}."
        if count > MAX_SWEEP_COMBINATIONS:
            return count, (
                f"The sweep has {count:,} attitudes; the maximum is "
                f"{MAX_SWEEP_COMBINATIONS:,}. Use a larger Step or a narrower range."
            )
        return count, None

    def validation_message(self) -> str | None:
        """Return why the current inputs cannot be run, or None when valid."""
        message = self._file_message() or self._axis_map_message()
        if message is not None:
            return message
        mode = self.attitude_mode.currentData()
        if self.analysis_mode == "sections":
            if self.mach.value() > 1.0 and self.section_symmetric.isChecked():
                if self.theta_count.value() % 2:
                    return "Use an even number of roll angles for a mirror-symmetric model."
                if self.section_beta.value():
                    return "Set Beta to 0 for a mirror-symmetric model."
        elif mode == "vector":
            if not any(field.value() for field in self.vector_fields):
                return "Unit vector cannot be (0, 0, 0)."
        else:
            _count, sweep_message = self.sweep_count()
            if sweep_message is not None:
                return sweep_message
        return self._component_message()

    def _refresh_validation(self, *_args: object) -> None:
        if self._bulk_component_change:
            return
        message = self.validation_message()
        self.validation_label.setText(message or "")
        self.validation_label.setVisible(message is not None)
        # An empty file field on a fresh start is a hint, not an error.
        severity = "hint" if message == EMPTY_FILE_MESSAGE else "error"
        if self.validation_label.property("severity") != severity:
            self.validation_label.setProperty("severity", severity)
            self.validation_label.style().unpolish(self.validation_label)
            self.validation_label.style().polish(self.validation_label)
        self.run_button.setEnabled(not self._busy and message is None)
        self._sync_format_controls()
        self._sync_pending_state()

    def _emit_request(self, signal: QtCore.SignalInstance) -> bool:
        try:
            request = self.request()
        except Exception as exc:
            self.error.emit(str(exc))
            return False
        signal.emit(request)
        return True

    def _run_calculation(self) -> None:
        if self._emit_request(self.calculation_requested):
            self._set_advanced_dirty(False)

    def _apply_advanced_settings(self) -> None:
        if self._emit_request(self.model_reload_requested):
            self._set_advanced_dirty(False)

    def _emit_viewer_options(self) -> None:
        self.viewer_options_changed.emit(self.viewer_options())

    def _emit_preview_request(self) -> None:
        request: CalculationRequest | None
        try:
            request = self.request()
        except Exception:
            request = None
        self.request_changed.emit(request)

    def _populate_components(self, model: ModelData) -> None:
        current = set(self._selected_components(self.file_paths) or ())
        self._clear_component_widgets()
        self._component_filter_path = self.file_paths
        self._applied_components = None
        if len(model.component_names) <= 1:
            self.component_summary.setText(
                "Single STEP component."
                if model.source_format == "step"
                else "Component filters are available for STEP files."
            )
            self._sync_component_controls(False)
            self._emit_component_selection()
            return
        self.component_detail.setVisible(True)
        toggle = self._section_toggles.get("Components")
        if toggle is not None:
            toggle.setChecked(True)
        selected = set(model.selected_components) or current
        for group_name, components in component_display_groups(
            model.component_names, grouped=model.is_assembly and model.source_format == "step"
        ):
            group_boxes: list[QtWidgets.QCheckBox] = []
            if group_name:
                group_label = QtWidgets.QLabel(group_name)
                group_label.setObjectName("subheadingLabel")
                self.component_list_layout.addWidget(group_label)
                self._component_group_labels.append((group_label, group_boxes))
            for index, name in components:
                checkbox = QtWidgets.QCheckBox(f"{index}: {name}")
                checkbox.setProperty("component_index", index)
                checkbox.setChecked(index in selected)
                checkbox.installEventFilter(self)
                checkbox.toggled.connect(self._sync_component_summary)
                checkbox.toggled.connect(self._on_components_changed)
                checkbox.toggled.connect(self._refresh_validation)
                checkbox.toggled.connect(self._emit_component_selection)
                self.component_list_layout.addWidget(checkbox)
                self._component_checkboxes.append(checkbox)
                group_boxes.append(checkbox)
        self.component_list_layout.addStretch(1)
        count = len(self._component_checkboxes)
        self._applied_components = frozenset(model.selected_components) or frozenset(
            range(1, count + 1)
        )
        self._applied_component_mode = model.step_component_mode or "filter"
        self.component_filter.setVisible(count >= COMPONENT_FILTER_MIN_COUNT)
        self.component_hint.setVisible(bool(model.component_meshes))
        self._fit_component_list()
        self._emit_component_selection()
        self._sync_component_summary()
        self._sync_component_controls(True)

    def _fit_component_list(self) -> None:
        """Fit short lists exactly and scroll only long ones."""
        # New rows stay hidden until the event loop runs, and the layout caches their
        # unstyled size hints; show and polish them, then drop the cache before measuring.
        layout = self.component_list_layout
        for index in range(layout.count()):
            item = layout.itemAt(index)
            row = item.widget() if item is not None else None
            if row is not None:
                row.ensurePolished()
                row.setVisible(True)
        layout.invalidate()
        content = self._component_list.sizeHint().height()
        frame = self.component_scroll.frameWidth() * 2
        self.component_scroll.setFixedHeight(min(content + frame, COMPONENT_LIST_MAX_HEIGHT))

    def _selected_components(self, paths: tuple[Path, ...]) -> tuple[int, ...] | None:
        if not self._component_checkboxes or paths != self._component_filter_path:
            return None
        selected = tuple(
            int(box.property("component_index"))
            for box in self._component_checkboxes
            if box.isChecked()
        )
        if not selected:
            raise ValueError("Select at least one STEP component.")
        return selected

    def _clear_components(self) -> None:
        self._component_filter_path = None
        self._applied_components = None
        self._clear_component_widgets()
        self.component_summary.setText("Load a multi-solid STEP file.")
        self._sync_component_controls(False)
        self._emit_component_selection()

    def _clear_component_widgets(self) -> None:
        self._component_checkboxes = []
        self._component_group_labels = []
        self.component_hovered.emit(None)
        self.component_filter.blockSignals(True)
        self.component_filter.clear()
        self.component_filter.blockSignals(False)
        self.component_detail.setVisible(False)
        self._sync_component_pending()
        while self.component_list_layout.count():
            item = self.component_list_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def _emit_component_selection(self, *_args: object) -> None:
        if self._bulk_component_change:
            return
        if not self._component_checkboxes:
            self.component_selection_changed.emit(None)
            return
        selected = tuple(
            int(box.property("component_index"))
            for box in self._component_checkboxes
            if box.isChecked()
        )
        self.component_selection_changed.emit((selected, self.step_component_mode.currentData()))

    def toggle_component(self, index: int) -> bool:
        """Flip one component's checkbox, as if it were clicked in the list."""
        if self._busy:
            return False
        for checkbox in self._component_checkboxes:
            if checkbox.property("component_index") == index:
                toggle = self._section_toggles.get("Components")
                if toggle is not None:
                    toggle.setChecked(True)
                if checkbox.isHidden():
                    self.component_filter.clear()
                checkbox.toggle()
                self.component_scroll.ensureWidgetVisible(checkbox)
                return True
        return False

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:  # noqa: N802
        if isinstance(watched, QtWidgets.QCheckBox) and watched in self._component_checkboxes:
            if event.type() == QtCore.QEvent.Type.Enter:
                self.component_hovered.emit(int(watched.property("component_index")))
            elif event.type() == QtCore.QEvent.Type.Leave:
                self.component_hovered.emit(None)
        return super().eventFilter(watched, event)

    def _apply_component_filter(self, text: str) -> None:
        query = text.strip().casefold()
        for checkbox in self._component_checkboxes:
            checkbox.setVisible(not query or query in checkbox.text().casefold())
        for label, boxes in self._component_group_labels:
            label.setVisible(
                not query
                or query in label.text().casefold()
                or any(not box.isHidden() for box in boxes)
            )
            if query and query in label.text().casefold():
                for box in boxes:
                    box.setVisible(True)

    def _set_all_components(self, checked: bool) -> None:
        # All/None act on the listed components, so a filter can select a subset at once.
        changed = [
            box
            for box in self._component_checkboxes
            if box.isChecked() != checked and not box.isHidden()
        ]
        # Report All/None as one change: per-checkbox updates would re-render the
        # preview once for every component.
        self._bulk_component_change = True
        try:
            for checkbox in changed:
                checkbox.setChecked(checked)
        finally:
            self._bulk_component_change = False
        self._sync_component_summary()
        if changed:
            self._on_components_changed()
            self._refresh_validation()
            self._emit_component_selection()

    def _sync_component_summary(self) -> None:
        total = len(self._component_checkboxes)
        selected = sum(box.isChecked() for box in self._component_checkboxes)
        if total:
            self.component_summary.setText(f"{selected} of {total} components enabled.")
        self._refresh_validation()

    def _sync_component_controls(self, enabled: bool) -> None:
        self.component_all_button.setEnabled(enabled)
        self.component_none_button.setEnabled(enabled)

    def _on_analysis_toggled(self, _checked: bool) -> None:
        self._sync_analysis_controls()
        self._refresh_validation()
        self.analysis_changed.emit(self.analysis_mode)
        self._emit_preview_request()

    def _sync_analysis_controls(self) -> None:
        sections = self.analysis_mode == "sections"
        self.attitude_box.setVisible(not sections)
        self.sections_box.setVisible(sections)
        # Sections draw a cutting plane; there is no projection arrow or centroid.
        self.show_projection_arrow.setEnabled(not sections)
        self.show_centroid.setEnabled(not sections)
        self.show_projection_arrow.setToolTip(
            SECTIONS_ARROW_TOOLTIP if sections else self._projection_arrow_tooltip
        )
        self.show_centroid.setToolTip(
            SECTIONS_ARROW_TOOLTIP if sections else self._centroid_tooltip
        )
        self.run_button.setText("Run Sections" if sections else "Run Sweep")
        self.run_button.setToolTip(
            "Calculate the cross-sectional area distribution."
            if sections
            else "Run the configured attitude sweep."
        )
        self.cancel_button.setToolTip(
            "Stop after the current section."
            if sections
            else "Stop the sweep after the current case finishes."
        )

    def _sync_section_controls(self, *_args: object) -> None:
        supersonic = self.mach.value() > 1.0
        self.theta_count.setEnabled(supersonic)
        self.section_symmetric.setEnabled(supersonic)
        self.theta_count.setToolTip(
            self._theta_count_tooltip if supersonic else SUPERSONIC_ONLY_TOOLTIP
        )
        self.section_symmetric.setToolTip(
            self._section_symmetric_tooltip if supersonic else SUPERSONIC_ONLY_TOOLTIP
        )
        # A mirror-symmetric model needs an even number of roll angles.
        self.theta_count.set_even_only(self.section_symmetric.isChecked())
        sections = self.section_count.value()
        if not supersonic:
            along_x = not self.section_alpha.value() and not self.section_beta.value()
            text = f"{sections:,} sections normal to {'X' if along_x else 'the flow'}"
            invalid = False
        else:
            try:
                angles = len(
                    theta_angles(
                        self.theta_count.value(), symmetric=self.section_symmetric.isChecked()
                    )
                )
            except ValueError:
                text = "Use an even number of roll angles"
                invalid = True
            else:
                text = f"{angles} roll angle{'s' if angles != 1 else ''} × {sections:,} sections"
                invalid = False
        self.section_case_count.setText(text)
        self.section_case_count.setProperty("invalid", invalid)
        self.section_case_count.style().unpolish(self.section_case_count)
        self.section_case_count.style().polish(self.section_case_count)

    def _sync_attitude_controls(self) -> None:
        mode = self.attitude_mode.currentData()
        self.alpha_beta_group.setVisible(mode == "alpha_beta")
        self.roll_pitch_group.setVisible(mode == "roll_pitch")
        self.vector_group.setVisible(mode == "vector")
        self._sync_sweep_inputs()

    def _sync_sweep_inputs(self) -> None:
        for fields in (
            self.alpha_fields,
            self.beta_fields,
            self.roll_fields,
            self.pitch_fields,
        ):
            is_range = fields[0].value() != fields[1].value()
            fields[2].setToolTip(
                "Increment between sweep values."
                if is_range
                else "Ignored when Start and End are the same."
            )
        self._sync_case_count()

    def _sync_case_count(self) -> None:
        count, message = self.sweep_count()
        if count is None:
            text = "Check sweep values"
        elif message is not None:
            text = f"{count:,} results (max {MAX_SWEEP_COMBINATIONS:,})"
        else:
            text = f"{count:,} result{'s' if count != 1 else ''}"
        self.case_count.setText(text)
        self.case_count.setToolTip(message or "")
        self.case_count.setProperty("invalid", message is not None)
        self.case_count.style().unpolish(self.case_count)
        self.case_count.style().polish(self.case_count)

    @staticmethod
    def _sweep_spec(start: float, end: float, step: float) -> str:
        return SweepRange(start, end, step).spec

    def _connect_advanced_dirty_signals(self) -> None:
        for combo in (
            self.axis_x,
            self.axis_y,
            self.axis_z,
            self.step_metrics,
            self.mesh_quality,
        ):
            combo.currentIndexChanged.connect(self._mark_advanced_dirty)
        self.step_component_mode.currentIndexChanged.connect(self._on_components_changed)
        self.step_component_mode.currentIndexChanged.connect(self._emit_component_selection)
        for field in (
            self.mesh_deflection,
            self.angular_deflection,
            self.base_tolerance,
        ):
            field.valueChanged.connect(self._mark_advanced_dirty)
        self.mesh_deflection_auto.toggled.connect(self._mark_advanced_dirty)
        self.angular_deflection_auto.toggled.connect(self._mark_advanced_dirty)

    def _step_settings_apply(self) -> bool:
        """False while the loaded STL model is shown: STEP meshing settings do nothing."""
        return not (self._loaded_format == "stl" and self._current_paths() == self._loaded_paths)

    def _sync_format_controls(self) -> None:
        step = self._step_settings_apply()
        if step == self._step_controls_enabled:
            return
        self._step_controls_enabled = step
        for widget in self._step_only_widgets:
            widget.setEnabled(step)
            widget.setToolTip(self._step_only_tooltips[widget] if step else STL_ONLY_TOOLTIP)
        if step:
            self._sync_mesh_controls()

    def _sync_mesh_controls(self, *_args: object) -> None:
        mesh_auto = self.mesh_deflection_auto.isChecked()
        angular_auto = self.angular_deflection_auto.isChecked()
        step = self._step_settings_apply()
        self.mesh_deflection.setEnabled(step and not mesh_auto)
        self.angular_deflection.setEnabled(step and not angular_auto)
        # The quality preset is the Auto mesh deflection; an Auto angle follows it.
        self.mesh_quality.setEnabled(step and mesh_auto)
        if angular_auto:
            # Show the angle the preset will use. The value is ignored while Auto is checked.
            preset_angle = resolve_angular_deflection(
                "auto",
                mesh_deflection=(
                    self.mesh_quality.currentData() if mesh_auto else AUTO_MESH_DEFLECTION
                ),
            )
            with QtCore.QSignalBlocker(self.angular_deflection):
                self.angular_deflection.setValue(preset_angle)

    def _mark_advanced_dirty(self, *_args: object) -> None:
        if self._bulk_component_change:
            return
        # An invalid axis map is reported, and blocks Run, as soon as it is chosen.
        self._refresh_validation()
        self._emit_preview_request()

    def _on_components_changed(self, *_args: object) -> None:
        if self._bulk_component_change:
            return
        self._sync_pending_state()
        self._emit_preview_request()

    @property
    def components_pending(self) -> bool:
        """Whether the checked components or mode differ from the loaded model."""
        if self._applied_components is None or not self._component_checkboxes:
            return False
        selected = {
            int(box.property("component_index"))
            for box in self._component_checkboxes
            if box.isChecked()
        }
        if selected != self._applied_components:
            return True
        # The mode only changes the geometry when some component is unchecked.
        mode = self.step_component_mode.currentData()
        return mode != self._applied_component_mode and len(selected) < len(
            self._component_checkboxes
        )

    def _sync_component_pending(self) -> None:
        self._sync_pending_state()

    def _sync_pending_state(self, *_args: object) -> None:
        """Show each section's pending changes; every Apply & Reload applies all of them."""
        setup = self.setup_pending
        advanced = self.advanced_pending
        components = self.components_pending
        self._advanced_dirty = advanced
        apply_enabled = (setup or advanced or components) and self.can_reload_model()
        run_label = self._run_label()
        tooltip = (
            SECTIONS_APPLY_BUTTON_TOOLTIP if run_label == "Run Sections" else APPLY_BUTTON_TOOLTIP
        )

        self.setup_status.setText(f"Unit changes will apply on the next {run_label}")
        for widget in (self.setup_pending_box, self.setup_status, self.setup_apply_button):
            widget.setVisible(setup)
        self.setup_apply_button.setEnabled(apply_enabled)
        self.setup_apply_button.setToolTip(tooltip)

        subtract = self.step_component_mode.currentData() == "subtract"
        self.component_status.setText(
            COMPONENT_PENDING_SUBTRACT_TEXT if subtract else COMPONENT_PENDING_TEXT
        )
        self.component_status.setVisible(components)
        self.component_apply_button.setEnabled(apply_enabled)
        self.component_apply_button.setToolTip(tooltip)
        self._set_emphasis(self.component_apply_button, components)
        toggle = self._section_toggles.get("Components")
        if toggle is not None:
            toggle.setText("Components · changes pending" if components else "Components")

        self.advanced_status.setText(f"Changes will apply on the next {run_label}")
        self.advanced_status.setVisible(advanced)
        self.apply_advanced_button.setEnabled(apply_enabled)
        self._set_emphasis(self.apply_advanced_button, advanced)
        self.apply_advanced_button.setToolTip(
            tooltip
            if self._model_loaded
            else "Load a model before reloading it with Advanced settings."
        )
        toggle = self._section_toggles.get("Advanced")
        if toggle is not None:
            toggle.setText("Advanced · changes pending" if advanced else "Advanced")

    @staticmethod
    def _set_emphasis(button: QtWidgets.QPushButton, emphasis: bool) -> None:
        if bool(button.property("emphasis")) == emphasis:
            return
        button.setProperty("emphasis", emphasis)
        button.style().unpolish(button)
        button.style().polish(button)

    def _set_advanced_dirty(self, dirty: bool) -> None:
        """Record the current values as applied (``False``), then show what is pending."""
        if not dirty:
            self._applied_setup = self._setup_values()
            self._applied_advanced = self._advanced_values()
        self._sync_pending_state()

    def _section(self, parent: QtWidgets.QVBoxLayout, title: str) -> QtWidgets.QFormLayout:
        box = QtWidgets.QGroupBox(title)
        form = QtWidgets.QFormLayout(box)
        self._configure_form_layout(form, margins=(CARD_INSET, 2, CARD_INSET, CARD_INSET))
        parent.addWidget(box)
        return form

    def _collapsible_widget(self, parent: QtWidgets.QVBoxLayout, title: str) -> QtWidgets.QWidget:
        right_arrow, down_arrow = disclosure_arrow_image_urls()
        section = QtWidgets.QWidget()
        section.setObjectName("collapsibleSection")
        section_layout = QtWidgets.QVBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(0)

        toggle = QtWidgets.QToolButton(section)
        toggle.setText(title)
        toggle.setCheckable(True)
        toggle.setChecked(False)
        toggle.setObjectName("sectionToggle")
        toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setArrowType(QtCore.Qt.ArrowType.NoArrow)
        toggle.setIcon(QtGui.QIcon(right_arrow))
        toggle.setIconSize(QtCore.QSize(10, 10))
        toggle.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        content = QtWidgets.QGroupBox(section)
        content.setObjectName("sectionContent")
        content.setVisible(False)
        self._section_toggles[title] = toggle

        def sync_collapsed_state(checked: bool) -> None:
            toggle.setIcon(QtGui.QIcon(down_arrow if checked else right_arrow))
            content.setVisible(checked)

        toggle.toggled.connect(sync_collapsed_state)
        section_layout.addWidget(toggle)
        section_layout.addWidget(content)
        parent.addWidget(section)
        return content

    def _collapsible(self, parent: QtWidgets.QVBoxLayout, title: str) -> QtWidgets.QFormLayout:
        content = self._collapsible_widget(parent, title)
        form = QtWidgets.QFormLayout(content)
        self._configure_form_layout(form, margins=(CARD_INSET, 10, CARD_INSET, CARD_INSET))
        return form

    def _sweep_grid(
        self, first_label: str, second_label: str
    ) -> tuple[
        QtWidgets.QWidget,
        tuple[FlexibleDoubleSpinBox, FlexibleDoubleSpinBox, FlexibleDoubleSpinBox],
        tuple[FlexibleDoubleSpinBox, FlexibleDoubleSpinBox, FlexibleDoubleSpinBox],
    ]:
        widget = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(GRID_GAP)
        grid.setVerticalSpacing(ROW_GAP)
        for column, text in enumerate(("Start", "End", "Step"), start=1):
            grid.addWidget(self._column_heading(text), 0, column)
        first = self._sweep_row(grid, 1, first_label)
        second = self._sweep_row(grid, 2, second_label)
        grid.setColumnStretch(0, 0)
        for column in (1, 2, 3):
            grid.setColumnStretch(column, 1)
        return widget, first, second

    def _sweep_row(
        self, grid: QtWidgets.QGridLayout, row: int, label: str
    ) -> tuple[FlexibleDoubleSpinBox, FlexibleDoubleSpinBox, FlexibleDoubleSpinBox]:
        grid.addWidget(self._grid_label(label), row, 0)
        fields = (self._number(0.0), self._number(0.0), self._number(1.0))
        for column, field in enumerate(fields, start=1):
            field.setSuffix("°")
            grid.addWidget(field, row, column)
            field.valueChanged.connect(self._emit_preview_request)
            field.valueChanged.connect(self._sync_sweep_inputs)
            field.valueChanged.connect(self._refresh_validation)
        return fields

    def _vector_inputs(
        self,
    ) -> tuple[
        QtWidgets.QWidget,
        tuple[FlexibleDoubleSpinBox, FlexibleDoubleSpinBox, FlexibleDoubleSpinBox],
    ]:
        widget = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(GRID_GAP)
        grid.setVerticalSpacing(ROW_GAP)
        grid.addWidget(self._grid_label("Direction"), 1, 0)
        fields = (self._number(1.0), self._number(0.0), self._number(0.0))
        for column, (label, field) in enumerate(zip(("X", "Y", "Z"), fields, strict=True), start=1):
            field.setSingleStep(0.1)
            grid.addWidget(self._column_heading(label), 0, column)
            grid.addWidget(field, 1, column)
            grid.setColumnStretch(column, 1)
            field.valueChanged.connect(self._emit_preview_request)
            field.valueChanged.connect(self._refresh_validation)
        return widget, fields

    def _number(self, value: float) -> FlexibleDoubleSpinBox:
        field = FlexibleDoubleSpinBox()
        field.setRange(-1.0e6, 1.0e6)
        field.setDecimals(6)
        field.setSingleStep(1.0)
        field.setValue(value)
        field.setMinimumWidth(60)
        return field

    def _axis_combo(self, default: str) -> PanelComboBox:
        combo = PanelComboBox()
        combo.setMinimumWidth(56)
        combo.setMinimumContentsLength(2)
        combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for axis in AXIS_CHOICES:
            combo.addItem(axis.upper(), axis)
        combo.setCurrentIndex(combo.findData(default))
        return combo

    def _add_row(
        self,
        form: QtWidgets.QFormLayout,
        text: str,
        field: QtWidgets.QWidget | QtWidgets.QLayout,
    ) -> QtWidgets.QLabel:
        label = self._field_label(text, LABEL_WIDTH)
        form.addRow(label, field)
        return label

    @staticmethod
    def _flow_angle_field(tooltip: str) -> FlexibleDoubleSpinBox:
        field = FlexibleDoubleSpinBox()
        field.setRange(-360.0, 360.0)
        field.setDecimals(3)
        field.setSingleStep(0.5)
        field.setSuffix("°")
        field.setValue(0.0)
        field.setToolTip(wrap_tooltip(tooltip))
        return field

    @staticmethod
    def _labelled_row(text: str, field: QtWidgets.QWidget) -> QtWidgets.QHBoxLayout:
        """A single label/field row outside a form, aligned with the form columns."""
        # A one-row QFormLayout inside a widget that starts hidden can lay its label
        # column out at zero width on Windows; a plain row has no such special case.
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(FIELD_GAP)
        row.addWidget(ControlPanel._field_label(text, LABEL_WIDTH))
        row.addWidget(field, 1)
        return row

    @staticmethod
    def _grid_label(text: str) -> QtWidgets.QLabel:
        """Row label for grids, sized so its fields line up with form fields."""
        return ControlPanel._field_label(text, LABEL_WIDTH + FIELD_GAP - GRID_GAP)

    @staticmethod
    def _field_label(text: str, width: int) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("fieldLabel")
        label.setFixedWidth(width)
        # Span the control height so the text centres on the field beside it.
        label.setMinimumHeight(CONTROL_HEIGHT)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
        return label

    @staticmethod
    def _column_heading(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("subheadingLabel")
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        return label

    @staticmethod
    def _subheading(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("subheadingLabel")
        return label

    @staticmethod
    def _analysis_button(text: str, tooltip: str) -> QtWidgets.QToolButton:
        button = QtWidgets.QToolButton()
        button.setObjectName("analysisButton")
        button.setText(text)
        button.setToolTip(tooltip)
        button.setCheckable(True)
        button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        return button

    def _check(self, text: str, checked: bool) -> QtWidgets.QCheckBox:
        checkbox = QtWidgets.QCheckBox(text)
        checkbox.setChecked(checked)
        return checkbox

    @staticmethod
    def _configure_form_layout(
        form: QtWidgets.QFormLayout,
        *,
        margins: tuple[int, int, int, int],
    ) -> None:
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(
            QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter
        )
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setVerticalSpacing(ROW_GAP)
        form.setHorizontalSpacing(FIELD_GAP)
        form.setContentsMargins(*margins)
