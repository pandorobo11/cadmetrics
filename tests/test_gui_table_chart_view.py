"""The table and the chart of the results: one at a time, or side by side in a wide window."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402
from test_gui_viewer import _row  # noqa: E402

from cadmetrics import inspect_model  # noqa: E402
from cadmetrics.gui.results_panel import ResultsPanel  # noqa: E402
from cadmetrics.gui.sections_panel import SectionsPanel  # noqa: E402
from cadmetrics.gui.styles import application_stylesheet  # noqa: E402
from cadmetrics.sections import calculate_sections  # noqa: E402

CUBE = Path(__file__).parent / "data" / "unit_cube.stl"
WIDE = 1200
NARROW = 800


@pytest.fixture(params=[ResultsPanel, SectionsPanel])
def panel(request, qtbot):
    panel = request.param()
    qtbot.addWidget(panel)
    panel.setStyleSheet(application_stylesheet())
    panel.resize(NARROW, 400)
    panel.show()
    qtbot.waitExposed(panel)
    if isinstance(panel, ResultsPanel):
        panel.set_rows(
            [replace(_row(), alpha_deg=float(a), projected_area=1.0 + a) for a in range(60)]
        )
    else:
        panel.set_result(calculate_sections(inspect_model(CUBE), section_count=61))
    return panel


def _shown(panel) -> tuple[bool, bool]:
    return panel.table.isVisible(), panel.chart.isVisible()


def test_both_are_shown_only_while_the_panel_is_wide(panel, qtbot) -> None:
    before = _shown(panel)
    assert sorted(before) == [False, True]
    assert panel.view.switch.isVisible()

    panel.resize(WIDE, 400)
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))
    assert not panel.view.switch.isVisible()
    assert panel.save_image_button.isVisible()
    assert panel.chart.width() > panel.table.width() > 300

    # Back to the one that was chosen before.
    panel.resize(NARROW, 400)
    qtbot.waitUntil(lambda: _shown(panel) == before)
    assert panel.view.switch.isVisible()


def test_narrowing_while_another_panel_is_shown_still_picks_one(panel, qtbot) -> None:
    before = _shown(panel)
    stack = QtWidgets.QStackedWidget()
    qtbot.addWidget(stack)
    stack.addWidget(panel)
    stack.addWidget(QtWidgets.QWidget())
    stack.resize(WIDE, 400)
    stack.show()
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))

    stack.setCurrentIndex(1)
    stack.resize(NARROW, 400)
    qtbot.waitUntil(lambda: stack.width() == NARROW)
    stack.setCurrentIndex(0)
    qtbot.waitUntil(lambda: _shown(panel) == before)
    assert panel.view.switch.isVisible()
    panel.setParent(None)  # The fixture closes the panel, not the stack.


def test_narrowing_without_results_still_picks_one(qtbot) -> None:
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    panel.resize(WIDE, 400)
    panel.show()
    rows = [replace(_row(), alpha_deg=float(a)) for a in range(3)]
    panel.set_rows(rows)
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))
    panel.clear()
    panel.resize(NARROW, 400)
    panel.set_rows(rows)
    qtbot.waitUntil(lambda: _shown(panel) == (True, False))
    assert panel.view.switch.isVisible()


@pytest.mark.parametrize("sizes", [[0, 1200], [1200, 0]])
def test_divider_cannot_hide_the_chart_or_the_table(panel, qtbot, sizes) -> None:
    panel.resize(WIDE, 400)
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))
    panel.view.moveSplitter(sizes[0], 1)
    assert min(panel.view.sizes()) >= 200


def test_a_row_chosen_in_the_chart_is_in_view_in_the_table(panel, qtbot) -> None:
    panel.chart_view_button.click()
    panel.chart.row_clicked.emit(50)
    panel.resize(WIDE, 400)
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))

    def in_view() -> bool:
        row = panel.table.visualRect(panel.table.currentIndex())
        return row.isValid() and panel.table.viewport().rect().contains(
            QtCore.QRect(0, row.top(), 1, row.height())
        )

    qtbot.waitUntil(in_view)
    for height in range(399, 299, -1):
        panel.resize(WIDE, height)
        QtWidgets.QApplication.processEvents()
        assert in_view(), height
    # And the other way round.
    panel.table.setCurrentIndex(panel.table.model().index(3, panel.table.currentIndex().column()))
    assert panel.chart._selected == 3


def test_switching_back_to_the_table_keeps_its_scroll_position(panel, qtbot) -> None:
    panel.table_view_button.click()
    panel.table.setCurrentIndex(panel.table.model().index(0, panel.table.columnAt(5)))
    scroll = panel.table.horizontalScrollBar()
    qtbot.waitUntil(lambda: scroll.maximum() > 0)
    scroll.setValue(scroll.maximum())
    position = scroll.value()
    panel.chart_view_button.click()
    panel.table_view_button.click()
    assert scroll.value() == position


def test_a_wide_panel_without_results_shows_the_message(qtbot) -> None:
    panel = ResultsPanel()
    qtbot.addWidget(panel)
    panel.resize(WIDE, 400)
    panel.show()
    assert panel.empty_state.isVisible()
    assert not panel.save_image_button.isVisible()
    panel.set_rows([replace(_row(), alpha_deg=float(a)) for a in range(3)])
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))
    assert not panel.view.switch.isVisible()


def test_side_by_side_view_does_not_keep_the_window_wide(panel, qtbot) -> None:
    panel.resize(WIDE, 400)
    qtbot.waitUntil(lambda: _shown(panel) == (True, True))
    assert panel.minimumSizeHint().width() < 700


def test_switch_works_with_the_keyboard(panel, qtbot) -> None:
    before = _shown(panel)
    button = panel.table_view_button if before[1] else panel.chart_view_button
    button.setFocus()
    qtbot.keyClick(button, QtCore.Qt.Key.Key_Space)
    assert _shown(panel) == before[::-1]
