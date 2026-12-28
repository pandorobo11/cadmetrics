from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("shapely")

from PySide6 import QtCore, QtTest, QtWidgets  # noqa: E402

import cadmetrics.gui.pyside_app as pyside_app  # noqa: E402
from cadmetrics.api import inspect_model  # noqa: E402
from cadmetrics.csv_io import SECTION_CSV_FIELDS  # noqa: E402
from cadmetrics.gui.control_panel import ControlPanel  # noqa: E402
from cadmetrics.gui.gui_types import OperationState  # noqa: E402
from cadmetrics.gui.jobs import CalculationRequest  # noqa: E402
from cadmetrics.gui.sections_panel import (  # noqa: E402
    SECTION_DISPLAY_FIELDS,
    ROLL_ANGLES,
    SLOPE,
    TERMS,
    SectionsPanel,
    roll_angle_chart_data,
    section_chart_data,
    term_chart_data,
)
from cadmetrics.gui.styles import application_stylesheet  # noqa: E402
from cadmetrics.gui.viewer_geometry import section_plane_corners  # noqa: E402
from cadmetrics.sections import calculate_sections, wind_axes  # noqa: E402

DATA_DIR = Path(__file__).parent / "data"
CUBE = DATA_DIR / "unit_cube.stl"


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
        self.section_mode = False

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
        self.result_calls.append(row)

    def set_section_mode(self, enabled: bool) -> None:
        self.section_mode = enabled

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


def _cube_result(**kwargs):
    return calculate_sections(inspect_model(CUBE), section_count=11, **kwargs)


def test_sections_mode_swaps_the_attitude_inputs(qtbot) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.set_file_paths((CUBE,))
    changes = []
    panel.analysis_changed.connect(changes.append)

    panel.sections_mode_button.click()

    assert changes == ["sections"]
    assert panel.attitude_box.isHidden()
    assert not panel.sections_box.isHidden()
    assert panel.run_button.text() == "Run Sections"
    assert not panel.theta_count.isEnabled()
    assert panel.section_case_count.text() == "101 sections normal to X"

    panel.mach.setValue(1.5)
    panel.theta_count.setValue(8)
    panel.section_symmetric.setChecked(True)
    assert panel.theta_count.isEnabled()
    assert panel.section_case_count.text() == "5 roll angles × 101 sections"
    request = panel.request()
    assert request.analysis == "sections"
    assert (request.mach, request.theta_count, request.symmetric) == (1.5, 8, True)

    panel.theta_count.setValue(7)
    assert not panel.run_button.isEnabled()
    assert "even" in panel.validation_label.text()
    panel.theta_count.setValue(8)
    panel.section_beta.setValue(2.0)
    assert not panel.run_button.isEnabled()
    assert "Beta" in panel.validation_label.text()
    panel.section_beta.setValue(0.0)

    panel.mach.setValue(1.0)
    panel.section_alpha.setValue(3.0)
    assert panel.section_case_count.text() == "101 sections normal to the flow"
    assert panel.request().section_alpha == 3.0

    panel.projection_mode_button.click()
    assert panel.run_button.text() == "Run Sweep"
    assert panel.run_button.isEnabled()


def test_each_analysis_ignores_the_other_analysis_inputs() -> None:
    request = CalculationRequest(file=CUBE)

    assert replace(request, alpha_end=30.0).section_inputs() == request.section_inputs()
    assert replace(request, mach=2.0).projection_inputs() == request.projection_inputs()
    assert replace(request, section_alpha=3.0).projection_inputs() == request.projection_inputs()
    assert replace(request, section_alpha=3.0).section_inputs() != request.section_inputs()
    # Roll angles only matter above Mach 1.
    assert replace(request, theta_count=8).section_inputs() == request.section_inputs()
    supersonic = replace(request, mach=2.0)
    assert replace(supersonic, theta_count=8).section_inputs() != supersonic.section_inputs()


def test_sections_panel_shows_summary_chart_and_saves_csv(qtbot, tmp_path) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    selected = []
    panel.selected_row_changed.connect(selected.append)

    panel.set_result(_cube_result(), protected_paths=(CUBE,))
    panel.select_max_area()

    assert panel.stack.currentWidget() is panel.chart
    assert len(panel.chart.data.series) == 1
    assert "Max area 1 m²" in panel.summary_label.text()
    assert "blunt" in panel.warning_label.text()
    assert selected and selected[-1].area == pytest.approx(1.0)
    output = tmp_path / "sections.csv"
    panel.save_csv(output)
    rows = list(csv.DictReader(output.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 11
    with pytest.raises(ValueError, match="overwrite"):
        panel.save_csv(CUBE)


def test_sections_table_shows_only_the_main_columns(qtbot) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    shown = [
        key for c, key in enumerate(SECTION_DISPLAY_FIELDS) if not panel.table.isColumnHidden(c)
    ]
    assert shown == [
        "theta_deg",
        "x",
        "area",
        "sears_haack_area",
        "area_slope",
        "fitted_area_slope",
        "sears_haack_area_slope",
        "wave_drag_area",
        "sears_haack_drag_area",
        "open_section",
    ]
    assert set(SECTION_DISPLAY_FIELDS) == set(SECTION_CSV_FIELDS)


def test_sections_table_copies_a_value_the_row_and_all_rows(qtbot) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    selected = []
    panel.selected_row_changed.connect(selected.append)
    panel.set_result(_cube_result())
    panel.select_max_area()
    selection = panel.table.selectionModel().selectedIndexes()
    assert len(selection) == len(SECTION_DISPLAY_FIELDS)
    assert selected and selected[-1] is panel.selected_row()
    clipboard = QtWidgets.QApplication.clipboard()
    actions = panel.copy_actions
    area = SECTION_DISPLAY_FIELDS.index("area")

    actions.copy_row.trigger()
    header, values = (line.split("\t") for line in clipboard.text().splitlines())
    assert header[area] == "Area (m²)"
    assert float(values[area]) == pytest.approx(1.0)

    actions.menu(panel.table.model().index(0, SECTION_DISPLAY_FIELDS.index("x")))
    actions.copy_value.trigger()
    assert clipboard.text() == f"{panel.rows[0].x:.12g}"

    actions.copy_all.trigger()
    assert len(clipboard.text().splitlines()) == len(panel.rows) + 1


def test_selecting_from_the_chart_returns_to_the_first_visible_column(qtbot) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(600, 300)
    panel.show()
    panel.set_result(_cube_result())
    panel.table_view_button.setChecked(True)
    scroll = panel.table.horizontalScrollBar()
    scroll.setValue(scroll.maximum())
    assert scroll.value() > 0
    panel.chart_view_button.setChecked(True)

    panel.chart.row_clicked.emit(1)
    panel.table_view_button.setChecked(True)

    visible = [c for c, key in enumerate(SECTION_DISPLAY_FIELDS) if key != "file"]
    assert panel.table.currentIndex().column() == visible[0]
    assert len(panel.table.selectionModel().selectedIndexes()) == len(SECTION_DISPLAY_FIELDS)
    qtbot.waitUntil(lambda: scroll.value() == 0)


def test_supersonic_chart_has_one_line_per_roll_angle() -> None:
    result = _cube_result(mach=1.5, theta_count=4)
    data = section_chart_data(result.rows())

    assert data.series_label == "Theta"
    assert [series.value for series in data.series] == [-90.0, 0.0, 90.0, 180.0]


def test_slope_chart_plots_the_fitted_slope_over_the_differences(qtbot) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.set_result(_cube_result())

    panel.slope_view_button.click()

    rows = panel.rows
    points = panel.chart.data.series[0].points
    assert panel.chart.y_title == "dArea/dX"
    assert [point.y for point in points] == [row.fitted_area_slope for row in rows]
    assert [line.label for line in panel.chart._overlay_lines()] == [
        "Differences",
        "Sears-Haack",
    ]
    differences, reference = panel.chart._overlay_lines()
    assert [y for _, y in differences.points] == [row.area_slope for row in rows]
    assert [y for _, y in reference.points] == [row.sears_haack_area_slope for row in rows]
    # A step such as the cube's flat front would squeeze the fitted line; it is clipped.
    assert not differences.scales_axis

    panel.sears_haack_check.setChecked(False)
    assert [line.label for line in panel.chart._overlay_lines()] == ["Differences"]


def test_one_roll_angle_can_be_charted_with_its_sears_haack_body(qtbot) -> None:
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    result = _cube_result(mach=1.5, theta_count=4)
    panel.set_result(result)

    combo = panel.theta_combo
    assert combo.isVisible()
    assert combo.itemText(0) == "All"
    assert [combo.itemData(index) for index in range(1, combo.count())] == [
        -90.0,
        0.0,
        90.0,
        180.0,
    ]
    assert all("% of mean" in combo.itemText(index) for index in range(1, combo.count()))
    assert sum("(largest)" in combo.itemText(index) for index in range(combo.count())) >= 1
    assert not panel.sears_haack_check.isVisible()
    assert panel.chart._overlay_lines() == []

    combo.setCurrentIndex(combo.findData(90.0))
    panel.slope_view_button.click()

    (series,) = panel.chart.data.series
    assert {panel.rows[point.row].theta_deg for point in series.points} == {90.0}
    assert panel.sears_haack_check.isVisible()
    assert [line.label for line in panel.chart._overlay_lines()] == [
        "Differences",
        "Sears-Haack",
    ]

    # Selecting a row of another roll angle switches the chart to that roll angle.
    other = next(index for index, row in enumerate(panel.rows) if row.theta_deg == 0.0)
    panel.select_row(other)
    assert combo.currentData() == 0.0
    assert other in {point.row for point in panel.chart.data.series[0].points}


def test_section_chart_can_show_one_roll_angle_and_the_slope() -> None:
    rows = _cube_result(mach=1.5, theta_count=4).rows()
    data = section_chart_data(rows, quantity=SLOPE, theta=0.0)

    assert data.series_label is None
    (series,) = data.series
    assert all(rows[point.row].theta_deg == 0.0 for point in series.points)
    assert [point.y for point in series.points] == [
        rows[point.row].fitted_area_slope for point in series.points
    ]


def test_terms_chart_splits_the_wave_drag_into_its_terms(qtbot) -> None:
    result = _cube_result(mach=1.5, theta_count=4)
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    panel.set_result(result)

    panel.terms_view_button.click()

    assert panel.chart.quantity == TERMS
    (series,) = panel.chart.data.series
    assert [point.x for point in series.points] == list(range(1, len(series.points) + 1))
    # The bars add up to the mean wave drag, and none of them is a table row.
    assert sum(point.y for point in series.points) == pytest.approx(result.wave_drag_area)
    assert all(point.row < 0 for point in series.points)
    assert panel.sears_haack_check.isVisible()

    panel.theta_combo.setCurrentIndex(panel.theta_combo.findData(0.0))
    (series,) = panel.chart.data.series
    zero = next(s for s in result.series if s.theta_deg == 0.0)
    assert sum(point.y for point in series.points) == pytest.approx(zero.wave_drag_area)
    assert term_chart_data(result, theta=0.0) == panel.chart.data


def test_term_bars_stand_on_zero_when_the_terms_are_close(qtbot) -> None:
    # A cone of 11 sections has two terms of similar size, about 0.069 and 0.044.
    result = _cube_result()
    (series,) = result.series
    x = np.linspace(0.0, 4.0, series.x.shape[0])
    result = replace(result, series=(replace(series, x=x, area=(x / 4.0) ** 2),))
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    panel.set_result(result)
    panel.terms_view_button.click()
    chart = panel.chart

    for show_reference in (False, True):
        panel.sears_haack_check.setChecked(show_reference)
        chart.grab()
        assert chart._y_range[0] == 0.0
        for point in chart.data.series[0].points:
            assert chart._bar_rect(point.x, point.y).bottom() == pytest.approx(chart._plot.bottom())

    # Only the bars add zero; the area and slope charts keep their own ranges.
    for button in (panel.area_view_button, panel.slope_view_button):
        button.click()
        assert chart._extra_y_values() == []


def test_roll_angle_chart_does_not_refit_the_wave_drag_to_paint(qtbot, monkeypatch) -> None:
    fits = []
    lstsq = np.linalg.lstsq
    monkeypatch.setattr(
        np.linalg, "lstsq", lambda *args, **kw: fits.append(1) or lstsq(*args, **kw)
    )
    result = _cube_result(mach=1.5, theta_count=4)
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    panel.set_result(result)
    panel.roll_angles_view_button.click()
    chart = panel.chart
    chart.grab()

    fitted = len(fits)
    point = chart.data.series[0].points[0]
    for _ in range(3):
        chart.grab()
        chart._roll_angle_tooltip(point, "m")
    assert len(fits) == fitted

    # A new result brings its own mean.
    monkeypatch.setattr(np.linalg, "lstsq", lstsq)
    other = _cube_result(mach=2.0, theta_count=4)
    panel.set_result(other)
    (mean,) = [line for line in chart._overlay_lines() if line.label == "Mean"]
    assert mean.points[0][1] == pytest.approx(other.wave_drag_area)
    assert other.wave_drag_area != pytest.approx(result.wave_drag_area)


def test_roll_angle_chart_plots_each_wave_drag_and_picks_the_roll_angle(qtbot) -> None:
    result = _cube_result(mach=1.5, theta_count=4)
    panel = SectionsPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    panel.set_result(result)

    panel.roll_angles_view_button.click()

    assert panel.chart.quantity == ROLL_ANGLES
    data = roll_angle_chart_data(result)
    assert panel.chart.data == data
    (series,) = data.series
    drags = {s.theta_deg: s.wave_drag_area for s in result.series}
    assert {point.x: point.y for point in series.points} == drags
    assert [line.label for line in panel.chart._overlay_lines()] == ["Sears-Haack", "Mean"]

    # Clicking a roll angle selects its largest section and chooses it in the list.
    point = next(point for point in series.points if point.x == 90.0)
    panel.chart.row_clicked.emit(point.row)
    assert panel.theta_combo.currentData() == 90.0
    selected = panel.selected_row()
    assert selected is not None and selected.theta_deg == 90.0
    assert selected.area == max(row.area for row in panel.rows if row.theta_deg == 90.0)

    # A Mach 1 result has a single roll angle; the chart falls back to the area.
    panel.set_result(_cube_result())
    assert not panel.roll_angles_view_button.isVisible()
    assert panel.chart.quantity != ROLL_ANGLES


def test_section_plane_corners_lie_on_the_cutting_plane() -> None:
    vertices = np.array([[0.0, -1.0, -2.0], [3.0, 1.0, 2.0]])
    corners = section_plane_corners(vertices, (1.0, -0.5, 0.25), 1.0)

    assert corners @ np.array([1.0, -0.5, 0.25]) == pytest.approx(np.ones(4))
    assert corners[:, 1].min() < -1.0 and corners[:, 2].max() > 2.0

    axes = wind_axes(10.0, 5.0)
    turned = section_plane_corners(vertices, (1.0, 0.0, 0.0), 1.0, axes=axes)
    assert turned @ axes[0] == pytest.approx(np.ones(4))


def test_main_window_runs_sections_without_touching_projection_results(window, qtbot) -> None:
    window.controls.set_file_paths((CUBE,))
    window.controls.sections_mode_button.click()
    assert window.results_stack.currentWidget() is window.sections
    assert window.viewer.section_mode
    assert window.run_action.text() == "Run Sections"

    window.controls.section_count.setValue(11)
    window.controls.run_button.click()
    qtbot.waitUntil(lambda: bool(window.sections.rows), timeout=10000)
    qtbot.waitUntil(lambda: window.controller.state is OperationState.IDLE)

    assert window.status.text() == "Done: 11 section(s)"
    assert window.results.rows == []
    assert window.save_csv_action.isEnabled()
    shown = [section for section in window.viewer.sections if section is not None]
    assert shown and shown[-1].loops
    assert shown[-1].overlay_lines[1].startswith("Section area  1 ")

    window.controls.mach.setValue(1.2)
    assert window.sections.is_stale
    window.controls.mach.setValue(1.0)
    assert not window.sections.is_stale

    window.controls.projection_mode_button.click()
    assert window.results_stack.currentWidget() is window.results
    assert not window.viewer.section_mode
    assert window.run_action.text() == "Run Sweep"
    assert not window.save_csv_action.isEnabled()


def test_results_of_a_reloaded_model_are_not_drawn_on_it(window, qtbot) -> None:
    def run() -> None:
        window.controls.run_button.click()
        qtbot.waitUntil(lambda: window.controller.state is OperationState.IDLE, timeout=10000)

    window.controls.set_file_paths((CUBE,))
    window.controls.section_count.setValue(11)
    run()
    window.controls.sections_mode_button.click()
    run()
    model_in_m = window.controller.model

    # Same model: switching keeps showing each analysis's selected result.
    window.controls.projection_mode_button.click()
    assert window.viewer.result_calls[-1] is not None
    window.controls.sections_mode_button.click()
    assert window.viewer.sections[-1] is not None

    # Sections calculated in m, model reloaded in mm for projected area.
    window.controls.projection_mode_button.click()
    window.controls.output_unit.setCurrentText("mm")
    run()
    assert window.controller.model is not model_in_m
    window.controls.sections_mode_button.click()
    window.sections.select_max_area()
    assert window.viewer.sections[-1] is None
    assert "model changed" in window.status.text()
    assert window.sections.rows

    # Projected area calculated in mm, model reloaded in m for sections.
    window.controls.output_unit.setCurrentText("m")
    run()
    window.controls.projection_mode_button.click()
    assert window.viewer.result_calls[-1] is None
    assert window.results.rows


def test_long_roll_angle_list_scrolls_to_the_last_angle(qtbot) -> None:
    window = QtWidgets.QMainWindow()
    qtbot.addWidget(window)
    panel = SectionsPanel()
    window.setCentralWidget(panel)
    window.setStyleSheet(application_stylesheet())
    window.resize(900, 500)
    window.show()
    panel.set_result(_cube_result(mach=1.5, theta_count=24))
    combo = panel.theta_combo
    assert combo.count() > combo.maxVisibleItems()

    combo.showPopup()
    try:
        view = combo.view()
        qtbot.waitUntil(view.verticalScrollBar().isVisible)
        QtTest.QTest.keyClick(view, QtCore.Qt.Key.Key_End)
        last = view.visualRect(combo.model().index(combo.count() - 1, 0))
        assert view.viewport().rect().contains(last)
        QtTest.QTest.keyClick(view, QtCore.Qt.Key.Key_Return)
        assert combo.currentIndex() == combo.count() - 1
    finally:
        combo.hidePopup()
