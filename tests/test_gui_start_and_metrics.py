"""The start screen, and the key values above the 3D view."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402
from test_gui_sections import _FakeViewer  # noqa: E402
from test_gui_viewer import _model, _row  # noqa: E402

from cadmetrics.gui import pyside_app, start_screen  # noqa: E402
from cadmetrics.gui.gui_types import OperationState  # noqa: E402
from cadmetrics.gui.metrics_bar import NO_VALUE  # noqa: E402

CUBE = Path(__file__).parent / "data" / "unit_cube.stl"


@pytest.fixture
def make_window(qtbot, monkeypatch):
    monkeypatch.setattr(pyside_app, "ModelViewer", _FakeViewer)
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *args: None)

    def make(settings: QtCore.QSettings | None = None):
        window = pyside_app.MainWindow(settings=settings)
        qtbot.addWidget(window)
        return window

    return make


@pytest.fixture
def window(make_window):
    return make_window()


@pytest.fixture
def cube_window(window, qtbot):
    """A window with the unit cube loaded and its projected area calculated."""
    window.load_dropped_files((CUBE,))
    qtbot.waitUntil(lambda: _idle(window) and window.controls.run_button.isEnabled(), timeout=20000)
    window.controls.run_button.click()
    qtbot.waitUntil(lambda: _idle(window) and bool(window.results.rows), timeout=20000)
    return window


def _idle(window) -> bool:
    return window.controller.state is OperationState.IDLE


def _drag(path: Path) -> QtGui.QDragEnterEvent:
    mime = QtCore.QMimeData()
    mime.setUrls([QtCore.QUrl.fromLocalFile(str(path))])
    event = QtGui.QDragEnterEvent(
        QtCore.QPoint(10, 10),
        QtCore.Qt.DropAction.CopyAction,
        mime,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    event.keep_mime = mime  # Qt does not own the data.
    return event


# Start screen


def test_window_starts_with_the_drop_area_until_a_file_is_opened(window, qtbot) -> None:
    window.show()
    assert window.start_screen.isVisible()
    assert not window.controls.isVisible()
    assert not window.run_action.isEnabled()
    assert not window.toggle_controls_action.isEnabled()
    assert window.open_action.isEnabled()

    assert window.load_dropped_files((CUBE,))
    # The controls show the progress of the first load.
    assert window.controls.isVisible()
    assert not window.start_screen.isVisible()
    qtbot.waitUntil(lambda: _idle(window), timeout=20000)
    assert window.run_action.isEnabled()
    assert window.toggle_controls_action.isEnabled()


def test_a_file_that_cannot_be_read_leaves_the_start_screen(window, qtbot, tmp_path) -> None:
    broken = tmp_path / "broken.stl"
    broken.write_bytes(b"not a model")
    window.load_dropped_files((broken,))
    qtbot.waitUntil(lambda: _idle(window), timeout=20000)
    # The controls name the file, and offer to open another one.
    assert window.workspace_shown
    assert window.controls.browse_button.isEnabled()


def test_open_button_uses_the_same_dialog_as_the_controls(window, monkeypatch) -> None:
    dialogs = []
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getOpenFileNames",
        lambda *args, **kwargs: (dialogs.append(args), ([], ""))[1],
    )
    window.start_screen.open_button.click()
    window.start_screen.more_samples_button.click()
    assert len(dialogs) == 2
    # Closing the dialogs without a file keeps the start screen.
    assert not window.workspace_shown


def test_start_samples_exist_and_load(window, monkeypatch) -> None:
    buttons = window.start_screen.sample_buttons
    assert len(buttons) == len(start_screen.START_SAMPLES)
    loads = []
    monkeypatch.setattr(window.controls, "load_files", loads.append)
    for button in buttons:
        button.click()
    assert [len(paths) for paths in loads] == [1, 2]
    assert all(path.is_file() for paths in loads for path in paths)


def test_start_screen_without_samples_only_offers_files(qtbot, monkeypatch) -> None:
    def missing() -> Path:
        raise FileNotFoundError

    monkeypatch.setattr(start_screen, "samples_dir", missing)
    screen = start_screen.StartScreen()
    qtbot.addWidget(screen)
    screen.show()
    assert screen.open_button.isVisible()
    assert not screen.samples.isVisible()


def test_drop_area_lights_up_only_for_model_files(window, tmp_path) -> None:
    area = window.start_screen.drop_area
    window.dragEnterEvent(_drag(tmp_path / "notes.txt"))
    assert not area.property("active")
    window.dragEnterEvent(_drag(CUBE))
    assert area.property("active") is True
    window.dragLeaveEvent(QtGui.QDragLeaveEvent())
    assert area.property("active") is False


def test_closing_on_the_start_screen_keeps_the_saved_layout(make_window, qtbot, tmp_path) -> None:
    def settings() -> QtCore.QSettings:
        return QtCore.QSettings(str(tmp_path / "gui.ini"), QtCore.QSettings.Format.IniFormat)

    first = make_window(settings())
    first.resize(1320, 820)
    first.show_workspace()
    first.show()
    qtbot.waitExposed(first)
    first.root_splitter.setSizes([470, 850])
    first.right_splitter.setSizes([300, 420])
    qtbot.waitUntil(lambda: abs(first.controls.width() - 470) <= 10)
    first.close()

    second = make_window(settings())
    second.resize(1320, 820)
    second.show()
    qtbot.waitExposed(second)

    # Another window saves its layout while this one stays on the start screen.
    other = make_window(settings())
    other.resize(1320, 820)
    other.show_workspace()
    other.show()
    qtbot.waitExposed(other)
    other.root_splitter.setSizes([420, 900])
    other.right_splitter.setSizes([420, 300])
    qtbot.waitUntil(lambda: abs(other.controls.width() - 420) <= 10)
    width, heights = other.controls.width(), other.right_splitter.sizes()
    other.set_controls_visible(False)
    other.close()
    second.close()

    third = make_window(settings())
    third.resize(1320, 820)
    third.show()
    qtbot.waitExposed(third)
    third.show_workspace()
    assert third.controls_visible is False
    third.set_controls_visible(True)
    qtbot.waitUntil(lambda: third.controls.isVisible() and third.controls.width() > 0)
    assert third.controls.width() == pytest.approx(width, abs=10)
    assert third.right_splitter.sizes() == pytest.approx(heights, abs=10)


# Values above the 3D view


def test_values_follow_the_selected_result(cube_window) -> None:
    window = cube_window
    metrics = window.metrics
    assert metrics.volume.value.text() == "1 m³"
    assert metrics.surface_area.value.text() == "6 m²"
    assert metrics.base_area.value.text() == "1 m²"
    assert metrics.result.value.text() == "1 m²"

    first = window.results.rows[0]
    window._on_results_ready(
        [first, replace(first, alpha_deg=157.5, beta_deg=-0.25, projected_area=1.25)]
    )
    window.results.select_source_row(1)
    assert metrics.result.value.text() == "1.25 m²"
    # Angles are not rounded to whole degrees.
    assert metrics.result.caption.text() == "Projected area  ·  Alpha 157.5°  ·  Beta -0.25°"


def test_last_value_stays_but_is_marked_when_the_inputs_change(cube_window) -> None:
    window = cube_window
    result = window.metrics.result
    window.controls.beta.set_values(30.0, 30.0, 1.0)
    assert window.results.is_stale
    assert result.value.text() == "1 m²"
    assert result.value.property("stale") is True
    assert "out of date" in result.caption.text()

    window.controls.beta.set_values(0.0, 0.0, 1.0)
    assert not window.results.is_stale
    assert result.value.property("stale") is False
    assert "out of date" not in result.caption.text()


def test_a_new_calculation_or_model_clears_the_old_value(cube_window) -> None:
    window = cube_window
    window._invalidate_results()
    assert window.metrics.result.value.text() == NO_VALUE
    assert window.metrics.result.caption.text() == "Projected area"


def test_values_switch_with_the_calculation(cube_window, qtbot) -> None:
    window = cube_window
    result = window.metrics.result
    window.controls.sections_mode_button.click()
    assert result.caption.text() == "Section area"
    assert result.value.text() == NO_VALUE

    window.controls.run_button.click()
    qtbot.waitUntil(lambda: _idle(window) and bool(window.sections.rows), timeout=20000)
    window.sections.select_row(3)
    row = window.sections.rows[3]
    assert result.caption.text() == f"Section area  ·  x {row.x:.6g} m"
    assert result.value.text() == "1 m²"

    window.controls.projection_mode_button.click()
    assert result.caption.text().startswith("Projected area")
    assert result.value.text() == "1 m²"


def test_model_values_are_dimmed_while_changes_are_not_applied(cube_window) -> None:
    window = cube_window
    volume = window.metrics.volume
    window.controls.output_unit.setCurrentText("mm")
    assert volume.value.text() == "1 m³"
    assert volume.value.property("stale") is True
    assert "Update 3D View" in volume.toolTip()
    window.controls.output_unit.setCurrentText("m")
    assert volume.value.property("stale") is False
    assert volume.toolTip() == ""


def test_values_wrap_in_a_narrow_window(window, qtbot) -> None:
    metrics = window.metrics
    metrics.set_model(_model())
    metrics.set_result("Projected area", details="x" * 20, area=_row().projected_area, unit="m")
    window.show_workspace()
    assert metrics.minimumSizeHint().width() < 400
    assert metrics.heightForWidth(300) > metrics.heightForWidth(1200)
