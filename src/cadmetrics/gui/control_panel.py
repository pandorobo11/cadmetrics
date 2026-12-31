from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.coordinates import AXIS_CHOICES, parse_axis_map
from cadmetrics.gui.gui_formatters import (
    component_display_groups,
    format_file_selection,
    model_details,
    wrap_tooltip,
)
from cadmetrics.gui.gui_types import OperationState
from cadmetrics.gui.jobs import AnalysisMode, AttitudeInputMode, CalculationRequest, GuiModelPath
from cadmetrics.gui.panel_widgets import (
    CaptionedField,
    FittedScrollArea,
    FlexibleDoubleSpinBox,
    PanelComboBox,
    PanelSpinBox,
    PathLineEdit,
    ScientificDoubleSpinBox,
    SegmentedControl,
    SweepAxisInput,
    refresh_style,
)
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
    StepComponentMode,
    resolve_angular_deflection,
)
from cadmetrics.sweep import MAX_SWEEP_COMBINATIONS
from cadmetrics.types import ModelData

UNIT_OPTIONS = ["auto", "m", "mm", "cm", "in", "ft"]
OUTPUT_UNIT_OPTIONS = ["m", "mm", "cm", "in", "ft"]
# Long component lists get a filter field; short ones fit without it.
COMPONENT_FILTER_MIN_COUNT = 9
APPLY_BUTTON_TEXT = "Update 3D View"
APPLY_BUTTON_TOOLTIP = wrap_tooltip(
    "Load the model again with these changes, which clears the results. Run also applies them."
)
NO_COMPONENTS_TEXT = "Load a multi-solid STEP file to choose its components."
EMPTY_FILE_MESSAGE = "Select one or more model files."
AXIS_MAP_MESSAGE = "Axis map must use each model axis (X, Y, Z) exactly once."
STL_ONLY_TOOLTIP = "STEP only: an STL model is already a mesh, so this setting does not apply."
SUPERSONIC_ONLY_TOOLTIP = wrap_tooltip(
    "Applies above Mach 1 (supersonic area rule), where the planes are cut at each roll "
    "angle. Set Mach above 1 to use it."
)
# One label column for the settings so all fields share a left edge.
LABEL_WIDTH = 112
FIELD_GAP = 10  # Between a label and its field.
GRID_GAP = 6  # Between fields in a row.
ROW_GAP = 6
PAGE_INSET = 14
CONTROL_HEIGHT = 34  # Matches the stylesheet's input and button height.

ATTITUDE_TAB, COMPONENTS_TAB, SETTINGS_TAB = range(3)


class ControlPanel(QtWidgets.QWidget):
    calculation_requested = QtCore.Signal(object)
    model_reload_requested = QtCore.Signal(object)
    cancel_requested = QtCore.Signal()
    request_changed = QtCore.Signal(object)
    # (checked component indexes, component mode), or None when there is nothing to pick.
    component_selection_changed = QtCore.Signal(object)
    # Component index under the pointer in the list, or None.
    component_hovered = QtCore.Signal(object)
    # "projection" or "sections"
    analysis_changed = QtCore.Signal(str)
    # Whether some settings are not in the loaded model yet.
    pending_changed = QtCore.Signal(bool)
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
        self._model_loaded = False
        # Model settings the loaded model was read with.
        self._applied_settings: tuple[object, ...] | None = None
        # The settings of the load or run in progress, until its model is in the 3D view.
        self._requested_settings: tuple[object, ...] | None = None
        # Format and files of the loaded model, for STEP-only settings.
        self._loaded_format: str | None = None
        self._loaded_paths: tuple[Path, ...] = ()
        self._last_directory = ""
        self._step_controls_enabled = True
        self._bulk_component_change = False
        self._busy = False
        self.setMinimumWidth(380)
        self.setMaximumWidth(540)
        self.setObjectName("controlPanel")
        self._build()
        self.set_busy(OperationState.IDLE)
        self._refresh_validation()

    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        self.tabs = QtWidgets.QTabBar()
        self.tabs.setObjectName("panelTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(QtCore.Qt.TextElideMode.ElideNone)
        tab_row = QtWidgets.QWidget()
        tab_row.setObjectName("panelTabRow")
        tab_layout = QtWidgets.QHBoxLayout(tab_row)
        tab_layout.setContentsMargins(PAGE_INSET, 0, PAGE_INSET, 0)
        tab_layout.addWidget(self.tabs)
        tab_layout.addStretch(1)
        root.addWidget(tab_row)
        tab_line = QtWidgets.QFrame()
        tab_line.setObjectName("panelTabLine")
        tab_line.setFixedHeight(1)
        root.addWidget(tab_line)
        self.pages = QtWidgets.QStackedWidget()
        self.scroll_area = self._scroll_page(self._build_calculation_page())
        self.settings_scroll = self._scroll_page(self._build_settings_page())
        for title, page in (
            ("Attitude", self.scroll_area),
            ("Components", self._build_components_page()),
            ("Model settings", self.settings_scroll),
        ):
            self.tabs.addTab(title)
            self.pages.addWidget(page)
        root.addWidget(self.pages, 1)
        root.addWidget(self._build_pending_bar())
        self._build_details_popup()
        self._connect()

    def _build_header(self) -> QtWidgets.QWidget:
        """The calculation, the model, and Run, which stay visible above every tab."""
        header = QtWidgets.QWidget()
        header.setObjectName("panelHeader")
        layout = QtWidgets.QVBoxLayout(header)
        layout.setContentsMargins(PAGE_INSET, 10, PAGE_INSET, 6)
        layout.setSpacing(4)
        self.analysis = SegmentedControl()
        self.projection_mode_button = self.analysis.addItem(
            "Projected area", "projection", "Projected area for a sweep of attitudes."
        )
        self.sections_mode_button = self.analysis.addItem(
            "Sections",
            "sections",
            "Cross-sectional area distribution along X, for area-rule studies.",
        )
        layout.addWidget(self.analysis)
        layout.addSpacing(6)

        self.file_edit = PathLineEdit()
        self.file_edit.setObjectName("modelField")
        self.file_edit.setAccessibleName("File")
        self.file_edit.setPlaceholderText("STL or STEP file(s)")
        self.browse_button = QtWidgets.QPushButton("Open…")
        self.browse_button.setObjectName("secondaryButton")
        self.browse_button.setToolTip("Choose one or more STL or STEP files.")
        file_row = QtWidgets.QHBoxLayout()
        file_row.setSpacing(8)
        file_row.addWidget(self.file_edit, 1)
        file_row.addWidget(self.browse_button)
        layout.addLayout(file_row)
        self.model_summary = QtWidgets.QLabel("No model loaded")
        self.model_summary.setObjectName("modelSummaryLabel")
        self.details_button = QtWidgets.QToolButton()
        self.details_button.setObjectName("linkButton")
        self.details_button.setText("Details")
        self.details_button.setToolTip("Show bounds, mesh size, and warnings of the loaded model.")
        self.details_button.setEnabled(False)
        summary_row = QtWidgets.QHBoxLayout()
        summary_row.addWidget(self.model_summary, 1)
        summary_row.addWidget(self.details_button)
        layout.addLayout(summary_row)
        layout.addSpacing(4)

        self.run_button = QtWidgets.QPushButton("Run")
        self.run_button.setObjectName("primaryButton")
        self.cancel_button = QtWidgets.QPushButton("Cancel")
        self.cancel_button.setObjectName("dangerButton")
        run_row = QtWidgets.QHBoxLayout()
        run_row.setSpacing(8)
        run_row.addWidget(self.run_button, 2)
        run_row.addWidget(self.cancel_button, 1)
        layout.addLayout(run_row)
        # Keeps one line free, so a message does not move the tabs under the pointer.
        status = QtWidgets.QWidget()
        status.setMinimumHeight(20)
        status_layout = QtWidgets.QVBoxLayout(status)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        self.operation_label = QtWidgets.QLabel()
        self.operation_label.setObjectName("operationLabel")
        self.operation_label.setVisible(False)
        self.validation_label = QtWidgets.QLabel()
        self.validation_label.setObjectName("validationMessageLabel")
        self.validation_label.setVisible(False)
        for label in (self.operation_label, self.validation_label):
            label.setWordWrap(True)
            status_layout.addWidget(label)
        layout.addWidget(status)
        return header

    def _build_calculation_page(self) -> QtWidgets.QWidget:
        page, layout = self._page()
        self.attitude_box = QtWidgets.QWidget()
        attitude = QtWidgets.QVBoxLayout(self.attitude_box)
        attitude.setContentsMargins(0, 0, 0, 0)
        attitude.setSpacing(12)
        self.attitude_mode = SegmentedControl()
        self.attitude_mode.addItem("Alpha / Beta", "alpha_beta", "Angle of attack and sideslip.")
        self.attitude_mode.addItem("Roll / Pitch", "roll_pitch", "Roll and pitch angles.")
        self.attitude_mode.addItem("Vector", "vector", "One direction, given as X, Y, and Z.")
        attitude.addWidget(self.attitude_mode)
        self.alpha = SweepAxisInput("Alpha", range_end=90.0, range_step=15.0)
        self.beta = SweepAxisInput("Beta", range_end=10.0, range_step=5.0)
        self.roll = SweepAxisInput("Roll", range_end=90.0, range_step=15.0)
        self.pitch = SweepAxisInput("Pitch", range_end=90.0, range_step=15.0)
        self._sweep_axes: dict[AttitudeInputMode, tuple[SweepAxisInput, SweepAxisInput]] = {
            "alpha_beta": (self.alpha, self.beta),
            "roll_pitch": (self.roll, self.pitch),
        }
        for axes in self._sweep_axes.values():
            for axis in axes:
                attitude.addWidget(axis)
        self.vector_group, self.vector_fields = self._vector_inputs()
        attitude.addWidget(self.vector_group)
        layout.addWidget(self.attitude_box)

        self.sections_box = QtWidgets.QWidget()
        sections = QtWidgets.QVBoxLayout(self.sections_box)
        sections.setContentsMargins(0, 0, 0, 0)
        sections.setSpacing(12)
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
            wrap_tooltip(
                "Number of equally spaced roll angles around the flow; the wave drag is averaged "
                "over them."
            )
        )
        self.section_symmetric = self._check("Mirror-symmetric about XZ", False)
        self.section_symmetric.setToolTip(
            "Left and right halves are mirror images: calculate about half the roll angles."
        )
        self._theta_count_tooltip = self.theta_count.toolTip()
        self._section_symmetric_tooltip = self.section_symmetric.toolTip()
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(FIELD_GAP)
        grid.setVerticalSpacing(12)
        for index, (text, field) in enumerate(
            (
                ("Sections", self.section_count),
                ("Mach", self.mach),
                ("Alpha", self.section_alpha),
                ("Beta", self.section_beta),
                ("Roll angles", self.theta_count),
            )
        ):
            grid.addWidget(CaptionedField(text, field), index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        sections.addLayout(grid)
        sections.addWidget(self.section_symmetric)
        self.section_case_count = QtWidgets.QLabel()
        self.section_case_count.setObjectName("axisNote")
        sections.addWidget(self.section_case_count)
        self.sections_box.setVisible(False)
        layout.addWidget(self.sections_box)
        layout.addStretch(1)
        return page

    def _build_components_page(self) -> QtWidgets.QWidget:
        page, layout = self._page()
        layout.setSpacing(8)
        self.component_summary = QtWidgets.QLabel(NO_COMPONENTS_TEXT)
        self.component_summary.setObjectName("axisNote")
        self.component_summary.setWordWrap(True)
        self.component_all_button = self._link_button("All", "Check every listed component.")
        self.component_none_button = self._link_button("None", "Clear every listed component.")
        summary_row = QtWidgets.QHBoxLayout()
        summary_row.addWidget(self.component_summary, 1)
        summary_row.addWidget(self.component_all_button)
        summary_row.addWidget(self.component_none_button)
        layout.addLayout(summary_row)
        self.component_detail = QtWidgets.QWidget()
        detail = QtWidgets.QVBoxLayout(self.component_detail)
        detail.setContentsMargins(0, 0, 0, 0)
        detail.setSpacing(8)
        self.component_filter = QtWidgets.QLineEdit()
        self.component_filter.setPlaceholderText("Filter components")
        self.component_filter.setClearButtonEnabled(True)
        self.component_filter.setToolTip("Show only components whose name contains this text.")
        self.component_filter.setVisible(False)
        detail.addWidget(self.component_filter)
        component_list = QtWidgets.QWidget()
        component_list.setObjectName("componentListContent")
        self.component_list_layout = QtWidgets.QVBoxLayout(component_list)
        self.component_list_layout.setContentsMargins(0, 0, 0, 0)
        self.component_list_layout.setSpacing(2)
        self.component_scroll = FittedScrollArea()
        self.component_scroll.setObjectName("componentList")
        self.component_scroll.setWidgetResizable(True)
        self.component_scroll.setMinimumHeight(80)
        self.component_scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.component_scroll.setWidget(component_list)
        detail.addWidget(self.component_scroll)
        self.component_hint = QtWidgets.QLabel(
            "Point at a component to highlight it in the 3D view; "
            "double-click a part there to toggle it."
        )
        self.component_hint.setObjectName("fieldHint")
        self.component_hint.setWordWrap(True)
        detail.addWidget(self.component_hint)
        self.step_component_mode = SegmentedControl()
        self.step_component_mode.addItem(
            "Exclude", "filter", "Unchecked components are left out of the measurement."
        )
        self.step_component_mode.addItem(
            "Subtract",
            "subtract",
            "Unchecked components are cut away from the checked ones, which can expose new "
            "surfaces.",
        )
        detail.addWidget(CaptionedField("Unchecked components", self.step_component_mode))
        layout.addWidget(self.component_detail)
        layout.addStretch(1)
        self.component_detail.setVisible(False)
        return page

    def _build_settings_page(self) -> QtWidgets.QWidget:
        page, layout = self._page()
        form = self._form()
        layout.addLayout(form)
        self.input_unit = PanelComboBox()
        self.input_unit.addItems(UNIT_OPTIONS)
        self._add_row(form, "Input unit", self.input_unit)
        self.output_unit = PanelComboBox()
        self.output_unit.addItems(OUTPUT_UNIT_OPTIONS)
        self._add_row(form, "Output unit", self.output_unit)
        self.axis_x = self._axis_combo("x")
        self.axis_y = self._axis_combo("y")
        self.axis_z = self._axis_combo("z")
        # X/Y/Z sit above the combos so they keep room for "-Z" in a narrow panel.
        axis_widget = QtWidgets.QWidget()
        axis_grid = QtWidgets.QGridLayout(axis_widget)
        axis_grid.setContentsMargins(0, 0, 0, 0)
        axis_grid.setHorizontalSpacing(GRID_GAP)
        axis_grid.setVerticalSpacing(2)
        axis_label = self._field_label("Axis map", LABEL_WIDTH + FIELD_GAP - GRID_GAP)
        axis_label.setToolTip(
            wrap_tooltip(
                "Choose which model axis becomes cadmetrics X, Y, and Z. "
                "Use a minus sign for a reversed axis."
            )
        )
        axis_grid.addWidget(axis_label, 1, 0)
        for column, (label, combo) in enumerate(
            (("X", self.axis_x), ("Y", self.axis_y), ("Z", self.axis_z)), start=1
        ):
            axis_grid.addWidget(self._column_heading(label), 0, column)
            axis_grid.addWidget(combo, 1, column)
            axis_grid.setColumnStretch(column, 1)
            combo.setAccessibleName(f"Axis map {label}")
        form.addRow(axis_widget)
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
        self._add_row(form, "Mesh quality", self.mesh_quality)
        self.step_metrics = PanelComboBox()
        self.step_metrics.addItem("B-Rep (default)", "brep")
        self.step_metrics.addItem("Mesh", "mesh")
        self._add_row(form, "STEP metrics", self.step_metrics)

        self.tolerances_toggle = QtWidgets.QToolButton()
        self.tolerances_toggle.setObjectName("sectionToggle")
        self.tolerances_toggle.setText("Mesh and base tolerances")
        self.tolerances_toggle.setCheckable(True)
        self.tolerances_toggle.setToolButtonStyle(
            QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.tolerances_toggle.setIconSize(QtCore.QSize(10, 10))
        layout.addWidget(self.tolerances_toggle)
        self.tolerances_box = QtWidgets.QWidget()
        tolerances = self._form(self.tolerances_box)
        layout.addWidget(self.tolerances_box)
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
        self._add_row(
            tolerances,
            "Mesh deflection",
            self._auto_row(self.mesh_deflection, self.mesh_deflection_auto),
        )
        self.angular_deflection = FlexibleDoubleSpinBox()
        self.angular_deflection.setRange(1.0e-6, 1.0)
        self.angular_deflection.setValue(DEFAULT_ANGULAR_DEFLECTION)
        self.angular_deflection.setToolTip("Maximum angle between tessellation facets, in radians.")
        self.angular_deflection_auto = self._check("Auto", True)
        self._add_row(
            tolerances,
            "Angular deflection",
            self._auto_row(self.angular_deflection, self.angular_deflection_auto),
        )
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
        self._add_row(tolerances, "Base tolerance", self.base_tolerance)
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
        layout.addStretch(1)
        self._show_tolerances(False)
        return page

    def _build_pending_bar(self) -> QtWidgets.QWidget:
        """Changes the 3D view does not show. Below the tabs, so it never moves them."""
        self.pending_bar = QtWidgets.QWidget()
        self.pending_bar.setObjectName("pendingBar")
        layout = QtWidgets.QHBoxLayout(self.pending_bar)
        layout.setContentsMargins(PAGE_INSET, 8, PAGE_INSET, 8)
        self.pending_label = QtWidgets.QLabel()
        self.pending_label.setObjectName("pendingLabel")
        self.pending_label.setWordWrap(True)
        self.apply_button = QtWidgets.QPushButton(APPLY_BUTTON_TEXT)
        self.apply_button.setObjectName("applyButton")
        self.apply_button.setToolTip(APPLY_BUTTON_TOOLTIP)
        layout.addWidget(self.pending_label, 1)
        layout.addWidget(self.apply_button)
        self.pending_bar.setVisible(False)
        return self.pending_bar

    def _build_details_popup(self) -> None:
        self.details_popup = QtWidgets.QFrame(self, QtCore.Qt.WindowType.Popup)
        self.details_popup.setObjectName("detailsPopup")
        layout = QtWidgets.QVBoxLayout(self.details_popup)
        layout.setContentsMargins(8, 8, 8, 8)
        self.model_info = QtWidgets.QTextEdit()
        self.model_info.setReadOnly(True)
        self.model_info.setAccessibleName("Model details")
        layout.addWidget(self.model_info)

    def _connect(self) -> None:
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        # An error is spelled out below Run only while its field is on another tab.
        self.tabs.currentChanged.connect(self._refresh_validation)
        self.analysis.currentIndexChanged.connect(self._on_analysis_changed)
        self.file_edit.focus_changed.connect(self._sync_file_text)
        self.file_edit.textChanged.connect(self._emit_preview_request)
        self.file_edit.textChanged.connect(self._refresh_validation)
        self.file_edit.returnPressed.connect(self._reload_from_edit)
        self.browse_button.clicked.connect(self._browse)
        self.details_button.clicked.connect(self._show_details)
        self.run_button.clicked.connect(self._run_calculation)
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.apply_button.clicked.connect(self._apply_model_changes)

        self.attitude_mode.currentIndexChanged.connect(self._sync_attitude_controls)
        calculation_inputs = [self.attitude_mode.currentIndexChanged]
        for axes in self._sweep_axes.values():
            calculation_inputs += [axis.changed for axis in axes]
        calculation_inputs += [field.valueChanged for field in self.vector_fields]
        section_inputs = [
            self.section_count.valueChanged,
            self.theta_count.valueChanged,
            self.mach.valueChanged,
            self.section_alpha.valueChanged,
            self.section_beta.valueChanged,
            self.section_symmetric.toggled,
        ]
        for signal in section_inputs:
            signal.connect(self._sync_section_controls)
        for signal in (*calculation_inputs, *section_inputs):
            signal.connect(self._emit_preview_request)
            signal.connect(self._refresh_validation)

        self.component_filter.textChanged.connect(self._apply_component_filter)
        self.component_all_button.clicked.connect(lambda: self._set_all_components(True))
        self.component_none_button.clicked.connect(lambda: self._set_all_components(False))
        self.step_component_mode.currentIndexChanged.connect(self._on_components_changed)
        self.step_component_mode.currentIndexChanged.connect(self._emit_component_selection)

        self.tolerances_toggle.toggled.connect(self._show_tolerances)
        self.mesh_deflection_auto.toggled.connect(self._sync_mesh_controls)
        self.angular_deflection_auto.toggled.connect(self._sync_mesh_controls)
        self.mesh_quality.currentIndexChanged.connect(self._sync_mesh_controls)
        for signal in (
            self.input_unit.currentIndexChanged,
            self.output_unit.currentIndexChanged,
            self.axis_x.currentIndexChanged,
            self.axis_y.currentIndexChanged,
            self.axis_z.currentIndexChanged,
            self.step_metrics.currentIndexChanged,
            self.mesh_quality.currentIndexChanged,
            self.mesh_deflection.valueChanged,
            self.mesh_deflection_auto.toggled,
            self.angular_deflection.valueChanged,
            self.angular_deflection_auto.toggled,
            self.base_tolerance.valueChanged,
        ):
            signal.connect(self._on_settings_changed)
        self._sync_analysis_controls()
        self._sync_section_controls()
        self._sync_attitude_controls()
        self._sync_mesh_controls()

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
        alpha_start, alpha_end, alpha_step = self.alpha.values()
        beta_start, beta_end, beta_step = self.beta.values()
        roll_start, roll_end, roll_step = self.roll.values()
        pitch_start, pitch_end, pitch_step = self.pitch.values()
        vector_x, vector_y, vector_z = (field.value() for field in self.vector_fields)
        return CalculationRequest(
            file=model_path,
            attitude_mode=self._attitude(),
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
            step_component_mode=self._component_mode(),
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
        return "sections" if self.analysis.currentData() == "sections" else "projection"

    def set_analysis_mode(self, mode: AnalysisMode) -> None:
        self.analysis.setCurrentIndex(self.analysis.findData(mode))

    def _attitude(self) -> AttitudeInputMode:
        mode = self.attitude_mode.currentData()
        return (
            "roll_pitch" if mode == "roll_pitch" else "vector" if mode == "vector" else "alpha_beta"
        )

    def _component_mode(self) -> StepComponentMode:
        return "subtract" if self.step_component_mode.currentData() == "subtract" else "filter"

    def set_busy(self, state: OperationState) -> None:
        busy = state is not OperationState.IDLE
        self._busy = busy
        if state is OperationState.CALCULATING:
            # The model is ready, also when the run could use the loaded one.
            self._accept_requested_settings()
        elif not busy:
            # After a failed load, the changes are still not in the 3D view.
            self._requested_settings = None
        for widget in (
            self.file_edit,
            self.browse_button,
            self.input_unit,
            self.output_unit,
            self.attitude_box,
            self.sections_box,
            self.analysis,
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
        self.model_info.setHtml(_details_table(model_details(model)))
        self.details_button.setEnabled(True)
        warnings = len(model.warnings)
        self.details_button.setText(
            f"{warnings} warning{'s' if warnings != 1 else ''}" if warnings else "Details"
        )
        # Files without a unit are read as the assumed one, so name it.
        parts = [model.source_format.upper()]
        if model.source_format == "stl":
            parts.append(f"read as {model.input_unit}")
        elif model.component_names:
            count = len(model.component_names)
            used = len(model.selected_components) or count
            shown = f"{count}" if used == count else f"{used} of {count}"
            parts.append(f"{shown} component{'s' if count != 1 else ''}")
        parts.append(f"results in {model.output_unit}")
        self.model_summary.setText(" · ".join(parts))
        self.model_summary.setToolTip(str(model.path))
        self._loaded_format = model.source_format
        try:
            self._loaded_paths = self.file_paths
        except ValueError:
            self._loaded_paths = ()
        self._populate_components(model)
        if self._requested_settings is None:
            self.remember_requested_settings()
        self._accept_requested_settings()
        self._refresh_validation()

    def remember_requested_settings(self) -> None:
        """Keep the Model settings a load starts with; the user can edit them while it runs."""
        self._requested_settings = self._settings_values()

    def _accept_requested_settings(self) -> None:
        """Record the requested Model settings as the ones the model uses."""
        if self._requested_settings is not None:
            self._applied_settings = self._requested_settings
            self._requested_settings = None
            self._sync_pending_state()

    def pending_settings_count(self) -> int:
        """Number of Model settings that differ from those of the loaded model."""
        if not self._model_loaded or self._applied_settings is None:
            return 0
        return sum(
            current != applied
            for current, applied in zip(
                self._settings_values(), self._applied_settings, strict=True
            )
        )

    def can_reload_model(self) -> bool:
        """Whether the current inputs can load a model now."""
        return not self._busy and self._model_load_message() is None

    def _settings_values(self) -> tuple[object, ...]:
        """The Model settings as the model load uses them."""
        return (
            self.input_unit.currentText(),
            self.output_unit.currentText(),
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
        self.load_files(tuple(Path(name) for name in names))

    def load_files(self, paths: tuple[Path, ...]) -> None:
        """Load other model files with the current settings."""
        self.set_file_paths(paths)
        self._clear_components()
        self._apply_model_changes()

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
        self.load_files(self.file_paths)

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
        count = 1
        for axis in self._sweep_axes.get(self._attitude(), ()):
            try:
                count *= axis.count()
            except ValueError as exc:
                reason = str(exc).rstrip(".")
                return None, f"Check the {axis.name} sweep: {reason[:1].lower()}{reason[1:]}."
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
        if self.analysis_mode == "sections":
            if self.mach.value() > 1.0 and self.section_symmetric.isChecked():
                if self.theta_count.value() % 2:
                    return "Use an even number of roll angles for a mirror-symmetric model."
                if self.section_beta.value():
                    return "Set Beta to 0 for a mirror-symmetric model."
        elif self._attitude() == "vector":
            if not any(field.value() for field in self.vector_fields):
                return "Vector cannot be (0, 0, 0)."
        else:
            _count, sweep_message = self.sweep_count()
            if sweep_message is not None:
                return sweep_message
        return self._component_message()

    def _refresh_validation(self, *_args: object) -> None:
        if self._bulk_component_change:
            return
        message = self.validation_message()
        marked = self.tabs.currentIndex() == ATTITUDE_TAB and self._has_marked_field()
        self.validation_label.setText("Fix the marked value." if marked else message or "")
        self.validation_label.setVisible(message is not None and not self._busy)
        # An empty file field on a fresh start is a hint, not an error.
        refresh_style(
            self.validation_label,
            "severity",
            "hint" if message == EMPTY_FILE_MESSAGE else "error",
        )
        self._sync_run_button(message is None)
        self.run_button.setEnabled(not self._busy and message is None)
        self._sync_format_controls()
        self._sync_pending_state()

    def _has_marked_field(self) -> bool:
        """Whether the message to show is about an angle that is marked in the Attitude tab."""
        return (
            self.analysis_mode == "projection"
            and self._model_load_message() is None
            and any(axis.problem() for axis in self._sweep_axes.get(self._attitude(), ()))
        )

    def _sync_run_button(self, valid: bool) -> None:
        """Name what Run calculates, such as ``Run 7 directions``."""
        text = "Run"
        if valid and self.analysis_mode == "sections":
            text = f"Run {self.section_count.value():,} sections"
        elif valid:
            count, _message = self.sweep_count()
            if count is not None:
                text = f"Run {count:,} direction{'s' if count != 1 else ''}"
        self.run_button.setText(text)

    def _emit_request(self, signal: QtCore.SignalInstance) -> None:
        try:
            request = self.request()
        except Exception as exc:
            self.error.emit(str(exc))
            return
        self.remember_requested_settings()
        signal.emit(request)

    def _run_calculation(self) -> None:
        self._emit_request(self.calculation_requested)

    def _apply_model_changes(self) -> None:
        self._emit_request(self.model_reload_requested)

    def _show_details(self) -> None:
        self.details_popup.resize(self.width() - 2 * PAGE_INSET, 340)
        self.details_popup.move(
            self.mapToGlobal(
                QtCore.QPoint(
                    PAGE_INSET,
                    self.details_button.mapTo(self, self.details_button.rect().bottomLeft()).y()
                    + 4,
                )
            )
        )
        self.details_popup.show()
        self.model_info.setFocus()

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
        self._sync_tab_titles()
        if len(model.component_names) <= 1:
            self.component_summary.setText(
                "Single STEP component."
                if model.source_format == "step"
                else "Component filters are available for STEP files."
            )
            self._sync_component_controls(False)
            self._emit_component_selection()
            return
        self._show_component_list(True)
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
        self._emit_component_selection()
        self._sync_component_summary()
        self._sync_component_controls(True)

    def _show_component_list(self, visible: bool) -> None:
        self.component_detail.setVisible(visible)
        self.component_all_button.setVisible(visible)
        self.component_none_button.setVisible(visible)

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
        self.component_summary.setText(NO_COMPONENTS_TEXT)
        self._sync_component_controls(False)
        self._emit_component_selection()

    def _clear_component_widgets(self) -> None:
        self._component_checkboxes = []
        self._component_group_labels = []
        self.component_hovered.emit(None)
        self.component_filter.blockSignals(True)
        self.component_filter.clear()
        self.component_filter.blockSignals(False)
        self._show_component_list(False)
        refresh_style(self.component_summary, "invalid", False)
        self._sync_pending_state()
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
        self.component_selection_changed.emit((selected, self._component_mode()))

    def toggle_component(self, index: int) -> bool:
        """Flip one component's checkbox, as if it were clicked in the list."""
        if self._busy:
            return False
        for checkbox in self._component_checkboxes:
            if checkbox.property("component_index") == index:
                self.tabs.setCurrentIndex(COMPONENTS_TAB)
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
            text = f"{selected} of {total} components included."
            self.component_summary.setText(text if selected else f"{text} Check at least one.")
            refresh_style(self.component_summary, "invalid", not selected)
        self._refresh_validation()

    def _sync_component_controls(self, enabled: bool) -> None:
        self.component_all_button.setEnabled(enabled)
        self.component_none_button.setEnabled(enabled)

    def _on_analysis_changed(self, _index: int) -> None:
        self._sync_analysis_controls()
        self.tabs.setCurrentIndex(ATTITUDE_TAB)
        self._refresh_validation()
        self.analysis_changed.emit(self.analysis_mode)
        self._emit_preview_request()

    def _sync_analysis_controls(self) -> None:
        sections = self.analysis_mode == "sections"
        self.attitude_box.setVisible(not sections)
        self.sections_box.setVisible(sections)
        self.run_button.setToolTip(
            "Calculate the cross-sectional area distribution."
            if sections
            else "Calculate the projected area for each direction."
        )
        self.cancel_button.setToolTip(
            "Stop after the current section."
            if sections
            else "Stop the sweep after the current case finishes."
        )
        self._sync_tab_titles()

    def _sync_tab_titles(self) -> None:
        """Name the tabs, with how many components are checked and which tabs have changes."""
        components = "Components"
        if self._component_checkboxes:
            checked = sum(box.isChecked() for box in self._component_checkboxes)
            components += f" {checked}/{len(self._component_checkboxes)}"
        first = "Cutting planes" if self.analysis_mode == "sections" else "Attitude"
        for tab, title, pending in (
            (ATTITUDE_TAB, first, False),
            (COMPONENTS_TAB, components, self.components_pending),
            (SETTINGS_TAB, "Model settings", self.pending_settings_count() > 0),
        ):
            self.tabs.setTabText(tab, f"{title} •" if pending else title)
            self.tabs.setTabToolTip(tab, "Changes are not in the 3D view yet." if pending else "")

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
        refresh_style(self.section_case_count, "invalid", invalid)

    def _sync_attitude_controls(self, *_args: object) -> None:
        mode = self._attitude()
        for axes_mode, axes in self._sweep_axes.items():
            for axis in axes:
                axis.setVisible(axes_mode == mode)
        self.vector_group.setVisible(mode == "vector")

    def _show_tolerances(self, visible: bool) -> None:
        right_arrow, down_arrow = disclosure_arrow_image_urls()
        self.tolerances_toggle.setIcon(QtGui.QIcon(down_arrow if visible else right_arrow))
        self.tolerances_box.setVisible(visible)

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

    def _on_settings_changed(self, *_args: object) -> None:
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
        return self._component_mode() != self._applied_component_mode and len(selected) < len(
            self._component_checkboxes
        )

    def _sync_pending_state(self) -> None:
        """Show how many changes the 3D view does not have, and where they are."""
        count = self.pending_settings_count() + int(self.components_pending)
        self.pending_label.setText(
            f"{count} change{'s' if count != 1 else ''} not in the 3D view yet"
        )
        self.pending_bar.setVisible(count > 0)
        self.pending_changed.emit(count > 0)
        self.apply_button.setEnabled(count > 0 and self.can_reload_model())
        self._sync_tab_titles()

    @staticmethod
    def _page() -> tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        page = QtWidgets.QWidget()
        page.setObjectName("panelPage")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(PAGE_INSET, 14, PAGE_INSET, 14)
        layout.setSpacing(12)
        return page, layout

    @staticmethod
    def _scroll_page(page: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
        """Scrolls a page only when the window is too short for it."""
        area = QtWidgets.QScrollArea()
        area.setObjectName("controlScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(page)
        return area

    @staticmethod
    def _auto_row(field: QtWidgets.QWidget, auto: QtWidgets.QCheckBox) -> QtWidgets.QHBoxLayout:
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(field, 1)
        row.addWidget(auto)
        return row

    @staticmethod
    def _link_button(text: str, tooltip: str) -> QtWidgets.QToolButton:
        button = QtWidgets.QToolButton()
        button.setObjectName("linkButton")
        button.setText(text)
        button.setToolTip(tooltip)
        return button

    def _vector_inputs(
        self,
    ) -> tuple[
        QtWidgets.QWidget,
        tuple[FlexibleDoubleSpinBox, FlexibleDoubleSpinBox, FlexibleDoubleSpinBox],
    ]:
        widget = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GRID_GAP)
        fields = (FlexibleDoubleSpinBox(), FlexibleDoubleSpinBox(), FlexibleDoubleSpinBox())
        for text, value, field in zip(("X", "Y", "Z"), (1.0, 0.0, 0.0), fields, strict=True):
            field.setRange(-1.0e6, 1.0e6)
            field.setDecimals(6)
            field.setSingleStep(0.1)
            field.setValue(value)
            field.setMinimumWidth(60)
            row.addWidget(CaptionedField(text, field), 1)
        return widget, fields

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

    def _check(self, text: str, checked: bool) -> QtWidgets.QCheckBox:
        checkbox = QtWidgets.QCheckBox(text)
        checkbox.setChecked(checked)
        # The macOS style otherwise lays it out by the native box, off the other fields' edges.
        checkbox.setAttribute(QtCore.Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        return checkbox

    @staticmethod
    def _form(parent: QtWidgets.QWidget | None = None) -> QtWidgets.QFormLayout:
        form = QtWidgets.QFormLayout()
        if parent is not None:
            parent.setLayout(form)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(
            QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter
        )
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(FIELD_GAP)
        form.setContentsMargins(0, 0, 0, 0)
        return form


def _details_table(rows: list[tuple[str, str]]) -> str:
    cells = "".join(
        f'<tr><td style="color: #5f6b78; padding-right: 14px; white-space: nowrap">{escape(label)}'
        f'</td><td style="white-space: pre-wrap">{escape(value)}</td></tr>'
        for label, value in rows
    )
    return f'<table cellspacing="0" cellpadding="1">{cells}</table>'
