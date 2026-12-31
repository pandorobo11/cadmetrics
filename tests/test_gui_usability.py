"""Reloading, pending changes, live validation, and result-panel ergonomics."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("shapely")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import cadmetrics.gui.pyside_app as pyside_app  # noqa: E402
from cadmetrics.api import inspect_model  # noqa: E402
from cadmetrics.gui.calculation_controller import CalculationController  # noqa: E402
from cadmetrics.gui.control_panel import (  # noqa: E402
    SETTINGS_TAB,
    AXIS_MAP_MESSAGE,
    EMPTY_FILE_MESSAGE,
    STL_ONLY_TOOLTIP,
    ControlPanel,
)
from cadmetrics.gui.gui_formatters import default_export_path, model_details, overlay_content  # noqa: E402
from cadmetrics.gui.display_options import DisplayOptions  # noqa: E402
from cadmetrics.gui.gui_types import ModelLoadKey, OperationState  # noqa: E402
from cadmetrics.gui.jobs import CalculationRequest  # noqa: E402
from cadmetrics.gui.results_chart import ResultsChart  # noqa: E402
from cadmetrics.gui.results_model import DISPLAY_FIELDS, SORT_ROLE  # noqa: E402
from cadmetrics.gui.results_panel import ResultsPanel  # noqa: E402
from cadmetrics.gui.sections_panel import SECTION_DISPLAY_FIELDS, SectionsPanel  # noqa: E402
from cadmetrics.gui.styles import application_stylesheet  # noqa: E402
from cadmetrics.sections import calculate_sections  # noqa: E402
from cadmetrics.sweep import MAX_SWEEP_COMBINATIONS  # noqa: E402
from cadmetrics.types import MeasurementRow, ModelData  # noqa: E402

CUBE = Path(__file__).parent / "data" / "unit_cube.stl"


class _FakeViewer(QtWidgets.QWidget):
    error = QtCore.Signal(str)
    message = QtCore.Signal(str)
    base_face_available = QtCore.Signal(bool)
    newly_exposed_surface_available = QtCore.Signal(bool)
    component_toggle_requested = QtCore.Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.result_calls = []
        self.sections = []
        self.auto_align_enabled = True

    def set_options(self, options) -> None:
        pass

    def set_request(self, request) -> None:
        pass

    def set_model(self, model) -> None:
        pass

    def set_component_selection(self, selection) -> None:
        pass

    def set_highlighted_component(self, index) -> None:
        pass

    def set_result(self, row, request, *, align_camera=False) -> None:
        self.result_calls.append((row, request, align_camera))

    def set_section_mode(self, enabled: bool) -> None:
        pass

    def set_section(self, section) -> None:
        self.sections.append(section)

    def choose_and_save_image(self) -> None:
        pass


@pytest.fixture
def window(qtbot, monkeypatch):
    monkeypatch.setattr(pyside_app, "ModelViewer", _FakeViewer)
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *args: None)
    main_window = pyside_app.MainWindow()
    qtbot.addWidget(main_window)
    return main_window


def _model(path: Path, names: tuple[str, ...] = (), fmt: str = "stl") -> ModelData:
    return ModelData(
        path=path,
        source_format=fmt,
        vertices=np.empty((0, 3), dtype=float),
        faces=np.empty((0, 3), dtype=np.int64),
        input_unit="m",
        output_unit="m",
        volume=1.0,
        surface_area=6.0,
        base_area=1.0,
        is_watertight=True,
        component_names=names,
        selected_components=tuple(range(1, len(names) + 1)),
    )


def _row(alpha: float = 0.0, beta: float = 0.0, area: float = 1.0) -> MeasurementRow:
    return MeasurementRow(
        file="model.stl",
        input_unit="m",
        output_unit="m",
        roll_deg=0.0,
        alpha_deg=alpha,
        beta_deg=beta,
        volume=1.0,
        surface_area=6.0,
        projected_area=area,
        is_watertight=True,
    )


def _panel(qtbot, tmp_path: Path, name: str = "model.stl") -> tuple[ControlPanel, Path]:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    path = tmp_path / name
    path.touch()
    panel.set_file_paths((path,))
    return panel, path


def _loaded_panel(qtbot, tmp_path: Path, name: str = "model.stl", names=()) -> ControlPanel:
    panel, path = _panel(qtbot, tmp_path, name)
    panel.set_model(_model(path, names, fmt=Path(name).suffix.lstrip(".")))
    return panel


# 1. Reloading reads files that changed on disk.


def test_model_load_key_follows_file_modification(tmp_path: Path) -> None:
    path = tmp_path / "model.stl"
    path.write_bytes(b"solid a")
    request = CalculationRequest(file=path)
    first = ModelLoadKey.from_request(request)
    assert first == ModelLoadKey.from_request(request)
    assert first.file_signatures[0] is not None

    path.write_bytes(b"solid overwritten with a longer body")
    assert ModelLoadKey.from_request(request) != first

    # Paths that cannot be read still give a stable key.
    missing = CalculationRequest(file=tmp_path / "missing.stl")
    key = ModelLoadKey.from_request(missing)
    assert key.file_signatures == (None,)
    assert key == ModelLoadKey.from_request(missing)


def test_overwritten_file_and_forced_reload_skip_the_cached_model(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    path = tmp_path / "model.stl"
    path.write_bytes(b"first")
    loads = []

    def fake_load(request):
        loads.append(request)
        return _model(path)

    monkeypatch.setattr("cadmetrics.gui.calculation_controller.load_model_for_request", fake_load)
    controller = CalculationController()
    request = CalculationRequest(file=path)

    def load(**kwargs) -> None:
        controller.load_only(request, **kwargs)
        qtbot.waitUntil(lambda: controller.state is OperationState.IDLE)

    load()
    load()
    assert len(loads) == 1  # Unchanged files reuse the loaded model.

    load(force=True)
    assert len(loads) == 2

    path.write_bytes(b"overwritten with another size")
    load()
    assert len(loads) == 3


def test_reload_action_reads_the_model_again(window, monkeypatch, tmp_path: Path) -> None:
    loads = []
    monkeypatch.setattr(
        window.controller, "load_only", lambda request, **kwargs: loads.append((request, kwargs))
    )
    assert not window.reload_action.isEnabled()

    source = tmp_path / "model.stl"
    source.touch()
    window.controls.set_file_paths((source,))
    assert window.reload_action.isEnabled()
    request = window.controls.request()
    window._request = window._results_request = request
    window._on_results_ready([_row()])
    assert window.results.rows

    window.reload_action.trigger()

    assert len(loads) == 1
    assert loads[0][0].file == source
    assert loads[0][1] == {"force": True}
    assert window.results.rows == []

    for state in OperationState:
        monkeypatch.setattr(type(window.controller), "state", property(lambda _self: state))
        window._on_state_changed(state)
        assert window.reload_action.isEnabled() is (state is OperationState.IDLE)


# 2. Pending component and model setting changes.


def test_unit_changes_are_pending_without_reloading(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path)
    reloads = []
    panel.model_reload_requested.connect(reloads.append)
    assert panel.pending_bar.isHidden()

    panel.output_unit.setCurrentText("mm")
    assert reloads == []
    assert panel.pending_settings_count() == 1
    assert not panel.pending_bar.isHidden()
    assert panel.apply_button.isEnabled()

    panel.output_unit.setCurrentText("m")
    assert panel.pending_bar.isHidden()

    panel.input_unit.setCurrentText("mm")
    panel.apply_button.click()
    assert len(reloads) == 1
    assert reloads[0].input_unit == "mm"
    # The change is in the 3D view when the model arrives, not when it is requested.
    assert not panel.pending_bar.isHidden()
    panel.set_model(_model(tmp_path / "model.stl"))
    assert panel.pending_bar.isHidden()


def test_edits_during_a_load_stay_pending(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path, "model.step")
    panel.output_unit.setCurrentText("mm")
    panel.apply_button.click()
    panel.set_busy(OperationState.LOADING)
    panel.axis_x.setCurrentIndex(panel.axis_x.findData("-x"))
    panel.set_model(_model(tmp_path / "model.step", fmt="step"))
    panel.set_busy(OperationState.IDLE)
    assert panel.pending_settings_count() == 1
    assert panel.apply_button.isEnabled()


def test_changes_stay_pending_after_a_failed_load(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path)
    panel.output_unit.setCurrentText("mm")
    panel.apply_button.click()
    panel.set_busy(OperationState.LOADING)
    panel.set_busy(OperationState.IDLE)
    assert panel.pending_settings_count() == 1


def test_run_with_the_loaded_model_clears_pending_changes(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path)
    panel.output_unit.setCurrentText("mm")
    panel.run_button.click()
    panel.set_busy(OperationState.CALCULATING)
    assert panel.pending_settings_count() == 0


def test_unit_changes_before_a_model_loads_are_not_pending(qtbot, tmp_path: Path) -> None:
    panel, _ = _panel(qtbot, tmp_path)
    panel.output_unit.setCurrentText("mm")
    assert panel.pending_settings_count() == 0
    assert panel.pending_bar.isHidden()


def test_reverting_a_setting_clears_the_pending_state(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path, "model.step")
    original = panel.base_tolerance.value()

    panel.base_tolerance.setValue(1.0e-3)
    assert panel.pending_settings_count() == 1
    assert panel.tabs.tabText(SETTINGS_TAB) == "Model settings •"

    panel.base_tolerance.setValue(original)
    assert panel.pending_settings_count() == 0
    assert panel.pending_bar.isHidden()
    assert panel.tabs.tabText(SETTINGS_TAB) == "Model settings"

    # Settings that the load ignores, such as a deflection under Auto, are not pending.
    panel.mesh_deflection_auto.setChecked(False)
    panel.mesh_deflection.setValue(0.25)
    assert panel.pending_settings_count() == 1
    panel.mesh_deflection_auto.setChecked(True)
    assert panel.pending_settings_count() == 0


def test_apply_button_applies_every_pending_change(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path, "model.step", ("A", "B", "C"))
    reloads = []
    panel.model_reload_requested.connect(reloads.append)

    panel._component_checkboxes[2].setChecked(False)
    panel.axis_x.setCurrentIndex(panel.axis_x.findData("-x"))
    assert panel.pending_label.text() == "2 changes not in the 3D view yet"

    panel.apply_button.click()
    assert len(reloads) == 1
    assert reloads[0].step_components == (1, 2)
    assert reloads[0].axis_map == "-x,y,z"

    panel.set_busy(OperationState.LOADING)
    panel.axis_x.setCurrentIndex(panel.axis_x.findData("x"))
    assert not panel.apply_button.isEnabled()


# 3. Live validation.


def test_sweeps_over_the_combination_limit_are_reported(qtbot, tmp_path: Path) -> None:
    panel, _ = _panel(qtbot, tmp_path)
    panel.alpha.set_values(0.0, 200.0, 1.0)
    panel.beta.set_values(0.0, 100.0, 1.0)

    message = panel.validation_label.text()
    assert "20,301" in message and f"{MAX_SWEEP_COMBINATIONS:,}" in message
    assert not panel.run_button.isEnabled()

    panel.beta.kind.button(0).click()
    assert panel.run_button.text() == "Run 201 directions"
    assert panel.run_button.isEnabled()


def test_sweep_errors_explain_the_reason(qtbot, tmp_path: Path) -> None:
    panel, _ = _panel(qtbot, tmp_path)
    panel.alpha.set_values(10.0, 0.0, 5.0)
    message = panel.validation_message()
    assert "Alpha sweep" in message and "negative" in message
    assert "negative" in panel.alpha.note.text()
    assert not panel.run_button.isEnabled()

    panel.alpha.step.setValue(-5.0)
    assert panel.run_button.isEnabled()
    assert panel.run_button.text() == "Run 3 directions"


def test_duplicate_axis_map_blocks_run_and_reload(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path)
    reloads = []
    panel.model_reload_requested.connect(reloads.append)

    panel.axis_y.setCurrentIndex(panel.axis_y.findData("x"))

    assert panel.validation_label.text() == AXIS_MAP_MESSAGE
    assert panel.validation_label.property("severity") == "error"
    assert not panel.run_button.isEnabled()
    assert panel.pending_settings_count() == 1
    assert not panel.apply_button.isEnabled()
    assert not panel.can_reload_model()
    qtbot.keyClick(panel.file_edit, QtCore.Qt.Key.Key_Return)
    assert reloads == []

    panel.axis_y.setCurrentIndex(panel.axis_y.findData("y"))
    assert panel.run_button.isEnabled()


@pytest.mark.parametrize("alpha_step", [5.0, 0.0], ids=["valid sweep", "invalid sweep"])
def test_enter_in_file_field_loads_the_model_whatever_the_sweep(
    qtbot, tmp_path: Path, alpha_step: float
) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.alpha.set_values(0.0, 10.0, alpha_step)
    path = tmp_path / "typed.stl"
    path.touch()
    requests = []
    panel.model_reload_requested.connect(requests.append)

    panel.file_edit.setText(str(path))
    assert panel.run_button.isEnabled() is (alpha_step > 0.0)
    assert requests == []
    qtbot.keyClick(panel.file_edit, QtCore.Qt.Key.Key_Return)

    assert len(requests) == 1
    assert requests[0].file == path


def test_empty_file_is_a_hint_and_other_problems_are_errors(qtbot, tmp_path: Path) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.setStyleSheet(application_stylesheet())
    label = panel.validation_label
    assert label.text() == EMPTY_FILE_MESSAGE
    assert label.property("severity") == "hint"
    assert not label.isHidden()

    panel.file_edit.setText(str(tmp_path / "missing.stl"))
    assert label.property("severity") == "error"
    panel.file_edit.clear()
    assert label.property("severity") == "hint"
    assert 'QLabel#validationMessageLabel[severity="hint"]' in application_stylesheet()


# 4. Mode- and format-aware controls.


def test_section_roll_angle_controls_explain_and_step_by_two(qtbot, tmp_path: Path) -> None:
    panel, _ = _panel(qtbot, tmp_path)
    panel.sections_mode_button.click()
    assert not panel.theta_count.isEnabled()
    assert "above Mach 1" in panel.theta_count.toolTip()
    assert "above Mach 1" in panel.section_symmetric.toolTip()

    panel.mach.setValue(2.0)
    assert "above Mach 1" not in panel.theta_count.toolTip()
    assert panel.theta_count.singleStep() == 1
    panel.theta_count.setValue(7)
    panel.section_symmetric.setChecked(True)
    assert panel.theta_count.singleStep() == 2
    assert not panel.run_button.isEnabled()

    # Stepping from an odd count snaps onto an adjacent valid even count.
    panel.theta_count.stepBy(1)
    assert panel.theta_count.value() == 8
    assert panel.run_button.isEnabled()
    panel.theta_count.setValue(7)
    panel.theta_count.stepBy(-1)
    assert panel.theta_count.value() == 6
    panel.theta_count.setValue(2)
    panel.theta_count.stepBy(-1)
    assert panel.theta_count.value() == 2


def test_projection_only_annotations_are_disabled_for_sections(qtbot) -> None:
    display = DisplayOptions()
    qtbot.addWidget(display)
    display.set_section_mode(True)
    for checkbox in (display.show_projection_arrow, display.show_centroid):
        assert not checkbox.isEnabled()
        assert "Sections" in checkbox.toolTip()
    display.set_section_mode(False)
    assert display.show_projection_arrow.isEnabled() and display.show_centroid.isEnabled()


def test_step_only_settings_are_disabled_for_a_loaded_stl(qtbot, tmp_path: Path) -> None:
    panel = _loaded_panel(qtbot, tmp_path)
    step_only = (
        panel.step_metrics,
        panel.mesh_quality,
        panel.mesh_deflection,
        panel.mesh_deflection_auto,
        panel.angular_deflection,
        panel.angular_deflection_auto,
    )
    assert not any(widget.isEnabled() for widget in step_only)
    assert panel.step_metrics.toolTip() == STL_ONLY_TOOLTIP
    assert panel.axis_x.isEnabled() and panel.base_tolerance.isEnabled()

    # Another file in the field may be a STEP file: its settings apply again.
    other = tmp_path / "other.step"
    other.touch()
    panel.file_edit.setText(str(other))
    assert panel.step_metrics.isEnabled() and panel.mesh_quality.isEnabled()
    # Auto deflections keep their own fields disabled.
    assert not panel.mesh_deflection.isEnabled()
    assert panel.step_metrics.toolTip() != STL_ONLY_TOOLTIP

    panel.set_model(_model(other, fmt="step"))
    assert panel.step_metrics.isEnabled()


def test_newly_exposed_surface_follows_availability(qtbot) -> None:
    display = DisplayOptions()
    qtbot.addWidget(display)
    checkbox = display.show_newly_exposed_surface
    display.set_newly_exposed_surface_available(True)
    assert checkbox.isEnabled() and checkbox.isChecked()

    # A choice made while available is kept for the next model with such surfaces.
    checkbox.setChecked(False)
    display.set_newly_exposed_surface_available(True)
    assert not checkbox.isChecked()

    display.set_newly_exposed_surface_available(False)
    assert not checkbox.isEnabled() and not checkbox.isChecked()
    # Newly available surfaces are highlighted again automatically.
    display.set_newly_exposed_surface_available(True)
    assert checkbox.isChecked()


def test_browse_starts_in_the_last_directory(qtbot, monkeypatch, tmp_path: Path) -> None:
    panel, path = _panel(qtbot, tmp_path)
    directories = []
    chosen = tmp_path / "nested"
    chosen.mkdir()
    model = chosen / "part.stl"
    model.touch()

    def choose(parent, caption, directory, file_filter):
        directories.append(directory)
        return [str(model)], ""

    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", choose)
    panel._browse()
    panel._browse()
    assert directories == [str(path.parent), str(chosen)]


# 5. Result panels.


def test_results_columns_follow_the_attitude_mode(qtbot) -> None:
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    header = panel.table.horizontalHeader()

    def shown() -> list[str]:
        order = sorted(range(header.count()), key=header.visualIndex)
        return [DISPLAY_FIELDS[c] for c in order if not header.isSectionHidden(c)][:5]

    assert shown() == ["alpha_deg", "beta_deg", "projected_area", "roll_deg", "pitch_deg"]
    panel.set_attitude_mode("roll_pitch")
    assert shown() == ["roll_deg", "pitch_deg", "projected_area", "alpha_deg", "beta_deg"]
    panel.set_attitude_mode("vector")
    assert shown() == ["direction_x", "direction_y", "direction_z", "projected_area", "alpha_deg"]
    # Only the on-screen order changes; the model keeps its columns.
    assert panel.table.model().headerData(1, QtCore.Qt.Orientation.Horizontal) == "Alpha (°)"


@pytest.mark.parametrize("panel_type", [ResultsPanel, SectionsPanel])
def test_stale_banner_is_its_own_row_below_the_toolbar(qtbot, panel_type) -> None:
    panel = panel_type()
    qtbot.addWidget(panel)
    panel.setStyleSheet(application_stylesheet())
    panel.resize(560, 360)
    panel.show()
    if panel_type is ResultsPanel:
        panel.set_rows([_row(a, b, 1.0 + a / 90.0) for a in (0, 15, 30) for b in (0, 10)])
        panel.chart_view_button.click()
    else:
        panel.set_result(calculate_sections(inspect_model(CUBE), section_count=11))
    toolbar = panel.save_button.parentWidget()
    assert panel.stale_label.parentWidget() is panel.stale_banner
    assert panel.stale_banner.parentWidget() is not toolbar

    panel.mark_stale()
    qtbot.wait(10)
    assert not panel.stale_label.isHidden() and not panel.stale_banner.isHidden()
    assert panel.stale_banner.geometry().top() >= toolbar.geometry().bottom()
    for button in (panel.save_button, panel.save_image_button):
        assert button.width() >= button.minimumSizeHint().width()
        assert button.geometry().right() <= toolbar.width()

    panel.mark_stale(False)
    assert panel.stale_label.isHidden() and panel.stale_banner.isHidden()


def test_saving_reports_the_path_and_suggests_the_model_name(
    window, monkeypatch, tmp_path: Path
) -> None:
    source = tmp_path / "wing.stl"
    source.touch()
    window.controls.set_file_paths((source,))
    request = window.controls.request()
    window._request = request
    window.results.set_protected_paths((source,))
    window._on_results_ready([_row()])
    suggested = []
    output = tmp_path / "out.csv"

    def save(parent, caption, directory, file_filter):
        suggested.append(directory)
        return str(output), ""

    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", save)
    window.results.choose_csv_path()

    assert suggested == [str(tmp_path / "wing_results.csv")]
    assert output.is_file()
    assert window.status.text() == f"Saved CSV: {output}"


def test_default_export_path_names_the_first_model() -> None:
    assert default_export_path([Path("/data/wing.step")], "chart.png") == str(
        Path("/data/wing_chart.png")
    )
    assert default_export_path(["/data/a.step;/data/b.step"], "view.png") == str(
        Path("/data/a_view.png")
    )
    assert default_export_path([], "results.csv") == "cadmetrics_results.csv"


def _sections_panel(qtbot, **kwargs) -> SectionsPanel:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    panel.set_result(calculate_sections(inspect_model(CUBE), section_count=11, **kwargs))
    return panel


def test_sections_table_fits_headers_and_sorts(qtbot) -> None:
    panel = _sections_panel(qtbot, mach=1.5, theta_count=4)
    panel.table_view_button.click()
    header = panel.table.horizontalHeader()
    for section in range(header.count()):
        if not header.isSectionHidden(section):
            assert header.sectionSize(section) >= header.sectionSizeHint(section)
    area = SECTION_DISPLAY_FIELDS.index("area")
    alignment = panel.table.model().headerData(
        area, QtCore.Qt.Orientation.Horizontal, QtCore.Qt.ItemDataRole.TextAlignmentRole
    )
    assert alignment & QtCore.Qt.AlignmentFlag.AlignRight
    # Sortable, but shown in station order until a header is clicked.
    assert panel.table.isSortingEnabled()
    x = SECTION_DISPLAY_FIELDS.index("x")
    shown = [panel.table.model().index(row, x).data(SORT_ROLE) for row in range(3)]
    assert shown == [row.x for row in panel.rows[:3]]

    panel.table.sortByColumn(area, QtCore.Qt.SortOrder.DescendingOrder)
    largest = max(panel.rows, key=lambda row: row.area)
    assert panel.table.model().index(0, area).data(QtCore.Qt.ItemDataRole.DisplayRole) == (
        f"{largest.area:.6g}"
    )
    # Selecting by station order still finds the station, whatever the sort.
    panel.select_row(3)
    assert panel.selected_row() is panel.rows[3]

    clipboard = QtWidgets.QApplication.clipboard()
    panel.copy_all_rows()
    first = clipboard.text().splitlines()[1].split("\t")
    assert float(first[area]) == pytest.approx(largest.area)


def test_roll_angle_chart_disables_the_roll_angle_filter(qtbot) -> None:
    panel = _sections_panel(qtbot, mach=1.5, theta_count=4)
    assert panel.theta_combo.isEnabled()
    panel.roll_angles_view_button.click()
    assert not panel.theta_combo.isEnabled()
    assert "Click a point" in panel.theta_combo.toolTip()
    panel.area_view_button.click()
    assert panel.theta_combo.isEnabled()


def _move(chart: ResultsChart, position: QtCore.QPointF) -> None:
    event = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove,
        position,
        chart.mapToGlobal(position),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseMoveEvent(event)


def test_only_clickable_chart_points_show_a_hand_cursor(qtbot) -> None:
    panel = _sections_panel(qtbot, mach=1.5, theta_count=4)
    chart = panel.chart
    hand = QtCore.Qt.CursorShape.PointingHandCursor

    chart.grab()
    point = chart.data.series[0].points[3]
    _move(chart, chart._map(point))
    assert chart.cursor().shape() == hand

    panel.terms_view_button.click()
    chart.grab()
    bar = chart.data.series[0].points[1]
    _move(chart, chart._bar_rect(bar.x, bar.y).center())
    assert chart._hovered == bar.row
    assert chart.cursor().shape() != hand


def test_arrow_keys_step_through_the_selected_line(qtbot) -> None:
    panel = _sections_panel(qtbot)
    chart = panel.chart
    assert chart.focusPolicy() == QtCore.Qt.FocusPolicy.ClickFocus
    panel.select_row(4)

    qtbot.keyClick(chart, QtCore.Qt.Key.Key_Right)
    assert panel.selected_row() is panel.rows[5]
    qtbot.keyClick(chart, QtCore.Qt.Key.Key_Left)
    qtbot.keyClick(chart, QtCore.Qt.Key.Key_Left)
    assert panel.selected_row() is panel.rows[3]

    # The first point has no previous point.
    panel.select_row(0)
    assert chart.step_selection(-1) is False
    assert panel.selected_row() is panel.rows[0]

    # Term bars stand for no row, so the keys do nothing there.
    panel.terms_view_button.click()
    assert chart.step_selection(1) is False


def test_sections_image_asks_before_replacing_a_completed_name(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    panel = _sections_panel(qtbot)
    existing = tmp_path / "report.png"
    existing.write_bytes(b"keep me")
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(tmp_path / "report"), "PNG Image (*.png)")),
    )
    answers = [QtWidgets.QMessageBox.StandardButton.No]
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question", staticmethod(lambda *args: answers.pop(0))
    )
    messages = []
    panel.message.connect(messages.append)

    panel.choose_image_path()
    assert existing.read_bytes() == b"keep me"
    assert messages == []

    answers.append(QtWidgets.QMessageBox.StandardButton.Yes)
    panel.choose_image_path()
    assert existing.read_bytes() != b"keep me"
    assert messages == [f"Saved chart: {existing}"]


# 6. Charts and overlays.


def test_chart_y_title_clears_the_top_tick_label(qtbot) -> None:
    chart = ResultsChart()
    qtbot.addWidget(chart)
    chart.resize(600, 300)
    chart.set_rows(
        [_row(a, b, 1.0 + a / 90.0 + b) for a in (0, 15, 30) for b in (0, 10)], "alpha_beta"
    )
    chart.grab()
    metrics = chart.fontMetrics()
    title_bottom = chart._y_title_baseline() + metrics.descent()
    tick_baseline = chart._plot.top() + metrics.ascent() / 2 - 1
    assert title_bottom < tick_baseline - metrics.ascent()


def test_direct_labels_reserve_width_only_when_drawn(qtbot) -> None:
    chart = ResultsChart()
    qtbot.addWidget(chart)
    chart.resize(600, 300)
    # Both lines end at the same area, so their labels would collide and are not drawn.
    chart.set_rows([_row(a, b, 1.0 + a) for a in (0, 10, 20) for b in (0, 5)], "alpha_beta")
    chart.grab()
    assert chart._plot.right() == pytest.approx(600 - 18)

    chart.set_rows(
        [_row(a, b, 1.0 + a + 10 * b) for a in (0, 10, 20) for b in (0, 5)], "alpha_beta"
    )
    chart.grab()
    assert chart._plot.right() < 600 - 18


def test_detailed_overlay_describes_section_inputs() -> None:
    request = CalculationRequest(
        file=Path("model.stl"),
        analysis="sections",
        section_count=51,
        mach=1.5,
        theta_count=8,
        symmetric=True,
        section_alpha=2.0,
    )
    rows = dict(
        overlay_content(None, model=_model(Path("model.stl")), request=request, detailed=True).rows
    )
    assert rows["Sections"] == "51"
    assert rows["Mach"] == "1.5"
    assert rows["Alpha, beta"] == "2°, 0°"
    assert rows["Roll angles"] == "8" and rows["Symmetric"] == "Yes"
    assert "Alpha" not in rows

    transonic = replace(request, mach=1.0)
    content = overlay_content(
        None, model=_model(Path("model.stl")), request=transonic, detailed=True
    )
    assert "Roll angles" not in dict(content.rows)


def test_model_details_use_readable_names_and_units() -> None:
    model = replace(
        _model(Path("model.step"), ("a", "b"), "step"),
        selected_components=(1,),
        step_component_mode="subtract",
        is_watertight=False,
        volume=None,
        warnings=("Could not find an Xmax base face; base_area set to 0.", "<b>"),
    )
    rows = model_details(model)
    assert rows[0] == (
        "Warnings",
        "Could not find an Xmax base face; base area set to 0.\n<b>",
    )
    details = dict(rows)
    assert details["Components"] == "1 of 2 selected"
    assert details["Unchecked components"] == "Subtracted"
    assert details["Volume"] == "n/a" and details["Surface area"] == "6 m²"
    assert details["X range"] == "n/a" and details["Watertight"] == "No"
    assert not any("_" in label for label in details)


def test_detailed_overlay_says_what_became_of_unchecked_components() -> None:
    model = _model(Path("model.step"), ("a", "b"), "step")
    row = replace(_row(), step_component_mode="subtract", method="step-brep-subtract")

    def rows(model: ModelData) -> dict[str, str]:
        return dict(overlay_content(row, model=model, request=None, detailed=True).rows)

    assert "Unchecked components" not in rows(model)
    part = rows(replace(model, selected_components=(1,)))
    assert part["Unchecked components"] == "Subtracted"
    assert part["Method"] == "Exact STEP"


def test_overwritten_file_reload_marks_other_analysis_results_stale(
    window, qtbot, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.stl"
    model_path.write_bytes(CUBE.read_bytes())
    window.controls.set_file_paths((model_path,))
    window.controls.section_count.setValue(11)

    def run() -> None:
        window.controls.run_button.click()
        qtbot.waitUntil(lambda: window.controller.state is OperationState.IDLE, timeout=10000)

    run()
    assert window.results.rows and not window.results.is_stale

    # Overwrite the STL with different size/timestamp so Sections reloads from disk.
    model_path.write_bytes(CUBE.read_bytes() + b"\n")
    window.controls.sections_mode_button.click()
    run()

    assert window.sections.rows and not window.sections.is_stale
    assert window.results.is_stale
    assert window.status.text() == "Done: 11 section(s)"

    # Overwrite again and rerun Projected area: Sections must become stale too.
    model_path.write_bytes(CUBE.read_bytes() + b"\n\n")
    window.controls.projection_mode_button.click()
    run()

    assert window.results.rows and not window.results.is_stale
    assert window.sections.is_stale


def test_selecting_stale_section_uses_its_original_request_in_display(window, qtbot) -> None:
    window.controls.set_file_paths((CUBE,))
    window.controls.sections_mode_button.click()
    window.controls.section_count.setValue(11)
    window.controls.mach.setValue(1.5)
    window.controls.theta_count.setValue(4)
    window.controls.run_button.click()
    qtbot.waitUntil(lambda: window.controller.state is OperationState.IDLE, timeout=10000)

    window.controls.mach.setValue(2.0)
    assert window.sections.is_stale

    window.sections.select_row(2)
    shown = window.viewer.sections[-1]
    assert shown is not None
    assert shown.request is not None
    assert shown.request.mach == pytest.approx(1.5)


# 7. Scientific base tolerance, controls toggle, recent files, settings, and chart scrubbing.


def test_base_tolerance_formats_and_accepts_scientific_notation(qtbot) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    field = panel.base_tolerance
    assert field.text() == "1e-6"

    state, _, _ = field.validate("2.5e-5", 6)
    assert state == QtGui.QValidator.State.Acceptable
    assert field.valueFromText("2.5e-5") == pytest.approx(2.5e-5)
    assert field.valueFromText("0.00001") == pytest.approx(1e-5)
    assert field.validate("1e-", 3)[0] == QtGui.QValidator.State.Intermediate
    assert field.validate("abc", 3)[0] == QtGui.QValidator.State.Invalid

    field.setValue(1e-6)
    field.stepBy(1)
    assert field.value() == pytest.approx(2e-6)
    field.stepBy(-1)
    assert field.value() == pytest.approx(1e-6)
    field.stepBy(-1)
    assert field.value() == pytest.approx(9e-7)


def test_save_buttons_have_distinct_labels_with_ellipses(qtbot) -> None:
    from cadmetrics.gui.viewer import ModelViewer

    class _StubActor:
        prop = object()

    class _StubPlotter(QtWidgets.QWidget):
        def add_text(self, *args, **kwargs):
            return _StubActor()

        def __getattr__(self, _name: str):
            return lambda *args, **kwargs: None

    results = ResultsPanel()
    sections = SectionsPanel()
    viewer = ModelViewer(plotter_factory=lambda parent: _StubPlotter(parent))
    for widget in (results, sections, viewer):
        qtbot.addWidget(widget)
    assert viewer.save_image_button.text() == "Save View…"
    assert results.save_image_button.text() == "Save Chart…"
    assert results.save_button.text() == "Save CSV…"
    assert sections.save_image_button.text() == "Save Chart…"
    assert sections.save_button.text() == "Save CSV…"


def test_view_menu_and_controls_toggle_hide_and_restore_panel(window) -> None:
    window.show_workspace()
    view_menu = window.menuBar().actions()[1]
    assert view_menu.text() == "View"
    assert window.toggle_controls_action.text() == "Hide Controls"
    assert window.toggle_controls_action.shortcut() == QtGui.QKeySequence("Ctrl+B")
    assert window.controls_visible is True

    window.toggle_controls_action.trigger()
    assert window.controls_visible is False
    assert window.controls.isHidden() is True
    assert window.toggle_controls_action.text() == "Show Controls"

    window.toggle_controls_action.trigger()
    assert window.controls_visible is True
    assert window.controls.isHidden() is False
    assert window.toggle_controls_action.text() == "Hide Controls"
    assert window.root_splitter.isCollapsible(0) is False
    assert window.root_splitter.isCollapsible(1) is False

    # Triggering Run while controls are hidden and Run is blocked reveals the panel.
    window.set_controls_visible(False)
    assert not window.controls.run_button.isEnabled()
    window.run_action.trigger()
    assert window.controls_visible is True


def test_base_tolerance_key_editing_preserves_value_on_invalid_input(qtbot) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.tabs.setCurrentIndex(SETTINGS_TAB)
    panel.tolerances_toggle.setChecked(True)
    panel.show()
    qtbot.waitExposed(panel)
    field = panel.base_tolerance
    editor = field.lineEdit()

    def type_and_commit(text: str) -> tuple[float, str]:
        field.setFocus()
        editor.selectAll()
        qtbot.keyClicks(editor, text)
        qtbot.keyClick(editor, QtCore.Qt.Key.Key_Return)
        return field.value(), editor.text()

    # Out-of-range or incomplete exponent must not commit an intermediate prefix like 0.1 or 1.
    value, shown = type_and_commit("1e-13")
    assert value == pytest.approx(1e-6)
    assert shown == "1e-6"

    value, shown = type_and_commit("1e-")
    assert value == pytest.approx(1e-6)
    assert shown == "1e-6"

    # Focus loss on invalid text also reverts to the value before editing.
    panel.activateWindow()
    field.setFocus()
    qtbot.waitUntil(field.hasFocus, timeout=2000)
    editor.selectAll()
    qtbot.keyClicks(editor, "1e-13")
    panel.file_edit.setFocus()
    qtbot.waitUntil(lambda: not field.hasFocus(), timeout=2000)
    assert field.value() == pytest.approx(1e-6)
    assert editor.text() == "1e-6"

    # Typing a leading decimal character by character works just like pasting.
    value, shown = type_and_commit(".0002")
    assert value == pytest.approx(0.0002)
    assert shown == "0.0002"

    # Pressing Return twice keeps full precision instead of re-rounding the display string.
    value, shown = type_and_commit("0.123456789")
    assert value == pytest.approx(0.123456789)
    assert shown == "0.123456789"
    qtbot.keyClick(editor, QtCore.Qt.Key.Key_Return)
    assert field.value() == pytest.approx(0.123456789)

    # Pressing Up on an incomplete entry does not clobber the user's typing.
    field.setValue(1e-6)
    field.setFocus()
    editor.selectAll()
    qtbot.keyClicks(editor, "5e-")
    qtbot.keyClick(editor, QtCore.Qt.Key.Key_Up)
    assert editor.text() == "5e-"
    assert field.value() == pytest.approx(1e-6)


def test_settings_persist_layout_units_and_recent_files(qtbot, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(pyside_app, "ModelViewer", _FakeViewer)
    errors = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda _p, _t, msg: errors.append(msg))
    ini = tmp_path / "prefs.ini"
    model_a = tmp_path / "alpha.stl"
    model_b = tmp_path / "beta.stl"
    model_a.write_bytes(CUBE.read_bytes())
    model_b.write_bytes(CUBE.read_bytes())

    first = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(first)
    first.resize(1200, 760)
    first.controls.input_unit.setCurrentText("mm")
    first.controls.output_unit.setCurrentText("cm")
    first.set_controls_visible(False)
    first.controls.set_file_paths((model_a,))
    first._on_model_loaded(_model(model_a))
    first.controls.set_file_paths((model_b,))
    first._on_model_loaded(_model(model_b))
    first.close()

    second = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(second)
    assert second.has_saved_geometry is True
    # Input unit is model-specific and always starts at "auto"; only output_unit persists.
    assert second.controls.input_unit.currentText() == "auto"
    assert second.controls.output_unit.currentText() == "cm"
    assert second.controls_visible is False
    assert second.controls.last_directory == str(tmp_path.resolve())
    assert second.recent_menu.toolTipsVisible() is True
    assert [entry[0].name for entry in second.recent_files] == ["beta.stl", "alpha.stl"]
    recent_labels = [a.text() for a in second.recent_menu.actions() if not a.isSeparator()]
    assert recent_labels == ["beta.stl", "alpha.stl", "Clear Menu"]

    # Clicking a recent entry loads it; clicking a missing entry drops it and shows an error.
    loaded = []
    monkeypatch.setattr(second, "load_dropped_files", lambda paths: loaded.append(paths) or True)
    second.recent_menu.actions()[0].trigger()
    assert loaded == [(model_b.resolve(),)]

    model_a.unlink()
    second.recent_menu.actions()[1].trigger()
    assert errors and "does not exist" in errors[-1]
    assert [entry[0].name for entry in second.recent_files] == ["beta.stl"]

    second.clear_recent_files()
    assert second.recent_files == ()
    assert [a.text() for a in second.recent_menu.actions()] == ["(No recent files)"]


def test_recent_menu_escapes_ampersands_disambiguates_names_and_preserves_across_windows(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pyside_app, "ModelViewer", _FakeViewer)
    ini = tmp_path / "multi.ini"
    dir_a = tmp_path / "proj_a"
    dir_b = tmp_path / "proj_b"
    dir_a.mkdir()
    dir_b.mkdir()
    part_a = dir_a / "wing.stl"
    part_b = dir_b / "wing.stl"
    rd_file = dir_a / "R&D.stl"
    for path in (part_a, part_b, rd_file):
        path.write_bytes(CUBE.read_bytes())

    first = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    second = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(first)
    qtbot.addWidget(second)

    # Opening in window 2 and then closing idle window 1 must not erase window 2's recent files.
    for path in (part_a, part_b, rd_file):
        second.controls.set_file_paths((path,))
        second._on_model_loaded(_model(path))
    first.close()

    reopened = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(reopened)
    labels = [a.text() for a in reopened.recent_menu.actions() if not a.isSeparator()]
    assert labels == ["R&&D.stl", "wing.stl — proj_b", "wing.stl — proj_a", "Clear Menu"]

    # Loading a bundled sample does not overwrite the user's last_directory.
    from cadmetrics.samples import samples_dir

    sample = next(samples_dir().rglob("*.step"))
    reopened.controls.last_directory = str(dir_a.resolve())
    reopened.controls.set_file_paths((sample,))
    reopened._on_model_loaded(_model(sample))
    assert reopened.controls.last_directory == str(dir_a.resolve())


def test_settings_preserve_default_and_saved_controls_width(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pyside_app, "ModelViewer", _FakeViewer)
    ini = tmp_path / "splitter.ini"

    first = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(first)
    first.resize(1320, 820)
    first.show_workspace()
    first.show()
    qtbot.waitExposed(first)
    # Empty QSettings must keep the 400/920 initial split instead of stretching to 540px.
    assert first.controls.width() == pytest.approx(400, abs=10)

    first.root_splitter.setSizes([475, 845])
    qtbot.waitUntil(lambda: abs(first.controls.width() - 475) <= 10, timeout=2000)
    saved_width = first.controls.width()
    first.close()

    second = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(second)
    # Offscreen Qt's default screen is 800px wide, so resize back to 1320px after restoreGeometry.
    second.resize(1320, 820)
    second.show_workspace()
    second.show()
    qtbot.waitExposed(second)
    assert second.controls.width() == pytest.approx(saved_width, abs=10)

    # Closing while controls are hidden still remembers the previous width on re-show.
    second.set_controls_visible(False)
    second.close()

    third = pyside_app.MainWindow(
        settings=QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
    )
    qtbot.addWidget(third)
    third.resize(1320, 820)
    third.show_workspace()
    third.show()
    qtbot.waitExposed(third)
    assert third.controls_visible is False
    third.set_controls_visible(True)
    qtbot.waitUntil(lambda: third.controls.width() > 0, timeout=2000)
    assert third.controls.width() == pytest.approx(saved_width, abs=10)


def test_empty_state_messages_wrap_so_wide_fonts_do_not_pin_the_splitter(qtbot) -> None:
    results = ResultsPanel()
    sections = SectionsPanel()
    for panel in (results, sections):
        qtbot.addWidget(panel)
        panel.setStyleSheet("QLabel#emptyStateMessage { font-size: 32px; }")
        assert panel.empty_message.wordWrap() is True
        assert panel.stale_label.wordWrap() is True
        assert panel.minimumSizeHint().width() < 600


def test_sections_chart_supports_drag_scrubbing_along_x(qtbot) -> None:
    panel = _sections_panel(qtbot)
    chart = panel.chart
    chart.grab()
    points = chart.data.series[0].points
    first_x = chart._map(points[1]).x()
    later_x = chart._map(points[8]).x()
    mid_y = chart._plot.center().y()

    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        QtCore.QPointF(first_x, mid_y),
        chart.mapToGlobal(QtCore.QPointF(first_x, mid_y)),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mousePressEvent(press)
    assert panel.selected_row() is panel.rows[points[1].row]

    drag = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove,
        QtCore.QPointF(later_x, mid_y),
        chart.mapToGlobal(QtCore.QPointF(later_x, mid_y)),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseMoveEvent(drag)
    assert panel.selected_row() is panel.rows[points[8].row]

    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        QtCore.QPointF(later_x, mid_y),
        chart.mapToGlobal(QtCore.QPointF(later_x, mid_y)),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseReleaseEvent(release)
    assert chart._scrub_series is None


def test_sections_chart_multiseries_drag_picks_nearest_curve(qtbot) -> None:
    from cadmetrics.sections import CrossSectionResult, SectionSeries

    model = _model(CUBE)
    xs = np.linspace(0.0, 1.0, 6)
    areas_a = np.full_like(xs, 1.0)
    areas_b = np.full_like(xs, 4.0)
    flags = np.zeros(xs.shape, dtype=bool)
    series_a = SectionSeries(
        theta_deg=0.0, weight=0.5, x=xs, area=areas_a, open_flags=flags, elapsed_sec=0.01
    )
    series_b = SectionSeries(
        theta_deg=90.0, weight=0.5, x=xs, area=areas_b, open_flags=flags, elapsed_sec=0.01
    )
    result = CrossSectionResult(
        model=model,
        mach=1.5,
        alpha_deg=0.0,
        beta_deg=0.0,
        section_count=6,
        theta_count=2,
        symmetric=False,
        series=(series_a, series_b),
        warnings=(),
        elapsed_sec=0.02,
    )
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(700, 360)
    panel.set_result(result)
    chart = panel.chart
    chart.grab()

    # Select a point on curve A (theta = 0 deg), then press midway between samples on curve B.
    panel.select_row(0)
    assert panel.selected_row().theta_deg == pytest.approx(0.0)
    pts_b = chart.data.series[1].points
    mid_b = (chart._map(pts_b[1]) + chart._map(pts_b[2])) / 2.0
    assert chart.point_at(mid_b) is None

    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        mid_b,
        chart.mapToGlobal(mid_b),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mousePressEvent(press)
    assert panel.selected_row().theta_deg == pytest.approx(90.0)

    target_b = chart._map(pts_b[4])
    drag = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove,
        QtCore.QPointF(target_b.x(), mid_b.y()),
        chart.mapToGlobal(QtCore.QPointF(target_b.x(), mid_b.y())),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseMoveEvent(drag)
    assert panel.selected_row() is panel.rows[pts_b[4].row]

    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        target_b,
        chart.mapToGlobal(target_b),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseReleaseEvent(release)
    assert chart._scrub_series is None


def test_results_chart_supports_drag_scrubbing_from_a_point(qtbot) -> None:
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    panel.resize(700, 360)
    panel.set_rows([_row(alpha=float(a), area=1.0 + a / 30.0) for a in (0, 15, 30, 45, 60)])
    panel.chart_view_button.click()
    chart = panel.chart
    chart.grab()
    points = chart.data.series[0].points
    start = chart._map(points[1])
    end = chart._map(points[4])

    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        start,
        chart.mapToGlobal(start),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mousePressEvent(press)
    assert panel.selected_row() is panel.rows[points[1].row]

    drag = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove,
        QtCore.QPointF(end.x(), start.y()),
        chart.mapToGlobal(QtCore.QPointF(end.x(), start.y())),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseMoveEvent(drag)
    assert panel.selected_row() is panel.rows[points[4].row]

    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        end,
        chart.mapToGlobal(end),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    chart.mouseReleaseEvent(release)
    assert chart._scrub_series is None


def test_tooltips_are_wrapped_instead_of_one_long_line(window) -> None:
    tooltips = {widget.toolTip() for widget in window.findChildren(QtWidgets.QWidget)}
    for mode in (window.controls.sections_mode_button, window.controls.projection_mode_button):
        mode.click()
        tooltips |= {widget.toolTip() for widget in window.findChildren(QtWidgets.QWidget)}
    for table in (window.results.table, window.sections.table):
        model = table.model()
        tooltips |= {
            model.headerData(
                column, QtCore.Qt.Orientation.Horizontal, QtCore.Qt.ItemDataRole.ToolTipRole
            )
            for column in range(model.columnCount())
        }
    assert [text for text in tooltips if any(len(line) > 90 for line in text.splitlines())] == []
