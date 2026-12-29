from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.gui.control_panel import (
    ATTITUDE_TAB,
    COMPONENTS_TAB,
    SETTINGS_TAB,
    ControlPanel,
)
from cadmetrics.gui.gui_types import OperationState
from cadmetrics.gui.panel_widgets import SegmentedControl
from cadmetrics.types import ModelData


def _model(path: Path, names: tuple[str, ...] = (), fmt: str = "step") -> ModelData:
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


def _panel(qtbot, tmp_path: Path, name: str = "model.stl") -> ControlPanel:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    path = tmp_path / name
    path.touch()
    panel.set_file_paths((path,))
    return panel


def test_model_summary_names_the_units_and_components(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    assert not panel.details_button.isEnabled()
    panel.set_model(_model(Path("a.step;b.step"), ("A", "B")))
    assert panel.model_summary.text() == "STEP · 2 components · results in m"
    panel.set_model(replace(_model(Path("a.step"), ("A", "B")), selected_components=(1,)))
    assert panel.model_summary.text() == "STEP · 1 of 2 components · results in m"
    # An STL file has no unit, so the summary names the one it was read with.
    panel.set_model(replace(_model(tmp_path / "model.stl", fmt="stl"), output_unit="mm"))
    assert panel.model_summary.text() == "STL · read as m · results in mm"


def test_details_button_opens_the_model_details_and_counts_warnings(qtbot, tmp_path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.set_model(_model(tmp_path / "model.stl", fmt="stl"))
    assert panel.details_button.text() == "Details"
    panel.set_model(
        replace(_model(tmp_path / "model.stl", fmt="stl"), warnings=("Mesh is not watertight.",))
    )
    assert panel.details_button.text() == "1 warning"
    panel.show()
    qtbot.waitExposed(panel)
    panel.details_button.click()
    assert panel.details_popup.isVisible()
    assert "Mesh is not watertight." in panel.model_info.toPlainText()
    panel.details_popup.close()


def test_run_disabled_with_message_when_inputs_invalid(qtbot, tmp_path: Path) -> None:
    panel = ControlPanel()
    qtbot.addWidget(panel)
    assert panel.run_button.isEnabled() is False
    assert panel.validation_label.objectName() == "validationMessageLabel"
    assert panel.validation_label.isHidden() is False

    panel.file_edit.setText(str(tmp_path / "missing.stl"))
    assert panel.run_button.isEnabled() is False
    assert "does not exist" in panel.validation_label.text()

    panel = _panel(qtbot, tmp_path)
    assert panel.run_button.isEnabled() is True
    assert panel.validation_label.isHidden() is True

    panel.alpha.set_values(0.0, 10.0, 0.0)
    assert panel.run_button.isEnabled() is False
    assert panel.alpha.note.text() == "Sweep step must not be zero."
    assert panel.alpha.step.property("invalid") is True
    assert panel.validation_label.text() == "Fix the marked value."
    # The reason is spelled out while the marked field is on another tab.
    panel.tabs.setCurrentIndex(SETTINGS_TAB)
    assert "Alpha sweep" in panel.validation_label.text()
    panel.alpha.step.setValue(5.0)
    assert panel.run_button.isEnabled() is True
    assert panel.validation_label.isHidden()
    assert panel.alpha.step.property("invalid") is False


def test_zero_vector_disables_run(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.attitude_mode.setCurrentIndex(panel.attitude_mode.findData("vector"))
    for field in panel.vector_fields:
        field.setValue(0.0)
    assert panel.run_button.isEnabled() is False
    assert "(0, 0, 0)" in panel.validation_label.text()
    panel.vector_fields[2].setValue(1.0)
    assert panel.run_button.isEnabled() is True


def test_busy_state_controls_run_and_cancel(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.set_busy(OperationState.LOADING)
    assert panel.run_button.isEnabled() is False
    assert panel.file_edit.isEnabled() is False
    assert panel.cancel_button.isHidden() is True
    assert panel.cancel_button.isEnabled() is False

    panel.set_busy(OperationState.CALCULATING)
    assert panel.run_button.isEnabled() is False
    assert panel.cancel_button.isHidden() is False
    assert panel.cancel_button.isEnabled() is True

    panel.set_busy(OperationState.CANCELLING)
    assert panel.cancel_button.isEnabled() is False

    panel.set_busy(OperationState.IDLE)
    assert panel.run_button.isEnabled() is True
    # Leaving a busy state must not enable Run for invalid inputs.
    panel.file_edit.clear()
    panel.set_busy(OperationState.LOADING)
    panel.set_busy(OperationState.IDLE)
    assert panel.run_button.isEnabled() is False


def test_setting_changes_are_pending_only_after_model_load(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.axis_x.setCurrentIndex(panel.axis_x.findData("-x"))
    assert panel.pending_bar.isHidden() is True

    panel.set_model(_model(tmp_path / "model.stl", fmt="stl"))
    assert panel.pending_bar.isHidden() is True
    panel.axis_x.setCurrentIndex(panel.axis_x.findData("x"))
    assert panel.pending_bar.isHidden() is False
    assert panel.pending_label.text() == "1 change not in the 3D view yet"
    assert panel.apply_button.isEnabled() is True
    assert panel.tabs.tabText(SETTINGS_TAB) == "Model settings •"
    assert panel.tabs.tabText(COMPONENTS_TAB) == "Components"


def test_components_tab_shows_the_checked_count(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "asm.step")
    assert panel.tabs.tabText(COMPONENTS_TAB) == "Components"
    assert panel.component_detail.isHidden() is True

    panel.set_model(_model(tmp_path / "asm.step", ("A", "B")))
    assert panel.tabs.tabText(COMPONENTS_TAB) == "Components 2/2"
    assert panel.component_detail.isHidden() is False
    # Loading a model keeps the tab the user is working in.
    assert panel.tabs.currentIndex() == ATTITUDE_TAB


def test_single_component_shows_one_line_only(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.set_model(_model(tmp_path / "model.stl", fmt="stl"))
    assert panel.component_detail.isHidden() is True
    assert panel.component_summary.text()


def test_axis_map_combos_fit_the_longest_axis_label(qtbot) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.setStyleSheet(application_stylesheet())
    panel.tabs.setCurrentIndex(SETTINGS_TAB)
    # Use a short height so the vertical scrollbar appears and narrows the card width.
    panel.resize(panel.minimumWidth(), 400)
    panel.show()
    qtbot.waitExposed(panel)
    for combo in (panel.axis_x, panel.axis_y, panel.axis_z):
        # Text padding (7px) plus the 26px drop-down area must leave room for "-Z".
        assert combo.width() >= combo.fontMetrics().horizontalAdvance("-Z") + 7 + 26


def test_fields_share_their_left_and_right_edges(qtbot) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = ControlPanel()
    qtbot.addWidget(panel)
    panel.setStyleSheet(application_stylesheet())
    panel.tolerances_toggle.setChecked(True)
    panel.alpha.set_values(0.0, 90.0, 15.0)
    panel.resize(400, 1000)
    panel.show()
    qtbot.waitExposed(panel)

    def edges(widget) -> tuple[int, int]:
        left = widget.mapTo(panel, QtCore.QPoint(0, 0)).x()
        return left, left + widget.width()

    left, right = edges(panel.run_button)
    assert edges(panel.file_edit)[0] == left
    assert edges(panel.browse_button)[1] == right
    assert edges(panel.attitude_mode) == (left, right)
    assert edges(panel.alpha.start)[0] == left
    assert edges(panel.alpha.step)[1] == right
    assert edges(panel.beta.start) == (left, right)

    panel.tabs.setCurrentIndex(SETTINGS_TAB)
    QtWidgets.QApplication.processEvents()
    fields = (panel.input_unit, panel.output_unit, panel.mesh_quality, panel.step_metrics)
    assert len({edges(field) for field in (*fields, panel.base_tolerance)}) == 1
    assert edges(panel.input_unit)[1] == right
    assert edges(panel.axis_x)[0] == edges(panel.input_unit)[0]
    assert edges(panel.axis_z)[1] == right

    panel.sections_mode_button.click()
    QtWidgets.QApplication.processEvents()
    assert edges(panel.section_count)[0] == edges(panel.section_symmetric)[0] == left
    assert edges(panel.mach)[1] == right


def _wheel(widget) -> QtGui.QWheelEvent:
    center = QtCore.QPointF(widget.rect().center())
    return QtGui.QWheelEvent(
        center,
        widget.mapToGlobal(center),
        QtCore.QPoint(0, 0),
        QtCore.QPoint(0, 120),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
        QtCore.Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def test_wheel_over_unfocused_inputs_scrolls_instead_of_editing(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    spin = panel.alpha.start
    combo = panel.output_unit
    for widget in (spin, combo):
        assert widget.focusPolicy() == QtCore.Qt.FocusPolicy.StrongFocus

    event = _wheel(spin)
    QtWidgets.QApplication.sendEvent(spin, event)
    assert not event.isAccepted()
    assert spin.value() == 0.0

    event = _wheel(combo)
    QtWidgets.QApplication.sendEvent(combo, event)
    assert not event.isAccepted()
    assert combo.currentText() == "m"


def test_angle_fields_show_degrees_and_no_field_has_step_buttons(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    for axis in (panel.alpha, panel.beta, panel.roll, panel.pitch):
        assert {field.suffix() for field in (axis.start, axis.end, axis.step)} == {"°"}
    assert panel.alpha.end.text() == "90.0°"
    assert all(field.suffix() == "" for field in panel.vector_fields)

    no_buttons = QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons
    spin_boxes = panel.findChildren(QtWidgets.QDoubleSpinBox)
    assert all(field.buttonSymbols() == no_buttons for field in spin_boxes)

    # Keyboard stepping still works once a field has focus.
    field = panel.alpha.start
    field.setFocus()
    qtbot.keyClick(field, QtCore.Qt.Key.Key_Up)
    assert field.value() == 1.0


def test_buttons_match_input_height(qtbot, tmp_path: Path) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = _panel(qtbot, tmp_path)
    panel.setStyleSheet(application_stylesheet())
    panel.resize(400, 900)
    panel.show()
    qtbot.waitExposed(panel)
    height = panel.file_edit.height()
    for widget in (panel.browse_button, panel.alpha.start, panel.run_button):
        assert widget.height() == height == 34


def test_messages_do_not_move_the_tabs(qtbot, tmp_path: Path) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = _panel(qtbot, tmp_path)
    panel.setStyleSheet(application_stylesheet())
    panel.set_model(_model(tmp_path / "model.stl", fmt="stl"))
    panel.alpha.set_values(0.0, 90.0, 15.0)
    panel.resize(400, 900)
    panel.show()
    qtbot.waitExposed(panel)

    def positions() -> tuple[int, int]:
        QtWidgets.QApplication.processEvents()
        return tuple(
            widget.mapTo(panel, QtCore.QPoint(0, 0)).y() for widget in (panel.tabs, panel.beta)
        )

    before = positions()
    panel.alpha.step.setValue(0.0)
    assert not panel.validation_label.isHidden()
    assert positions() == before
    panel.alpha.step.setValue(15.0)
    panel.output_unit.setCurrentText("mm")
    assert not panel.pending_bar.isHidden()
    assert positions() == before


def test_component_list_scrolls_only_when_it_does_not_fit(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    panel.resize(400, 900)
    panel.tabs.setCurrentIndex(COMPONENTS_TAB)
    panel.show()
    qtbot.waitExposed(panel)
    scroll = panel.component_scroll

    panel.set_model(_model(tmp_path / "model.step", ("A", "B")))
    qtbot.waitUntil(lambda: not scroll.verticalScrollBar().isVisible() and scroll.height() < 200)

    names = tuple(f"Part {index}" for index in range(100))
    panel.set_model(_model(tmp_path / "model.step", names))
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().isVisible() and scroll.height() > 300)
    # The choice below the list stays in the panel.
    mode = panel.step_component_mode
    assert mode.mapTo(panel, QtCore.QPoint(0, mode.height())).y() <= panel.height()


def test_all_and_none_report_one_component_change(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    names = tuple(f"Part {index}" for index in range(50))
    panel.set_model(_model(tmp_path / "model.step", names))
    requests = []
    panel.request_changed.connect(requests.append)

    panel.component_none_button.setEnabled(True)
    panel.component_none_button.click()
    assert len(requests) == 1
    assert panel.component_summary.text() == "0 of 50 components included. Check at least one."
    assert panel.run_button.isEnabled() is False
    assert "component" in panel.validation_label.text().lower()
    assert panel.components_pending is True
    assert panel.pending_settings_count() == 0

    panel.component_all_button.click()
    assert len(requests) == 2
    assert requests[-1] is not None
    assert requests[-1].step_components == tuple(range(1, 51))
    assert panel.run_button.isEnabled() is True

    # Nothing changes, so nothing is reported.
    panel.component_all_button.click()
    assert len(requests) == 2

    panel._component_checkboxes[1].setChecked(False)
    panel.step_component_mode.setCurrentIndex(panel.step_component_mode.findData("subtract"))
    request = panel.request()
    assert request.step_components == (1, *range(3, 51))
    assert request.step_component_mode == "subtract"
    assert panel.component_summary.text() == "49 of 50 components included."


def test_component_selection_is_reported_for_the_viewer(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    selections = []
    panel.component_selection_changed.connect(selections.append)
    panel.set_model(_model(tmp_path / "model.step", ("A", "B", "C")))
    assert selections[-1] == ((1, 2, 3), "filter")

    panel._component_checkboxes[1].setChecked(False)
    assert selections[-1] == ((1, 3), "filter")
    panel.step_component_mode.setCurrentIndex(1)
    assert selections[-1] == ((1, 3), "subtract")

    count = len(selections)
    panel.component_none_button.click()
    assert len(selections) == count + 1
    assert selections[-1] == ((), "subtract")

    panel._clear_components()
    assert selections[-1] is None


def test_component_changes_are_pending_until_restored(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    panel.set_model(_model(tmp_path / "model.step", ("A", "B", "C")))
    assert panel.components_pending is False
    assert panel.pending_bar.isHidden() is True

    panel._component_checkboxes[1].setChecked(False)
    assert panel.components_pending is True
    assert panel.pending_bar.isHidden() is False
    assert panel.tabs.tabText(COMPONENTS_TAB) == "Components 2/3 •"
    # Component edits do not flag the unrelated settings.
    assert panel.tabs.tabText(SETTINGS_TAB) == "Model settings"

    # Restoring the loaded selection clears the pending state.
    panel._component_checkboxes[1].setChecked(True)
    assert panel.components_pending is False
    assert panel.pending_bar.isHidden() is True
    assert panel.tabs.tabText(COMPONENTS_TAB) == "Components 3/3"


def test_component_filter_limits_list_and_all_none(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    names = tuple(f"Bolt {index}" for index in range(6)) + tuple(f"Panel {i}" for i in range(6))
    panel.set_model(_model(tmp_path / "model.step", names))
    assert panel.component_filter.isHidden() is False

    panel.component_filter.setText("bolt")
    shown = [box for box in panel._component_checkboxes if not box.isHidden()]
    assert len(shown) == 6
    panel.component_none_button.click()
    assert [box.isChecked() for box in panel._component_checkboxes] == [False] * 6 + [True] * 6

    panel.component_filter.clear()
    assert all(not box.isHidden() for box in panel._component_checkboxes)


def test_short_component_lists_have_no_filter(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    panel.set_model(_model(tmp_path / "model.step", ("A", "B", "C")))
    assert panel.component_filter.isHidden() is True


def test_toggle_component_and_hover_report(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.step")
    panel.set_model(_model(tmp_path / "model.step", ("A", "B")))
    hovered = []
    panel.component_hovered.connect(hovered.append)

    assert panel.toggle_component(2) is True
    assert panel._component_checkboxes[1].isChecked() is False
    assert panel.tabs.currentIndex() == COMPONENTS_TAB
    assert panel.toggle_component(99) is False

    box = panel._component_checkboxes[0]
    QtWidgets.QApplication.sendEvent(box, QtCore.QEvent(QtCore.QEvent.Type.Enter))
    QtWidgets.QApplication.sendEvent(box, QtCore.QEvent(QtCore.QEvent.Type.Leave))
    assert hovered == [1, None]

    panel.set_busy(OperationState.LOADING)
    assert panel.toggle_component(1) is False


def test_file_field_shows_name_until_edited(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path, "model.stl")
    path = tmp_path / "model.stl"
    assert panel.file_edit.text() == "model.stl"
    assert panel.file_edit.toolTip() == str(path)
    assert panel.file_paths == (path,)
    assert panel.validation_message() is None

    panel.file_edit.focus_changed.emit(True)
    assert panel.file_edit.text() == str(path)
    assert panel.file_paths == (path,)
    panel.file_edit.focus_changed.emit(False)
    assert panel.file_edit.text() == "model.stl"

    # A path typed by the user is left as typed.
    panel.file_edit.setText(str(tmp_path / "other.stl"))
    panel.file_edit.focus_changed.emit(False)
    assert panel.file_edit.text() == str(tmp_path / "other.stl")


def test_single_and_range_angles(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    assert not panel.alpha.is_range
    assert panel.run_button.text() == "Run 1 direction"

    panel.alpha.start.setValue(30.0)
    request = panel.request()
    assert (request.alpha_start, request.alpha_end, request.alpha_step) == (30.0, 30.0, 1.0)

    # Range starts at the single angle and shows which values it calculates.
    panel.alpha.kind.button(1).click()
    assert panel.alpha.values() == (30.0, 90.0, 15.0)
    assert panel.alpha.note.text() == "30°, 45°, 60°, 75°, 90°  ·  5 values"
    assert panel.run_button.text() == "Run 5 directions"
    panel.alpha.step.setValue(1.0)
    assert panel.alpha.note.text() == "30°, 31°, 32°, … 90°  ·  61 values"

    # Going back to one angle ignores the range but keeps it.
    panel.alpha.kind.button(0).click()
    assert panel.request() == request
    panel.alpha.kind.button(1).click()
    assert panel.alpha.values() == (30.0, 90.0, 1.0)

    # A kept range that does not go with the angle is replaced by a usable one.
    panel.alpha.kind.button(0).click()
    panel.alpha.start.setValue(120.0)
    panel.alpha.kind.button(1).click()
    assert panel.alpha.values() == (120.0, 210.0, 15.0)
    assert panel.run_button.isEnabled()


def test_set_values_reports_one_change(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    requests = []
    panel.request_changed.connect(requests.append)
    panel.alpha.set_values(10.0, -10.0, -5.0)
    assert len(requests) == 1
    assert panel.alpha.values() == (10.0, -10.0, -5.0)
    panel.alpha.set_values(5.0, 5.0, 2.0)
    assert not panel.alpha.is_range
    assert panel.alpha.values() == (5.0, 5.0, 1.0)


def test_segmented_control_picks_one_option(qtbot) -> None:
    control = SegmentedControl()
    qtbot.addWidget(control)
    for text in ("A", "B", "C"):
        control.addItem(text, text.lower())
    changes = []
    control.currentIndexChanged.connect(changes.append)
    assert (control.currentIndex(), control.currentData()) == (0, "a")
    control.button(2).click()
    control.button(2).click()
    assert changes == [2]
    control.setCurrentIndex(control.findData("missing"))
    assert control.currentData() == "c"
    control.show()
    control.activateWindow()
    qtbot.waitUntil(control.isActiveWindow)
    control.button(2).setFocus()
    qtbot.keyClick(control.button(2), QtCore.Qt.Key.Key_Left)
    assert control.currentData() == "b"


def test_long_notes_wrap_inside_a_narrow_panel(qtbot, tmp_path: Path) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = _panel(qtbot, tmp_path)
    panel.setStyleSheet(application_stylesheet())
    panel.resize(panel.minimumWidth(), 500)
    panel.show()
    qtbot.waitExposed(panel)
    viewport = panel.scroll_area.viewport()
    for sweep in ((0.0, 90.0, 0.000001), (-123.456, -123.452, 0.001)):
        panel.alpha.set_values(*sweep)
        QtWidgets.QApplication.processEvents()
        for axis in (panel.alpha, panel.beta):
            right = axis.kind.mapTo(viewport, QtCore.QPoint(axis.kind.width(), 0)).x()
            assert right <= viewport.width()
        note = panel.alpha.note
        assert note.height() >= note.heightForWidth(note.width())


def test_range_note_shows_the_precision_of_the_fields(qtbot, tmp_path: Path) -> None:
    panel = _panel(qtbot, tmp_path)
    panel.alpha.set_values(10.000001, 10.000003, 0.000001)
    assert panel.alpha.note.text() == "10.000001°, 10.000002°, 10.000003°  ·  3 values"
    panel.alpha.set_values(-1.0, 1.0, 0.5)
    assert panel.alpha.note.text() == "-1°, -0.5°, 0°, 0.5°, 1°  ·  5 values"


def test_wide_fonts_keep_every_option_inside_the_panel(qtbot, tmp_path: Path) -> None:
    from cadmetrics.gui.styles import application_stylesheet

    panel = _panel(qtbot, tmp_path)
    font = panel.font()
    font.setLetterSpacing(QtGui.QFont.SpacingType.AbsoluteSpacing, 12.0)
    panel.setFont(font)
    panel.setStyleSheet(application_stylesheet())
    panel.resize(panel.minimumWidth(), 700)
    panel.show()
    qtbot.waitExposed(panel)
    QtWidgets.QApplication.processEvents()
    viewport = panel.scroll_area.viewport()
    for control in (panel.attitude_mode, panel.alpha.kind, panel.beta.kind):
        assert control.mapTo(viewport, QtCore.QPoint(control.width(), 0)).x() <= viewport.width()

    # No page may need more width than the panel has, whatever it shows.
    panel.tolerances_toggle.setChecked(True)
    for area in (panel.scroll_area, panel.settings_scroll):
        assert area.widget().minimumSizeHint().width() <= panel.width()
    panel.sections_mode_button.click()
    QtWidgets.QApplication.processEvents()
    assert panel.scroll_area.widget().minimumSizeHint().width() <= panel.width()
