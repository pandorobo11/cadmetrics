"""Read the result tables as a macOS accessibility client does, in a separate process."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

CUBE = Path(__file__).parent / "data" / "unit_cube.stl"

# Older PySide6 crashed here or deleted the table's accessibility interface (QTBUG-149612, fixed
# in 6.12.1). Only the native macOS platform runs this code; the offscreen one does not.
_PROBE = r"""
import ctypes
import sys

from PySide6 import QtGui, QtWidgets

from cadmetrics.api import calculate_sections, inspect_model
from cadmetrics.gui.results_panel import ResultsPanel
from cadmetrics.gui.sections_panel import SectionsPanel
from cadmetrics.types import MeasurementRow

app = QtWidgets.QApplication([])
assert app.platformName() == "cocoa"
objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
objc.objc_getClass.argtypes = [ctypes.c_char_p]
objc.objc_getClass.restype = ctypes.c_void_p
objc.sel_registerName.argtypes = [ctypes.c_char_p]
objc.sel_registerName.restype = ctypes.c_void_p


def send(receiver, selector, result=ctypes.c_void_p, arguments=(), types=()):
    method = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *types)
    return method(("objc_msgSend", objc))(
        receiver, objc.sel_registerName(selector.encode()), *arguments
    )


def items(array):
    return [
        send(array, "objectAtIndex:", arguments=(i,), types=(ctypes.c_ulong,))
        for i in range(send(array, "count", ctypes.c_ulong))
    ]


def text(cell, attribute):
    return send(send(cell, attribute), "UTF8String", ctypes.c_char_p).decode()


def check(panel, select, row_count):
    panel.table_view_button.setChecked(True)
    panel.resize(900, 300)
    panel.show()
    app.processEvents()
    table = panel.table
    assert table.isVisible()
    table_id = QtGui.QAccessible.uniqueId(QtGui.QAccessible.queryAccessibleInterface(table))
    native = send(
        objc.objc_getClass(b"QMacAccessibilityElement"),
        "elementWithId:",
        arguments=(table_id,),
        types=(ctypes.c_uint,),
    )
    assert native
    # Create the native rows and cells before asking for the selected ones.
    native_rows = items(send(native, "accessibilityRows"))
    assert len(native_rows) == row_count
    for row in native_rows:
        assert items(send(row, "accessibilityChildren"))
    for row in range(row_count):
        select(row)
        app.processEvents()
        selected = items(send(native, "accessibilitySelectedChildren"))
        assert QtGui.QAccessible.accessibleInterface(table_id) is not None
        # macOS lists the selected cells that are on screen.
        on_screen = [
            index.data()
            for index in table.selectionModel().selectedIndexes()
            if table.visualRect(index).intersects(table.viewport().rect())
        ]
        assert len(on_screen) > 1
        assert [text(cell, "accessibilityTitle") for cell in selected] == on_screen
        assert {text(cell, "accessibilityRole") for cell in selected} == {"AXCell"}
    panel.close()


results = ResultsPanel()
rows = [
    MeasurementRow(
        file="model.stl",
        input_unit="m",
        output_unit="m",
        roll_deg=0.0,
        alpha_deg=float(alpha),
        beta_deg=0.0,
        volume=1.0,
        surface_area=6.0,
        projected_area=1.0,
        is_watertight=True,
    )
    for alpha in range(3)
]
results.set_rows(rows)
check(results, results.select_source_row, len(rows))

sections = SectionsPanel()
sections.set_result(calculate_sections(inspect_model(sys.argv[1]), section_count=5))
check(sections, sections.select_row, len(sections.rows))
"""


@pytest.mark.skipif(sys.platform != "darwin", reason="uses the native macOS accessibility API")
def test_selected_rows_stay_readable_by_accessibility_clients() -> None:
    env = {**os.environ, "QT_QPA_PLATFORM": "cocoa"}
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, str(CUBE)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
