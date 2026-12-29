"""Capture the GUI images used in the documentation.

Run ``uv run python scripts/capture_gui_images.py`` on a desktop. It opens the GUI with the bundled
samples, sets up each state, and writes ``docs/assets/gui-*.png``. Your saved GUI settings are not
read or changed. The images have no text added, so the English and Japanese pages share them.
"""

from __future__ import annotations

import argparse
import io
import time
from collections.abc import Callable
from pathlib import Path

from PIL import Image
from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.gui.gui_types import OperationState
from cadmetrics.gui.pyside_app import MainWindow

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
SATELLITE = (SAMPLES / "satellite" / "satellite.step",)
BOX_PAIRS = tuple(
    SAMPLES / "multi_file_step_components" / name for name in ("box_pair_a.step", "box_pair_b.step")
)
WINDOW_SIZE = (1320, 820)
# The -X-Y+Z view, from the front, left, and above.
ANGLED_VIEW = (-1.0, -1.0, 1.0)
MARK_COLOR = QtGui.QColor("#c2410c")
TIMEOUT_SEC = 120.0


class Capture:
    def __init__(self, output: Path) -> None:
        self.output = output
        self.window = MainWindow()
        self.window.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.window.resize(*WINDOW_SIZE)
        self.window.show()
        self.settle()

    def settle(self, seconds: float = 0.5) -> None:
        """Let layouts, timers, and rendering finish."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.01)

    def wait(self, ready: Callable[[], bool]) -> None:
        end = time.monotonic() + TIMEOUT_SEC
        while not ready():
            if time.monotonic() > end:
                raise TimeoutError("The GUI did not finish in time.")
            self.settle(0.05)
        self.settle()

    def idle(self) -> bool:
        return self.window.controller.state is OperationState.IDLE

    def load(self, paths: tuple[Path, ...]) -> None:
        if not self.window.load_dropped_files(paths):
            raise RuntimeError("The GUI did not accept the model files.")
        self.wait(self.idle)

    def run(self) -> None:
        self.window.controls.run_button.click()
        self.wait(self.idle)

    def sweep(self, alpha: tuple[float, float, float], beta: tuple[float, float, float]) -> None:
        controls = self.window.controls
        controls.alpha.set_values(*alpha)
        controls.beta.set_values(*beta)
        self.run()

    def select_result(self, alpha: float, beta: float) -> None:
        results = self.window.results
        for index, row in enumerate(results.rows):
            if row.alpha_deg == alpha and row.beta_deg == beta:
                results.select_source_row(index)
                self.settle()
                return
        raise RuntimeError(f"No result at alpha {alpha}, beta {beta}.")

    def area(self, *widgets: QtWidgets.QWidget) -> QtCore.QRect:
        """Return the window area covered by the widgets."""
        area = QtCore.QRect()
        for widget in widgets:
            corner = widget.mapTo(self.window, QtCore.QPoint(0, 0))
            area = area.united(QtCore.QRect(corner, widget.size()))
        return area

    def grab(self) -> QtGui.QPixmap:
        """Grab the window; Qt leaves the 3D view blank, so draw its own image there."""
        pixmap = self.window.grab()
        plotter = self.window.viewer._plotter
        buffer = io.BytesIO()
        Image.fromarray(plotter.screenshot(return_img=True)).save(buffer, "png")
        view = QtGui.QImage.fromData(buffer.getvalue())
        painter = QtGui.QPainter(pixmap)
        painter.drawImage(self.area(plotter), view)
        painter.end()
        # High-resolution displays give more pixels; keep the images the same size everywhere.
        if pixmap.size() != self.window.size():
            pixmap.setDevicePixelRatio(1)
            pixmap = pixmap.scaled(
                self.window.size(),
                mode=QtCore.Qt.TransformationMode.SmoothTransformation,
            )
        return pixmap

    def save(self, name: str, pixmap: QtGui.QPixmap, area: QtCore.QRect | None = None) -> None:
        if area is not None:
            pixmap = pixmap.copy(area)
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buffer, "PNG")
        image = Image.open(io.BytesIO(buffer.data().data())).convert("RGB")
        path = self.output / f"{name}.png"
        image.save(path, optimize=True)
        print(f"{path.name}: {image.width} x {image.height}, {path.stat().st_size / 1000:.0f} kB")


def mark(pixmap: QtGui.QPixmap, positions: list[QtCore.QPoint]) -> QtGui.QPixmap:
    """Draw circled numbers, which the text next to the image explains."""
    marked = QtGui.QPixmap(pixmap)
    painter = QtGui.QPainter(marked)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    font = QtGui.QFont(QtWidgets.QApplication.font())
    font.setPixelSize(17)
    font.setBold(True)
    painter.setFont(font)
    for number, position in enumerate(positions, start=1):
        circle = QtCore.QRect(0, 0, 28, 28)
        circle.moveCenter(position)
        painter.setPen(QtGui.QPen(QtGui.QColor("white"), 3))
        painter.setBrush(MARK_COLOR)
        painter.drawEllipse(circle)
        painter.drawText(circle, QtCore.Qt.AlignmentFlag.AlignCenter, str(number))
    painter.end()
    return marked


def beside(images: list[QtGui.QPixmap], gap: int = 24) -> QtGui.QPixmap:
    """Join images from left to right on a white background, centered vertically."""
    width = sum(image.width() for image in images) + gap * (len(images) - 1)
    height = max(image.height() for image in images)
    joined = QtGui.QPixmap(width, height)
    joined.fill(QtCore.Qt.GlobalColor.white)
    painter = QtGui.QPainter(joined)
    x = 0
    for image in images:
        painter.drawPixmap(x, (height - image.height()) // 2, image)
        x += image.width() + gap
    painter.end()
    return joined


def capture(output: Path) -> None:
    shot = Capture(output)
    window = shot.window
    controls, viewer, results = window.controls, window.viewer, window.results
    corner = QtCore.QPoint

    shot.save("gui-start", window.grab())

    # One line, with the direction arrow and the centroid in the 3D view.
    shot.load(SATELLITE)
    shot.sweep((0, 90, 15), (0, 0, 1))
    results.chart_view_button.click()
    shot.select_result(45, 0)
    viewer.set_camera(ANGLED_VIEW)
    shot.settle()
    main = shot.grab()
    shot.save("gui-main", main)

    view = shot.area(viewer._plotter)
    values = shot.area(window.metrics)
    panel = shot.area(controls)
    run = shot.area(controls.run_button)
    chart = shot.area(results)
    status = shot.area(window.statusBar())
    marks = [
        corner(panel.right() - 40, run.center().y()),
        corner(panel.right() - 40, panel.center().y() + 120),
        corner(values.center().x(), values.center().y()),
        corner(view.right() - 30, view.top() + 30),
        corner(chart.center().x() + 60, chart.top() + 22),
        corner(status.left() + 160, status.center().y() - 1),
    ]
    shot.save("gui-layout", mark(main, marks))
    model = QtCore.QRect(0, 0, 420, 340)
    model.moveCenter(view.center())
    shot.save("gui-direction", main, model)

    # Several lines.
    shot.sweep((0, 90, 5), (0, 40, 10))
    shot.select_result(45, 20)
    shot.save("gui-chart-lines", shot.grab(), shot.area(results))

    # Cross sections.
    controls.sections_mode_button.click()
    shot.run()
    viewer.set_camera(ANGLED_VIEW)
    shot.settle()
    shot.save("gui-sections", shot.grab(), shot.area(window.metrics, viewer, window.sections))

    # The component list, then the previews of excluding and subtracting a component.
    controls.set_analysis_mode("projection")
    shot.load(BOX_PAIRS)
    controls.toggle_component(2)
    shot.settle()
    exclude = shot.grab()
    controls.step_component_mode.setCurrentIndex(controls.step_component_mode.findData("subtract"))
    shot.settle()
    subtract = shot.grab()
    boxes = QtCore.QRect(0, 0, 330, 230)
    boxes.moveCenter(view.center() + corner(0, 10))
    component_list = shot.area(controls.component_scroll)
    component_list.adjust(-8, 0, 0, 0)
    component_list.setWidth(200)  # The rest of the list is empty.
    shot.save(
        "gui-components",
        beside([exclude.copy(component_list), exclude.copy(boxes), subtract.copy(boxes)]),
    )
    window.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "assets")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    _app = QtWidgets.QApplication([])
    capture(output)


if __name__ == "__main__":
    main()
