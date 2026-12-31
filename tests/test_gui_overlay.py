"""The panel of values in the 3D view: its layout, and how VTK shows it."""

from __future__ import annotations

import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

from PySide6 import QtGui  # noqa: E402

from cadmetrics.gui.gui_types import OverlayContent  # noqa: E402
from cadmetrics.gui.overlay import OverlayLayout, draw_overlay, fit_overlay  # noqa: E402

CONTENT = OverlayContent(
    caption="Projected area",
    headline="2.5 m²",
    rows=(("File", "model.stl"), ("Surface area", "6 m²"), ("Volume", "1 m³")),
    note="Values: applied 1/2 components",
)
WIDE = 2000.0
# Qt writes three periods when the font has no ellipsis.
ELLIPSES = ("…", "...")


def _fit(content: OverlayContent, *, width: float = WIDE, height: float = 2000.0):
    layout = fit_overlay(content, QtGui.QFont(), width, height)
    assert layout is not None
    return layout


def _texts(layout: OverlayLayout) -> list[str]:
    return [line.text for line in layout.lines]


def test_result_comes_first_in_large_type_and_values_share_a_column(qapp) -> None:
    lines = {line.text: line for line in _fit(CONTENT).lines}

    first = min(line.y for text, line in lines.items() if text not in ("Projected area", "2.5 m²"))
    assert lines["Projected area"].y < lines["2.5 m²"].y < first
    assert lines["2.5 m²"].font.pixelSize() > 1.5 * lines["1 m³"].font.pixelSize()
    assert lines["model.stl"].x == lines["6 m²"].x == lines["1 m³"].x > lines["File"].x
    assert lines["Volume"].y == lines["1 m³"].y


def test_short_view_leaves_out_rows_and_says_how_many(qapp) -> None:
    full = _fit(CONTENT)
    short = _fit(CONTENT, height=full.height - 1)
    assert short.height < full.height
    assert _texts(short) == [
        "Projected area",
        "2.5 m²",
        "File",
        "model.stl",
        "… 2 more values",
        "Values: applied 1/2 components",
    ]
    # The selected value is the last thing to go.
    headline = _fit(OverlayContent(headline="2.5 m²"))
    assert _texts(_fit(CONTENT, height=headline.height)) == ["2.5 m²"]
    assert fit_overlay(CONTENT, QtGui.QFont(), 500.0, headline.height - 1) is None
    assert fit_overlay(OverlayContent(), QtGui.QFont(), 500.0, 500.0) is None


@pytest.mark.parametrize("text", ["Mesh is not watertight; " * 40, "very_long_file_name" * 40])
def test_long_values_wrap_and_are_elided(qapp, text) -> None:
    layout = _fit(OverlayContent(rows=(("Warnings", text), ("Volume", "1 m³"))), width=300.0)
    assert layout.width <= 301.0
    value_x = next(line.x for line in layout.lines if line.text == "1 m³")
    wrapped = [line for line in layout.lines if line.x == value_x][:-1]
    assert len(wrapped) == 3
    assert wrapped[-1].text.endswith(ELLIPSES)
    assert max(line.y for line in wrapped) < layout.lines[-1].y


@pytest.mark.parametrize("character", ["\U0001f680", "\U00020bb7"])
def test_characters_of_two_utf16_units_wrap_like_others(qapp, character) -> None:
    # A font without the character may draw it with no width, so letters come between.
    name = f"{character}ab" * 12
    content = OverlayContent(rows=(("File", name),))
    width = 0.7 * _fit(content).width
    layout = _fit(content, width=width)
    # The advance of a line can differ a little from the width Qt wrapped it to.
    assert layout.width <= width + 4.0
    label, *parts = _texts(layout)
    assert len(parts) > 1 and "".join(parts) == name

    elided = _texts(_fit(OverlayContent(rows=(("File", name * 20),)), width=180.0))[1:]
    assert len(elided) == 3 and elided[-1].endswith(ELLIPSES)
    assert (name * 20).startswith("".join(elided).rstrip("…."))


def test_panel_image_follows_the_pixel_ratio(qapp) -> None:
    layout = _fit(CONTENT)
    for ratio in (1.0, 1.5, 2.0):
        image = draw_overlay(layout, ratio)
        assert image.width() == round(layout.width * ratio)
        assert image.height() == round(layout.height * ratio)


_DRAW_PANEL = """
import numpy as np
import pyvista as pv

pv.Plotter(off_screen=True).screenshot(return_img=True)
print("can draw", flush=True)

from PySide6 import QtGui
from cadmetrics.gui.overlay import overlay_actor

image = QtGui.QImage(31, 17, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
image.fill(QtGui.QColor("#204060"))
image.setPixelColor(0, 0, QtGui.QColor("#ff0000"))
image.setPixelColor(30, 16, QtGui.QColor("#00ff00"))
plotter = pv.Plotter(off_screen=True, window_size=(200, 100))
plotter.render_window.SetMultiSamples(0)
plotter.set_background("white")
actor = overlay_actor(image, left=10, top=90)
plotter.add_actor(actor, reset_camera=False, pickable=False, render=False)
expected = np.full((100, 200, 3), 255, np.uint8)
expected[10:27, 10:41] = (0x20, 0x40, 0x60)
expected[10, 10] = (255, 0, 0)
expected[26, 40] = (0, 255, 0)
drawn = plotter.screenshot(return_img=True)
assert np.abs(drawn.astype(int) - expected).max() <= 1, np.argwhere(drawn != expected)[:5]
plotter.remove_actor(actor)
plotter.render()
assert (plotter.screenshot(return_img=True) == 255).all()
print("done", flush=True)
"""


def test_vtk_shows_the_panel_pixel_by_pixel() -> None:
    pytest.importorskip("pyvista")
    # In its own process, because VTK can crash where nothing can be drawn.
    result = subprocess.run(
        [sys.executable, "-c", _DRAW_PANEL], capture_output=True, text=True, timeout=120
    )
    if "can draw" not in result.stdout:
        pytest.skip("VTK cannot draw off screen here")
    assert "done" in result.stdout and result.returncode == 0, result.stderr
